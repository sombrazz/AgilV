from dataclasses import dataclass, field
import json
import math
from pathlib import Path
from robotics.models import SensorSpec
from perception.observations import CameraSpec


@dataclass
class RobotConfig:
    wheel_radius: float = 0.025
    track_width: float = 0.10
    chassis_length: float = 0.10
    chassis_width: float = 0.09
    mass: float = 1.2
    max_speed: float = 0.18
    max_acceleration: float = 0.6
    max_angular: float = 2.0
    motor_tau: float = 0.10
    left_gain: float = 1.0
    right_gain: float = 0.97
    motor_noise: float = 0.0
    encoder_ppr: int = 360
    encoder_quadrature: int = 4
    encoder_noise: float = 0.0
    lost_pulse_probability: float = 0.0
    slip_left: float = 1.0
    slip_right: float = 1.0
    odometry_radius_scale: float = 1.0
    odometry_track_scale: float = 1.0
    safety_margin: float = 0.012
    resolution: float = 0.05
    timestep: float = 0.02
    seed: int = 42
    map_initial_cells: int = 11
    map_max_cells: int = 241
    exploration_time_limit: float = 600.0
    no_progress_limit: float = 120.0
    mission_time_limit: float = 240.0
    mission_rear_sensor: bool = True
    camera: CameraSpec = field(default_factory=CameraSpec)
    sensors: list[SensorSpec] = field(default_factory=lambda: [
        SensorSpec("front"),
        SensorSpec("left", x=0.032, y=0.032, angle=math.pi / 4),
        SensorSpec("right", x=0.032, y=-0.032, angle=-math.pi / 4)])

    @property
    def radius(self) -> float:
        # Circumscribed circle: safe for every chassis orientation.
        return math.hypot(self.chassis_length, self.chassis_width) / 2

    @property
    def ticks_per_revolution(self) -> int:
        return self.encoder_ppr * self.encoder_quadrature

    def validate(self):
        if not (3 <= self.map_initial_cells <= self.map_max_cells <= 501):
            raise ValueError("Map side must be between 3 and 501 cells")
        if not all(math.isfinite(v) and v > 0 for v in (self.exploration_time_limit,self.no_progress_limit,self.mission_time_limit)):
            raise ValueError("Exploration limits must be positive")
        positive = (self.wheel_radius, self.track_width, self.chassis_length,
                    self.chassis_width, self.mass, self.max_speed,
                    self.max_acceleration, self.max_angular, self.motor_tau,
                    self.left_gain, self.right_gain, self.odometry_radius_scale,
                    self.odometry_track_scale, self.resolution, self.timestep)
        if not all(math.isfinite(v) and v > 0 for v in positive):
            raise ValueError("Geometry, timing and limits must be finite and positive")
        if self.timestep > 0.05 or self.radius >= 0.2:
            raise ValueError("Timestep must be <= 0.05 s; chassis radius < 0.2 m")
        if not all(math.isfinite(v) and v >= 0 for v in
                   (self.safety_margin, self.motor_noise, self.encoder_noise)):
            raise ValueError("Noise and safety margin must be nonnegative")
        if not (0 <= self.lost_pulse_probability <= 1 and
                0 <= self.slip_left <= 1 and 0 <= self.slip_right <= 1):
            raise ValueError("Invalid loss/slip probabilities")
        if self.encoder_ppr <= 0 or self.encoder_quadrature <= 0:
            raise ValueError("Encoder resolution must be positive")
        if not self.sensors or len({s.name for s in self.sensors}) != len(self.sensors):
            raise ValueError("Provide sensors with unique names")
        if not any(abs(s.angle) < 0.2 for s in self.sensors):
            raise ValueError("A forward sensor is required for emergency stopping")

    @classmethod
    def load(cls, path: str | Path):
        values = json.loads(Path(path).read_text(encoding="utf-8"))
        if "sensors" in values:
            values["sensors"] = [SensorSpec(**v) for v in values["sensors"]]
        if "camera" in values:
            values["camera"] = CameraSpec(**values["camera"])
        result = cls(**values)
        result.validate()
        return result
