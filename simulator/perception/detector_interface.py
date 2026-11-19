from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class DetectedObject:
    id: str
    color: str
    shape: str
    estimated_position: tuple[float, float]
    confidence: float
    dimensions: tuple[float, float]
    timestamp: float = 0.0
    bearing: float = 0.0
    distance: float = 0.0
    observed_path: tuple[tuple[float,float,float],...] = ()

    @property
    def radius(self):
        import math
        return max(self.dimensions)/2 if self.shape == "circle" else math.hypot(*self.dimensions)/2


class ObjectDetector(ABC):
    @abstractmethod
    def detect(self, frame: object) -> list[DetectedObject]:
        """Return estimates in the documented arena frame, never simulator truth."""


class NullDetector(ObjectDetector):
    def detect(self, frame: object) -> list[DetectedObject]:
        return []
