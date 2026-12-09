"""Independent geometric and capacity feasibility validator."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List

from config import GEOMETRY_EPS
from engine.geometry import fits_within_container, placements_overlap
from models.container import ContainerSpec, Placement


@dataclass
class FeasibilityReport:
    """Detailed validation result for a set of container placements."""

    is_feasible: bool
    boundary_violations: int
    overlap_violations: int
    weight_violation: bool
    duplicate_item_violations: int
    total_weight: float
    total_volume: float
    errors: List[str] = field(default_factory=list)


def validate_solution(
    placements: List[Placement],
    container: ContainerSpec,
    eps: float = GEOMETRY_EPS,
) -> FeasibilityReport:
    """Independently verify boundary, 3D overlap, uniqueness, and payload weight constraints."""
    errors: List[str] = []
    boundary_violations = 0
    overlap_violations = 0
    duplicate_item_violations = 0
    seen_items: set[str] = set()

    for p in placements:
        if p.item_id in seen_items:
            duplicate_item_violations += 1
            errors.append(f"Duplicate placement for item '{p.item_id}'.")
        seen_items.add(p.item_id)

        if not fits_within_container(p.x, p.y, p.z, p.dx, p.dy, p.dz, container, eps=eps):
            boundary_violations += 1
            errors.append(
                f"Boundary violation for '{p.item_id}' at ({p.x:.3f}, {p.y:.3f}, {p.z:.3f}) "
                f"with size ({p.dx:.3f}, {p.dy:.3f}, {p.dz:.3f})."
            )

    n = len(placements)
    for i in range(n):
        for j in range(i + 1, n):
            if placements_overlap(placements[i], placements[j], eps=eps):
                overlap_violations += 1
                errors.append(
                    f"Overlap violation between '{placements[i].item_id}' and '{placements[j].item_id}'."
                )

    total_weight = sum(p.weight for p in placements)
    total_volume = sum(p.volume for p in placements)
    weight_violation = total_weight > container.max_weight + eps
    if weight_violation:
        errors.append(
            f"Weight violation: loaded {total_weight:.2f} kg exceeds max {container.max_weight:.2f} kg."
        )

    is_feasible = (
        boundary_violations == 0
        and overlap_violations == 0
        and duplicate_item_violations == 0
        and not weight_violation
    )

    return FeasibilityReport(
        is_feasible=is_feasible,
        boundary_violations=boundary_violations,
        overlap_violations=overlap_violations,
        weight_violation=weight_violation,
        duplicate_item_violations=duplicate_item_violations,
        total_weight=total_weight,
        total_volume=total_volume,
        errors=errors,
    )
