# Hybrid QUBO-Based 3D Container Loading Optimisation & Post-Quantum Secure Manifest System

## 1. Abstract
This technical report presents the design, implementation, and empirical evaluation of **CargoOpt3D**, a reproducible 3D container-loading optimisation prototype comparing deterministic **First-Fit Decreasing (FFD)** against a **Hybrid QUBO + Simulated Annealing** pipeline built with the D-Wave Ocean SDK (`dimod` and `dwave-neal`), paired with a separate **Post-Quantum Cryptography (PQC)** manifest transport layer using **ML-KEM-768** (NIST FIPS 203), **HKDF-SHA256 + AES-256-GCM**, and **ML-DSA-65** (NIST FIPS 204) via `liboqs`. Across three fixed benchmark scenarios (`small_10`, `medium_15`, `large_20`) with 5 repeated hybrid trials each, both methods achieved 100% post-repair feasibility. Classical FFD executed in **0.0008–0.0013 s** and matched or slightly exceeded Hybrid QUBO + SA on mean volume utilisation (`13.2826%` vs `13.2826%` on `small_10`; `16.4226%` vs `16.2580%` on `medium_15`; `23.6666%` vs `23.5038%` on `large_20`), while Hybrid QUBO + SA packed more individual packages on average in tight-payload scenarios (`12.8/15` vs `11/15` and `12.6/20` vs `11/20`) at **225×–333×** higher CPU runtime. Separately, the PQC layer demonstrated sub-millisecond primitive latency (`0.0328 ms` ML-KEM-768 encapsulation; `0.0896 ms` ML-DSA-65 verification), a fixed **+5,738-byte** JSON envelope overhead relative to X25519 + Ed25519, and deterministic rejection of all 6 tested network tamper vectors. The simulated-annealing solver runs strictly on classical CPU hardware and does not demonstrate quantum advantage.

---

## 2. Problem Statement
Three-dimensional Single Container Loading (3D-CLP) requires packing a subset or all of $M$ rectangular packages into a rectangular container $(L, W, H)$ with maximum payload weight $W_{\max}$ to maximise packed volume utilisation without geometric overlap, boundary violations, or overweight loading. Because 3D-CLP is NP-hard, practical systems rely on fast constructive heuristics (such as FFD) or metaheuristics. Concurrently, digital loading manifests exchanged across logistics networks face long-term confidentiality risks ("harvest-now, decrypt-later") and integrity risks, motivating evaluation of NIST-standardised PQC primitives alongside optimisation.

---

## 3. Project Objectives
1. Implement an exact, single-authority geometric and payload feasibility validator (`src/feasibility.py`).
2. Compare deterministic Classical FFD against a reproducible Hybrid QUBO + Simulated Annealing + Repair pipeline on identical datasets.
3. Quantify utilisation, packed package counts, stage-level runtimes, QUBO graph growth, and repair impact across multi-seed trials.
4. Implement and benchmark a separate ML-KEM-768 + AES-256-GCM + ML-DSA-65 client-server manifest security workflow (`pqc/`).
5. Deliver an interactive Streamlit research dashboard (`app.py`) with 3D Plotly visualisation and automated test coverage (`tests/`).

---

## 4. Mathematical Formulation of 3D Packing
Given container dimensions $(L, W, H) \in \mathbb{Z}_{>0}^3$, weight capacity $W_{\max} > 0$, and packages $i \in \{1, \dots, M\}$ with dimensions $(l_i, w_i, h_i)$, weight $m_i > 0$, and rotation flag $r_i \in \{\text{true}, \text{false}\}$:
- Each placed package $i$ receives origin $(x_i, y_i, z_i) \in \mathbb{Z}_{\ge 0}^3$ and oriented dimensions $(d_{i,x}, d_{i,y}, d_{i,z}) \in \mathcal{O}_i$, where $\mathcal{O}_i$ is the set of unique permutations of $(l_i, w_i, h_i)$ if $r_i$ is true, else $\{(l_i, w_i, h_i)\}$.
- Objective: Maximise total valid packed volume $\sum_{i \in S} d_{i,x} d_{i,y} d_{i,z}$ over packed subset $S \subseteq \{1, \dots, M\}$.

---

