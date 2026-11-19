from dataclasses import asdict, dataclass
import json
import math
from pathlib import Path
from robotics.models import Pose
from simulation.blocks import Block


@dataclass(frozen=True)
class Obstacle:
    kind: str
    x: float
    y: float
    width: float = 0.0
    height: float = 0.0
    radius: float = 0.0

    def collides(self, x: float, y: float, radius: float) -> bool:
        if self.kind == "circle":
            return math.hypot(x - self.x, y - self.y) <= radius + self.radius
        nx = max(self.x, min(x, self.x + self.width))
        ny = max(self.y, min(y, self.y + self.height))
        return math.hypot(x - nx, y - ny) <= radius

    def ray_distance(self, x: float, y: float, dx: float, dy: float) -> float:
        if self.collides(x, y, 0):
            return 0.0
        if self.kind == "circle":
            ox, oy = x - self.x, y - self.y
            b = ox * dx + oy * dy
            disc = b * b - (ox * ox + oy * oy - self.radius ** 2)
            if disc < 0:
                return math.inf
            t = -b - math.sqrt(disc)
            return t if t >= 0 else math.inf
        near, far = -math.inf, math.inf
        for origin, direction, lo, hi in ((x, dx, self.x, self.x + self.width),
                                         (y, dy, self.y, self.y + self.height)):
            if abs(direction) < 1e-12:
                if not lo <= origin <= hi:
                    return math.inf
            else:
                a, b = sorted(((lo - origin) / direction, (hi - origin) / direction))
                near, far = max(near, a), min(far, b)
        return max(near, 0.0) if far >= max(near, 0.0) else math.inf


class World:
    def __init__(self, size=1.5, start=Pose(0.225, 0.225), robot_radius=0.068, name="custom"):
        if not math.isfinite(size) or size <= 0:
            raise ValueError("Invalid arena size")
        self.size, self.start, self.robot_radius, self.name = size, start, robot_radius, name
        self.obstacles: list[Obstacle] = []
        self.blocks: list[Block] = []
        self.events: list[dict] = []
        if not all(math.isfinite(v) for v in (start.x, start.y, start.theta)) or self.collides(start.x, start.y, robot_radius):
            raise ValueError("Initial robot pose intersects arena walls")

    def static_collides(self, x, y, radius) -> bool:
        if min(x, y) <= radius or max(x, y) >= self.size - radius:
            return True
        return any(o.collides(x, y, radius) for o in self.obstacles)

    def collides(self,x,y,radius,ignore_block=None):
        return self.static_collides(x,y,radius) or any(
            b.id != ignore_block and b.collides(x,y,radius) for b in self.blocks)

    def add_block(self,block):
        if any(b.id == block.id for b in self.blocks):
            raise ValueError("Block IDs must be unique")
        if self.collides(block.x,block.y,block.radius) or block.collides(self.start.x,self.start.y,self.robot_radius):
            raise ValueError("Block overlaps robot, wall or another object")
        self.blocks.append(block)

    def try_robot_motion(self,old,candidate,radius,dt):
        if self.static_collides(candidate.x,candidate.y,radius):
            return False
        touching = [b for b in self.blocks if b.collides(candidate.x,candidate.y,radius)]
        if not touching:
            return True
        # Do not transmit chain pushes or simultaneous multi-object contacts.
        if len(touching) != 1:
            return False
        block = touching[0]
        dx,dy = candidate.x-old.x,candidate.y-old.y
        nx,ny = block.x-candidate.x,block.y-candidate.y
        distance = math.hypot(nx,ny)
        if distance <= 1e-9:
            return False
        nx,ny = nx/distance,ny/distance
        if dx*nx+dy*ny <= 0 or math.cos(candidate.theta)*nx+math.sin(candidate.theta)*ny < 0.9:
            return False
        movement = radius+block.radius-distance+1e-8
        if movement > block.max_push_speed*dt+1e-7:
            return False
        bx,by = block.x+nx*movement,block.y+ny*movement
        if self.collides(bx,by,block.radius,ignore_block=block.id):
            return False
        block.x,block.y = bx,by
        block.moving = True
        block.distance_moved += movement
        return True

    def add(self, obstacle: Obstacle, current: Pose | None = None):
        o = obstacle
        if o.kind not in ("rectangle", "circle") or not all(math.isfinite(v) for v in (o.x, o.y, o.width, o.height, o.radius)):
            raise ValueError("Invalid obstacle")
        if o.kind == "circle":
            valid = o.radius > 0 and min(o.x, o.y) >= o.radius and max(o.x, o.y) + o.radius <= self.size
        else:
            valid = o.width > 0 and o.height > 0 and min(o.x, o.y) >= 0 and o.x + o.width <= self.size and o.y + o.height <= self.size
        if not valid:
            raise ValueError("Obstacle dimensions or bounds invalid")
        if any(o.collides(b.x,b.y,b.radius) for b in self.blocks):
            raise ValueError("Obstacle overlaps a movable block")
        for pose in (self.start, current):
            if pose and o.collides(pose.x, pose.y, self.robot_radius + 0.005):
                raise ValueError("Obstacle overlaps initial or current robot position")
        self.obstacles.append(o)

    def remove_at(self, x, y) -> bool:
        for i in range(len(self.obstacles) - 1, -1, -1):
            if self.obstacles[i].collides(x, y, 0):
                self.obstacles.pop(i)
                return True
        return False

    def raycast(self, x, y, angle, maximum, ignore_block=None) -> float:
        dx, dy = math.cos(angle), math.sin(angle)
        distances = [math.inf]
        for origin, direction in ((x, dx), (y, dy)):
            if abs(direction) > 1e-12:
                t = ((self.size if direction > 0 else 0) - origin) / direction
                if t >= 0:
                    distances.append(t)
        distances.extend(o.ray_distance(x, y, dx, dy) for o in self.obstacles)
        distances.extend(Obstacle("circle",b.x,b.y,radius=b.radius).ray_distance(x,y,dx,dy)
                         for b in self.blocks if b.id != ignore_block)
        distance = min(distances)
        return distance if distance <= maximum else math.inf

    def to_dict(self):
        return {"name": self.name, "size": self.size, "start": asdict(self.start),
                "obstacles": [asdict(o) for o in self.obstacles],
                "blocks": [asdict(b) for b in self.blocks], "events": self.events}

    def save(self, path):
        Path(path).write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path, robot_radius=0.068):
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        world = cls(data["size"], Pose(**data["start"]), robot_radius, data.get("name", "custom"))
        for item in data["obstacles"]:
            world.add(Obstacle(**item))
        for item in data.get("blocks",[]):
            world.add_block(Block(**item))
        world.events = data.get("events",[])
        return world
