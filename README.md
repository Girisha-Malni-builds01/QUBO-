# CargoOpt3D: Hybrid QUBO 3D Container Loading & Post-Quantum Manifest System

A reproducible research-engineering prototype combining (1) **Classical First-Fit Decreasing (FFD)** vs **Hybrid QUBO + Simulated Annealing** 3D container-loading optimisation, (2) an independent geometric & payload feasibility validator, (3) a multi-scenario experimental benchmarking suite, and (4) a separate **Post-Quantum Cryptography (PQC)** manifest security demonstration using **ML-KEM-768**, **AES-256-GCM**, and **ML-DSA-65** via `liboqs`.

> **Important:** The QUBO solver executes classical simulated annealing (`dwave-neal`) on CPU. It is not quantum hardware and does not claim quantum advantage.

---

## Architecture

```text
CargoOpt3D/
├── app.py                          # Interactive Streamlit dashboard (Overview, 3D View, Benchmarking, PQC)
├── data/                           # Sample & fixed benchmark datasets (final_demo_15, small_10, medium_15, large_20)
├── docs/CARGOOPT3D_LIMITATIONS.md  # Modeling & algorithmic limitations
├── experiments/benchmark_pqc.py    # PQC primitive, memory, scaling & client-server benchmarks
├── pqc/                            # ML-KEM-768, HKDF-SHA256 + AES-256-GCM, ML-DSA-65, HTTP client/server demo
├── reports/RESEARCH_REPORT.md      # 18-section technical report grounded in measured results
├── results/                        # Persisted CSV/JSON benchmark outputs & per-run experiment JSONs
├── src/
│   ├── models.py                   # Container, Package, Placement dataclasses
│   ├── geometry.py                 # Axis-aligned orientation, bounds, and overlap checks
│   ├── feasibility.py              # Single-authority packing validator
│   ├── classical/ffd.py            # Deterministic First-Fit Decreasing extreme-point heuristic
│   ├── hybrid/                     # Candidate generator, dimod QUBO model, neal SA runner, greedy repair
│   ├── evaluation/                 # Reproducible experiment runner (experiments.py) & benchmark suite
│   └── visualisation/container_3d.py # Interactive Plotly 3D cuboid renderer
└── tests/                          # Automated pytest suite (37 tests)
```

---

## Technology Stack

- **Python:** 3.11+ (tested on CPython 3.14.3)
- **Optimisation & Numerics:** `dimod`, `dwave-neal`, `numpy`, `pandas`
- **Visualisation & UI:** `streamlit`, `plotly`
- **Post-Quantum Cryptography:** `liboqs-python` (`liboqs` 0.16.0), `cryptography` (AES-256-GCM, HKDF-SHA256)
- **Testing:** `pytest`

---

## Installation & Setup

### 1. System Prerequisites (macOS / Linux)
Building `liboqs` requires a C compiler, CMake, Ninja, OpenSSL, and Git. On macOS with Homebrew:
```bash
brew install cmake ninja openssl@3 git
```

### 2. Python Virtual Environment & Dependencies
From the repository root:
```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip setuptools wheel
pip install -r requirements.txt
pip install -r requirements-pqc.txt
```

### 3. Verify `liboqs` Support
```bash
python -c "import pqc, oqs; print('liboqs:', oqs.oqs_version(), 'ML-KEM-768:', 'ML-KEM-768' in oqs.get_enabled_kem_mechanisms(), 'ML-DSA-65:', 'ML-DSA-65' in oqs.get_enabled_sig_mechanisms())"
```
*(If `liboqs` shared libraries are not yet installed, `liboqs-python` builds them into `$HOME/_oqs` on first import, or you can point `OQS_INSTALL_PATH` to your local build.)*

### 4. Optional D-Wave Leap Configuration
Copy `.env.example` to `.env` if you have D-Wave Leap credentials:
```bash
cp .env.example .env
```
If `DWAVE_API_TOKEN` is unset, CargoOpt3D automatically runs on the local `dwave-neal` simulated annealing backend.

---

## Dataset Format

Package CSV/JSON datasets require the following fields:
- `package_id` (unique string)
- `length`, `width`, `height` (positive integers in mm)
- `weight` (positive float in kg)
- `can_rotate` (optional boolean, default `true`)

Built-in datasets in `data/`:
- `data/final_demo_15.csv` (15 packages including `D15_OVERSIZE` to demonstrate realistic rejection)
- `data/sample_packages.json` / `data/sample_packages.csv` (12 packages)
- `data/scenario_small_10.csv` (10 packages)
- `data/scenario_medium_15.csv` (15 packages, tight payload)
- `data/scenario_large_20.csv` (20 packages, tight payload)

---

## Running the Application

Launch the interactive Streamlit dashboard:
```bash
streamlit run app.py
```
The dashboard opens at `http://localhost:8501` and provides:
1. **Container Load:** Dataset & container configuration, in-app package add/edit, Classical FFD & Hybrid QUBO execution, independent feasibility validation, and interactive Plotly 3D visualisation.
2. **Experimental Benchmarking:** Multi-scenario Classical vs Hybrid trials, statistical summaries, Plotly analytics, 3D arrangement switching (Classical / Best Hybrid / Mean Hybrid), automatic insights, and CSV/JSON/metadata exports.
3. **PQC Client-Server Demo:** Live localhost ML-KEM-768 shared-secret establishment, AES-256-GCM encryption, ML-DSA-65 signing, and 6-vector tamper rejection.
4. **Performance Study & Research Report:** Interactive benchmark charts and the full technical report.

---

## Testing, Benchmarks & PQC CLI

### Run All Automated Tests
```bash
python -m pytest -v
```

### Run Reproducible Packing Experiments (Small, Medium, Larger)
```bash
python -m src.evaluation.experiments --repeats 5 --reads 50 --out-dir results
```
Exports:
- `results/benchmark_summary.csv`
- `results/benchmark_summary.json`
- `results/experiment_metadata.json`
- `results/experiments/*.json`

### Run PQC Client-Server & Tamper Demonstration
```bash
python -m pqc.demo --json-out results/pqc_demo_transcript.json
```

### Run PQC Performance & Overhead Study
```bash
python -m experiments.benchmark_pqc --trials 30 --warmup 3 --out-dir results
```

---

## Known Limitations
- **Physical Packing:** Models axis-aligned cuboids, 90° orthogonal rotations, containment, pairwise non-overlap, and scalar payload weight. Does not enforce gravity/vertical support, stacking load-bearing, centre-of-gravity, or lashing clearances (see `docs/CARGOOPT3D_LIMITATIONS.md`).
- **QUBO Formulation:** Bounded FFD-anchored candidate pool and dense integer-gram slack variables; simulated annealing runs on CPU with no optimality or quantum-advantage claim.
- **PQC Prototype:** Demo private keys in `pqc_keys/` are unencrypted `0600` base64 files; no certificate PKI, key rotation, or replay-protection sequence numbers are implemented.
