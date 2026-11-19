from dataclasses import dataclass
import math
from perception.observations import COLORS,SHAPES


@dataclass
class Block:
    id: str
    color: str
    shape: str
    x: float
    y: float
    width: float = 0.07
    height: float = 0.07
    theta: float = 0.0
    max_push_speed: float = 0.12
    moving: bool = False
    distance_moved: float = 0.0

    def __post_init__(self):
        if not self.id or self.color not in COLORS or self.shape not in SHAPES:
            raise ValueError("Invalid block identity, color or shape")
        if not all(math.isfinite(v) for v in (self.x,self.y,self.theta,self.width,self.height,self.max_push_speed)):
            raise ValueError("Block parameters must be finite")
        if min(self.width,self.height,self.max_push_speed) <= 0:
            raise ValueError("Block dimensions and speed must be positive")

    @property
    def radius(self):
        # Orientation-independent bounding disc, shared with estimated planning.
        return max(self.width,self.height)/2 if self.shape == "circle" else math.hypot(self.width,self.height)/2

    def collides(self,x,y,radius):
        return math.hypot(x-self.x,y-self.y) < self.radius+radius-1e-9
