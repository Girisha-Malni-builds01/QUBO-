"""3D geometric primitives, orientations, bounding-box checks, and CSV loading."""

from __future__ import annotations

from pathlib import Path
from typing import IO, Iterable, List, Tuple, Union

import pandas as pd

from config import GEOMETRY_EPS
from models.container import ContainerSpec, PackageItem, PackageSpec, Placement

DEFAULT_PALETTE = [
    "#2563EB", "#16A34A", "#DC2626", "#D97706", "#7C3AED", "#0891B2",
    "#DB2777", "#65A30D", "#EA580C", "#0284C4", "#9333EA", "#0D9488",
]


def expand_packages(packages: Iterable[PackageSpec]) -> List[PackageItem]:
    """Expand PackageSpec quantities into individual PackageItem units."""
    items: List[PackageItem] = []
    for pkg in packages:
        if pkg.quantity == 1:
            items.append(
                PackageItem(
                    item_id=pkg.package_id,
                    package_id=pkg.package_id,
                    length=pkg.length,
                    width=pkg.width,
                    height=pkg.height,
                    weight=pkg.weight,
                    allow_rotation=pkg.allow_rotation,
                    color=pkg.color,
                )
            )
        else:
            for idx in range(1, pkg.quantity + 1):
                items.append(
                    PackageItem(
                        item_id=f"{pkg.package_id}#{idx}",
                        package_id=pkg.package_id,
                        length=pkg.length,
                        width=pkg.width,
                        height=pkg.height,
                        weight=pkg.weight,
                        allow_rotation=pkg.allow_rotation,
                        color=pkg.color,
                    )
                )
    return items


def get_orientations(
    length: float,
    width: float,
    height: float,
    allow_rotation: bool = True,
) -> List[Tuple[int, float, float, float]]:
    """Return unique axis-aligned orientations as (orientation_index, dx, dy, dz).

    If allow_rotation is False, only the original (0, length, width, height)
    orientation is returned. Otherwise, up to 6 permutations are returned,
    deduplicated for symmetric dimensions.
    """
    if not allow_rotation:
        return [(0, length, width, height)]

    raw = [
        (0, length, width, height),
        (1, length, height, width),
        (2, width, length, height),
        (3, width, height, length),
        (4, height, length, width),
        (5, height, width, length),
    ]
    seen: set[Tuple[float, float, float]] = set()
    unique: List[Tuple[int, float, float, float]] = []
    for idx, dx, dy, dz in raw:
        key = (round(dx, 9), round(dy, 9), round(dz, 9))
        if key not in seen:
            seen.add(key)
            unique.append((idx, dx, dy, dz))
    return unique


def fits_within_container(
    x: float,
    y: float,
    z: float,
    dx: float,
    dy: float,
    dz: float,
    container: ContainerSpec,
    eps: float = GEOMETRY_EPS,
) -> bool:
    """Return True if the axis-aligned box lies completely inside the container."""
    return (
        x >= -eps
        and y >= -eps
        and z >= -eps
        and (x + dx) <= container.length + eps
        and (y + dy) <= container.width + eps
        and (z + dz) <= container.height + eps
    )


def coords_overlap(
    ax1: float, ay1: float, az1: float, ax2: float, ay2: float, az2: float,
    bx1: float, by1: float, bz1: float, bx2: float, by2: float, bz2: float,
    eps: float = GEOMETRY_EPS,
) -> bool:
    """Return True if two axis-aligned boxes have strictly positive 3D intersection."""
    return (
        ax1 < bx2 - eps
        and ax2 > bx1 + eps
        and ay1 < by2 - eps
        and ay2 > by1 + eps
        and az1 < bz2 - eps
        and az2 > bz1 + eps
    )


def placements_overlap(a: Placement, b: Placement, eps: float = GEOMETRY_EPS) -> bool:
    """Return True if two Placement instances overlap in 3D space."""
    return coords_overlap(
        a.x, a.y, a.z, a.x_max, a.y_max, a.z_max,
        b.x, b.y, b.z, b.x_max, b.y_max, b.z_max,
        eps=eps,
    )


def generate_extreme_points(
    placements: List[Placement],
    container: ContainerSpec,
    eps: float = GEOMETRY_EPS,
) -> List[Tuple[float, float, float]]:
    """Generate sorted candidate (x, y, z) anchor coordinates from existing placements.

    Includes the origin (0, 0, 0) and projections along the positive x, y, z faces
    of placed boxes, sorted bottom-up (z, x, y) for stable, compact packing.
    """
    points: set[Tuple[float, float, float]] = {(0.0, 0.0, 0.0)}
    for p in placements:
        candidates = [
            (round(p.x_max, 6), round(p.y, 6), round(p.z, 6)),
            (round(p.x, 6), round(p.y_max, 6), round(p.z, 6)),
            (round(p.x, 6), round(p.y, 6), round(p.z_max, 6)),
            (round(p.x_max, 6), 0.0, round(p.z, 6)),
            (0.0, round(p.y_max, 6), round(p.z, 6)),
        ]
        for cx, cy, cz in candidates:
            if (
                cx < container.length - eps
                and cy < container.width - eps
                and cz < container.height - eps
            ):
                points.add((cx, cy, cz))

    return sorted(points, key=lambda pt: (pt[2], pt[0], pt[1]))


def load_packages_from_csv(source: Union[str, Path, IO[str], IO[bytes]]) -> List[PackageSpec]:
    """Parse a CSV file or file-like object into a list of PackageSpec objects."""
    df = pd.read_csv(source)
    df.columns = [str(c).strip().lower() for c in df.columns]

    required = {"package_id", "length", "width", "height", "weight"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"CSV is missing required columns: {sorted(missing)}")

    packages: List[PackageSpec] = []
    for idx, row in df.iterrows():
        allow_rot_raw = row.get("allow_rotation", True)
        if isinstance(allow_rot_raw, str):
            allow_rotation = allow_rot_raw.strip().lower() in {"true", "1", "yes", "y"}
        else:
            allow_rotation = bool(allow_rot_raw)

        color_raw = row.get("color", "")
        color = (
            str(color_raw).strip()
            if pd.notna(color_raw) and str(color_raw).strip()
            else DEFAULT_PALETTE[int(idx) % len(DEFAULT_PALETTE)]
        )

        qty_raw = row.get("quantity", 1)
        quantity = int(qty_raw) if pd.notna(qty_raw) else 1

        packages.append(
            PackageSpec(
                package_id=str(row["package_id"]).strip(),
                length=float(row["length"]),
                width=float(row["width"]),
                height=float(row["height"]),
                weight=float(row["weight"]),
                quantity=quantity,
                allow_rotation=allow_rotation,
                color=color,
            )
        )
    return packages
