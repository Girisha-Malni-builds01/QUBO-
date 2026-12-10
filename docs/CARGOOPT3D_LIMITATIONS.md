# CargoOpt3D Limitations and Modeling Assumptions

CargoOpt3D is a research-engineering prototype for 3D container-loading optimisation. It is **not** certified for operational freight, maritime, or aviation load planning.

## 1. Geometric & Physical Simplifications
- **Axis-aligned cuboids only:** All packages and containers are modeled as strict rectangular prisms aligned with the $(x, y, z)$ axes. Irregular shapes, cylinders, pallets with overhang, and non-orthogonal angles are unsupported.
- **Orthogonal 90-degree rotations:** When `can_rotate=True`, all 6 axis-aligned permutations of `(length, width, height)` are permitted. No upright-only (`keep_up`) or single-axis tilt restriction is modeled separately.
- **No gravity / vertical support enforcement:** Both First-Fit Decreasing (FFD) and the QUBO candidate pool place packages at extreme points $(x+L, y, z)$, $(x, y+W, z)$, $(x, y, z+H)$ checking only container bounds and non-overlap. An elevated package ($z > 0$) may lack full or partial vertical support beneath its base; `validate_packing` reports `unsupported_placements` as an informational diagnostic.
- **No load-bearing, stacking strength, or fragility:** Heavy packages can be placed above lighter or fragile packages without crush/pressure checks.
- **No centre-of-gravity or axle-weight balance:** Payload capacity is checked solely as a total scalar sum $\sum w_i \le W_{\max}$, without longitudinal/lateral balance or axle limits.
- **No operational logistics constraints:** Lashing/dunnage clearances, door-access LIFO/FIFO unloading sequence, hazardous-material segregation, and thermal zoning are omitted.

## 2. Algorithmic & QUBO Formulation Limitations
- **Bounded candidate pool:** The QUBO model (`src/hybrid/qubo_model.py`) does not discretise the full 3D container grid. Instead, it selects at most one placement per package from a bounded set of `max_per_package` extreme-point candidates seeded from the FFD baseline (`src/hybrid/candidate_generator.py`). Solution quality is therefore constrained by candidate coverage.
- **Binary slack scaling for payload weight:** Capacity $\sum w_i x_i + \text{slack} = W_{\max}$ is encoded in integer grams with $\lceil \log_2(W_{\max,\text{g}}) \rceil$ slack bits, introducing dense quadratic all-pairs interactions $(N + b_{\text{slack}})^2 / 2$. Large package counts or high-precision weights inflate QUBO density.
- **Penalty tuning sensitivity:** Fixed penalty weights (`assignment_penalty=25.0`, `conflict_penalty=25.0`, `weight_penalty=40.0`) do not guarantee constraint satisfaction in raw annealer samples; feasibility of the final output is enforced post-hoc by deterministic greedy repair (`src/hybrid/repair.py`).
- **Classical simulated annealing:** `dwave-neal` runs classical simulated annealing on CPU, not quantum hardware, and offers no formal optimality guarantee or evidence of quantum advantage.
