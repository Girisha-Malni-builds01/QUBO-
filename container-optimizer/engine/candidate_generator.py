"""Stage A: Reduced candidate-placement generation for Hybrid QUBO optimisation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Set, Tuple

import numpy as np

from config import DEFAULT_MAX_CANDIDATES_PER_ITEM, DEFAULT_MAX_TOTAL_CANDIDATES, GEOMETRY_EPS
from engine.geometry import (
    coords_overlap,
    expand_packages,
    fits_within_container,
    generate_extreme_points,
    get_orientations,
    placements_overlap,
)
from models.container import ContainerSpec, PackageItem, PackageSpec, Placement


@dataclass(frozen=True)
class CandidatePlacement:
    """A geometrically feasible single-item placement candidate for QUBO selection."""

    var_id: str
    item: PackageItem
    x: float
    y: float
    z: float
    dx: float
    dy: float
    dz: float
    orientation_index: int

    @property
    def volume(self) -> float:
        return self.dx * self.dy * self.dz

    @property
    def weight(self) -> float:
        return self.item.weight

    @property
    def x_max(self) -> float:
        return self.x + self.dx

    @property
    def y_max(self) -> float:
        return self.y + self.dy

    @property
    def z_max(self) -> float:
        return self.z + self.dz

    def to_placement(self) -> Placement:
        return Placement(
            item_id=self.item.item_id,
            package_id=self.item.package_id,
            x=self.x,
            y=self.y,
            z=self.z,
            dx=self.dx,
            dy=self.dy,
            dz=self.dz,
            orientation_index=self.orientation_index,
            weight=self.item.weight,
            color=self.item.color,
        )


def candidates_overlap(a: CandidatePlacement, b: CandidatePlacement, eps: float = GEOMETRY_EPS) -> bool:
    """Return True if two CandidatePlacement boxes overlap in 3D space."""
    return coords_overlap(
        a.x, a.y, a.z, a.x_max, a.y_max, a.z_max,
        b.x, b.y, b.z, b.x_max, b.y_max, b.z_max,
        eps=eps,
    )


def _build_spatial_anchors(
    container: ContainerSpec,
    items: List[PackageItem],
) -> List[Tuple[float, float, float]]:
    """Build a compact set of 3D anchor coordinates using greedy extreme points + coarse grid."""
    anchors: Set[Tuple[float, float, float]] = {(0.0, 0.0, 0.0)}

    # Collect extreme points from a fast bottom-up pass to ensure realistic non-overlapping anchors
    greedy_placements: List[Placement] = []
    for item in sorted(items, key=lambda it: (-it.volume, it.item_id)):
        pts = generate_extreme_points(greedy_placements, container)
        for px, py, pz in pts:
            anchors.add((px, py, pz))
        placed = False
        for px, py, pz in pts:
            for o_idx, dx, dy, dz in get_orientations(
                item.length, item.width, item.height, item.allow_rotation
            ):
                if not fits_within_container(px, py, pz, dx, dy, dz, container):
                    continue
                cand = Placement(
                    item_id=item.item_id,
                    package_id=item.package_id,
                    x=px, y=py, z=pz, dx=dx, dy=dy, dz=dz,
                    orientation_index=o_idx, weight=item.weight, color=item.color,
                )
                if not any(placements_overlap(cand, ex) for ex in greedy_placements):
                    greedy_placements.append(cand)
                    placed = True
                    break
            if placed:
                break

    # Add a coarse regular grid so the QUBO solver has alternative spatial positions to explore
    xs = np.linspace(0.0, max(0.0, container.length - 0.5), num=5)
    ys = np.linspace(0.0, max(0.0, container.width - 0.5), num=3)
    zs = np.linspace(0.0, max(0.0, container.height - 0.5), num=3)
    for x in xs:
        for y in ys:
            for z in zs:
                anchors.add((round(float(x), 4), round(float(y), 4), round(float(z), 4)))

    return sorted(anchors, key=lambda pt: (pt[2], pt[0], pt[1]))


def generate_candidates(
    container: ContainerSpec,
    packages: List[PackageSpec],
    max_candidates_per_item: int = DEFAULT_MAX_CANDIDATES_PER_ITEM,
    max_total_candidates: int = DEFAULT_MAX_TOTAL_CANDIDATES,
) -> Tuple[List[PackageItem], List[CandidatePlacement]]:
    """Generate a reduced, geometrically feasible set of CandidatePlacement objects."""
    items = expand_packages(packages)
    sorted_items = sorted(items, key=lambda it: (-it.volume, -it.weight, it.item_id))

    anchors = _build_spatial_anchors(container, sorted_items)
    candidates: List[CandidatePlacement] = []

    per_item_cap = max(
        2,
        min(max_candidates_per_item, max_total_candidates // max(1, len(sorted_items))),
    )

    for item_idx, item in enumerate(sorted_items):
        if item.weight > container.max_weight + GEOMETRY_EPS:
            continue

        orientations = get_orientations(
            item.length, item.width, item.height, item.allow_rotation
        )

        item_candidates: List[CandidatePlacement] = []
        seen_boxes: Set[Tuple[float, float, float, float, float, float]] = set()

        for x, y, z in anchors:
            for orient_idx, dx, dy, dz in orientations:
                if not fits_within_container(x, y, z, dx, dy, dz, container):
                    continue
                box_key = (
                    round(x, 4), round(y, 4), round(z, 4),
                    round(dx, 4), round(dy, 4), round(dz, 4),
                )
                if box_key in seen_boxes:
                    continue
                seen_boxes.add(box_key)

                var_id = f"x_{item_idx}_{len(item_candidates)}"
                item_candidates.append(
                    CandidatePlacement(
                        var_id=var_id,
                        item=item,
                        x=x,
                        y=y,
                        z=z,
                        dx=dx,
                        dy=dy,
                        dz=dz,
                        orientation_index=orient_idx,
                    )
                )
                if len(item_candidates) >= per_item_cap:
                    break
            if len(item_candidates) >= per_item_cap:
                break

        candidates.extend(item_candidates)
        if len(candidates) >= max_total_candidates:
            candidates = candidates[:max_total_candidates]
            break

    return sorted_items, candidates
