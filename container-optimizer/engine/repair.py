"""Stage D: Decoding QUBO binary solutions and classical geometric repair."""

from __future__ import annotations

from typing import Dict, List, Tuple

from config import GEOMETRY_EPS
from engine.candidate_generator import CandidatePlacement
from engine.feasibility import FeasibilityReport, validate_solution
from engine.geometry import (
    fits_within_container,
    generate_extreme_points,
    get_orientations,
    placements_overlap,
)
from models.container import ContainerSpec, PackageItem, Placement


def decode_and_repair(
    sample: Dict[str, int],
    candidates: List[CandidatePlacement],
    all_items: List[PackageItem],
    container: ContainerSpec,
) -> Tuple[List[Placement], List[PackageItem], FeasibilityReport, int]:
    """Decode binary QUBO variables into placements, remove conflicts, and repair remaining items.

    The independent feasibility validator is the final authority on validity.
    Returns (final_placements, unloaded_items, feasibility_report, repaired_count).
    """
    selected = [cand for cand in candidates if int(sample.get(cand.var_id, 0)) == 1]
    # Preserve largest valid QUBO selections first
    selected.sort(key=lambda c: (-c.volume, c.z, c.x, c.y, c.item.item_id))

    placements: List[Placement] = []
    placed_item_ids: set[str] = set()
    current_weight = 0.0
    removed_conflicts = 0

    for cand in selected:
        if cand.item.item_id in placed_item_ids:
            removed_conflicts += 1
            continue
        if current_weight + cand.weight > container.max_weight + GEOMETRY_EPS:
            removed_conflicts += 1
            continue
        if not fits_within_container(
            cand.x, cand.y, cand.z, cand.dx, cand.dy, cand.dz, container
        ):
            removed_conflicts += 1
            continue

        placement = cand.to_placement()
        if any(placements_overlap(placement, existing) for existing in placements):
            removed_conflicts += 1
            continue

        placements.append(placement)
        placed_item_ids.add(cand.item.item_id)
        current_weight += cand.weight

    # Classical repair pass: attempt to place remaining unplaced items
    remaining_items = [it for it in all_items if it.item_id not in placed_item_ids]
    remaining_items.sort(key=lambda it: (-it.volume, -it.weight, it.item_id))

    unloaded_items: List[PackageItem] = []
    added_by_repair = 0

    for item in remaining_items:
        if current_weight + item.weight > container.max_weight + GEOMETRY_EPS:
            unloaded_items.append(item)
            continue

        placed = False
        anchor_points = generate_extreme_points(placements, container)
        orientations = get_orientations(
            item.length, item.width, item.height, item.allow_rotation
        )

        for x, y, z in anchor_points:
            for orient_idx, dx, dy, dz in orientations:
                if not fits_within_container(x, y, z, dx, dy, dz, container):
                    continue

                candidate = Placement(
                    item_id=item.item_id,
                    package_id=item.package_id,
                    x=x,
                    y=y,
                    z=z,
                    dx=dx,
                    dy=dy,
                    dz=dz,
                    orientation_index=orient_idx,
                    weight=item.weight,
                    color=item.color,
                )
                if not any(placements_overlap(candidate, existing) for existing in placements):
                    placements.append(candidate)
                    placed_item_ids.add(item.item_id)
                    current_weight += item.weight
                    placed = True
                    added_by_repair += 1
                    break
            if placed:
                break

        if not placed:
            unloaded_items.append(item)

    report = validate_solution(placements, container)
    return placements, unloaded_items, report, removed_conflicts + added_by_repair
