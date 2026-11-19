"""Grid-only planning. This module has no World, sensor simulator or GUI access."""
import heapq
import math
import numpy as np
from robotics.mapping import OccupancyGrid

Cell = tuple[int, int]


def inflated_obstacles(grid: OccupancyGrid, robot_radius: float, margin: float) -> np.ndarray:
    occupied = grid.classify() == grid.OCCUPIED
    for obj in getattr(grid,"dynamic_obstacles",()):
        occupied |= np.hypot(grid.x-obj.estimated_position[0],grid.y-obj.estimated_position[1]) <= obj.radius
    blocked = occupied.copy()
    # Include cell half-diagonal to conservatively cover occupied square cells.
    clearance = robot_radius + margin + grid.resolution * math.sqrt(2) / 2
    reach = math.ceil(clearance / grid.resolution)
    for dy in range(-reach, reach + 1):
        for dx in range(-reach, reach + 1):
            if math.hypot(dx, dy) * grid.resolution > clearance:
                continue
            y0, y1 = max(0, dy), min(grid.n, grid.n + dy)
            x0, x1 = max(0, dx), min(grid.n, grid.n + dx)
            blocked[y0:y1, x0:x1] |= occupied[y0-dy:y1-dy, x0-dx:x1-dx]
    # Arena dimensions are public configuration, not hidden obstacle geometry.
    edge = robot_radius + margin
    if not grid.dynamic:
        blocked |= (grid.x <= edge) | (grid.y <= edge) | (grid.x >= grid.size-edge) | (grid.y >= grid.size-edge)
    return blocked


def navigation_mask(grid, robot_radius, margin, start: Cell | None = None):
    blocked = inflated_obstacles(grid, robot_radius, margin)
    walkable = (grid.classify() == grid.FREE) & ~blocked
    # A robot already occupies its starting cell. Permit departure from that one
    # unobserved cell, but never overwrite evidence or permit occupied starts.
    if start and 0 <= start[0] < grid.n and 0 <= start[1] < grid.n and not blocked[start[1], start[0]]:
        walkable[start[1], start[0]] = True
    return walkable


def neighbors(cell: Cell, walkable: np.ndarray):
    x, y = cell
    h, w = walkable.shape
    for dx, dy in ((1,0),(-1,0),(0,1),(0,-1),(1,1),(1,-1),(-1,1),(-1,-1)):
        nx, ny = x + dx, y + dy
        if not (0 <= nx < w and 0 <= ny < h and walkable[ny, nx]):
            continue
        if dx and dy and not (walkable[y, nx] and walkable[ny, x]):
            continue
        yield (nx, ny), math.hypot(dx, dy)


def astar(walkable: np.ndarray, start: Cell, goal: Cell) -> list[Cell]:
    h, w = walkable.shape
    if any(not (0 <= p[0] < w and 0 <= p[1] < h and walkable[p[1], p[0]]) for p in (start, goal)):
        return []
    queue = [(0.0, start)]
    costs, parent = {start: 0.0}, {}
    while queue:
        priority, current = heapq.heappop(queue)
        if current == goal:
            result = [current]
            while current in parent:
                current = parent[current]
                result.append(current)
            return result[::-1]
        if priority > costs[current] + math.dist(current, goal) + 1e-9:
            continue
        for nxt, step in neighbors(current, walkable):
            candidate = costs[current] + step
            if candidate < costs.get(nxt, math.inf):
                costs[nxt], parent[nxt] = candidate, current
                heapq.heappush(queue, (candidate + math.dist(nxt, goal), nxt))
    return []


def reachable_costs(walkable, start):
    if not walkable[start[1], start[0]]:
        return {}
    costs, queue = {start: 0.0}, [(0.0, start)]
    while queue:
        cost, current = heapq.heappop(queue)
        if cost > costs[current]:
            continue
        for nxt, step in neighbors(current, walkable):
            candidate = cost + step
            if candidate < costs.get(nxt, math.inf):
                costs[nxt] = candidate
                heapq.heappush(queue, (candidate, nxt))
    return costs


def path_is_valid(walkable, path):
    """Check both cells and diagonal side cells after new evidence arrives."""
    if not path:
        return False
    h, w = walkable.shape
    if any(not (0 <= x < w and 0 <= y < h and walkable[y,x]) for x,y in path):
        return False
    return all(b in {p for p,_ in neighbors(a,walkable)} for a,b in zip(path,path[1:]))
