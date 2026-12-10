"""Generate a bounded set of feasible candidate placements from FFD anchors."""
from ..geometry import orientations, make_placement, within_bounds
from ..classical.ffd import first_fit_decreasing, extreme_points
from ..models import Container, Package, Placement

def generate_candidates(container: Container, packages: list[Package],
                        max_per_package: int = 8):
    if max_per_package < 1:
        raise ValueError("max_per_package must be at least 1.")
    ordered_packages = sorted(packages, key=lambda p: (-p.volume, p.package_id))
    baseline, _ = first_fit_decreasing(container, ordered_packages)
    anchors = extreme_points(container, baseline)
    candidates = []
    for pkg in ordered_packages:
        seen = set()
        # Include the baseline location first when available.
        baseline_for_pkg = next((p for p in baseline if p.package_id == pkg.package_id), None)
        ordered_anchors = []
        if baseline_for_pkg:
            ordered_anchors.append((baseline_for_pkg.x, baseline_for_pkg.y, baseline_for_pkg.z))
        ordered_anchors.extend(anchors)
        for xyz in ordered_anchors:
            for dims in orientations(pkg):
                pl = make_placement(pkg, xyz, dims)
                key = (pl.x, pl.y, pl.z, pl.length, pl.width, pl.height)
                if key in seen or not within_bounds(container, pl):
                    continue
                seen.add(key)
                candidates.append(pl)
                if len(seen) >= max_per_package:
                    break
            if len(seen) >= max_per_package:
                break
    return candidates
