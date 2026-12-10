"""Geometric operations for axis-aligned rectangular packages."""
from itertools import permutations
from .models import Package, Placement, Container

def orientations(package: Package):
    """Return unique permitted (length, width, height) orientations."""
    original = (package.length, package.width, package.height)
    if not package.can_rotate:
        return [original]
    return sorted(set(permutations(original)), key=lambda d: (-d[0]*d[1], -d[2], d))

def within_bounds(container: Container, p: Placement) -> bool:
    return (p.x >= 0 and p.y >= 0 and p.z >= 0
            and p.x + p.length <= container.length
            and p.y + p.width <= container.width
            and p.z + p.height <= container.height
            and min(p.length, p.width, p.height) > 0)

def overlaps(a: Placement, b: Placement) -> bool:
    """Positive-volume intersection; face/edge/corner contact is allowed."""
    return (a.x < b.x + b.length and a.x + a.length > b.x
            and a.y < b.y + b.width and a.y + a.width > b.y
            and a.z < b.z + b.height and a.z + a.height > b.z)

def make_placement(package: Package, xyz, dims) -> Placement:
    return Placement(package.package_id, int(xyz[0]), int(xyz[1]), int(xyz[2]),
                     int(dims[0]), int(dims[1]), int(dims[2]))
