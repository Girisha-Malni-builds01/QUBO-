# Post-Quantum Cryptographic Protection for 3D Container Loading Manifests: Implementation, Reproducibility, and Performance Evaluation

## Abstract
Logistics loading manifests contain commercially sensitive cargo dimensions, weights, routing identifiers, and structural placement plans that require long-term confidentiality and end-to-end integrity. This study presents an integrated prototype combining **CargoOpt3D**—a reproducible 3D container-loading optimiser comparing deterministic First-Fit Decreasing (FFD) against a QUBO-formulated simulated-annealing hybrid solver—with a post-quantum cryptographic (PQC) manifest transport layer built from NIST-standardised **ML-KEM-768** (FIPS 203), **HKDF-SHA256**, **AES-256-GCM**, and **ML-DSA-65** (FIPS 204). We implement an interactive enterprise-style container load dashboard, an HTTP client-server demonstration with active tamper testing, and an empirical benchmark suite comparing PQC primitives against a classical **X25519 + Ed25519** baseline on Apple Silicon (M1, macOS 26.5.1, `liboqs` 0.16.0). Our results show that ML-KEM-768 key encapsulation (0.0328 ms) and ML-DSA-65 verification (0.0896 ms) remain sub-millisecond and match or outperform classical X25519/Ed25519 operations in CPU latency, while introducing a fixed **5,738-byte** JSON envelope communication overhead that decreases in relative impact from **6.28×** on a 12-package manifest (1,250 B plaintext) to **1.62×** on a 250-package manifest (21,688 B plaintext). All 6 simulated network tamper vectors are deterministically rejected at receiver signature verification prior to decapsulation.

---

## 1. Problem and Motivation
Containerised freight operations rely on digital loading plans and manifests exchanged between cargo planners, freight forwarders, port terminals, and carriers. These documents expose high-value supply-chain intelligence (cargo composition, package values inferred from dimensions/weights, routing, and stowage vulnerabilities) and directly govern physical loading execution.

Two security risks motivate post-quantum protection:
1. **Harvest-Now, Decrypt-Later (HNDL):** Encrypted manifests archived or intercepted in transit today can be stored by an adversary and decrypted once fault-tolerant quantum computers capable of running Shor's algorithm against classical Diffie-Hellman (X25519/ECDH) or RSA become available.
2. **Integrity & Authenticity Under Transition:** Manifest tampering (altering package weights, positions, or container bindings) introduces operational and safety risks. Migrating both confidentiality (**ML-KEM-768**) and authentication (**ML-DSA-65**) ensures quantum-resistant key establishment and non-repudiation.

This prototype does **not** claim novel cryptographic constructions, formal security proofs, constant-time audits, or quantum computing advantage; CargoOpt3D's QUBO solver executes classical simulated annealing (`dwave-neal`) on CPU.

---

## 2. Security Assumptions and Threat Model

### 2.1 Cryptographic Primitives
- **Key Establishment — ML-KEM-768 (NIST FIPS 203):** Module-Lattice-Based Key-Encapsulation Mechanism targeting NIST Security Category 3 (~192-bit equivalent lattice hardness against classical/quantum attacks under Module-LWE). Used strictly for establishing a 32-byte ephemeral shared secret, not bulk encryption.
- **Key Derivation — HKDF-SHA256 (RFC 5869):** Extracts and expands the ML-KEM shared secret with a fresh 16-byte random salt and domain-separation context (`b"CargoOpt3D manifest v1"`) into a 256-bit AES key.
- **Authenticated Encryption — AES-256-GCM:** Encrypts the canonical UTF-8 JSON manifest using a fresh 96-bit (`12`-byte) random nonce per envelope and binds protocol metadata (`b"CargoOpt3D manifest envelope v1"`) as Associated Authenticated Data (AAD).
- **Digital Signature — ML-DSA-65 (NIST FIPS 204):** Module-Lattice-Based Digital Signature Algorithm targeting NIST Security Category 3 (Module-LWE / Module-SIS). Signs canonical JSON over all envelope metadata, KEM ciphertext, salt, nonce, AAD, and AEAD ciphertext (*Encrypt-then-Sign* / Sign-the-Ciphertext-Envelope).

