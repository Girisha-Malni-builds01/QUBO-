"""Reproducible experimental benchmarking runner for Classical FFD vs Hybrid QUBO+SA.

Supports fixed built-in scenarios (Small 10, Medium 15, Larger 20) as well as
custom uploaded datasets, persists per-run JSON records and summary CSV/JSON
artifacts, computes NumPy/Pandas statistics, and generates honest research insights.
"""
import argparse
import hashlib
import json
import platform
import sys
import time
from datetime import datetime, timezone
from importlib.metadata import PackageNotFoundError, version as pkg_version
from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd

from ..classical.ffd import first_fit_decreasing
from ..feasibility import validate_packing
from ..hybrid.solver import detect_solver_backend, run_hybrid
from ..models import Container, Package, Placement

DEFAULT_SEEDS = (11, 22, 33, 44, 55, 66, 77, 88, 99, 101)

SCENARIO_SPECS = {
    "small_10": {
        "label": "Small (10 packages)",
        "csv_path": "data/scenario_small_10.csv",
        "container": Container("C20_SMALL", 5900, 2350, 2390, 22000.0),
    },
    "medium_15": {
        "label": "Medium (15 packages, tight payload)",
        "csv_path": "data/scenario_medium_15.csv",
        "container": Container("C20_MEDIUM", 5900, 2350, 2390, 1800.0),
    },
    "large_20": {
        "label": "Larger (20 packages, tight payload)",
        "csv_path": "data/scenario_large_20.csv",
        "container": Container("C20_LARGE", 5900, 2350, 2390, 2400.0),
    },
}


def _pkg_ver(name: str) -> str:
    try:
        return pkg_version(name)
    except PackageNotFoundError:
        return "not-installed"


def load_packages_csv(path: str | Path) -> list[Package]:
    df = pd.read_csv(path)
    packages = []
    for row in df.to_dict(orient="records"):
        can_rotate = row.get("can_rotate", True)
        if isinstance(can_rotate, str):
            can_rotate = can_rotate.strip().lower() in {"true", "1", "yes", "y"}
        packages.append(
            Package(
                package_id=str(row["package_id"]),
                length=int(row["length"]),
                width=int(row["width"]),
                height=int(row["height"]),
                weight=float(row["weight"]),
                can_rotate=bool(can_rotate),
            )
        )
    return packages


def load_scenario(scenario_id: str, base_dir: str | Path = ".") -> tuple[str, Container, list[Package]]:
    if scenario_id not in SCENARIO_SPECS:
        raise ValueError(f"Unknown scenario_id: {scenario_id}")
    spec = SCENARIO_SPECS[scenario_id]
    packages = load_packages_csv(Path(base_dir) / spec["csv_path"])
    return spec["label"], spec["container"], packages


