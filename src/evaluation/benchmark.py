"""Repeatable multi-scenario benchmark and reproducibility utilities for CargoOpt3D."""
import argparse
import csv
import json
import random
import statistics
import time
import tracemalloc
from pathlib import Path

from ..classical.ffd import first_fit_decreasing
from ..hybrid.solver import run_hybrid
from ..io_utils import load_container, load_packages
from ..metrics import packing_metrics
from ..models import Container, Package


def _measure_with_memory(fn):
    tracemalloc.start()
    t0 = time.perf_counter()
    result = fn()
    elapsed = time.perf_counter() - t0
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return result, elapsed, peak / 1024.0


def benchmark(container: Container, packages: list[Package],
              seeds=(11, 22, 33, 44, 55), num_reads=50,
              max_candidates_per_package=8, scenario="custom"):
    """Run Classical FFD and multi-seed Hybrid QUBO+SA on a scenario."""
    rows = []

    (cp, _), classical_time, classical_peak_kb = _measure_with_memory(
        lambda: first_fit_decreasing(container, packages)
    )
    cm = packing_metrics(container, packages, cp)
    rows.append({
        "scenario": scenario,
        "method": "Classical FFD",
        "seed": "-",
        "packages_total": len(packages),
        "packages_packed": len(cp),
        "utilisation_percent": round(cm["utilisation_percent"], 4),
        "weight_utilisation_percent": round(cm["weight_utilisation_percent"], 4),
        "length_utilisation_percent": round(cm["length_utilisation_percent"], 4),
        "unsupported_placements": cm["unsupported_placements"],
        "runtime_sec": round(classical_time, 6),
        "candidate_generation_sec": 0.0,
        "qubo_build_sec": 0.0,
        "solver_sec": 0.0,
        "repair_sec": 0.0,
        "qubo_variables": 0,
        "qubo_interactions": 0,
        "peak_memory_kb": round(classical_peak_kb, 2),
        "boundary_violations": cm["boundary_violations"],
        "overlap_violations": cm["overlap_violations"],
        "weight_violation": cm["weight_violation"],
        "feasible": cm["feasible"],
    })

    for seed in seeds:
        (hp, hd), total_wall, hybrid_peak_kb = _measure_with_memory(
            lambda s=seed: run_hybrid(
                container,
                packages,
                seed=s,
                num_reads=num_reads,
                max_candidates_per_package=max_candidates_per_package,
            )
        )
        hm = packing_metrics(container, packages, hp)
        rows.append({
            "scenario": scenario,
            "method": "Hybrid QUBO + repair",
            "seed": seed,
            "packages_total": len(packages),
            "packages_packed": len(hp),
            "utilisation_percent": round(hm["utilisation_percent"], 4),
            "weight_utilisation_percent": round(hm["weight_utilisation_percent"], 4),
            "length_utilisation_percent": round(hm["length_utilisation_percent"], 4),
            "unsupported_placements": hm["unsupported_placements"],
            "runtime_sec": round(hd.get("total_sec", total_wall), 6),
            "candidate_generation_sec": round(hd["candidate_generation_sec"], 6),
            "qubo_build_sec": round(hd.get("qubo_build_sec", 0.0), 6),
            "solver_sec": round(hd["solver_sec"], 6),
            "repair_sec": round(hd["repair_sec"], 6),
            "qubo_variables": hd.get("qubo_variables", 0),
            "qubo_interactions": hd.get("qubo_interactions", 0),
            "peak_memory_kb": round(hybrid_peak_kb, 2),
            "boundary_violations": hm["boundary_violations"],
            "overlap_violations": hm["overlap_violations"],
            "weight_violation": hm["weight_violation"],
            "feasible": hm["feasible"],
        })
    return rows


def verify_reproducibility(container: Container, packages: list[Package],
                           seed: int = 42, num_reads: int = 50,
                           repeats: int = 3) -> dict:
    """Verify FFD and Hybrid QUBO produce identical placements across repeats and shuffled inputs."""
    ffd_runs = [first_fit_decreasing(container, packages)[0] for _ in range(repeats)]
    rng = random.Random(seed)
    shuffled = list(packages)
    rng.shuffle(shuffled)
    ffd_shuffled = first_fit_decreasing(container, shuffled)[0]
    ffd_deterministic = all(run == ffd_runs[0] for run in ffd_runs) and (ffd_shuffled == ffd_runs[0])

    hybrid_runs = [run_hybrid(container, packages, seed=seed, num_reads=num_reads)[0] for _ in range(repeats)]
    hybrid_shuffled = run_hybrid(container, shuffled, seed=seed, num_reads=num_reads)[0]
    hybrid_deterministic = (
        all(run == hybrid_runs[0] for run in hybrid_runs)
        and (hybrid_shuffled == hybrid_runs[0])
    )
    return {
        "ffd_deterministic": ffd_deterministic,
        "hybrid_deterministic": hybrid_deterministic,
        "repeats": repeats,
        "seed": seed,
    }


def _generate_synthetic_packages(count: int, seed: int, allow_rotate: bool = True,
                                 weight_scale: float = 1.0) -> list[Package]:
    rng = random.Random(seed)
    pkgs = []
    for idx in range(1, count + 1):
        length = rng.choice([600, 750, 800, 900, 1000, 1100, 1200, 1400])
        width = rng.choice([450, 500, 600, 700, 800, 900])
        height = rng.choice([350, 400, 500, 600, 700, 800])
        weight = round(rng.uniform(35.0, 220.0) * weight_scale, 2)
        can_rotate = allow_rotate and (idx % 5 != 0)
        pkgs.append(Package(f"P{idx:03d}", length, width, height, weight, can_rotate))
    return pkgs


