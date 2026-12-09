"""Stages B & C: Genuine QUBO formulation (dimod) and D-Wave Ocean solver integration."""

from __future__ import annotations

import time
from collections import defaultdict
from typing import Dict, List, Optional, Tuple

import dimod
from dwave.samplers import SimulatedAnnealingSampler

from config import (
    DEFAULT_MAX_CANDIDATES_PER_ITEM,
    DEFAULT_MAX_TOTAL_CANDIDATES,
    DEFAULT_NUM_READS,
    DEFAULT_SEED,
)
from engine.candidate_generator import CandidatePlacement, candidates_overlap, generate_candidates
from engine.repair import decode_and_repair
from models.container import (
    ContainerSpec,
    OptimizationMetrics,
    OptimizationResult,
    PackageSpec,
)


def build_qubo_model(
    candidates: List[CandidatePlacement],
) -> Tuple[dimod.BinaryQuadraticModel, Dict[str, float]]:
    """Formulate the 3D container-loading QUBO as a dimod BinaryQuadraticModel.

    Decision variables:
        x_i in {0, 1} indicates whether candidate placement i is selected.

    Energy minimisation objective:
        E(x) = - sum_i (v_i * x_i)
               + P_assign * sum_p sum_{i < j in C(p)} (x_i * x_j)
               + P_conflict * sum_{i < j, overlap(i, j)} (x_i * x_j)

    where:
        - v_i is the occupied volume of candidate i (rewarded via negative linear bias).
        - P_assign = 2 * max_v + 1 penalises selecting more than one candidate for the same item.
        - P_conflict = 2 * max_v + 1 penalises selecting two geometrically overlapping candidates.
    """
    bqm = dimod.BinaryQuadraticModel(dimod.BINARY)
    if not candidates:
        return bqm, {"assign_penalty": 0.0, "conflict_penalty": 0.0, "num_conflicts": 0}

    max_vol = max(c.volume for c in candidates)
    assign_penalty = 2.0 * max_vol + 1.0
    conflict_penalty = 2.0 * max_vol + 1.0

    # Linear terms: reward selected volume
    for cand in candidates:
        bqm.add_variable(cand.var_id, -cand.volume)

    # Quadratic terms 1: at-most-one candidate per package item
    by_item: Dict[str, List[CandidatePlacement]] = defaultdict(list)
    for cand in candidates:
        by_item[cand.item.item_id].append(cand)

    for item_cands in by_item.values():
        for i in range(len(item_cands)):
            for j in range(i + 1, len(item_cands)):
                bqm.add_quadratic(item_cands[i].var_id, item_cands[j].var_id, assign_penalty)

    # Quadratic terms 2: pairwise 3D overlap conflicts
    num_conflicts = 0
    n = len(candidates)
    for i in range(n):
        ci = candidates[i]
        for j in range(i + 1, n):
            cj = candidates[j]
            if ci.item.item_id == cj.item.item_id:
                continue
            if candidates_overlap(ci, cj):
                bqm.add_quadratic(ci.var_id, cj.var_id, conflict_penalty)
                num_conflicts += 1

    meta = {
        "assign_penalty": assign_penalty,
        "conflict_penalty": conflict_penalty,
        "num_conflicts": float(num_conflicts),
    }
    return bqm, meta


def _solve_bqm(
    bqm: dimod.BinaryQuadraticModel,
    num_reads: int,
    seed: int,
    use_cloud: bool = False,
) -> Tuple[dimod.SampleSet, str]:
    """Solve BQM using optional D-Wave Leap QPU or local SimulatedAnnealingSampler."""
    if use_cloud:
        try:
            from dwave.system import DWaveSampler, EmbeddingComposite

            sampler = EmbeddingComposite(DWaveSampler())
            sampleset = sampler.sample(
                bqm,
                num_reads=min(num_reads, 100),
                label="3D-Container-Loading-QUBO",
            )
            return sampleset, "D-Wave Leap QPU (EmbeddingComposite)"
        except Exception as exc:
            fallback_note = f"SimulatedAnnealingSampler (Leap unavailable: {type(exc).__name__})"
            sa = SimulatedAnnealingSampler()
            sampleset = sa.sample(bqm, num_reads=num_reads, seed=seed)
            return sampleset, fallback_note

    sa = SimulatedAnnealingSampler()
    sampleset = sa.sample(bqm, num_reads=num_reads, seed=seed)
    return sampleset, "SimulatedAnnealingSampler (Ocean SDK Local)"


def run_qubo_hybrid(
    container: ContainerSpec,
    packages: List[PackageSpec],
    seed: int = DEFAULT_SEED,
    num_reads: int = DEFAULT_NUM_READS,
    max_candidates_per_item: int = DEFAULT_MAX_CANDIDATES_PER_ITEM,
    max_total_candidates: int = DEFAULT_MAX_TOTAL_CANDIDATES,
    use_cloud: bool = False,
) -> OptimizationResult:
    """Execute the full Hybrid QUBO pipeline: Candidates -> QUBO -> Solve -> Decode & Repair."""
    start_time = time.perf_counter()

    all_items, candidates = generate_candidates(
        container=container,
        packages=packages,
        max_candidates_per_item=max_candidates_per_item,
        max_total_candidates=max_total_candidates,
    )

    bqm, _meta = build_qubo_model(candidates)

    if len(bqm.variables) > 0:
        sampleset, solver_info = _solve_bqm(bqm, num_reads=num_reads, seed=seed, use_cloud=use_cloud)
        best_sample = dict(sampleset.first.sample)
        best_energy: Optional[float] = float(sampleset.first.energy)
    else:
        best_sample = {}
        solver_info = "SimulatedAnnealingSampler (No feasible candidates)"
        best_energy = 0.0

    placements, unloaded_items, report, repaired_count = decode_and_repair(
        sample=best_sample,
        candidates=candidates,
        all_items=all_items,
        container=container,
    )

    runtime = time.perf_counter() - start_time
    vol_util = (report.total_volume / container.volume) * 100.0 if container.volume > 0 else 0.0
    wt_util = (report.total_weight / container.max_weight) * 100.0 if container.max_weight > 0 else 0.0

    metrics = OptimizationMetrics(
        algorithm_name="Hybrid QUBO",
        solver_info=solver_info,
        total_items=len(all_items),
        loaded_count=len(placements),
        unloaded_count=len(unloaded_items),
        loaded_volume=report.total_volume,
        volume_utilization_pct=vol_util,
        loaded_weight=report.total_weight,
        weight_utilization_pct=wt_util,
        runtime_seconds=runtime,
        boundary_violations=report.boundary_violations,
        overlap_violations=report.overlap_violations,
        weight_violation=report.weight_violation,
        is_feasible=report.is_feasible,
        qubo_energy=best_energy,
        seed=seed,
        num_variables=len(bqm.variables),
        repaired_count=repaired_count,
    )

    return OptimizationResult(
        container=container,
        packages=packages,
        placements=placements,
        unloaded_items=unloaded_items,
        metrics=metrics,
        validation_errors=report.errors,
    )
