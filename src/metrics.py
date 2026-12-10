"""Common metrics for algorithm comparison."""
from .models import Container, Package, Placement
from .feasibility import validate_packing

def packing_metrics(container: Container, packages: list[Package],
                    placements: list[Placement]) -> dict:
    return validate_packing(container, packages, placements)
