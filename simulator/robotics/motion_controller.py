import math
from robotics.models import Velocity, Echo, wrap


class MotionController:
    def __init__(self, config):
        self.config = config
        self.path: list[tuple[float, float]] = []
        self.index = 0
        self.final_tolerance = 0.022
        self.waypoint_tolerance = 0.022

    def set_path(self, path):
        self.path, self.index = list(path), 0

    @property
    def arrived(self):
        return self.index >= len(self.path)

    def update(self, pose, readings, dt):
        while not self.arrived and math.dist((pose.x, pose.y), self.path[self.index]) < (
                self.final_tolerance if self.index == len(self.path)-1 else self.waypoint_tolerance):
            self.index += 1
        if self.arrived:
            return Velocity()
        target = self.path[self.index]
        error = wrap(math.atan2(target[1]-pose.y, target[0]-pose.x) - pose.theta)
        angular = max(-self.config.max_angular, min(self.config.max_angular, 3.5 * error))
        distance = math.dist((pose.x, pose.y), target)
        linear = min(self.config.max_speed, 2.0 * distance) * max(0.0, math.cos(error)) ** 3
        if abs(error) > 0.6:
            linear = 0.0
        return Velocity(linear, angular)


def safety_filter(command, readings, config, time, measured_linear=0.0, contact_object=None, pose=None):
    """Fail closed on stale/invalid forward measurements; include braking distance."""
    if abs(command.linear) < 1e-9:
        return command, False
    direction = 0.0 if command.linear > 0 else math.pi
    relevant = [r for r in readings if abs(wrap(r.sensor.angle-direction)) < 1.0]
    central = [r for r in relevant if abs(wrap(r.sensor.angle-direction)) < 0.25]
    if not central:
        return Velocity(0, command.angular), True
    speed = max(abs(command.linear), abs(measured_linear))
    for reading in relevant:
        if reading.status == Echo.INVALID or time-reading.timestamp > 2.5 / reading.sensor.frequency:
            return Velocity(0, command.angular), True
        if reading.status == Echo.HIT and reading.distance is not None:
            if contact_object is not None and pose is not None and command.linear > 0 and time-contact_object.timestamp < 0.4:
                from robotics.models import sensor_pose
                origin = sensor_pose(pose,reading.sensor)
                bx,by = contact_object.estimated_position
                distance = math.hypot(bx-origin.x,by-origin.y)
                bearing = abs(wrap(math.atan2(by-origin.y,bx-origin.x)-origin.theta))
                spread = math.asin(min(1,contact_object.radius/max(distance,1e-9)))
                predicted = distance-contact_object.radius
                if (bearing <= reading.sensor.aperture/2+spread and
                    abs(reading.distance-predicted) < 0.008 and command.linear <= 0.05):
                    continue  # Only the fresh, geometrically matching target echo.
            # Distance from sensor to body edge plus latency and braking reserve.
            mount = math.hypot(reading.sensor.x, reading.sensor.y)
            stop = config.radius - mount + config.safety_margin + speed * (1/reading.sensor.frequency + 0.10) + speed*speed/(2*config.max_acceleration)
            if reading.distance <= stop:
                return Velocity(0, command.angular), True
    return command, False
