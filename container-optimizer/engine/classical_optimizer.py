"""Classical deterministic First-Fit Decreasing (FFD) 3D container loading baseline."""

from __future__ import annotations

import time
from typing import List

from config import GEOMETRY_EPS
from engine.feasibility import validate_solution
from engine.geometry import (
    expand_packages,
    fits_within_container,
    generate_extreme_points,
    get_orientations,
    placements_overlap,
)
from models.container import (
    ContainerSpec,
    OptimizationMetrics,
    OptimizationResult,
    PackageItem,
    PackageSpec,
    Placement,
)


def run_classical_ffd(
    container: ContainerSpec,
    packages: List[PackageSpec],
) -> OptimizationResult:
    """Pack packages into the container using deterministic First-Fit Decreasing (FFD)."""
    start_time = time.perf_counter()

    items = expand_packages(packages)
    sorted_items = sorted(
        items,
        key=lambda it: (-it.volume, -it.weight, it.item_id),
    )

    placements: List[Placement] = []
    unloaded_items: List[PackageItem] = []
    current_weight = 0.0

    for item in sorted_items:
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
                    current_weight += item.weight
                    placed = True
                    break
            if placed:
                break

        if not placed:
            unloaded_items.append(item)

    runtime = time.perf_counter() - start_time
    report = validate_solution(placements, container)

    vol_util = (report.total_volume / container.volume) * 100.0 if container.volume > 0 else 0.0
    wt_util = (report.total_weight / container.max_weight) * 100.0 if container.max_weight > 0 else 0.0

    metrics = OptimizationMetrics(
        algorithm_name="Classical FFD",
        solver_info="Deterministic First-Fit Decreasing (Extreme-Point)",
        total_items=len(items),
        loaded_count=len(placements),
        unloaded_count=len(unloaded_items),
        loaded_volume=report.total_volume,
        volume_utilization_pct=vol_util,
        loaded_weight=report.total_weight,
        weight_utilization_pct=wt_util,
        runtime_seconds=runtime,
        boundary_violations=report.boundary_violations,
        overlap_violations=report.overlap_violations,
        weight_violation=report.weight_violation,
        is_feasible=report.is_feasible,
    )

    return OptimizationResult(
        container=container,
        packages=packages,
        placements=placements,
        unloaded_items=unloaded_items,
        metrics=metrics,
        validation_errors=report.errors,
    )
