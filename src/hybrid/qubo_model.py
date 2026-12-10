"""QUBO construction using dimod.

Binary variable x_c selects candidate placement c.
The model rewards packed volume, penalises multiple placements for one
package and overlapping candidate pairs, and encodes payload capacity
with binary slack variables in an integer-weight equality.
"""
from itertools import combinations
from ..geometry import overlaps
from ..models import Container, Package, Placement

def build_qubo(container: Container, packages: list[Package],
               candidates: list[Placement], assignment_penalty=25.0,
               conflict_penalty=25.0, weight_penalty=40.0):
    try:
        import dimod
    except ImportError as exc:
        raise RuntimeError("Install dimod to build the QUBO model: pip install dimod") from exc
    bqm = dimod.BinaryQuadraticModel.empty(dimod.BINARY)
    if not candidates:
        return bqm
    package_map = {p.package_id: p for p in packages}
    for candidate in candidates:
        if candidate.package_id not in package_map:
            raise ValueError(f"Unknown package ID in candidates: {candidate.package_id}")
    vars_by_package = {}
    total_volume = max(1, sum(p.volume for p in packages))

    for idx, candidate in enumerate(candidates):
        var = f"x_{idx}"
        vars_by_package.setdefault(candidate.package_id, []).append(var)
        reward = candidate.volume / total_volume
        bqm.add_variable(var, -reward)

    # At most one candidate placement per package.
    for vars_ in vars_by_package.values():
        for a, b in combinations(vars_, 2):
            bqm.add_interaction(a, b, assignment_penalty)

    # Pairwise geometric conflicts between different packages.
    for i in range(len(candidates)):
        for j in range(i + 1, len(candidates)):
            a, b = candidates[i], candidates[j]
            if a.package_id != b.package_id and overlaps(a, b):
                bqm.add_interaction(f"x_{i}", f"x_{j}", conflict_penalty)

    # Encode sum(weight_i * selected_i) + slack = capacity.
    # Use integer grams to avoid floating-point equality ambiguity.
    cap_g = int(round(container.max_payload_weight * 1000))
    weight_coeffs = {}
    for i, c in enumerate(candidates):
        weight_coeffs[f"x_{i}"] = int(round(package_map[c.package_id].weight * 1000)) / cap_g
    nbits = max(1, cap_g.bit_length())
    for bit in range(nbits):
        name = f"slack_{bit}"
        weight_coeffs[name] = (2 ** bit) / cap_g

    # A*(sum(a_i*b_i)-1)^2, using b_i^2=b_i for binary variables.
    items = list(weight_coeffs.items())
    for name, coeff in items:
        bqm.add_variable(name, weight_penalty * (coeff * coeff - 2.0 * coeff))
    for i in range(len(items)):
        ni, ai = items[i]
        for j in range(i + 1, len(items)):
            nj, aj = items[j]
            bqm.add_interaction(ni, nj, 2.0 * weight_penalty * ai * aj)

    return bqm
