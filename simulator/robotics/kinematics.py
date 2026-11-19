import math
from robotics.models import Pose, Velocity, wrap


def wheels_to_velocity(left: float, right: float, radius: float, track: float) -> Velocity:
    return Velocity(radius * (right + left) / 2, radius * (right - left) / track)


def velocity_to_wheels(command: Velocity, radius: float, track: float) -> tuple[float, float]:
    return ((command.linear - command.angular * track / 2) / radius,
            (command.linear + command.angular * track / 2) / radius)


def integrate(pose: Pose, distance: float, rotation: float) -> Pose:
    # Exact constant-curvature integration, stable as rotation tends to zero.
    half = rotation / 2
    scale = math.sin(half) / half if abs(half) > 1e-9 else 1.0
    return Pose(pose.x + distance * scale * math.cos(pose.theta + half),
                pose.y + distance * scale * math.sin(pose.theta + half),
                wrap(pose.theta + rotation))
