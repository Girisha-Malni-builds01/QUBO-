"""Core data models for 3D container loading optimisation."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional


@dataclass
class ContainerSpec:
    """Configurable rectangular container specification (dimensions in metres, weight in kg)."""

    length: float = 5.90
    width: float = 2.35
    height: float = 2.39
    max_weight: float = 28000.0

    def __post_init__(self) -> None:
        if self.length <= 0 or self.width <= 0 or self.height <= 0:
            raise ValueError("Container dimensions must be strictly positive.")
        if self.max_weight <= 0:
            raise ValueError("Container max_weight must be strictly positive.")

    @property
    def volume(self) -> float:
        return self.length * self.width * self.height


@dataclass
class PackageSpec:
    """Package type specification with quantity, rotation permission, and display colour."""

    package_id: str
    length: float
    width: float
    height: float
    weight: float
    quantity: int = 1
    allow_rotation: bool = True
    color: str = "#2563EB"

    def __post_init__(self) -> None:
        if not self.package_id or not str(self.package_id).strip():
            raise ValueError("package_id must be non-empty.")
        if self.length <= 0 or self.width <= 0 or self.height <= 0:
            raise ValueError(f"Package {self.package_id} dimensions must be strictly positive.")
        if self.weight <= 0:
            raise ValueError(f"Package {self.package_id} weight must be strictly positive.")
        if self.quantity < 1:
            raise ValueError(f"Package {self.package_id} quantity must be >= 1.")

    @property
    def volume(self) -> float:
        return self.length * self.width * self.height


@dataclass(frozen=True)
class PackageItem:
    """Individual packable unit expanded from a PackageSpec."""

    item_id: str
    package_id: str
    length: float
    width: float
    height: float
    weight: float
    allow_rotation: bool
    color: str

    @property
    def volume(self) -> float:
        return self.length * self.width * self.height


@dataclass(frozen=True)
class Placement:
    """A single placed package unit inside the container."""

    item_id: str
    package_id: str
    x: float
    y: float
    z: float
    dx: float
    dy: float
    dz: float
    orientation_index: int
    weight: float
    color: str

    @property
    def volume(self) -> float:
        return self.dx * self.dy * self.dz

    @property
    def x_max(self) -> float:
        return self.x + self.dx

    @property
    def y_max(self) -> float:
        return self.y + self.dy

    @property
    def z_max(self) -> float:
        return self.z + self.dz


@dataclass
class OptimizationMetrics:
    """Quantitative metrics recorded for an optimisation run."""

    algorithm_name: str
    solver_info: str
    total_items: int
    loaded_count: int
    unloaded_count: int
    loaded_volume: float
    volume_utilization_pct: float
    loaded_weight: float
    weight_utilization_pct: float
    runtime_seconds: float
    boundary_violations: int
    overlap_violations: int
    weight_violation: bool
    is_feasible: bool
    qubo_energy: Optional[float] = None
    seed: Optional[int] = None
    num_variables: Optional[int] = None
    repaired_count: int = 0


@dataclass
class OptimizationResult:
    """Complete output of a container loading optimisation run."""

    container: ContainerSpec
    packages: List[PackageSpec]
    placements: List[Placement]
    unloaded_items: List[PackageItem]
    metrics: OptimizationMetrics
    validation_errors: List[str] = field(default_factory=list)