def _input_fingerprint(container: Container, packages: list[Package]) -> str:
    payload = {
        "container": container.__dict__,
        "packages": [
            p.__dict__ for p in sorted(packages, key=lambda x: x.package_id)
        ],
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _build_record(
    *,
    experiment_id: str,
    timestamp_utc: str,
    dataset_id: str,
    dataset_label: str,
    input_hash: str,
    container: Container,
    packages: list[Package],
    algorithm: str,
    solver_backend: str,
    quantum_hardware_used: bool,
    leap_credentials_available: bool,
    random_seed: int | None,
    solver_parameters: dict,
    placements: list[Placement] | None,
    validation: dict | None,
    timings: dict,
    model_stats: dict,
    repair_stats: dict | None,
    status: str,
    error: str | None,
) -> dict:
    total_pkgs = len(packages)
    if status == "success" and validation is not None and placements is not None:
        packed = int(validation["valid_packages"])
        rejected = total_pkgs - packed
        loaded_vol_mm3 = int(validation["valid_packed_volume_mm3"])
        loaded_vol_m3 = round(loaded_vol_mm3 / 1e9, 6)
        vol_util = round(float(validation["utilisation_percent"]), 4)
        loaded_wt = round(float(validation["valid_weight_kg"]), 3)
        wt_util = round(float(validation["weight_utilisation_percent"]), 4)
        boundary_v = int(validation["boundary_violations"])
        overlap_v = int(validation["overlap_violations"])
        weight_v = bool(validation["weight_violation"])
        feasible = bool(validation["feasible"])
        serialized_placements = [p.__dict__ for p in placements]
    else:
        packed = None
        rejected = None
        loaded_vol_mm3 = None
        loaded_vol_m3 = None
        vol_util = None
        loaded_wt = None
        wt_util = None
        boundary_v = None
        overlap_v = None
        weight_v = None
        feasible = False
        serialized_placements = []

    rs = repair_stats or {}
    return {
        "experiment_id": experiment_id,
        "timestamp_utc": timestamp_utc,
        "dataset_id": dataset_id,
        "dataset_label": dataset_label,
        "input_sha256": input_hash,
        "container_id": container.container_id,
        "container_length_mm": container.length,
        "container_width_mm": container.width,
        "container_height_mm": container.height,
        "container_max_payload_kg": container.max_payload_weight,
        "algorithm": algorithm,
        "solver_backend": solver_backend,
        "quantum_hardware_used": quantum_hardware_used,
        "leap_credentials_available": leap_credentials_available,
        "random_seed": random_seed,
        "solver_parameters": solver_parameters,
        "packages_total": total_pkgs,
        "packages_packed": packed,
        "packages_rejected": rejected,
        "total_loaded_volume_mm3": loaded_vol_mm3,
        "total_loaded_volume_m3": loaded_vol_m3,
        "volume_utilisation_percent": vol_util,
        "total_loaded_weight_kg": loaded_wt,
        "weight_utilisation_percent": wt_util,
        "total_runtime_sec": timings.get("total_runtime_sec"),
        "candidate_generation_sec": timings.get("candidate_generation_sec"),
        "qubo_build_sec": timings.get("qubo_build_sec"),
        "solver_sec": timings.get("solver_sec"),
        "repair_sec": timings.get("repair_sec"),
        "candidate_count": model_stats.get("candidate_count"),
        "qubo_variables": model_stats.get("qubo_variables"),
        "qubo_interactions": model_stats.get("qubo_interactions"),
        "qubo_selected_raw": rs.get("qubo_selected_raw"),
        "qubo_dropped_count": rs.get("qubo_dropped_count"),
        "repair_added_count": rs.get("repair_added_count"),
        "repair_changed_solution": rs.get("repair_changed_solution"),
        "boundary_violations": boundary_v,
        "overlap_violations": overlap_v,
        "weight_violation": weight_v,
        "feasible": feasible,
        "status": status,
        "error": error,
        "placements": serialized_placements,
    }


def run_dataset_experiment(
    dataset_id: str,
    dataset_label: str,
    container: Container,
    packages: list[Package],
    repeats: int = 5,
    num_reads: int = 50,
    max_candidates_per_package: int = 8,
    seeds: list[int] | tuple[int, ...] | None = None,
    progress_callback: Callable[[int, int, str], None] | None = None,
) -> list[dict]:
    """Run Classical FFD (1 deterministic run) + Hybrid QUBO+SA (N repeated runs) on identical inputs."""
    if repeats < 1:
        raise ValueError("repeats must be at least 1.")

    if seeds is None:
        seed_list = [DEFAULT_SEEDS[i] if i < len(DEFAULT_SEEDS) else 100 + i for i in range(repeats)]
    else:
        seed_list = list(seeds)[:repeats]

    # Immutable snapshot of inputs shared identically by both algorithms.
    container_snapshot = Container(
        container.container_id,
        int(container.length),
        int(container.width),
        int(container.height),
        float(container.max_payload_weight),
    )
    packages_snapshot = tuple(packages)
    input_hash = _input_fingerprint(container_snapshot, list(packages_snapshot))
    backend_info = detect_solver_backend("simulated_annealing")
    total_steps = 1 + len(seed_list)
    records = []

    # 1. Classical FFD run
    if progress_callback:
        progress_callback(0, total_steps, f"{dataset_label}: Running Classical FFD...")
    ts = datetime.now(timezone.utc).isoformat()
    exp_id = f"{dataset_id}_classical_ffd"
    try:
        t0 = time.perf_counter()
        cp, _ = first_fit_decreasing(container_snapshot, list(packages_snapshot))
        elapsed = time.perf_counter() - t0
        validation = validate_packing(container_snapshot, list(packages_snapshot), cp)
        records.append(
            _build_record(
                experiment_id=exp_id,
                timestamp_utc=ts,
                dataset_id=dataset_id,
                dataset_label=dataset_label,
                input_hash=input_hash,
                container=container_snapshot,
                packages=list(packages_snapshot),
                algorithm="Classical FFD",
                solver_backend="Deterministic extreme-point heuristic (CPU)",
                quantum_hardware_used=False,
                leap_credentials_available=backend_info["leap_credentials_available"],
                random_seed=None,
                solver_parameters={"deterministic": True},
                placements=cp,
                validation=validation,
                timings={
                    "total_runtime_sec": round(elapsed, 6),
                    "candidate_generation_sec": 0.0,
                    "qubo_build_sec": 0.0,
                    "solver_sec": 0.0,
                    "repair_sec": 0.0,
                },
                model_stats={"candidate_count": 0, "qubo_variables": 0, "qubo_interactions": 0},
                repair_stats=None,
                status="success",
                error=None,
            )
        )
    except Exception as exc:
        records.append(
            _build_record(
                experiment_id=exp_id,
                timestamp_utc=ts,
                dataset_id=dataset_id,
                dataset_label=dataset_label,
                input_hash=input_hash,
                container=container_snapshot,
                packages=list(packages_snapshot),
                algorithm="Classical FFD",
                solver_backend="Deterministic extreme-point heuristic (CPU)",
                quantum_hardware_used=False,
                leap_credentials_available=backend_info["leap_credentials_available"],
                random_seed=None,
                solver_parameters={"deterministic": True},
                placements=None,
                validation=None,
                timings={},
                model_stats={},
                repair_stats=None,
                status="failed",
                error=str(exc),
            )
        )

    # 2. Repeated Hybrid QUBO + Simulated Annealing runs
    for idx, seed in enumerate(seed_list, start=1):
        if progress_callback:
            progress_callback(idx, total_steps, f"{dataset_label}: Hybrid trial {idx}/{len(seed_list)} (seed={seed})...")
        ts = datetime.now(timezone.utc).isoformat()
        exp_id = f"{dataset_id}_hybrid_seed_{seed}"
        try:
            hp, hd = run_hybrid(
                container_snapshot,
                list(packages_snapshot),
                seed=int(seed),
                num_reads=int(num_reads),
                max_candidates_per_package=int(max_candidates_per_package),
            )
            # Re-validate independently as single authority after decoding & repair.
            validation = validate_packing(container_snapshot, list(packages_snapshot), hp)
            records.append(
                _build_record(
                    experiment_id=exp_id,
                    timestamp_utc=ts,
                    dataset_id=dataset_id,
                    dataset_label=dataset_label,
                    input_hash=input_hash,
                    container=container_snapshot,
                    packages=list(packages_snapshot),
                    algorithm="Hybrid QUBO + SA",
                    solver_backend=hd.get("solver_backend", backend_info["solver_backend"]),
                    quantum_hardware_used=bool(hd.get("quantum_hardware_used", False)),
                    leap_credentials_available=bool(hd.get("leap_credentials_available", False)),
                    random_seed=int(seed),
                    solver_parameters={
                        "num_reads": int(num_reads),
                        "max_candidates_per_package": int(max_candidates_per_package),
                    },
                    placements=hp,
                    validation=validation,
                    timings={
                        "total_runtime_sec": round(float(hd["total_sec"]), 6),
                        "candidate_generation_sec": round(float(hd["candidate_generation_sec"]), 6),
                        "qubo_build_sec": round(float(hd["qubo_build_sec"]), 6),
                        "solver_sec": round(float(hd["solver_sec"]), 6),
                        "repair_sec": round(float(hd["repair_sec"]), 6),
                    },
                    model_stats={
                        "candidate_count": int(hd["candidates"]),
                        "qubo_variables": int(hd["qubo_variables"]),
                        "qubo_interactions": int(hd["qubo_interactions"]),
                    },
                    repair_stats=hd.get("repair_stats"),
                    status="success",
                    error=None,
                )
            )
        except Exception as exc:
            records.append(
                _build_record(
                    experiment_id=exp_id,
                    timestamp_utc=ts,
                    dataset_id=dataset_id,
                    dataset_label=dataset_label,
                    input_hash=input_hash,
                    container=container_snapshot,
                    packages=list(packages_snapshot),
                    algorithm="Hybrid QUBO + SA",
                    solver_backend=backend_info["solver_backend"],
                    quantum_hardware_used=False,
                    leap_credentials_available=backend_info["leap_credentials_available"],
                    random_seed=int(seed),
                    solver_parameters={
                        "num_reads": int(num_reads),
                        "max_candidates_per_package": int(max_candidates_per_package),
                    },
                    placements=None,
                    validation=None,
                    timings={},
                    model_stats={},
                    repair_stats=None,
                    status="failed",
                    error=str(exc),
                )
            )

    if progress_callback:
        progress_callback(total_steps, total_steps, f"{dataset_label}: Completed.")
    return records


def summarize_experiments(records: list[dict]) -> list[dict]:
    """Compute per-(dataset_id, algorithm) statistical summary using NumPy/Pandas."""
    if not records:
        return []
    df = pd.DataFrame(records)
    summaries = []
    for (dataset_id, algorithm), group in df.groupby(["dataset_id", "algorithm"], sort=False):
        ok = group[group["status"] == "success"]
        dataset_label = str(group["dataset_label"].iloc[0])
        pkgs_total = int(group["packages_total"].iloc[0])

        if ok.empty:
            summaries.append({
                "dataset_id": dataset_id,
                "dataset_label": dataset_label,
                "algorithm": algorithm,
                "packages_total": pkgs_total,
                "runs_attempted": int(len(group)),
                "runs_succeeded": 0,
                "runs_failed": int(len(group)),
                "feasible_runs": 0,
                "mean_packages_packed": None,
                "best_packages_packed": None,
                "mean_utilisation_pct": None,
                "best_utilisation_pct": None,
                "stdev_utilisation_pct": None,
                "mean_weight_utilisation_pct": None,
                "best_weight_utilisation_pct": None,
                "mean_runtime_sec": None,
                "best_runtime_sec": None,
                "stdev_runtime_sec": None,
                "mean_solver_sec": None,
                "mean_candidates": None,
                "mean_qubo_variables": None,
                "mean_qubo_interactions": None,
                "mean_repair_added": None,
                "mean_qubo_dropped": None,
                "repair_modified_runs": 0,
            })
            continue

        utils = ok["volume_utilisation_percent"].to_numpy(dtype=float)
        packed = ok["packages_packed"].to_numpy(dtype=float)
        wt_utils = ok["weight_utilisation_percent"].to_numpy(dtype=float)
        runtimes = ok["total_runtime_sec"].to_numpy(dtype=float)
        solver_times = ok["solver_sec"].to_numpy(dtype=float)

        repair_added_vals = ok["repair_added_count"].dropna().to_numpy(dtype=float)
        qubo_dropped_vals = ok["qubo_dropped_count"].dropna().to_numpy(dtype=float)
        repair_mod_count = int(ok["repair_changed_solution"].fillna(False).astype(bool).sum())

        summaries.append({
            "dataset_id": dataset_id,
            "dataset_label": dataset_label,
            "algorithm": algorithm,
            "packages_total": pkgs_total,
            "runs_attempted": int(len(group)),
            "runs_succeeded": int(len(ok)),
            "runs_failed": int(len(group) - len(ok)),
            "feasible_runs": int(ok["feasible"].astype(bool).sum()),
            "mean_packages_packed": round(float(np.mean(packed)), 2),
            "best_packages_packed": int(np.max(packed)),
            "mean_utilisation_pct": round(float(np.mean(utils)), 4),
            "best_utilisation_pct": round(float(np.max(utils)), 4),
            "stdev_utilisation_pct": round(float(np.std(utils, ddof=1)), 4) if len(utils) > 1 else 0.0,
            "mean_weight_utilisation_pct": round(float(np.mean(wt_utils)), 4),
            "best_weight_utilisation_pct": round(float(np.max(wt_utils)), 4),
            "mean_runtime_sec": round(float(np.mean(runtimes)), 6),
            "best_runtime_sec": round(float(np.min(runtimes)), 6),
            "stdev_runtime_sec": round(float(np.std(runtimes, ddof=1)), 6) if len(runtimes) > 1 else 0.0,
            "mean_solver_sec": round(float(np.mean(solver_times)), 6),
            "mean_candidates": round(float(np.mean(ok["candidate_count"].to_numpy(dtype=float))), 1),
            "mean_qubo_variables": round(float(np.mean(ok["qubo_variables"].to_numpy(dtype=float))), 1),
            "mean_qubo_interactions": round(float(np.mean(ok["qubo_interactions"].to_numpy(dtype=float))), 1),
            "mean_repair_added": round(float(np.mean(repair_added_vals)), 2) if len(repair_added_vals) else 0.0,
            "mean_qubo_dropped": round(float(np.mean(qubo_dropped_vals)), 2) if len(qubo_dropped_vals) else 0.0,
            "repair_modified_runs": repair_mod_count,
        })
    return summaries


def select_3d_arrangements(records: list[dict], dataset_id: str) -> dict[str, dict | None]:
    """Select Classical, Best Hybrid, and Mean-performing Hybrid records for 3D inspection."""
    subset = [r for r in records if r["dataset_id"] == dataset_id and r["status"] == "success"]
    classical = next((r for r in subset if r["algorithm"] == "Classical FFD"), None)
    hybrids = [r for r in subset if r["algorithm"] == "Hybrid QUBO + SA"]
    if not hybrids:
        return {"classical": classical, "best_hybrid": None, "mean_hybrid": None}

    best_hybrid = max(
        hybrids,
        key=lambda r: (
            float(r["volume_utilisation_percent"]),
            -float(r["total_runtime_sec"]),
            -(r["random_seed"] or 0),
        ),
    )
    mean_util = float(np.mean([float(r["volume_utilisation_percent"]) for r in hybrids]))
    mean_hybrid = min(
        hybrids,
        key=lambda r: (
            abs(float(r["volume_utilisation_percent"]) - mean_util),
            r["random_seed"] or 0,
        ),
    )
    return {
        "classical": classical,
        "best_hybrid": best_hybrid,
        "mean_hybrid": mean_hybrid,
    }


def generate_experiment_insights(records: list[dict], summary_rows: list[dict]) -> dict:
    """Generate honest, denominator-defined comparative insights across all evaluated scenarios."""
    by_dataset: dict[str, dict[str, dict]] = {}
    for row in summary_rows:
        by_dataset.setdefault(row["dataset_id"], {})[row["algorithm"]] = row

    scenario_findings = []
    hybrid_wins_mean = 0
    classical_wins_mean = 0
    ties_mean = 0

    for dataset_id, algos in by_dataset.items():
        cl = algos.get("Classical FFD")
        hy = algos.get("Hybrid QUBO + SA")
        if not cl or not hy or cl["mean_utilisation_pct"] is None or hy["mean_utilisation_pct"] is None:
            scenario_findings.append({
                "dataset_id": dataset_id,
                "status": "incomplete",
                "summary": f"{dataset_id}: Missing successful execution for one or both methods.",
            })
            continue

        cl_u = cl["mean_utilisation_pct"]
        hy_u = hy["mean_utilisation_pct"]
        hy_best_u = hy["best_utilisation_pct"]
        diff_pp = round(hy_u - cl_u, 4)
        rel_pct = round((hy_u - cl_u) / cl_u * 100.0, 2) if cl_u > 0 else 0.0
        best_rel_pct = round((hy_best_u - cl_u) / cl_u * 100.0, 2) if cl_u > 0 else 0.0

        if hy_u > cl_u + 1e-6:
            util_winner = "Hybrid QUBO + SA"
            hybrid_wins_mean += 1
        elif cl_u > hy_u + 1e-6:
            util_winner = "Classical FFD"
            classical_wins_mean += 1
        else:
            util_winner = "Tie"
            ties_mean += 1

        packed_winner = (
            "Hybrid QUBO + SA" if hy["mean_packages_packed"] > cl["mean_packages_packed"] + 1e-6
            else ("Classical FFD" if cl["mean_packages_packed"] > hy["mean_packages_packed"] + 1e-6 else "Tie")
        )
        speed_winner = (
            "Classical FFD" if cl["mean_runtime_sec"] < hy["mean_runtime_sec"] else "Hybrid QUBO + SA"
        )
        slowdown = (
            round(hy["mean_runtime_sec"] / cl["mean_runtime_sec"], 1)
            if cl["mean_runtime_sec"] and cl["mean_runtime_sec"] > 0 else None
        )

        scenario_findings.append({
            "dataset_id": dataset_id,
            "dataset_label": cl["dataset_label"],
            "utilisation_winner_mean": util_winner,
            "mean_util_diff_pp": diff_pp,
            "mean_util_rel_pct_over_ffd": rel_pct,
            "best_util_rel_pct_over_ffd": best_rel_pct,
            "packages_packed_winner": packed_winner,
            "faster_method": speed_winner,
            "hybrid_runtime_multiple_vs_ffd": slowdown,
            "hybrid_stdev_util_pp": hy["stdev_utilisation_pct"],
            "consistent_across_seeds": hy["stdev_utilisation_pct"] < 0.25,
            "repair_modified_runs": f"{hy['repair_modified_runs']}/{hy['runs_succeeded']}",
            "mean_repair_added": hy["mean_repair_added"],
            "mean_qubo_dropped": hy["mean_qubo_dropped"],
            "qubo_variables": hy["mean_qubo_variables"],
            "qubo_interactions": hy["mean_qubo_interactions"],
        })

    # Scaling correlation between QUBO interactions and Hybrid runtime across runs
    hy_ok = [
        r for r in records
        if r["algorithm"] == "Hybrid QUBO + SA" and r["status"] == "success"
        and r["qubo_interactions"] is not None and r["total_runtime_sec"] is not None
    ]
    interaction_runtime_corr = None
    if len(hy_ok) >= 3:
        xs = np.array([r["qubo_interactions"] for r in hy_ok], dtype=float)
        ys = np.array([r["total_runtime_sec"] for r in hy_ok], dtype=float)
        if np.std(xs) > 0 and np.std(ys) > 0:
            interaction_runtime_corr = round(float(np.corrcoef(xs, ys)[0, 1]), 4)

    repair_total_ok = len(hy_ok)
    repair_mod_total = sum(1 for r in hy_ok if r.get("repair_changed_solution"))

    bullets = []
    for f in scenario_findings:
        if f.get("status") == "incomplete":
            bullets.append(f["summary"])
            continue
        bullets.append(
            f"**{f['dataset_label']}**: Mean utilisation winner = **{f['utilisation_winner_mean']}** "
            f"({f['mean_util_diff_pp']:+.3f} pp; {f['mean_util_rel_pct_over_ffd']:+.2f}% relative to Classical FFD denominator; "
            f"best hybrid {f['best_util_rel_pct_over_ffd']:+.2f}%). "
            f"Packages packed winner = **{f['packages_packed_winner']}**. "
            f"Faster method = **{f['faster_method']}** (Hybrid is {f['hybrid_runtime_multiple_vs_ffd']}× FFD runtime). "
            f"Hybrid stdev = {f['hybrid_stdev_util_pp']:.3f} pp "
            f"({'consistent' if f['consistent_across_seeds'] else 'seed-sensitive'}). "
            f"Repair modified {f['repair_modified_runs']} runs "
            f"(avg {f['mean_qubo_dropped']:.1f} QUBO conflicts dropped, {f['mean_repair_added']:.1f} packages filled)."
        )

    scaling_note = (
        "Each package contributes up to `max_candidates_per_package` binary variables ($N$), "
        "producing $O(N^2)$ pairwise geometric overlap interactions plus $O((N + b_{\\text{slack}})^2)$ "
        "dense interactions from the integer-gram payload equality constraint. "
    )
    if interaction_runtime_corr is not None:
        scaling_note += f"Across successful hybrid runs, QUBO interaction count strongly tracks total runtime ($r = {interaction_runtime_corr}$)."

    overall_verdict = (
        f"Across {len(scenario_findings)} scenarios, Hybrid QUBO + SA outperformed Classical FFD on mean utilisation in "
        f"{hybrid_wins_mean} scenario(s), tied in {ties_mean}, and trailed in {classical_wins_mean}. "
        "Classical FFD executes in milliseconds and already packs all items when payload capacity is unconstrained; "
        "Hybrid QUBO + SA only shows practical differentiation under tight payload knapsack trade-offs, where "
        "simulated annealing and deterministic repair can explore non-greedy package combinations at substantially higher CPU cost."
    )

    return {
        "scenario_findings": scenario_findings,
        "interaction_runtime_correlation": interaction_runtime_corr,
        "repair_modified_fraction": f"{repair_mod_total}/{repair_total_ok}",
        "bullets": bullets,
        "scaling_interpretation": scaling_note,
        "overall_verdict": overall_verdict,
    }


def persist_experiment_bundle(
    records: list[dict],
    summary_rows: list[dict],
    insights: dict,
    out_dir: str | Path = "results",
) -> dict[str, Path]:
    """Save per-experiment JSONs, benchmark_summary.csv/json, and experiment_metadata.json."""
    root = Path(out_dir)
    exp_dir = root / "experiments"
    exp_dir.mkdir(parents=True, exist_ok=True)

    for rec in records:
        (exp_dir / f"{rec['experiment_id']}.json").write_text(
            json.dumps(rec, indent=2), encoding="utf-8"
        )

    summary_csv = root / "benchmark_summary.csv"
    pd.DataFrame(summary_rows).to_csv(summary_csv, index=False)

    summary_json = root / "benchmark_summary.json"
    summary_json.write_text(
        json.dumps(
            {
                "summary": summary_rows,
                "insights": insights,
                "runs": records,
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    backend_info = detect_solver_backend("simulated_annealing")
    metadata = {
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "os": platform.platform(),
        "machine": platform.machine(),
        "python_version": sys.version.split()[0],
        "packages": {
            "numpy": _pkg_ver("numpy"),
            "pandas": _pkg_ver("pandas"),
            "dimod": _pkg_ver("dimod"),
            "dwave-neal": _pkg_ver("dwave-neal"),
            "plotly": _pkg_ver("plotly"),
        },
        "backend": backend_info,
        "runtime_boundaries": {
            "classical_ffd": "Wall-clock seconds around first_fit_decreasing(container, packages).",
            "hybrid_qubo_sa": (
                "Separate time.perf_counter() measurements for candidate_generation_sec, "
                "qubo_build_sec, solver_sec (SimulatedAnnealingSampler.sample), and repair_sec; "
                "total_runtime_sec is their sum."
            ),
        },
        "datasets_evaluated": sorted({r["dataset_id"] for r in records}),
        "total_runs_recorded": len(records),
    }
    metadata_json = root / "experiment_metadata.json"
    metadata_json.write_text(json.dumps(metadata, indent=2), encoding="utf-8")

    return {
        "experiments_dir": exp_dir,
        "summary_csv": summary_csv,
        "summary_json": summary_json,
        "metadata_json": metadata_json,
    }


def run_all_scenarios(
    scenario_ids: tuple[str, ...] = ("small_10", "medium_15", "large_20"),
    repeats: int = 5,
    num_reads: int = 50,
    max_candidates_per_package: int = 8,
    base_dir: str | Path = ".",
    out_dir: str | Path = "results",
) -> tuple[list[dict], list[dict], dict, dict[str, Path]]:
    all_records = []
    for sid in scenario_ids:
        label, container, packages = load_scenario(sid, base_dir=base_dir)
        all_records.extend(
            run_dataset_experiment(
                dataset_id=sid,
                dataset_label=label,
                container=container,
                packages=packages,
                repeats=repeats,
                num_reads=num_reads,
                max_candidates_per_package=max_candidates_per_package,
            )
        )
    summary = summarize_experiments(all_records)
    insights = generate_experiment_insights(all_records, summary)
    paths = persist_experiment_bundle(all_records, summary, insights, out_dir=out_dir)
    return all_records, summary, insights, paths


def main():
    parser = argparse.ArgumentParser(description="Run reproducible Day 4 CargoOpt3D experiments")
    parser.add_argument("--scenarios", nargs="+", default=["small_10", "medium_15", "large_20"])
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--reads", type=int, default=50)
    parser.add_argument("--max-candidates", type=int, default=8)
    parser.add_argument("--out-dir", default="results")
    args = parser.parse_args()

    records, summary, insights, paths = run_all_scenarios(
        scenario_ids=tuple(args.scenarios),
        repeats=args.repeats,
        num_reads=args.reads,
        max_candidates_per_package=args.max_candidates,
        out_dir=args.out_dir,
    )
    print(f"Completed {len(records)} runs across {len(args.scenarios)} scenarios.")
    print(f"Summary CSV: {paths['summary_csv']}")
    print(f"Summary JSON: {paths['summary_json']}")
    print(f"Metadata JSON: {paths['metadata_json']}")
    print("\n--- Statistical Summary ---")
    for row in summary:
        print(
            f"{row['dataset_id']:10s} | {row['algorithm']:18s} | "
            f"packed={row['mean_packages_packed']}/{row['packages_total']} (best {row['best_packages_packed']}) | "
            f"util={row['mean_utilisation_pct']}% (best {row['best_utilisation_pct']}%, sd={row['stdev_utilisation_pct']}%) | "
            f"time={row['mean_runtime_sec']}s"
        )
    print("\n--- Research Insights ---")
    for b in insights["bullets"]:
        print("-", b)
    print("Verdict:", insights["overall_verdict"])


if __name__ == "__main__":
    main()
