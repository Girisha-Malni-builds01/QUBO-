# Hybrid QUBO-Based 3D Container Loading Optimisation with Post-Quantum Cryptographic Integration

A reproducible research prototype comparing **Classical First-Fit Decreasing (FFD)** against a **Hybrid QUBO Optimisation** workflow (D-Wave Ocean SDK `dimod` + `SimulatedAnnealingSampler` + classical geometric repair), alongside a separate experimental **Post-Quantum Cryptography (PQC)** demonstration using `liboqs-python` (`ML-KEM-768`, `AES-256-GCM`, and `ML-DSA-65`).

> **Scope & Claims:** This prototype does **not** claim quantum advantage, and simulated annealing is **not** execution on a quantum computer. QUBO optimisation is strictly separate from post-quantum cryptography.

## Project Structure

```text
container-optimizer/
├── app.py                        # Streamlit interactive dashboard
├── config.py                     # Default container, QUBO, and PQC constants
├── requirements.txt              # Python dependencies
├── data/
│   └── sample_packages.csv       # Reproducible 12-SKU (22-item) cargo dataset
├── models/
│   └── container.py              # ContainerSpec, PackageSpec, Placement, Metrics
├── engine/
│   ├── geometry.py               # 3D coordinates, 6 orientations, CSV loader
│   ├── feasibility.py            # Independent boundary, overlap & weight validator
│   ├── candidate_generator.py    # Stage A: Reduced feasible candidate generation
│   ├── classical_optimizer.py    # Deterministic First-Fit Decreasing (FFD)
│   ├── qubo_optimizer.py         # Stages B & C: dimod QUBO + Ocean SDK sampler
│   └── repair.py                 # Stage D: Decoding & classical repair
├── security/
│   └── pqc.py                    # Experimental ML-KEM-768 + AES-256-GCM + ML-DSA-65
├── visualisation/
│   └── container_3d.py           # Interactive 3D Plotly container & cuboid view
└── tests/
    ├── test_geometry.py
    ├── test_feasibility.py
    ├── test_classical.py
    ├── test_qubo.py
    └── test_pqc.py
```

## QUBO Mathematical Formulation

Let $x_i \in \{0, 1\}$ denote whether candidate placement $i$ (representing an item, 3D anchor $(x, y, z)$, and orientation) is selected. The energy minimisation objective is:

$$E(x) = -\sum_{i} v_i x_i + P_{\text{assign}} \sum_{p} \sum_{\substack{i < j \\ i,j \in C(p)}} x_i x_j + P_{\text{conflict}} \sum_{\substack{i < j \\ \text{overlap}(i, j)}} x_i x_j$$

- **Volume Reward ($-v_i x_i$):** Favours selecting candidates with larger occupied volume $v_i$.
- **Assignment Penalty ($P_{\text{assign}} = 2 v_{\max} + 1$):** Penalises selecting more than one candidate placement for the same package item $p$.
- **Overlap Conflict Penalty ($P_{\text{conflict}} = 2 v_{\max} + 1$):** Penalises selecting any pair of geometrically overlapping candidates.
- **Final Authority:** All decoded QUBO solutions pass through `engine/repair.py` and `engine/feasibility.py` so no invalid placement can bypass geometric or payload-weight validation.

## Setup & Execution

```bash
cd container-optimizer
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### Run Automated Tests

```bash
pytest -v
```

### Launch Streamlit Application

```bash
streamlit run app.py
```
