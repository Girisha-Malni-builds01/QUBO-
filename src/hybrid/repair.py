"""Decode QUBO selections, validate them, then greedily repair/fill."""
from ..geometry import overlaps, within_bounds, orientations
from ..classical.ffd import find_position
from ..models import Container, Package, Placement
from ..feasibility import validate_packing

def repair_solution(container: Container, packages: list[Package],
                    candidates: list[Placement], selected_indices: list[int]):
    package_map = {p.package_id: p for p in packages}
    selected = []
    used = set()
    weight = 0.0
    # Deterministic decode: larger-volume packages first, then package_id and geometry.
    chosen = [candidates[i] for i in selected_indices if 0 <= i < len(candidates)]
    chosen.sort(key=lambda p: (
        -package_map[p.package_id].volume, p.package_id,
        p.z, p.y, p.x, p.length, p.width, p.height,
    ))
    for pl in chosen:
        pkg = package_map.get(pl.package_id)
        if pkg is None or pkg.package_id in used:
            continue
        if not within_bounds(container, pl):
            continue
        allowed = set(orientations(pkg)) if pkg.can_rotate else {(pkg.length, pkg.width, pkg.height)}
        if (pl.length, pl.width, pl.height) not in allowed:
            continue
        if weight + pkg.weight > container.max_payload_weight + 1e-9:
            continue
        if any(overlaps(pl, other) for other in selected):
            continue
        selected.append(pl)
        used.add(pkg.package_id)
        weight += pkg.weight

    # Classical repair/fill for packages not retained by QUBO.
    unplaced = []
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

    report = validate_packing(container, packages, selected)
    return selected, unplaced, report
