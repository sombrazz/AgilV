import math
import numpy as np
from robotics.pathfinding import reachable_costs


def frontier_groups(grid):
    states = grid.classify()
    unknown = states == grid.UNKNOWN
    adjacent = np.zeros_like(unknown)
    adjacent[1:] |= unknown[:-1]
    adjacent[:-1] |= unknown[1:]
    adjacent[:, 1:] |= unknown[:, :-1]
    adjacent[:, :-1] |= unknown[:, 1:]
    mask = (states == grid.FREE) & adjacent
    remaining = {(int(x), int(y)) for y, x in zip(*np.where(mask))}
    groups = []
    while remaining:
        root = min(remaining)
        remaining.remove(root)
        group, stack = [root], [root]
        while stack:
            x, y = stack.pop()
            for dx, dy in ((1,0),(-1,0),(0,1),(0,-1)):
                nxt = x+dx, y+dy
                if nxt in remaining:
                    remaining.remove(nxt)
                    stack.append(nxt)
                    group.append(nxt)
        groups.append(sorted(group))
    return groups


class FrontierExplorer:
    def __init__(self):
        self.groups = []
        self.scanned: list[tuple[float, float]] = []
        self.failed: set[tuple[int, int]] = set()
        self.unreachable = 0
        self.reason = ""
        self.preference = None

    def select(self, grid, walkable, start):
        self.groups = frontier_groups(grid)
        costs = reachable_costs(walkable, start)
        candidates = []
        self.unreachable = 0
        for group in self.groups:
            reachable = [p for p in group if p in costs]
            if not reachable:
                self.unreachable += 1
            for cell in reachable:
                point = grid.center(cell)
                if cell in self.failed or any(math.dist(point, scan) < 0.12 for scan in self.scanned):
                    continue
                # Balance travel cost and unknown cells near the goal.
                x, y = cell
                region = grid.classify()[max(0,y-5):y+6, max(0,x-5):x+6]
                gain = int(np.count_nonzero(region == grid.UNKNOWN))
                score = costs[cell] - 0.12 * gain - 0.1 * len(group)
                if self.preference is not None:
                    score += 4*math.dist(point,self.preference)/grid.resolution
                candidates.append((score, cell))
        if candidates:
            return min(candidates)[1]
        if not self.groups:
            self.reason = "no_frontiers"
        elif not any(p in costs for group in self.groups for p in group):
            self.reason = "no_reachable_frontiers"
        else:
            self.reason = "no_new_safe_frontier_viewpoints"
        return None
