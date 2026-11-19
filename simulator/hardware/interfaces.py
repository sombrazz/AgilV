"""SI-only contracts: autonomy does not depend on a simulator or GUI."""
from typing import Protocol
from robotics.models import Pose, RangeReading, Velocity


class MotorDriver(Protocol):
    def set_speed(self, radians_per_second: float) -> None: ...
    def stop(self) -> None: ...


class EncoderReader(Protocol):
    def read(self) -> int: ...


class DistanceSensor(Protocol):
    def read(self) -> RangeReading | None: ...


class PoseEstimator(Protocol):
    pose: Pose
    def update(self, left_count: int, right_count: int, dt: float) -> Pose: ...


class RobotController(Protocol):
    def update(self, pose: Pose, readings: list[RangeReading], dt: float) -> Velocity: ...