def build_benchmark_scenarios(base_dir: str | Path = ".") -> list[tuple[str, Container, list[Package]]]:
    root = Path(base_dir)
    sample_container = load_container(root / "data" / "sample_container.json")
    sample_packages = load_packages(root / "data" / "sample_packages.json")

    c20_tight = Container("C20_TIGHT", 5900, 2350, 2390, 1800.0)
    c20_rot_lock = Container("C20_NOROT", 5900, 2350, 2390, 22000.0)
    c40_std = Container("C40_STD", 12030, 2350, 2390, 26500.0)

    return [
        ("sample_20ft_12", sample_container, sample_packages),
        ("tight_payload_20", c20_tight, _generate_synthetic_packages(20, seed=101, allow_rotate=True, weight_scale=1.6)),
        ("no_rotation_16", c20_rot_lock, _generate_synthetic_packages(16, seed=202, allow_rotate=False, weight_scale=1.0)),
        ("dense_40ft_30", c40_std, _generate_synthetic_packages(30, seed=303, allow_rotate=True, weight_scale=1.1)),
        ("stress_40ft_50", c40_std, _generate_synthetic_packages(50, seed=404, allow_rotate=True, weight_scale=1.0)),
    ]


def summarize_benchmark(rows: list[dict]) -> list[dict]:
    grouped: dict[tuple[str, str], list[dict]] = {}
    for row in rows:
        grouped.setdefault((row["scenario"], row["method"]), []).append(row)

    summary = []
    for (scenario, method), items in grouped.items():
        utils = [r["utilisation_percent"] for r in items]
        times = [r["runtime_sec"] for r in items]
        mems = [r["peak_memory_kb"] for r in items]
        packed = [r["packages_packed"] for r in items]
        summary.append({
            "scenario": scenario,
            "method": method,
            "runs": len(items),
            "feasible_runs": sum(1 for r in items if r["feasible"]),
            "mean_packed": round(statistics.mean(packed), 2),
            "mean_utilisation_pct": round(statistics.mean(utils), 3),
            "stdev_utilisation_pct": round(statistics.stdev(utils), 4) if len(utils) > 1 else 0.0,
            "mean_runtime_sec": round(statistics.mean(times), 6),
            "stdev_runtime_sec": round(statistics.stdev(times), 6) if len(times) > 1 else 0.0,
            "mean_peak_memory_kb": round(statistics.mean(mems), 2),
        })
    return summary


def run_benchmark_suite(seeds=(11, 22, 33, 44, 55), num_reads=50,
                        out_csv: str | Path = "results/cargoopt3d_benchmark.csv",
                        out_summary_json: str | Path = "results/cargoopt3d_summary.json",
                        base_dir: str | Path = ".") -> tuple[list[dict], list[dict], dict]:
    scenarios = build_benchmark_scenarios(base_dir)
    all_rows = []
    repro_checks = {}
    for name, container, packages in scenarios:
        all_rows.extend(benchmark(container, packages, seeds=seeds, num_reads=num_reads, scenario=name))
        repro_checks[name] = verify_reproducibility(container, packages, seed=42, num_reads=num_reads, repeats=3)

    summary = summarize_benchmark(all_rows)
    out_csv_path = Path(out_csv)
    out_csv_path.parent.mkdir(parents=True, exist_ok=True)
    with out_csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(all_rows[0].keys()))
        writer.writeheader()
        writer.writerows(all_rows)

    out_json_path = Path(out_summary_json)
    out_json_path.parent.mkdir(parents=True, exist_ok=True)
    out_json_path.write_text(
        json.dumps({"summary": summary, "reproducibility": repro_checks}, indent=2),
        encoding="utf-8",
    )
    return all_rows, summary, repro_checks


def main():
    parser = argparse.ArgumentParser(description="CargoOpt3D multi-scenario benchmark suite")
    parser.add_argument("--seeds", type=int, nargs="+", default=[11, 22, 33, 44, 55])
    parser.add_argument("--reads", type=int, default=50)
    parser.add_argument("--out", default="results/cargoopt3d_benchmark.csv")
    parser.add_argument("--summary", default="results/cargoopt3d_summary.json")
    args = parser.parse_args()

    rows, summary, repro = run_benchmark_suite(
        seeds=tuple(args.seeds),
        num_reads=args.reads,
        out_csv=args.out,
        out_summary_json=args.summary,
    )
    print(f"Saved {len(rows)} benchmark runs to {args.out}")
    print(f"Saved summary + reproducibility checks to {args.summary}")
    for item in summary:
        print(
            f"{item['scenario']} | {item['method']}: "
            f"util={item['mean_utilisation_pct']:.2f}% (±{item['stdev_utilisation_pct']:.2f}%), "
            f"time={item['mean_runtime_sec']:.4f}s, "
            f"mem={item['mean_peak_memory_kb']:.1f} KB, "
            f"feasible={item['feasible_runs']}/{item['runs']}"
        )
    print("Reproducibility:", json.dumps(repro))


if __name__ == "__main__":
    main()