### 2.2 Trust and Threat Assumptions
- **Pre-authenticated Public Keys:** Public-key distribution is out of band. The client must obtain an authentic server ML-KEM-768 public key, and the receiver server must pin or verify the sender's ML-DSA-65 public key via a trusted PKI or fingerprint registry. Embedding a public key inside an envelope would not establish identity.
- **Verify-Before-Decapsulate Ordering:** The server executes `ML-DSA-65.Verify` **before** calling `ML-KEM-768.Decaps` or `AES-256-GCM.Decrypt`, preventing chosen-ciphertext probing and wasted decapsulation work on unauthenticated or forged envelopes.
- **Adversary Capabilities:** We assume an active network adversary (Dolev-Yao model) capable of eavesdropping, intercepting, modifying, or substituting any field in transit (`ciphertext`, `signature`, `kem_ciphertext`, `aad`, `nonce`), or injecting envelopes signed by an untrusted keypair.
- **Out of Scope:** Local endpoint compromise, side-channel/timing attacks, replay attacks across identical valid submissions (no monotonic sequence numbers or server-side nonce cache), and encrypted-at-rest keystore management (demo keys are stored as `0600` base64 files).

---

## 3. Implementation Architecture

### 3.1 CargoOpt3D Packing Engine (`src/`)
- **Data Models & Feasibility (`src/models.py`, `src/feasibility.py`, `src/geometry.py`):** Models axis-aligned integer-millimetre `Container` and `Package` cuboids with optional 90° orthogonal rotations (`can_rotate`). `validate_packing` serves as the single feasibility authority verifying positive dimensions, unique package IDs, container boundaries, permitted orientations, pairwise non-overlap, and scalar payload limits, while reporting `unsupported_placements` as a non-fatal diagnostic.
- **Classical Baseline (`src/classical/ffd.py`):** Deterministic First-Fit Decreasing sorting packages by `(-volume, package_id)` and placing at sorted extreme points `(z, y, x)`.
- **Reproducible Hybrid QUBO + SA (`src/hybrid/`):**
  - `candidate_generator.py`: Canonically sorts input packages (`(-volume, package_id)`) so QUBO variable numbering is invariant to input list permutation, then extracts up to `max_per_package` FFD-anchored extreme-point candidates.
  - `qubo_model.py`: Formulates a `dimod.BinaryQuadraticModel` rewarding candidate volume (`-v_c / V_total`), penalising duplicate package assignments (`25.0`), overlapping pairs (`25.0`), and payload violation via integer-gram binary slack variables (`40.0`).
  - `solver.py` & `repair.py`: Samples via `neal.SimulatedAnnealingSampler` with explicit `seed`, resolves lowest-energy ties deterministically (`(rounded_energy, tuple(indices))`), and repairs/greedily fills residual space while enforcing all hard geometric and payload constraints.
- **Enterprise UI (`app.py`, `src/visualisation/container_3d.py`):** Streamlit application styled as an interactive container load planner featuring preset/custom containers, a color-swatched product manifest table, boxed load metrics, edge-outlined 3D Plotly cuboid rendering, an interactive PQC Client-Server Demo tab, and a live Benchmarks & Report view.

### 3.2 PQC Manifest & Client-Server Protocol (`pqc/`)
1. **Server Startup (`pqc/server.py`):** `ManifestReceiverServer` (`ThreadingHTTPServer` on `127.0.0.1`) holds an ML-KEM-768 keypair and a map of trusted `sender_id → ML-DSA-65 public key`.
2. **Key Retrieval (`GET /public-key`):** Client (`pqc/client.py`) retrieves the server's 1,184-byte ML-KEM-768 public key and SHA-256 fingerprint.
3. **Client Sealing (`pqc/manifest.py`):** Client encapsulates a 32-byte shared secret to the server's KEM key, derives the AES-256-GCM key via HKDF-SHA256, encrypts the canonical JSON manifest, and signs the envelope fields with its ML-DSA-65 secret key.
4. **Server Verification & Decryption (`POST /submit-manifest`):** Server checks `sender_id`, verifies the ML-DSA-65 signature (`HTTP 403` on failure), decapsulates the ML-KEM-768 ciphertext, derives the AES key, decrypts/authenticates AES-256-GCM (`HTTP 400` on AEAD failure), and returns a receipt (`HTTP 200`).

---

## 4. Experimental Methodology and Setup

All measurements were collected on a single quiet workstation without background builds. Hardware and software configuration captured in `results/experimental_setup.json`:

| Parameter | Measured Value |
|---|---|
| Operating System | `macOS-26.5.1-arm64-arm-64bit-Mach-O` |
| CPU | Apple M1 (8 physical / 8 logical cores) |
| System Memory | 8.0 GB RAM |
| Python Runtime | CPython 3.14.3 (`arm64`) |
| Post-Quantum Library | `liboqs` 0.16.0 (`liboqs-python` 0.16.0.2) |
| Classical / AEAD Library | `cryptography` 51.0.1 |
| QUBO / Annealing Stack | `dimod` 0.12.24, `dwave-neal` 0.6.0, `numpy` 2.5.5 |
| Benchmarking Protocol | 3 warmup iterations + 30 measured trials (20 trials for HTTP client-server) |