## 5. Geometric Constraints
`validate_packing` (`src/feasibility.py`) enforces:
1. **Non-negative boundary containment:** $0 \le x_i, x_i + d_{i,x} \le L$; $0 \le y_i, y_i + d_{i,y} \le W$; $0 \le z_i, z_i + d_{i,z} \le H$.
2. **Pairwise non-overlap:** For any $i \ne j \in S$, at least one axis separates them: $x_i + d_{i,x} \le x_j$ or $x_j + d_{j,x} \le x_i$ (and analogously for $y, z$). Face/edge/corner contact is permitted.
3. **Permitted orientation & uniqueness:** $(d_{i,x}, d_{i,y}, d_{i,z}) \in \mathcal{O}_i$ and each package ID is placed at most once.
4. **Scalar payload capacity:** $\sum_{i \in S} m_i \le W_{\max} + 10^{-9}$.
*(Note: Base vertical support is tracked only via the non-fatal `unsupported_placements` diagnostic; gravity/load-bearing is not enforced.)*

---

## 6. Classical FFD Methodology
`first_fit_decreasing` (`src/classical/ffd.py`) sorts packages deterministically by `(-volume, package_id)`. For each package, it iterates through sorted extreme points $(z, y, x)$ seeded at `(0, 0, 0)` and expanded by $(x+d_x, y, z)$, $(x, y+d_y, z)$, $(x, y, z+d_z)$ of placed items, selecting the first permitted orientation satisfying containment, non-overlap, and remaining payload capacity.

---

## 7. Hybrid QUBO Methodology
The hybrid pipeline (`src/hybrid/solver.py`) executes four timed stages:
1. **Candidate Generation (`candidate_generator.py`):** Canonically sorts packages by `(-volume, package_id)` for permutation invariance, runs FFD to obtain baseline anchors, and generates up to `max_per_package` (default 8) in-bounds extreme-point candidate placements $c \in \{0, \dots, N-1\}$ per package.
2. **QUBO Construction (`qubo_model.py`):** Builds a `dimod.BinaryQuadraticModel` over binary variables $x_c \in \{0, 1\}$.
3. **Simulated Annealing:** Samples the BQM via `neal.SimulatedAnnealingSampler` with explicit `seed` and `num_reads=50`.
4. **Canonical Tie-Breaking, Decoding & Repair (`repair.py`):** Selects the lowest-energy sample deterministically, validates and filters conflicts, and greedily fills remaining capacity.

---

## 8. Binary Variable Encoding
Each candidate placement $c$ is represented by a binary variable $x_c \in \{0, 1\}$ (`x_c = 1` selects placement $c$). To encode the integer-gram payload inequality $\sum_c w_c x_c \le W_{\max,\text{g}}$, the model introduces $b_{\text{slack}} = \lceil \log_2(W_{\max,\text{g}}) \rceil$ binary slack variables $s_k \in \{0, 1\}$ representing $\sum_{k=0}^{b_{\text{slack}}-1} 2^k s_k$.

---

## 9. Assignment and Conflict Penalties
The objective and penalty Hamiltonian is:
$$E(x, s) = -\sum_{c=0}^{N-1} \frac{v_c}{V_{\text{total}}} x_c + P_{\text{assign}} \sum_{p} \sum_{\substack{a < b \\ a,b \in C_p}} x_a x_b + P_{\text{conflict}} \sum_{\substack{a < b \\ \text{pkg}(a)\ne \text{pkg}(b) \\ \text{overlaps}(a,b)}} x_a x_b + P_{\text{weight}} \left(\sum_c \frac{w_c}{W_{\max,\text{g}}} x_c + \sum_k \frac{2^k}{W_{\max,\text{g}}} s_k - 1\right)^2$$
with defaults $P_{\text{assign}} = 25.0$, $P_{\text{conflict}} = 25.0$, and $P_{\text{weight}} = 40.0$.

---

## 10. D-Wave Ocean SDK and Simulated Annealing Implementation
The QUBO is constructed using `dimod.BinaryQuadraticModel.empty(dimod.BINARY)` and solved with `neal.SimulatedAnnealingSampler().sample(bqm, num_reads=num_reads, seed=int(seed))`. When D-Wave Leap credentials (`DWAVE_API_TOKEN`) are absent, the system explicitly logs `quantum_hardware_used: false` and executes local classical simulated annealing on CPU. **Simulated annealing is a classical metaheuristic, not execution on quantum hardware.**

---

## 11. Decoding and Repair Mechanism
Because penalty terms in soft-constrained QUBOs do not guarantee hard feasibility in every annealer sample, `repair_solution_with_stats` (`src/hybrid/repair.py`):
1. Sorts QUBO-selected candidates deterministically by `(-package_volume, package_id, z, y, x, length, width, height)`.
2. Rejects duplicate package IDs, out-of-bounds, unpermitted orientations, overweight additions, or overlaps, recording each drop reason.
3. Runs greedy FFD placement over all remaining unplaced packages to fill residual space.
4. Calls `validate_packing` as the final single authority.

