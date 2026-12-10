import random
import pytest

from src.models import Container, Package, Placement
from src.classical.ffd import first_fit_decreasing
from src.hybrid.candidate_generator import generate_candidates
from src.hybrid.qubo_model import build_qubo
from src.hybrid.repair import repair_solution
from src.hybrid.solver import run_hybrid
from src.feasibility import validate_packing
from src.io_utils import load_container, load_packages
from src.evaluation.benchmark import benchmark, verify_reproducibility


def test_ffd_respects_boundaries_overlaps_weight_and_rotation():
    container = Container("C1", 200, 100, 100, 25.0)
    packages = [
        Package("A", 150, 80, 80, 12.0, can_rotate=False),
        Package("B", 120, 60, 60, 10.0, can_rotate=True),
        Package("C", 80, 60, 60, 10.0, can_rotate=True),   # pushes total weight over 25 kg if A+B placed
        Package("BIG", 500, 50, 50, 2.0, can_rotate=True), # oversized in all dimensions
    ]
    placements, unplaced = first_fit_decreasing(container, packages)
    report = validate_packing(container, packages, placements)
    assert report["feasible"]
    assert report["boundary_violations"] == 0
    assert report["overlap_violations"] == 0
    assert not report["weight_violation"]
    assert "BIG" in unplaced
    # Package A has rotation disabled, so orientation must stay (150, 80, 80)
    placed_a = next((p for p in placements if p.package_id == "A"), None)
    assert placed_a is not None
    assert (placed_a.length, placed_a.width, placed_a.height) == (150, 80, 80)


def test_ffd_reproducible_across_shuffled_inputs():
    container = load_container("data/sample_container.json")
    packages = load_packages("data/sample_packages.json")
    p1, u1 = first_fit_decreasing(container, packages)
    shuffled = list(packages)
    random.Random(7).shuffle(shuffled)
    p2, u2 = first_fit_decreasing(container, shuffled)
    assert p1 == p2
    assert u1 == u2


def test_hybrid_reproducible_same_seed_and_shuffled_inputs():
    container = load_container("data/sample_container.json")
    packages = load_packages("data/sample_packages.json")
    p1, d1 = run_hybrid(container, packages, seed=42, num_reads=25)
    p2, d2 = run_hybrid(container, packages, seed=42, num_reads=25)
    shuffled = list(packages)
    random.Random(99).shuffle(shuffled)
    p3, d3 = run_hybrid(container, shuffled, seed=42, num_reads=25)

    assert p1 == p2 == p3
    assert d1["energy"] == d2["energy"] == d3["energy"]
    assert d1["validation"]["feasible"]
    assert d1["validation"]["utilisation_percent"] > 0


def test_hybrid_constraints_tight_payload_and_no_rotation():
    container = Container("TIGHT", 2000, 1500, 1500, 150.0)
    packages = [
        Package("P1", 1000, 700, 600, 80.0, can_rotate=False),
        Package("P2", 1000, 700, 600, 60.0, can_rotate=False),
        Package("P3", 1000, 700, 600, 50.0, can_rotate=True),
        Package("P4", 800, 500, 400, 40.0, can_rotate=True),
    ]
    placements, details = run_hybrid(container, packages, seed=12, num_reads=30)
    report = validate_packing(container, packages, placements)
    assert report["feasible"]
    assert report["valid_weight_kg"] <= 150.0 + 1e-9
    for pl in placements:
        if pl.package_id in {"P1", "P2"}:
            assert (pl.length, pl.width, pl.height) == (1000, 700, 600)
    assert len(details["unplaced"]) >= 1


def test_repair_enforces_constraints_against_adversarial_qubo_selection():
    container = Container("C", 100, 100, 100, 15.0)
    packages = [
        Package("A", 60, 60, 60, 10.0, can_rotate=False),
        Package("B", 60, 60, 60, 10.0, can_rotate=True),
    ]
    # Construct candidates containing duplicate package IDs, overlapping geometry,
    # an out-of-bounds placement, and an illegal rotation.
    bad_candidates = [
        Placement("A", 0, 0, 0, 60, 60, 60),
        Placement("A", 20, 0, 0, 60, 60, 60),     # duplicate package A
        Placement("B", 10, 10, 10, 60, 60, 60),   # overlaps A and exceeds weight 15
        Placement("B", 90, 0, 0, 60, 60, 60),     # out of bounds
    ]
    placements, _, report = repair_solution(container, packages, bad_candidates, [0, 1, 2, 3])
    assert report["feasible"]
    assert report["boundary_violations"] == 0
    assert report["overlap_violations"] == 0
    assert not report["weight_violation"]
    assert len(placements) == 1


def test_oversized_packages_return_empty_feasible_packing():
    container = Container("SMALL", 100, 100, 100, 50.0)
    packages = [Package("HUGE", 200, 200, 200, 10.0, can_rotate=True)]
    candidates = generate_candidates(container, packages)
    assert candidates == []
    bqm = build_qubo(container, packages, candidates)
    assert len(bqm.variables) == 0
    placements, details = run_hybrid(container, packages, seed=42, num_reads=10)
    assert placements == []
    assert details["unplaced"] == ["HUGE"]


def test_benchmark_and_reproducibility_check():
    container = load_container("data/sample_container.json")
    packages = load_packages("data/sample_packages.json")
    rows = benchmark(container, packages, seeds=(11, 22), num_reads=20, scenario="sample")
    assert len(rows) == 3
    assert all(r["feasible"] for r in rows)
    repro = verify_reproducibility(container, packages, seed=42, num_reads=20, repeats=2)
    assert repro["ffd_deterministic"]
    assert repro["hybrid_deterministic"]


def test_model_validation_rejects_invalid_dimensions():
    with pytest.raises(ValueError):
        Container("BAD", 0, 100, 100, 10.0)
    with pytest.raises(ValueError):
        Package(" ", 10, 10, 10, 1.0)
    with pytest.raises(ValueError):
        Package("NEG", 10, -1, 10, 1.0)
    with pytest.raises(ValueError):
        Package("ZERO_W", 10, 10, 10, 0.0)