- **Timing:** High-resolution `time.perf_counter_ns()` per operation after 3 warmup calls to separate cold-start library loading from steady-state execution. We report mean, standard deviation, median, p95, min, and max in milliseconds.
- **Memory:** Python heap peak allocation measured via `tracemalloc` over a dedicated post-warmup invocation, alongside process maximum resident set size (`ru_maxrss`). Note that `liboqs` internal C stack/heap buffers allocated outside Python's `PyMem` allocator are reflected in `ru_maxrss` rather than `tracemalloc` Python allocations.
- **CargoOpt3D Evaluation:** Five deterministic scenarios (`sample_20ft_12`, `tight_payload_20`, `no_rotation_16`, `dense_40ft_30`, `stress_40ft_50`) evaluated across Classical FFD and 5 annealing seeds `(11, 22, 33, 44, 55)` (`num_reads=50`), plus 3-repeat permutation invariance checks (`seed=42`).

---

## 5. Results and Analysis

### 5.1 CargoOpt3D Optimiser Reproducibility and Scaling
Measured from `results/cargoopt3d_summary.json` and `results/cargoopt3d_benchmark.csv`:

| Scenario | Packages | Method | Mean Packed | Mean Util (%) | Mean Runtime (s) | QUBO Vars / Edges | Peak Py Mem (KB) | Feasible |
|---|---:|---|---:|---:|---:|---:|---:|:---:|
| `sample_20ft_12` | 12 | Classical FFD | 12.0 | 14.969 | 0.0045 | 0 / 0 | 11.1 | 1/1 |
| `sample_20ft_12` | 12 | Hybrid QUBO + repair | 12.0 | 14.969 ± 0.000 | 0.3958 | 121 / 7,260 | 3,391.2 | 5/5 |
| `tight_payload_20` | 20 | Classical FFD | 8.0 | 12.637 | 0.0009 | 0 / 0 | 3.8 | 1/1 |
| `tight_payload_20` | 20 | Hybrid QUBO + repair | 9.4 | 12.805 ± 1.179 | 0.7839 | 181 / 16,290 | 411.0 | 5/5 |
| `no_rotation_16` | 16 | Classical FFD | 16.0 | 19.089 | 0.0014 | 0 / 0 | 7.4 | 1/1 |
| `no_rotation_16` | 16 | Hybrid QUBO + repair | 16.0 | 19.089 ± 0.000 | 0.5504 | 153 / 11,628 | 294.6 | 5/5 |
| `dense_40ft_30` | 30 | Classical FFD | 30.0 | 14.914 | 0.0197 | 0 / 0 | 20.1 | 1/1 |
| `dense_40ft_30` | 30 | Hybrid QUBO + repair | 30.0 | 14.914 ± 0.000 | 1.5980 | 265 / 34,980 | 740.1 | 5/5 |
| `stress_40ft_50` | 50 | Classical FFD | 50.0 | 27.109 | 0.0840 | 0 / 0 | 31.2 | 1/1 |
| `stress_40ft_50` | 50 | Hybrid QUBO + repair | 50.0 | 27.109 ± 0.000 | 4.2186 | 425 / 90,100 | 1,766.0 | 5/5 |

