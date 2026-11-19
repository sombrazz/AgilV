from dataclasses import dataclass
import numpy as np


@dataclass
class PID:
    kp: float = 0.10
    ki: float = 0.7
    kd: float = 0.0
    integral: float = 0.0
    previous: float = 0.0

    def update(self, target: float, measured: float, dt: float, feedforward=0.0) -> float:
        if dt <= 0:
            raise ValueError("PID timestep must be positive")
        error = target - measured
        candidate = self.integral + error * dt
        raw = feedforward + self.kp * error + self.ki * candidate + self.kd * (error - self.previous) / dt
        output = float(np.clip(raw, -1, 1))
        # Conditional integration: integrate only when not worsening saturation.
        if abs(raw) <= 1 or error * raw < 0:
            self.integral = candidate
        self.previous = error
        return output


class SimulatedMotor:
    def __init__(self, maximum, acceleration, tau, gain, noise, rng):
        self.maximum, self.acceleration, self.tau = maximum, acceleration, tau
        self.gain, self.noise, self.rng = gain, noise, rng
        self.speed = self.target = self.angle = 0.0
        self.pid = PID()

    def set_speed(self, radians_per_second: float) -> None:
        if abs(radians_per_second) < 1e-9 and abs(self.target) > 1e-9:
            self.pid.integral = 0.0
        self.target = float(np.clip(radians_per_second, -self.maximum, self.maximum))

    def stop(self) -> None:
        self.set_speed(0.0)

    def update(self, dt: float, measured_speed: float) -> float:
        if self.target == 0 and abs(self.speed) < 0.02:
            self.speed = self.pid.integral = self.pid.previous = 0.0
            return 0.0
        if self.target == 0:
            # Active braking must not accumulate integral that later drives the
            # wheel backwards after a stop. Static friction holds the zero state.
            self.pid.integral = 0.0
        effort = self.pid.update(self.target, measured_speed, dt, self.target / self.maximum)
        if self.target == 0:
            self.pid.integral = 0.0
        desired = effort * self.maximum * self.gain
        if self.noise:
            desired += self.rng.normal(0, self.noise)
        change = np.clip((desired - self.speed) / self.tau, -self.acceleration, self.acceleration) * dt
        previous_speed = self.speed
        self.speed = float(np.clip(self.speed + change, -self.maximum, self.maximum))
        if self.target == 0 and self.speed * previous_speed < 0:
            self.speed = 0.0
        delta = self.speed * dt
        self.angle += delta
        return delta
