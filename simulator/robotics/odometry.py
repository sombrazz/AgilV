import math
from robotics.models import Pose, Velocity
from robotics.kinematics import integrate


class Odometry:
    """Only encoder counts and calibrated geometry enter this estimator."""
    def __init__(self, initial: Pose, radius: float, track: float, ticks: int):
        self.pose, self.radius, self.track, self.ticks = initial, radius, track, ticks
        self.previous = (0, 0)
        self.distance = 0.0
        self.velocity = Velocity()
        self.wheel_speeds = (0.0, 0.0)

    def update(self, left_count: int, right_count: int, dt: float) -> Pose:
        if dt <= 0:
            raise ValueError("Odometry timestep must be positive")
        dl = (left_count - self.previous[0]) * 2 * math.pi / self.ticks
        dr = (right_count - self.previous[1]) * 2 * math.pi / self.ticks
        self.previous = (left_count, right_count)
        distance = self.radius * (dl + dr) / 2
        rotation = self.radius * (dr - dl) / self.track
        self.pose = integrate(self.pose, distance, rotation)
        self.distance += abs(distance)
        self.velocity = Velocity(distance / dt, rotation / dt)
        self.wheel_speeds = (dl / dt, dr / dt)
        return self.pose
