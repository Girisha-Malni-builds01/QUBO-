"""QUBO simulated-annealing runner with explicit backend reporting."""
import os
import time
from .candidate_generator import generate_candidates
from .qubo_model import build_qubo
from .repair import repair_solution_with_stats


def detect_solver_backend(requested_backend: str = "simulated_annealing") -> dict:
    """Inspect whether D-Wave Leap credentials are available; default safely to local SA."""
    has_leap_env = bool(os.environ.get("DWAVE_API_TOKEN"))
    has_dwave_system = False
    try:
        import dwave.system  # noqa: F401
        has_dwave_system = True
    except ImportError:
        has_dwave_system = False

    leap_available = has_leap_env and has_dwave_system
    if requested_backend == "dwave_leap" and leap_available:
        note = "D-Wave Leap requested, but prototype enforces local SimulatedAnnealingSampler for offline reproducibility."
    elif not leap_available:
        note = "D-Wave Leap credentials unavailable; using local classical SimulatedAnnealingSampler (not quantum hardware)."
    else:
        note = "Using local classical SimulatedAnnealingSampler (not quantum hardware)."

    return {
        "solver_backend": "dwave-neal SimulatedAnnealingSampler",
        "execution_mode": "Classical simulated annealing (CPU)",
        "quantum_hardware_used": False,
        "leap_credentials_available": leap_available,
        "backend_note": note,
    }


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
               max_candidates_per_package=8, num_sweeps=None,
               backend: str = "simulated_annealing"):
    try:
        import neal
    except ImportError as exc:
        raise RuntimeError("Install dwave-neal to run the hybrid solver.") from exc

    if seed is None:
        seed = 42

    backend_info = detect_solver_backend(backend)

    t0 = time.perf_counter()
    candidates = generate_candidates(container, packages, max_candidates_per_package)
    candidate_time = time.perf_counter() - t0

    if not candidates:
        return [], {
            **backend_info,
            "seed": int(seed),
            "num_reads": int(num_reads),
            "num_sweeps": num_sweeps,
            "max_candidates_per_package": int(max_candidates_per_package),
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
            "repair_stats": {
                "qubo_selected_raw": 0,
                "qubo_accepted_count": 0,
                "qubo_dropped_count": 0,
                "dropped_duplicate": 0,
                "dropped_bounds": 0,
                "dropped_orientation": 0,
                "dropped_weight": 0,
                "dropped_overlap": 0,
                "dropped_unknown": 0,
                "repair_added_count": 0,
                "repair_changed_solution": False,
            },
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
    placements, unplaced, validation, repair_stats = repair_solution_with_stats(
        container, packages, candidates, selected
    )
    repair_time = time.perf_counter() - t2

    details = {
        **backend_info,
        "seed": int(seed),
        "num_reads": int(num_reads),
        "num_sweeps": num_sweeps,
        "max_candidates_per_package": int(max_candidates_per_package),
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
        "repair_stats": repair_stats,
        "validation": validation,
    }
    return placements, details
