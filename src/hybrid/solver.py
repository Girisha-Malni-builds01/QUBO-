"""QUBO simulated-annealing runner."""
import time
from .candidate_generator import generate_candidates
from .qubo_model import build_qubo
from .repair import repair_solution


def _select_canonical_lowest(sampleset, num_candidates: int) -> tuple[list[int], float]:
    lowest = sampleset.lowest(atol=1e-12)
    best_key = None
    best_indices = []
    best_energy = float(sampleset.first.energy)
    for datum in lowest.data(fields=["sample", "energy"]):
        indices = [i for i in range(num_candidates) if datum.sample.get(f"x_{i}", 0) == 1]
        key = (round(float(datum.energy), 12), tuple(indices))
        if best_key is None or key < best_key:
            best_key = key
            best_indices = indices
            best_energy = float(datum.energy)
    return best_indices, best_energy


def run_hybrid(container, packages, seed=42, num_reads=50,
               max_candidates_per_package=8, num_sweeps=None):
    try:
        import neal
    except ImportError as exc:
        raise RuntimeError("Install dwave-neal to run the hybrid solver.") from exc

    if seed is None:
        seed = 42

    t0 = time.perf_counter()
    candidates = generate_candidates(container, packages, max_candidates_per_package)
    candidate_time = time.perf_counter() - t0

    if not candidates:
        return [], {
            "seed": int(seed),
            "num_reads": int(num_reads),
            "unplaced": [p.package_id for p in sorted(packages, key=lambda p: (-p.volume, p.package_id))],
            "candidates": 0,
            "qubo_variables": 0,
            "qubo_interactions": 0,
            "qubo_selected_raw": 0,
            "candidate_generation_sec": candidate_time,
            "qubo_build_sec": 0.0,
            "solver_sec": 0.0,
            "repair_sec": 0.0,
            "total_sec": candidate_time,
            "energy": None,
            "validation": None,
        }

    t_build = time.perf_counter()
    bqm = build_qubo(container, packages, candidates)
    qubo_build_time = time.perf_counter() - t_build

    solver = neal.SimulatedAnnealingSampler()
    sample_kwargs = {"num_reads": int(num_reads), "seed": int(seed)}
    if num_sweeps is not None:
        sample_kwargs["num_sweeps"] = int(num_sweeps)

    t1 = time.perf_counter()
    sampleset = solver.sample(bqm, **sample_kwargs)
    solver_time = time.perf_counter() - t1

    selected, best_energy = _select_canonical_lowest(sampleset, len(candidates))

    t2 = time.perf_counter()
    placements, unplaced, validation = repair_solution(
        container, packages, candidates, selected
    )
    repair_time = time.perf_counter() - t2

    details = {
        "seed": int(seed),
        "num_reads": int(num_reads),
        "unplaced": unplaced,
        "candidates": len(candidates),
        "qubo_variables": len(bqm.variables),
        "qubo_interactions": len(bqm.quadratic),
        "qubo_selected_raw": len(selected),
        "candidate_generation_sec": candidate_time,
        "qubo_build_sec": qubo_build_time,
        "solver_sec": solver_time,
        "repair_sec": repair_time,
        "total_sec": candidate_time + qubo_build_time + solver_time + repair_time,
        "energy": best_energy,
        "validation": validation,
    }
    return placements, details
