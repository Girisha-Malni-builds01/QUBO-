"""Core data models for CargoOpt3D."""
from dataclasses import dataclass
from typing import Tuple

@dataclass(frozen=True)
class Container:
    container_id: str
    length: int
    width: int
    height: int
    max_payload_weight: float

    def __post_init__(self):
        if min(self.length, self.width, self.height) <= 0:
            raise ValueError("Container dimensions must be positive.")
        if self.max_payload_weight <= 0:
            raise ValueError("Maximum payload weight must be positive.")

    @property
    def volume(self) -> int:
        return self.length * self.width * self.height


@dataclass(frozen=True)
class Package:
    package_id: str
    length: int
    width: int
    height: int
    weight: float
    can_rotate: bool = True

    def __post_init__(self):
        if not self.package_id.strip():
            raise ValueError("Package ID cannot be empty.")
        if min(self.length, self.width, self.height) <= 0:
            raise ValueError(f"Package {self.package_id}: dimensions must be positive.")
        if self.weight <= 0:
            raise ValueError(f"Package {self.package_id}: weight must be positive.")

    @property
    def volume(self) -> int:
        return self.length * self.width * self.height


@dataclass(frozen=True)
class Placement:
    package_id: str
    x: int
    y: int
    z: int
    length: int
    width: int
    height: int

    @property
    def volume(self) -> int:
        return self.length * self.width * self.height

    def bounds(self) -> Tuple[int, int, int, int, int, int]:
        return (self.x, self.x + self.length,
                self.y, self.y + self.width,
                self.z, self.z + self.height)