**Key Observations:**
- **100% Feasibility & Reproducibility:** All 30 benchmark runs passed all boundary, overlap, rotation, and payload checks. All 5 scenarios passed `ffd_deterministic: true` and `hybrid_deterministic: true` across 3 repeats and randomly shuffled package lists.
- **Tight-Weight Tradeoff:** On `tight_payload_20` (1,800 kg cap), Hybrid QUBO + repair outperformed greedy FFD on average (**12.805%** vs **12.637%** utilisation, packing up to 11 packages / 13.91% on seed 55 vs FFD's 8 packages), because global knapsack selection can trade one heavy item for multiple lighter higher-volume items. On unconstrained-weight scenarios, FFD already packs 100% of packages in 0.9–84 ms whereas QUBO+SA scales quadratically in interactions (90,100 edges at 50 packages, 4.22 s).

### 5.2 Cryptographic Primitive Latency, Memory, and Artifact Sizes
Measured from `results/pqc_benchmark.csv` (30 trials, 3 warmup):

| Operation | Family | PK (B) | SK (B) | Artifact (B) | Mean (ms) | Stdev (ms) | P95 (ms) | Peak Py Alloc (KB) |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| ML-KEM-768 keygen | PQC-KEM | 1,184 | 2,400 | — | 0.0319 | 0.0011 | 0.0338 | 5.83 |
| ML-KEM-768 encapsulation | PQC-KEM | 1,184 | — | 1,088 | 0.0328 | 0.0005 | 0.0335 | 4.70 |
| ML-KEM-768 decapsulation | PQC-KEM | — | 2,400 | 1,088 | 0.0373 | 0.0002 | 0.0377 | 5.04 |
| ML-DSA-65 keygen | PQC-SIG | 1,952 | 4,032 | — | 0.0936 | 0.0007 | 0.0953 | 9.10 |
| ML-DSA-65 signing | PQC-SIG | — | 4,032 | 3,309 | 0.2366 | 0.1103 | 0.4066 | 13.26 |
| ML-DSA-65 verification | PQC-SIG | 1,952 | — | 3,309 | 0.0896 | 0.0005 | 0.0908 | 8.44 |
| X25519 keygen | Classical-KEX | 32 | 32 | — | 0.0449 | 0.0001 | 0.0452 | 0.04 |
| X25519 ECDH exchange | Classical-KEX | 32 | 32 | 32 | 0.0466 | 0.0022 | 0.0530 | 0.06 |
| Ed25519 keygen | Classical-SIG | 32 | 32 | — | 0.0452 | 0.0012 | 0.0453 | 0.04 |
| Ed25519 signing | Classical-SIG | — | 32 | 64 | 0.0482 | 0.0023 | 0.0525 | 0.09 |
| Ed25519 verification | Classical-SIG | 32 | — | 64 | 0.1556 | 0.0019 | 0.1607 | 0.00 |
| AES-256-GCM + HKDF encrypt (1.1 KB) | Symmetric | — | 32 | 1,136 | 0.0102 | 0.0005 | 0.0111 | 1.39 |
| AES-256-GCM + HKDF decrypt (1.1 KB) | Symmetric | — | 32 | 1,136 | 0.0068 | 0.0003 | 0.0073 | 1.28 |

**Key Observations:**
- **Sub-Millisecond Latency:** ML-KEM-768 encapsulation (0.0328 ms) and decapsulation (0.0373 ms) are slightly *faster* than OpenSSL-backed X25519 key exchange (0.0466 ms) on Apple M1, and ML-DSA-65 verification (0.0896 ms) is 1.74× faster than Ed25519 verification (0.1556 ms). Only ML-DSA-65 signing (0.2366 ms mean, 0.1103 ms stdev due to rejection-sampling loops) is slower than Ed25519 signing (0.0482 ms).
- **Artifact Size Expansion:** The primary PQC cost is bandwidth/storage rather than CPU: ML-KEM-768 public keys (1,184 B) and ciphertexts (1,088 B) are **37×** and **34×** larger than X25519 (32 B); ML-DSA-65 public keys (1,952 B) and signatures (3,309 B) are **61×** and **51.7×** larger than Ed25519 (32 B / 64 B).
- **Memory:** Process RSS remained tightly bounded at **43.36–43.42 MB** throughout all tests, with Python-wrapper peak allocations of **4.7–13.3 KB** per PQC call.

### 5.3 Manifest Scaling and Communication Overhead
Measured from `results/pqc_manifest_scaling.csv`:

| Packages | Plaintext (B) | PQC Raw Wire (B) | PQC JSON Envelope (B) | Classical JSON Envelope (B) | PQC Extra vs Classical (B) | PQC Expansion Ratio | PQC Seal (ms) | PQC Open (ms) |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 5 | 674 | 5,146 | 7,081 | 1,343 | +5,738 | 10.51× | 0.4227 | 0.2942 |
| 12 | 1,250 | 5,722 | 7,849 | 2,111 | +5,738 | 6.28× | 0.4342 | 0.3048 |
| 25 | 2,323 | 6,795 | 9,281 | 3,543 | +5,738 | 4.00× | 0.4983 | 0.3456 |
| 50 | 4,442 | 8,914 | 12,105 | 6,367 | +5,738 | 2.73× | 0.5626 | 0.3923 |
| 100 | 8,728 | 13,200 | 17,821 | 12,083 | +5,738 | 2.04× | 0.7360 | 0.5390 |
| 250 | 21,688 | 26,160 | 35,101 | 29,363 | +5,738 | 1.62× | 1.3998 | 0.8929 |

**Analysis:**
- Switching from classical X25519+Ed25519 to ML-KEM-768+ML-DSA-65 adds an invariant **5,738 bytes** of base64-encoded JSON overhead (comprising 1,056 additional raw KEM bytes + 3,245 additional raw signature bytes expanded ~1.33× by base64, plus small algorithm-name strings).
- On tiny 5-package manifests (674 B), PQC JSON framing produces a 10.51× expansion; however, this amortises rapidly as manifest size grows, falling to **1.62×** at 250 packages (35.1 KB vs 29.4 KB classical).
- Total cryptographic seal+open latency stays under **2.3 ms** even at 250 packages (1.40 ms seal + 0.89 ms open; peak Python allocations ~150–157 KB).

### 5.4 Live Client-Server Round-Trip & Tamper Verification
Measured over HTTP (`127.0.0.1`) in `results/pqc_client_server_benchmark.csv` (20 trials) and `results/pqc_demo_transcript.json`:

| Packages | Wire Request (B) | Fetch PK (ms) | Client Seal (ms) | HTTP Submit RTT (ms) | Server Open (ms) | End-to-End Mean (ms) | End-to-End P95 (ms) |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 12 | 7,922 | 0.4840 | 0.3979 | 0.9154 | 0.3977 | 1.9585 | 2.0562 |
| 50 | 12,178 | 0.5170 | 0.5015 | 1.2676 | 0.6283 | 2.5658 | 2.6437 |
| 250 | 35,174 | 0.5383 | 0.6256 | 2.1637 | 1.0246 | 4.1249 | 4.6493 |

In `pqc/demo.py` and `tests/test_pqc_client_server.py`:
- **Authentic Session:** Client and server matched SHA-256 digests of the 32-byte ML-KEM-768 shared secret (`shared_secret_match = True`), verified the ML-DSA-65 signature, and decrypted all 12 placements (`HTTP 200`).
- **Tamper Rejection:** Modifying any of `ciphertext`, `signature`, `kem_ciphertext`, `aad`, `nonce`, or signing with an untrusted ML-DSA key resulted in deterministic rejection (`HTTP 403`, `stage=mldsa_verify`, `Manifest signature verification failed`). Isolated AES-256-GCM ciphertext tampering independently raised `InvalidTag`.

---

## 6. Limitations
1. **CargoOpt3D Physical Scope:** Models axis-aligned cuboids with 90° rotations, boundary containment, pairwise non-overlap, and total scalar payload weight. It omits gravity/base-support constraints (tracked only via `unsupported_placements` diagnostic), stacking crush limits, centre-of-gravity/axle-load balance, hazardous segregation, and door-access sequencing.
2. **QUBO & Annealing Scope:** The QUBO selects from a bounded FFD-anchored candidate pool (`max_per_package=8`) rather than a full continuous/discrete 3D space, uses integer-gram binary slack bits that create $O((N + b)^2)$ quadratic interactions, relies on heuristic penalties repaired greedily post-hoc, and runs on classical CPU (`dwave-neal`) with no quantum hardware or optimality guarantee.
3. **Cryptographic & Protocol Scope:** Uses `liboqs` 0.16.0 via `liboqs-python` without formal security verification, side-channel/constant-time auditing, or FIPS validation. Private keys in `pqc_keys/` are unencrypted base64 files (`0600`), not HSM-backed. No certificate validation, replay-protection sequence numbers/cache, key rotation, or revocation is implemented.
4. **Benchmark Scope:** Timing and memory figures reflect a single Apple M1 workstation over localhost HTTP; real WAN latency, packet fragmentation (especially 7.9–35 KB envelopes across MTU boundaries), and multi-tenant concurrency are not modeled.

---

## 7. Potential Applications and Future Work
- **Applications:** Cross-border maritime/air cargo manifest exchange requiring long-lived confidentiality against HNDL threats; tamper-evident customs pre-arrival declarations and dangerous-goods manifests; integrity-protected autonomous warehouse/port crane loading schedules.
- **Future Work:**
  1. Integrate X.509 / PQC certificate chains (or DANE/pinned-key rotation) and replay-prevention nonces/timestamps with server-side sliding-window tracking.
  2. Replace JSON base64 envelope transport with binary CBOR/COSE framing to eliminate the ~33% base64 expansion (~1.4 KB saved per envelope).
  3. Add physical support-area ($\ge 70\%$ base contact), centre-of-gravity envelope, and stacking weight constraints to CargoOpt3D's feasibility model and MILP/branch-and-bound comparison baselines.
