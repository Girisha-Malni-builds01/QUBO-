"""Tests for Classical First-Fit Decreasing (FFD) baseline."""

from pathlib import Path

from engine.classical_optimizer import run_classical_ffd
from engine.feasibility import validate_solution
from engine.geometry import load_packages_from_csv
from models.container import ContainerSpec, PackageSpec


def test_classical_ffd_sample_dataset_feasible() -> None:
    csv_path = Path(__file__).resolve().parents[1] / "data" / "sample_packages.csv"
    packages = load_packages_from_csv(csv_path)
    container = ContainerSpec()

    result = run_classical_ffd(container, packages)
    report = validate_solution(result.placements, container)

    assert result.metrics.is_feasible
    assert report.is_feasible
    assert result.metrics.loaded_count > 0
    assert result.metrics.boundary_violations == 0
    assert result.metrics.overlap_violations == 0


def test_classical_ffd_respects_weight_limit() -> None:
    container = ContainerSpec(length=5.0, width=2.0, height=2.0, max_weight=150.0)
    packages = [
        PackageSpec("HEAVY-1", 1.0, 1.0, 1.0, weight=100.0, quantity=2),
    ]
    result = run_classical_ffd(container, packages)
    assert result.metrics.is_feasible
    assert result.metrics.loaded_count == 1
    assert result.metrics.unloaded_count == 1
    assert result.metrics.loaded_weight == 100.0
