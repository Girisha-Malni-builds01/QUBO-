"""Decode QUBO selections, validate them, then greedily repair/fill."""
from ..geometry import overlaps, within_bounds, orientations
from ..classical.ffd import find_position
from ..models import Container, Package, Placement
from ..feasibility import validate_packing


def repair_solution_with_stats(container: Container, packages: list[Package],
                               candidates: list[Placement], selected_indices: list[int]):
    """Decode QUBO selections, repair constraint violations, and return repair telemetry."""
    package_map = {p.package_id: p for p in packages}
    selected = []
    used = set()
    weight = 0.0

    dropped_duplicate = 0
    dropped_bounds = 0
    dropped_orientation = 0
    dropped_weight = 0
    dropped_overlap = 0
    dropped_unknown = 0

    # Deterministic decode: larger-volume packages first, then package_id and geometry.
    chosen = [candidates[i] for i in selected_indices if 0 <= i < len(candidates)]
    chosen.sort(key=lambda p: (
        -package_map[p.package_id].volume if p.package_id in package_map else 0,
        p.package_id,
        p.z, p.y, p.x, p.length, p.width, p.height,
    ))
    for pl in chosen:
        pkg = package_map.get(pl.package_id)
        if pkg is None:
            dropped_unknown += 1
            continue
        if pkg.package_id in used:
            dropped_duplicate += 1
            continue
        if not within_bounds(container, pl):
            dropped_bounds += 1
            continue
        allowed = set(orientations(pkg)) if pkg.can_rotate else {(pkg.length, pkg.width, pkg.height)}
        if (pl.length, pl.width, pl.height) not in allowed:
            dropped_orientation += 1
            continue
        if weight + pkg.weight > container.max_payload_weight + 1e-9:
            dropped_weight += 1
            continue
        if any(overlaps(pl, other) for other in selected):
            dropped_overlap += 1
            continue
        selected.append(pl)
        used.add(pkg.package_id)
        weight += pkg.weight

    qubo_accepted_count = len(selected)

    # Classical repair/fill for packages not retained by QUBO.
    unplaced = []
    repair_added_count = 0
    for pkg in sorted(packages, key=lambda p: (-p.volume, p.package_id)):
        if pkg.package_id in used:
            continue
        pl = find_position(container, pkg, selected, weight)
        if pl is None:
            unplaced.append(pkg.package_id)
        else:
            selected.append(pl)
            used.add(pkg.package_id)
            weight += pkg.weight
            repair_added_count += 1

    qubo_dropped_count = (
        dropped_unknown
        + dropped_duplicate
        + dropped_bounds
        + dropped_orientation
        + dropped_weight
        + dropped_overlap
    )
    repair_stats = {
        "qubo_selected_raw": len(chosen),
        "qubo_accepted_count": qubo_accepted_count,
        "qubo_dropped_count": qubo_dropped_count,
        "dropped_duplicate": dropped_duplicate,
        "dropped_bounds": dropped_bounds,
        "dropped_orientation": dropped_orientation,
        "dropped_weight": dropped_weight,
        "dropped_overlap": dropped_overlap,
        "dropped_unknown": dropped_unknown,
        "repair_added_count": repair_added_count,
        "repair_changed_solution": (qubo_dropped_count > 0 or repair_added_count > 0),
    }

    report = validate_packing(container, packages, selected)
    return selected, unplaced, report, repair_stats


def repair_solution(container: Container, packages: list[Package],
                    candidates: list[Placement], selected_indices: list[int]):
    """Decode QUBO selections, validate them, then greedily repair/fill."""
    selected, unplaced, report, _ = repair_solution_with_stats(
        container, packages, candidates, selected_indices
    )
    return selected, unplaced, report
