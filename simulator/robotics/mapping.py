import json
import math
from pathlib import Path
import numpy as np
from robotics.models import Echo, Pose, RangeReading, sensor_pose
from robotics.coordinates import world_to_grid, grid_to_world


class OccupancyGrid:
    UNKNOWN, FREE, OCCUPIED = 0, -1, 1

    def __init__(self, size=1.5, resolution=0.05):
        if resolution <= 0 or size <= 0 or not math.isclose(size / resolution, round(size / resolution)):
            raise ValueError("Arena must contain an integral number of cells")
        self.size, self.resolution = size, resolution
        self.n = round(size / resolution)
        self.log_odds = np.zeros((self.n, self.n), dtype=float)
        self.observed = np.zeros((self.n, self.n), dtype=bool)
        yy, xx = np.indices(self.log_odds.shape)
        self.x = (xx + 0.5) * resolution
        self.y = (yy + 0.5) * resolution
        self.revision = 0
        self.layout_revision = 0
        self.dynamic = False
        self.origin_x = self.origin_y = 0.0
        self.last_update = np.full((self.n,self.n), -1.0)

    def cell(self, x, y):
        return world_to_grid(x, y, self.resolution, self.size)

    def center(self, cell):
        return grid_to_world(int(cell[0]), int(cell[1]), self.resolution, self.size)

    def classify(self):
        result = np.zeros_like(self.log_odds, dtype=np.int8)
        result[self.observed & (self.log_odds <= -0.45)] = self.FREE
        result[self.observed & (self.log_odds >= 0.65)] = self.OCCUPIED
        return result

    @property
    def known_count(self):
        return int(np.count_nonzero(self.classify()))

    def update(self, pose: Pose, readings: list[RangeReading]):
        before = self.classify()
        for reading in readings:
            if reading.status == Echo.INVALID or reading.distance is None:
                continue
            spec = reading.sensor
            origin = sensor_pose(pose, spec)
            dx, dy = self.x - origin.x, self.y - origin.y
            distance = np.hypot(dx, dy)
            angle = (np.arctan2(dy, dx) - origin.theta + math.pi) % (2 * math.pi) - math.pi
            # Cells represent areas, not point samples. Include cells intersecting
            # the beam/min-range boundary so the near-field ring is not discarded.
            half_cell = self.resolution / 2
            angular_cell = np.arctan2(half_cell, np.maximum(distance, 1e-9))
            cone = (np.abs(angle) <= spec.aperture / 2 + angular_cell) & (distance + half_cell >= spec.minimum)
            limit = min(reading.distance, spec.maximum)
            band = self.resolution * 0.65 + spec.noise * 2
            if reading.status == Echo.NO_ECHO:
                free = cone & (distance <= limit)
                occupied = np.zeros_like(free)
            else:
                free = cone & (distance < limit - band)
                occupied = (cone & (np.abs(distance - limit) <= band) if reading.status != Echo.MOVABLE
                            else np.zeros_like(free))
            self.log_odds[free] -= 0.65
            # Spread evidence over an arc: the sensor cannot identify a hit bearing.
            self.log_odds[occupied] += 0.85
            self.observed |= free | occupied
            self.last_update[free | occupied] = reading.timestamp
        np.clip(self.log_odds, -4, 4, out=self.log_odds)
        if np.any(before != self.classify()):
            self.revision += 1

    def save(self, path):
        data = {"size_m": self.size, "resolution_m": self.resolution,
                "origin": "bottom-left; arrays[row_y][column_x]",
                "log_odds": self.log_odds.tolist(), "observed": self.observed.tolist(),
                "classes": self.classify().tolist()}
        data.update(origin_m=[self.origin_x,self.origin_y], dynamic=self.dynamic,
                    last_update_s=self.last_update.tolist())
        Path(path).write_text(json.dumps(data, indent=2), encoding="utf-8")


class MapLimitError(RuntimeError):
    pass


class ExpandingOccupancyGrid(OccupancyGrid):
    """Square NumPy tiles, unrelated to room size. Array indices can shift;
    metric coordinates never shift. layout_revision invalidates indexed plans.
    """
    def __init__(self, resolution=0.05, initial_cells=11, max_cells=241):
        if initial_cells < 3 or max_cells < initial_cells:
            raise ValueError("Invalid expanding-map limits")
        super().__init__(initial_cells*resolution,resolution)
        self.dynamic = True
        self.max_cells = max_cells
        self.origin_x = self.origin_y = -(initial_cells//2+0.5)*resolution
        self._coordinates()

    def _coordinates(self):
        yy,xx = np.indices(self.log_odds.shape)
        self.x = self.origin_x+(xx+0.5)*self.resolution
        self.y = self.origin_y+(yy+0.5)*self.resolution

    def cell(self,x,y):
        if not all(math.isfinite(v) for v in (x,y)):
            raise ValueError("Invalid map coordinate")
        col = math.floor((x-self.origin_x)/self.resolution+1e-10)
        row = math.floor((y-self.origin_y)/self.resolution+1e-10)
        if not (0 <= col < self.n and 0 <= row < self.n):
            raise ValueError("Coordinate outside allocated map")
        return col,row

    def center(self,cell):
        return (self.origin_x+(cell[0]+0.5)*self.resolution,
                self.origin_y+(cell[1]+0.5)*self.resolution)

    def ensure_bounds(self,x0,y0,x1,y1):
        if not all(math.isfinite(v) for v in (x0,y0,x1,y1)):
            raise ValueError("Map bounds must be finite")
        res = self.resolution
        left = max(0,math.ceil((self.origin_x-x0)/res))
        down = max(0,math.ceil((self.origin_y-y0)/res))
        right = max(0,math.ceil((x1-(self.origin_x+self.size))/res))
        up = max(0,math.ceil((y1-(self.origin_y+self.size))/res))
        if not max(left,down,right,up):
            return
        # Grow in ten-cell chunks to avoid shifting indices every sample.
        left,down,right,up = [math.ceil(v/10)*10 for v in (left,down,right,up)]
        width,height = self.n+left+right,self.n+down+up
        n = max(width,height)
        if n > self.max_cells:
            raise MapLimitError("map_memory_limit")
        right += n-width
        up += n-height
        pads = ((down,up),(left,right))
        self.log_odds = np.pad(self.log_odds,pads)
        self.observed = np.pad(self.observed,pads)
        self.last_update = np.pad(self.last_update,pads,constant_values=-1)
        self.origin_x -= left*res
        self.origin_y -= down*res
        self.n, self.size = n,n*res
        self._coordinates()
        self.layout_revision += 1
        self.revision += 1

    def update(self,pose,readings):
        valid = [r for r in readings if r.status != Echo.INVALID and r.distance is not None]
        if valid:
            points = [(pose.x,pose.y)]
            for reading in valid:
                p = sensor_pose(pose,reading.sensor)
                length = min(reading.distance,reading.sensor.maximum)+self.resolution
                points.append((p.x,p.y))
                for a in np.linspace(-reading.sensor.aperture/2,reading.sensor.aperture/2,7):
                    points.append((p.x+length*math.cos(p.theta+a),p.y+length*math.sin(p.theta+a)))
            self.ensure_bounds(min(x for x,y in points)-self.resolution,
                               min(y for x,y in points)-self.resolution,
                               max(x for x,y in points)+self.resolution,
                               max(y for x,y in points)+self.resolution)
        super().update(pose,readings)
