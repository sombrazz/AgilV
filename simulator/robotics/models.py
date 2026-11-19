from dataclasses import dataclass
from enum import Enum
import math


@dataclass(frozen=True)
class Pose:
    x: float
    y: float
    theta: float = 0.0


@dataclass(frozen=True)
class Velocity:
    linear: float = 0.0
    angular: float = 0.0


class Echo(str, Enum):
    HIT = "hit"
    MOVABLE = "movable"
    NO_ECHO = "no_echo"
    INVALID = "invalid"


@dataclass(frozen=True)
class SensorSpec:
    name: str
    x: float = 0.045
    y: float = 0.0
    angle: float = 0.0
    minimum: float = 0.015
    maximum: float = 0.65
    aperture: float = math.radians(16)
    frequency: float = 10.0
    rays: int = 9
    noise: float = 0.002
    invalid_probability: float = 0.0

    def __post_init__(self):
        values = (self.x, self.y, self.angle, self.minimum, self.maximum,
                  self.aperture, self.frequency, self.noise, self.invalid_probability)
        if not all(math.isfinite(v) for v in values):
            raise ValueError("Sensor values must be finite")
        if not (0 < self.minimum < self.maximum and 0 < self.aperture < math.pi
                and self.frequency > 0 and self.rays >= 3 and self.noise >= 0
                and 0 <= self.invalid_probability <= 1):
            raise ValueError("Invalid ultrasonic configuration")


@dataclass(frozen=True)
class RangeReading:
    sensor: SensorSpec
    timestamp: float
    status: Echo
    distance: float | None


def sensor_pose(pose: Pose, spec: SensorSpec) -> Pose:
    c, s = math.cos(pose.theta), math.sin(pose.theta)
    return Pose(pose.x + c * spec.x - s * spec.y,
                pose.y + s * spec.x + c * spec.y, pose.theta + spec.angle)


def wrap(angle: float) -> float:
    return (angle + math.pi) % (2 * math.pi) - math.pi
