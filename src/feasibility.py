"""Single source of truth for packing feasibility."""
from collections import Counter
from .geometry import within_bounds, overlaps
from .models import Container, Package, Placement

def validate_packing(container: Container, packages: list[Package],
                     placements: list[Placement]) -> dict:
    package_map = {p.package_id: p for p in packages}
    errors = []
    seen = Counter()
    total_weight = 0.0
    total_volume = 0

    for pl in placements:
        seen[pl.package_id] += 1
        if pl.package_id not in package_map:
            errors.append(f"Unknown package ID: {pl.package_id}")
            continue
        pkg = package_map[pl.package_id]
        total_weight += pkg.weight
        total_volume += pl.volume
        if seen[pl.package_id] > 1:
            errors.append(f"Package {pl.package_id} is placed more than once.")
        if not within_bounds(container, pl):
            errors.append(f"Package {pl.package_id} is outside container bounds.")
        allowed = set()
        if pkg.can_rotate:
            from .geometry import orientations
            allowed = set(orientations(pkg))
        else:
            allowed = {(pkg.length, pkg.width, pkg.height)}
        if (pl.length, pl.width, pl.height) not in allowed:
            errors.append(f"Package {pl.package_id} has an unpermitted orientation.")
        if min(pl.length, pl.width, pl.height) <= 0:
            errors.append(f"Package {pl.package_id} has non-positive dimensions.")

    for i in range(len(placements)):
        for j in range(i + 1, len(placements)):
            a, b = placements[i], placements[j]
            if a.package_id == b.package_id:
                continue
            if overlaps(a, b):
                errors.append(f"Packages {a.package_id} and {b.package_id} overlap.")

    if total_weight > container.max_payload_weight + 1e-9:
        errors.append(
            f"Payload exceeded: {total_weight:.2f} kg > "
            f"{container.max_payload_weight:.2f} kg."
        )

    # A package contributes to accepted metrics only if its ID is known,
    # unique, in bounds, correctly oriented, and not involved in a collision.
    invalid_ids = set()
    for msg in errors:
        for pid in package_map:
            if pid in msg:
                invalid_ids.add(pid)
    if total_weight > container.max_payload_weight + 1e-9:
        invalid_ids.update(seen.keys())

    valid_ids = set(seen) - invalid_ids
    valid_placements = [pl for pl in placements if pl.package_id in valid_ids]
    valid_volume = sum(pl.volume for pl in valid_placements)
    valid_weight = sum(package_map[pid].weight for pid in valid_ids if pid in package_map)
    length_used_mm = max((pl.x + pl.length for pl in valid_placements), default=0)

    # Diagnostic only: count valid elevated placements with zero base support.
    # CargoOpt3D does not enforce gravity/load-bearing constraints during packing.
    unsupported_placements = 0
    for pl in valid_placements:
        if pl.z == 0:
            continue
        has_support = any(
            other.package_id != pl.package_id
            and other.z + other.height == pl.z
            and pl.x < other.x + other.length and pl.x + pl.length > other.x
            and pl.y < other.y + other.width and pl.y + pl.width > other.y
            for other in valid_placements
        )
        if not has_support:
            unsupported_placements += 1

    return {
        "feasible": len(errors) == 0,
        "errors": errors,
        "packages_placed": len(placements),
        "unique_packages_placed": len(seen),
        "valid_packages": len(valid_ids),
        "total_weight_kg": round(total_weight, 3),
        "valid_weight_kg": round(valid_weight, 3),
        "valid_packed_volume_mm3": valid_volume,
        "utilisation_percent": 100.0 * valid_volume / container.volume,
        "length_used_mm": length_used_mm,
        "length_utilisation_percent": 100.0 * length_used_mm / container.length,
        "weight_utilisation_percent": 100.0 * valid_weight / container.max_payload_weight,
        "unsupported_placements": unsupported_placements,
        "boundary_violations": sum("outside container" in e for e in errors),
        "overlap_violations": sum("overlap." in e for e in errors),
        "weight_violation": total_weight > container.max_payload_weight + 1e-9,
    }
