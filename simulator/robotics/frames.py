"""Metric local frame and signed operator coordinates; no simulator dependency."""
from dataclasses import dataclass
import math
from robotics.models import Pose, wrap

OPERATOR_RESOLUTION = 0.15


@dataclass(frozen=True)
class LocalFrame:
    origin: Pose

    def to_local(self, pose: Pose) -> Pose:
        dx, dy = pose.x-self.origin.x, pose.y-self.origin.y
        c, s = math.cos(self.origin.theta), math.sin(self.origin.theta)
        return Pose(c*dx+s*dy, -s*dx+c*dy, wrap(pose.theta-self.origin.theta))

    def to_global(self, pose: Pose) -> Pose:
        c, s = math.cos(self.origin.theta), math.sin(self.origin.theta)
        return Pose(self.origin.x+c*pose.x-s*pose.y,
                    self.origin.y+s*pose.x+c*pose.y, wrap(pose.theta+self.origin.theta))


def operator_to_metric(x: int, y: int) -> tuple[float, float]:
    if not isinstance(x, int) or not isinstance(y, int):
        raise ValueError("Operator coordinates must be integers")
    return x*OPERATOR_RESOLUTION, y*OPERATOR_RESOLUTION


def metric_to_operator(x: float, y: float) -> tuple[int, int]:
    if not all(math.isfinite(v) for v in (x,y)):
        raise ValueError("Coordinates must be finite")
    # Half-open cells: [i*0.15 - 0.075, i*0.15 + 0.075).
    # Exact ties go toward positive infinity, including negative coordinates.
    return tuple(math.floor(v/OPERATOR_RESOLUTION + 0.5 + 1e-12) for v in (x,y))


def operator_to_navigation(grid, x, y):
    return grid.cell(*operator_to_metric(x,y))


def navigation_to_operator(grid, cell):
    return metric_to_operator(*grid.center(cell))