---

## 12. Experimental Setup
Measured on a single Apple M1 workstation (`results/experimental_setup.json`, `results/experiment_metadata.json`):
- **Hardware / OS:** `macOS-26.5.1-arm64`, Apple M1 (8 cores), 8.0 GB RAM.
- **Software:** CPython `3.14.3`, `numpy 2.5.5`, `pandas 3.1.2`, `dimod 0.12.24`, `dwave-neal 0.6.0`, `liboqs 0.16.0` (`liboqs-python 0.16.0.2`), `cryptography 51.0.1`.
- **Day 4 Packing Benchmark Protocol:** 3 fixed CSV scenarios (`small_10`, `medium_15`, `large_20`), 1 deterministic Classical FFD run + 5 Hybrid QUBO + SA trials (`seeds = [11, 22, 33, 44, 55]`, `num_reads=50`, `max_candidates=8`).
- **PQC Microbenchmark Protocol:** 3 warmup calls + 30 measured trials (20 trials for localhost HTTP client-server) using `time.perf_counter_ns()` and `tracemalloc`.

---

## 13. Performance Evaluation

### 13.1 Day 4 Packing Scenarios (`results/benchmark_summary.csv`)
| Scenario | Method | Packed (Mean / Best) | Utilisation % (Mean / Best ± Stdev) | Mean Runtime (s) | QUBO Vars / Edges | Repair Modified |
|---|---|---:|---:|---:|---:|---:|
| `small_10` (10 pkgs, 22 t) | Classical FFD | 10.0 / 10 | 13.2826 / 13.2826 ± 0.0000 | 0.000775 | 0 / 0 | — |
| `small_10` (10 pkgs, 22 t) | Hybrid QUBO + SA | 10.0 / 10 | 13.2826 / 13.2826 ± 0.0000 | 0.174497 | 105.0 / 5,460.0 | 0/5 |
| `medium_15` (15 pkgs, 1.8 t) | Classical FFD | 11.0 / 11 | 16.4226 / 16.4226 ± 0.0000 | 0.001231 | 0 / 0 | — |
| `medium_15` (15 pkgs, 1.8 t) | Hybrid QUBO + SA | 12.8 / 14 | 16.2580 / 16.4226 ± 0.1502 | 0.291503 | 141.0 / 9,870.0 | 3/5 |
| `large_20` (20 pkgs, 2.4 t) | Classical FFD | 11.0 / 11 | 23.6666 / 23.6666 ± 0.0000 | 0.001264 | 0 / 0 | — |
| `large_20` (20 pkgs, 2.4 t) | Hybrid QUBO + SA | 12.6 / 15 | 23.5038 / 23.6666 ± 0.2229 | 0.420510 | 182.0 / 16,471.0 | 5/5 |

### 13.2 Extended Multi-Scenario Benchmark (`results/cargoopt3d_summary.json`)
On an additional synthetic tight-payload scenario (`tight_payload_20`, 20 packages, 1,800 kg cap), Hybrid QUBO + SA averaged `12.805%` utilisation (`±1.1794%`) vs Classical FFD's `12.637%`, while on 50-package stress tests (`stress_40ft_50`), QUBO size grew to `425` variables and `90,100` interactions (`4.2186 s` vs `0.0840 s` for FFD).

---

