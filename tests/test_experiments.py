import json
import numpy as np
import pandas as pd
import pytest

from src.evaluation.experiments import (
    generate_experiment_insights,
    load_scenario,
    persist_experiment_bundle,
    run_dataset_experiment,
    select_3d_arrangements,
    summarize_experiments,
)
from src.feasibility import validate_packing
from src.models import Container, Package, Placement


def test_identical_inputs_independent_repeats_and_seed_preservation():
    label, container, packages = load_scenario("small_10", base_dir=".")
    seeds = (101, 202, 303, 404, 505)
    records = run_dataset_experiment(
        dataset_id="small_10",
        dataset_label=label,
        container=container,
        packages=packages,
        repeats=5,
        num_reads=20,
        seeds=seeds,
    )
    assert len(records) == 6
    hashes = {r["input_sha256"] for r in records}
    assert len(hashes) == 1

    classical = [r for r in records if r["algorithm"] == "Classical FFD"]
    hybrids = [r for r in records if r["algorithm"] == "Hybrid QUBO + SA"]
    assert len(classical) == 1
    assert len(hybrids) == 5
    assert [h["random_seed"] for h in hybrids] == list(seeds)
    assert len({h["experiment_id"] for h in hybrids}) == 5
    assert all(r["quantum_hardware_used"] is False for r in records)
    assert all(r["feasible"] is True for r in records)


def test_invalid_placement_excluded_without_substring_false_positive():
    container = Container("C", 100, 100, 100, 100.0)
    packages = [
        Package("P1", 20, 20, 20, 5.0, False),
        Package("P10", 20, 20, 20, 5.0, False),
    ]
    # P1 is valid; P10 is out of bounds. P1 must NOT be marked invalid by substring match.
    placements = [
        Placement("P1", 0, 0, 0, 20, 20, 20),
        Placement("P10", 95, 0, 0, 20, 20, 20),
    ]
    report = validate_packing(container, packages, placements)
    assert report["feasible"] is False
    assert report["boundary_violations"] == 1
    assert report["valid_packages"] == 1
    assert report["valid_packed_volume_mm3"] == 8000
    assert report["valid_weight_kg"] == 5.0


def test_summary_statistics_mean_best_stdev_accuracy():
    records = [
        {
            "experiment_id": "d_cl",
            "dataset_id": "d",
            "dataset_label": "Demo",
            "algorithm": "Classical FFD",
            "packages_total": 10,
            "packages_packed": 8,
            "packages_rejected": 2,
            "volume_utilisation_percent": 40.0,
            "weight_utilisation_percent": 50.0,
            "total_runtime_sec": 0.002,
            "solver_sec": 0.0,
            "candidate_count": 0,
            "qubo_variables": 0,
            "qubo_interactions": 0,
            "repair_added_count": None,
            "qubo_dropped_count": None,
            "repair_changed_solution": None,
            "feasible": True,
            "status": "success",
            "random_seed": None,
        },
    ]
    vals = [38.0, 42.0, 44.0, 40.0, 46.0]
    for i, v in enumerate(vals):
        records.append({
            "experiment_id": f"d_hy_{i}",
            "dataset_id": "d",
            "dataset_label": "Demo",
            "algorithm": "Hybrid QUBO + SA",
            "packages_total": 10,
            "packages_packed": 8 + (i % 2),
            "packages_rejected": 2 - (i % 2),
            "volume_utilisation_percent": v,
            "weight_utilisation_percent": 55.0,
            "total_runtime_sec": 0.2 + 0.05 * i,
            "solver_sec": 0.1 + 0.02 * i,
            "candidate_count": 40,
            "qubo_variables": 60,
            "qubo_interactions": 1200,
            "repair_added_count": 1,
            "qubo_dropped_count": 0,
            "repair_changed_solution": True,
            "feasible": True,
            "status": "success",
            "random_seed": i + 1,
        })

    summary = summarize_experiments(records)
    hy = next(s for s in summary if s["algorithm"] == "Hybrid QUBO + SA")
    assert hy["mean_utilisation_pct"] == pytest.approx(float(np.mean(vals)), abs=1e-4)
    assert hy["best_utilisation_pct"] == pytest.approx(46.0, abs=1e-4)
    assert hy["stdev_utilisation_pct"] == pytest.approx(float(np.std(vals, ddof=1)), abs=1e-4)
    assert hy["best_runtime_sec"] == pytest.approx(0.2, abs=1e-6)
    assert hy["repair_modified_runs"] == 5

    arr = select_3d_arrangements(records, "d")
    assert arr["best_hybrid"]["volume_utilisation_percent"] == 46.0
    assert arr["mean_hybrid"]["volume_utilisation_percent"] == 42.0


def test_export_and_reload_bundle(tmp_path):
    label, container, packages = load_scenario("small_10", base_dir=".")
    records = run_dataset_experiment(
        dataset_id="small_10",
        dataset_label=label,
        container=container,
        packages=packages,
        repeats=5,
        num_reads=15,
    )
    summary = summarize_experiments(records)
    insights = generate_experiment_insights(records, summary)
    paths = persist_experiment_bundle(records, summary, insights, out_dir=tmp_path)

    assert paths["summary_csv"].exists()
    assert paths["summary_json"].exists()
    assert paths["metadata_json"].exists()
    assert len(list(paths["experiments_dir"].glob("*.json"))) == 6

    reloaded_csv = pd.read_csv(paths["summary_csv"])
    assert len(reloaded_csv) == 2
    reloaded_json = json.loads(paths["summary_json"].read_text(encoding="utf-8"))
    assert len(reloaded_json["runs"]) == 6
    assert reloaded_json["insights"]["bullets"]


def test_failed_solver_execution_retained_not_fabricated(monkeypatch):
    label, container, packages = load_scenario("small_10", base_dir=".")

    def _boom(*args, **kwargs):
        raise RuntimeError("Simulated solver failure")

    monkeypatch.setattr("src.evaluation.experiments.run_hybrid", _boom)
    records = run_dataset_experiment(
        dataset_id="small_10",
        dataset_label=label,
        container=container,
        packages=packages,
        repeats=2,
        num_reads=10,
    )
    hybrids = [r for r in records if r["algorithm"] == "Hybrid QUBO + SA"]
    assert len(hybrids) == 2
    for h in hybrids:
        assert h["status"] == "failed"
        assert "Simulated solver failure" in h["error"]
        assert h["volume_utilisation_percent"] is None
        assert h["feasible"] is False
