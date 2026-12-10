"""Deterministic First-Fit Decreasing 3D packing heuristic."""
from ..geometry import orientations, make_placement, within_bounds, overlaps
from ..models import Container, Package, Placement

def extreme_points(container: Container, placements: list[Placement]):
    points = {(0, 0, 0)}
    for p in placements:
        points.add((p.x + p.length, p.y, p.z))
        points.add((p.x, p.y + p.width, p.z))
        points.add((p.x, p.y, p.z + p.height))
    return sorted(points, key=lambda q: (q[2], q[1], q[0]))

def find_position(container: Container, package: Package,
                  existing: list[Placement], current_weight: float):
    if current_weight + package.weight > container.max_payload_weight + 1e-9:
        return None
    for xyz in extreme_points(container, existing):
        for dims in orientations(package):
            candidate = make_placement(package, xyz, dims)
            if not within_bounds(container, candidate):
                continue
            if any(overlaps(candidate, p) for p in existing):
                continue
            return candidate
    return None

def first_fit_decreasing(container: Container, packages: list[Package]):
    placements = []
    unplaced = []
    weight = 0.0
    ordered = sorted(packages, key=lambda p: (-p.volume, p.package_id))
    for pkg in ordered:
        candidate = find_position(container, pkg, placements, weight)
        if candidate is None:
            unplaced.append(pkg.package_id)
        else:
            placements.append(candidate)
            weight += pkg.weight
    return placements, unplaced
