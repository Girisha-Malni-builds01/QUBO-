"""Tests for independent geometric and weight feasibility validator."""

from engine.feasibility import validate_solution
from models.container import ContainerSpec, Placement


def test_valid_placements_pass() -> None:
    c = ContainerSpec(length=4.0, width=2.0, height=2.0, max_weight=500.0)
    placements = [
        Placement("A", "A", 0.0, 0.0, 0.0, 2.0, 1.0, 1.0, 0, 200.0, "#111111"),
        Placement("B", "B", 2.0, 0.0, 0.0, 2.0, 1.0, 1.0, 0, 250.0, "#222222"),
    ]
    report = validate_solution(placements, c)
    assert report.is_feasible
    assert report.boundary_violations == 0
    assert report.overlap_violations == 0
    assert not report.weight_violation


def test_boundary_overlap_and_weight_violations_detected() -> None:
    c = ContainerSpec(length=3.0, width=2.0, height=2.0, max_weight=300.0)
    placements = [
        Placement("A", "A", 0.0, 0.0, 0.0, 2.0, 1.0, 1.0, 0, 200.0, "#111111"),
        Placement("B", "B", 1.5, 0.0, 0.0, 2.0, 1.0, 1.0, 0, 200.0, "#222222"),
    ]
    report = validate_solution(placements, c)
    assert not report.is_feasible
    assert report.boundary_violations == 1  # B extends to x=3.5 > 3.0
    assert report.overlap_violations == 1   # A and B overlap on [1.5, 2.0]
    assert report.weight_violation          # 400 > 300
