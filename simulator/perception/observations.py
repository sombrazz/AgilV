"""Camera contracts shared by geometric simulation and future OpenCV adapters."""
from dataclasses import dataclass
from typing import Protocol
import math

COLORS = ("blue","red","green","yellow")
SHAPES = ("square","rectangle","circle")


@dataclass(frozen=True)
class CameraSpec:
    x: float = 0.025
    y: float = 0.0
    angle: float = 0.0
    fov: float = math.radians(105)
    maximum: float = 1.2
    frequency: float = 12.0
    range_noise: float = 0.001
    bearing_noise: float = 0.002
    incorrect_probability: float = 0.0

    def __post_init__(self):
        if not all(math.isfinite(v) for v in self.__dict__.values()):
            raise ValueError("Camera configuration must be finite")
        if not (0 < self.fov < 2*math.pi and self.maximum > 0 and self.frequency > 0
                and self.range_noise >= 0 and self.bearing_noise >= 0
                and 0 <= self.incorrect_probability <= 1):
            raise ValueError("Invalid camera parameters")


@dataclass(frozen=True)
class VisualObservation:
    id: str
    color: str
    shape: str
    bearing: float
    distance: float
    confidence: float
    dimensions: tuple[float,float]
    timestamp: float


class CameraReader(Protocol):
    def read(self) -> list[VisualObservation]: ...
