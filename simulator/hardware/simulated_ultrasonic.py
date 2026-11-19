import math
import numpy as np
from robotics.models import Echo, RangeReading, SensorSpec, sensor_pose


class SimulatedUltrasonic:
    def __init__(self, spec: SensorSpec, rng):
        self.spec, self.rng = spec, rng
        self.next_update = 0.0
        self.latest: RangeReading | None = None
        self.debug_rays: list[tuple[float, float, float, float]] = []

    def sample(self, time, pose, world) -> RangeReading | None:
        if time + 1e-9 < self.next_update:
            return None
        self.next_update = time + 1 / self.spec.frequency
        spec = self.spec
        origin = sensor_pose(pose, spec)
        distances = []
        self.debug_rays = []
        for offset in np.linspace(-spec.aperture / 2, spec.aperture / 2, spec.rays):
            angle = origin.theta + offset
            distance = world.raycast(origin.x, origin.y, angle, spec.maximum)
            distances.append(distance)
            length = min(distance, spec.maximum)
            self.debug_rays.append((origin.x, origin.y, origin.x + length * math.cos(angle), origin.y + length * math.sin(angle)))
        nearest = min(distances)
        if self.rng.random() < spec.invalid_probability or nearest < spec.minimum:
            status, value = Echo.INVALID, None
        elif not math.isfinite(nearest):
            status, value = Echo.NO_ECHO, spec.maximum
        else:
            status = Echo.HIT
            value = float(np.clip(nearest + self.rng.normal(0, spec.noise), spec.minimum, spec.maximum))
        self.latest = RangeReading(spec, time, status, value)
        return self.latest

    def read(self):
        return self.latest
