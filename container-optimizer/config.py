"""Central configuration defaults for the 3D Container Loading Optimizer."""

DEFAULT_CONTAINER_LENGTH = 5.90  # meters (standard 20ft internal length)
DEFAULT_CONTAINER_WIDTH = 2.35   # meters
DEFAULT_CONTAINER_HEIGHT = 2.39  # meters
DEFAULT_MAX_PAYLOAD_KG = 28000.0 # kg

GEOMETRY_EPS = 1e-6

# QUBO / Hybrid optimization defaults
DEFAULT_SEED = 42
DEFAULT_NUM_READS = 250
DEFAULT_MAX_CANDIDATES_PER_ITEM = 15
DEFAULT_MAX_TOTAL_CANDIDATES = 180

# Post-Quantum Cryptography algorithm identifiers (NIST FIPS 203 / 204)
PQC_KEM_ALGORITHM = "ML-KEM-768"
PQC_SIG_ALGORITHM = "ML-DSA-65"