## 14. Classical-versus-Hybrid Comparison & Research Findings
- **Utilisation:** Hybrid QUBO + SA tied Classical FFD on `small_10` (`+0.00%`) and trailed slightly on mean utilisation in `medium_15` (`-0.165 pp`, `-1.00%` relative to FFD) and `large_20` (`-0.163 pp`, `-0.69%` relative to FFD), while matching FFD's best utilisation (`16.4226%` and `23.6666%`) on its top seeds.
- **Packages Packed:** Hybrid QUBO + SA packed more packages on average in both tight-payload scenarios (`12.8` vs `11.0` on `medium_15`; `12.6` vs `11.0` on `large_20`) because simulated annealing explored combinations of lighter packages.
- **Computational Overhead:** Hybrid QUBO + SA was **225.2× to 332.7×** slower than Classical FFD on 10–20 packages due to $O(N^2)$ pairwise conflict checks and dense slack-bit interactions.
- **Candidate-Space Reduction & Pairwise Scaling:** Restricting each package to `max_per_package=8` extreme-point candidates bounds variable count to $8M + b_{\text{slack}}$, but limits placement diversity to FFD-seeded anchors; meanwhile, the integer-gram equality constraint creates dense all-pairs interactions scaling quadratically with $(N + b_{\text{slack}})$.
- **Repair Impact & Consistency:** Repair modified `0/5` runs on `small_10`, `3/5` runs on `medium_15` (avg `1.8` packages filled), and `5/5` runs on `large_20` (avg `2.4` packages filled), confirming that raw QUBO outputs frequently under-fill residual capacity without classical repair. Across seeds, hybrid utilisation stdev remained low (`0.000%` to `0.223%`).
- **Evidence-Based Verdict & Next Experiment:** Classical FFD is strictly superior in speed and matches or beats mean volume utilisation in these scenarios; current evidence does **not** justify claiming practical advantage for this QUBO formulation. **Recommended next experiment:** Replace the dense binary-slack equality constraint with an inequality-penalty or coarse-kilogram discretisation, expand candidate generation beyond FFD anchors (e.g., guillotine/maximal-space heuristics), and benchmark against an exact MILP solver (e.g., HiGHS/OR-Tools) to isolate QUBO formulation gaps from heuristic baseline gaps.

---

## 15. Post-Quantum Cryptographic Integration
The separate PQC manifest security subsystem (`pqc/`) protects exported CargoOpt3D JSON manifests:
- **ML-KEM-768 (FIPS 203):** Establishes a 32-byte shared secret between client and localhost `ManifestReceiverServer` (`PK = 1,184 B`, `SK = 2,400 B`, `CT = 1,088 B`).
- **HKDF-SHA256 + AES-256-GCM:** Derives a 256-bit key and encrypts/authenticates the canonical JSON manifest with AAD.
- **ML-DSA-65 (FIPS 204):** Signs the envelope (`PK = 1,952 B`, `SK = 4,032 B`, `Sig = 3,309 B`). Receiver verifies signature **before** decapsulation.

Measured performance (`results/pqc_benchmark.csv`, `results/pqc_manifest_scaling.csv`, `results/pqc_client_server_benchmark.csv`):
- **Primitive Latencies (mean, 30 trials):** ML-KEM-768 keygen `0.0319 ms`, encaps `0.0328 ms`, decaps `0.0373 ms`; ML-DSA-65 keygen `0.0936 ms`, sign `0.2366 ms`, verify `0.0896 ms`.
- **Communication Overhead vs Classical (X25519 + Ed25519):** Fixed **+5,738 B** base64 JSON overhead (`6.28×` total expansion on a 1,250 B 12-package manifest, dropping to `1.62×` on a 21,688 B 250-package manifest).
- **Client-Server End-to-End RTT (20 trials):** `1.9585 ms` (12 pkgs) to `4.1249 ms` (250 pkgs).
- **Tamper Verification:** All 6 tamper vectors (`ciphertext`, `signature`, `kem_ciphertext`, `aad`, `nonce`, `untrusted_signer`) were deterministically rejected (`HTTP 403` at `mldsa_verify`).

---

## 16. Limitations
- **Physical Packing Scope:** Omits gravity/vertical support enforcement (tracked only as diagnostic), stacking strength, centre-of-gravity/axle balance, and lashing clearances.
- **QUBO Scope:** Bounded FFD-anchored candidate pool, dense binary-slack weight encoding, soft penalties requiring post-hoc repair, and classical CPU simulated annealing (not quantum hardware).
- **Cryptographic Scope:** Uses `liboqs` 0.16.0 without formal audit or constant-time verification; demo private keys are unencrypted `0600` base64 files; no certificate PKI, key rotation, or replay-protection nonces/sequence numbers are implemented.

---

## 17. Future Research Directions
1. Compare FFD and QUBO against exact MILP solvers on 3D-CLP benchmarks with physical base-support and centre-of-gravity constraints.
2. Investigate QUBO formulations without $O(b_{\text{slack}}^2)$ dense weight-slack cliques.
3. Replace base64 JSON PQC envelopes with binary COSE/CBOR framing and add certificate validation plus replay protection.

---

## 18. Conclusion
CargoOpt3D delivers a complete, tested, reproducible 3D container-loading and post-quantum manifest prototype. Empirical evaluation shows that deterministic Classical FFD remains the stronger baseline for speed and mean volume utilisation on standard and tight-payload scenarios, while ML-KEM-768 and ML-DSA-65 integrate cleanly with sub-millisecond primitive latencies and predictable fixed communication overhead.
