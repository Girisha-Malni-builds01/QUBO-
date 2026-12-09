"""Tests for 3D geometry primitives, orientations, and CSV loading."""

from pathlib import Path

from engine.geometry import (
    coords_overlap,
    expand_packages,
    fits_within_container,
    get_orientations,
    load_packages_from_csv,
)
from models.container import ContainerSpec, PackageSpec


def test_orientations_rotation_allowed_vs_disallowed() -> None:
    rot_allowed = get_orientations(1.2, 0.8, 0.5, allow_rotation=True)
    assert len(rot_allowed) == 6

    rot_disallowed = get_orientations(1.2, 0.8, 0.5, allow_rotation=False)
    assert rot_disallowed == [(0, 1.2, 0.8, 0.5)]

    cube = get_orientations(1.0, 1.0, 1.0, allow_rotation=True)
    assert len(cube) == 1


def test_container_boundary_checks() -> None:
    c = ContainerSpec(length=5.90, width=2.35, height=2.39, max_weight=28000.0)
    assert fits_within_container(0.0, 0.0, 0.0, 5.90, 2.35, 2.39, c)
    assert not fits_within_container(-0.01, 0.0, 0.0, 1.0, 1.0, 1.0, c)
    assert not fits_within_container(5.0, 0.0, 0.0, 1.0, 1.0, 1.0, c)
    assert not fits_within_container(0.0, 2.0, 0.0, 1.0, 0.5, 1.0, c)
    assert not fits_within_container(0.0, 0.0, 2.0, 1.0, 1.0, 0.5, c)


def test_overlap_detection_touching_vs_intersecting() -> None:
    # Touching faces at x=1.0 should NOT overlap
    assert not coords_overlap(0.0, 0.0, 0.0, 1.0, 1.0, 1.0, 1.0, 0.0, 0.0, 2.0, 1.0, 1.0)
    # Overlapping by 0.1 along x should overlap
    assert coords_overlap(0.0, 0.0, 0.0, 1.1, 1.0, 1.0, 1.0, 0.0, 0.0, 2.0, 1.0, 1.0)


def test_expand_packages_and_sample_csv() -> None:
    pkgs = [PackageSpec("A", 1.0, 1.0, 1.0, 10.0, quantity=3)]
    items = expand_packages(pkgs)
    assert [i.item_id for i in items] == ["A#1", "A#2", "A#3"]

    csv_path = Path(__file__).resolve().parents[1] / "data" / "sample_packages.csv"
    loaded = load_packages_from_csv(csv_path)
    assert len(loaded) == 12
