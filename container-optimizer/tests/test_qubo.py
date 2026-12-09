"""Tests for Hybrid QUBO formulation, solving, decoding, and classical repair."""

from pathlib import Path

from engine.candidate_generator import generate_candidates
from engine.feasibility import validate_solution
from engine.geometry import load_packages_from_csv
from engine.qubo_optimizer import build_qubo_model, run_qubo_hybrid
from engine.repair import decode_and_repair
from models.container import ContainerSpec, PackageSpec


def test_qubo_model_penalties_and_variables() -> None:
    container = ContainerSpec(length=3.0, width=2.0, height=2.0, max_weight=5000.0)
    packages = [
        PackageSpec("P1", 1.5, 1.0, 1.0, weight=100.0, quantity=1),
        PackageSpec("P2", 1.5, 1.0, 1.0, weight=100.0, quantity=1),
    ]
    items, candidates = generate_candidates(container, packages, max_candidates_per_item=4)
    assert len(items) == 2
    assert len(candidates) > 0

    bqm, meta = build_qubo_model(candidates)
    assert len(bqm.variables) == len(candidates)
    assert meta["assign_penalty"] > 0
    assert meta["conflict_penalty"] > 0
    # Linear bias must be negative (rewarding volume)
    for cand in candidates:
        assert bqm.linear[cand.var_id] < 0


def test_decode_and_repair_resolves_deliberate_conflicts() -> None:
    container = ContainerSpec(length=3.0, width=2.0, height=2.0, max_weight=5000.0)
    packages = [
        PackageSpec("P1", 1.5, 1.0, 1.0, weight=100.0, quantity=1),
        PackageSpec("P2", 1.5, 1.0, 1.0, weight=100.0, quantity=1),
    ]
    items, candidates = generate_candidates(container, packages, max_candidates_per_item=4)
    # Deliberately force all candidate variables to 1 (invalid selection)
    bad_sample = {c.var_id: 1 for c in candidates}
    placements, unloaded, report, repaired_count = decode_and_repair(
        sample=bad_sample,
        candidates=candidates,
        all_items=items,
        container=container,
    )
    assert report.is_feasible
    assert report.boundary_violations == 0
    assert report.overlap_violations == 0
    assert repaired_count > 0
    assert len(placements) + len(unloaded) == len(items)


def test_hybrid_qubo_sample_dataset_deterministic_and_feasible() -> None:
    csv_path = Path(__file__).resolve().parents[1] / "data" / "sample_packages.csv"
    packages = load_packages_from_csv(csv_path)
    container = ContainerSpec()

    res1 = run_qubo_hybrid(container, packages, seed=42, num_reads=150)
    res2 = run_qubo_hybrid(container, packages, seed=42, num_reads=150)

    report = validate_solution(res1.placements, container)
    assert res1.metrics.is_feasible
    assert report.is_feasible
    assert res1.metrics.qubo_energy is not None
    assert res1.metrics.num_variables is not None and res1.metrics.num_variables > 0
    assert res1.metrics.loaded_count == res2.metrics.loaded_count
    assert res1.metrics.qubo_energy == res2.metrics.qubo_energy
