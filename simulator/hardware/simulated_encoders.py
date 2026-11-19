import math


class SimulatedEncoder:
    def __init__(self, ticks_per_revolution, rng, noise=0.0, lost_probability=0.0, direction=1):
        if ticks_per_revolution <= 0 or direction not in (-1, 1):
            raise ValueError("Invalid encoder geometry")
        self.resolution, self.rng = ticks_per_revolution, rng
        self.noise, self.lost_probability, self.direction = noise, lost_probability, direction
        self.phase = 0.0
        self.count = 0

    def update(self, wheel_rotation: float) -> None:
        self.phase += wheel_rotation * self.resolution / (2 * math.pi)
        ticks = math.trunc(self.phase)
        self.phase -= ticks
        lost = self.rng.binomial(abs(ticks), self.lost_probability) if ticks else 0
        received = (abs(ticks) - lost) * (1 if ticks >= 0 else -1)
        jitter = round(self.rng.normal(0, self.noise)) if self.noise else 0
        self.count += self.direction * (received + jitter)

    def read(self) -> int:
        return self.count
