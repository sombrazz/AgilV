"""Incremental four-direction manipulation search over (block cell, robot side).

Only estimated grids/objects enter this module. Each edge includes a robot A*
route to the support pose. Circle bounds conservatively represent every shape.
"""
from dataclasses import dataclass
import copy
import heapq
import math
import numpy as np
from robotics.pathfinding import inflated_obstacles,astar


def semantic_grid(grid,objects,target_id):
    """Separate observed movable occupancy from static sonar occupancy.

    The observed object's known bounding shape is movable, not a wall. Remove
    its sonar arc locally; other objects remain explicit blocking discs.
    """
    view = copy.copy(grid)
    view.log_odds = grid.log_odds.copy()
    view.observed = grid.observed.copy()
    target = objects.get(target_id)
    if target:
        x,y = target.estimated_position
        region = np.hypot(grid.x-x,grid.y-y) <= target.radius+grid.resolution*1.1
        view.log_odds[region] = -2
        view.observed[region] = True
        for px,py,observed_at in target.observed_path:
            # A moved object's observed footprint can become available. Newer
            # static evidence supersedes this inference; no true pose is used.
            previous = (np.hypot(grid.x-px,grid.y-py) <= target.radius+grid.resolution*0.5)
            previous &= (grid.last_update <= observed_at+0.15) | (grid.log_odds < 0)
            view.log_odds[previous] = -2
            view.observed[previous] = True
    view.dynamic_obstacles = [o for o in objects.values() if o.id != target_id]
    return view


def disc_known_free(grid,point,radius):
    try:
        grid.cell(*point)
    except ValueError:
        return False
    region = np.hypot(grid.x-point[0],grid.y-point[1]) <= radius+grid.resolution*0.7
    if not np.any(region):
        return False
    # The whole footprint must fit the allocated map, which is not a room wall.
    if (point[0]-radius < grid.origin_x or point[1]-radius < grid.origin_y or
        point[0]+radius > grid.origin_x+grid.size or point[1]+radius > grid.origin_y+grid.size):
        return False
    return bool(np.all(grid.classify()[region] == grid.FREE))


@dataclass(frozen=True)
class PushAction:
    start: tuple[float,float]
    end: tuple[float,float]
    direction: tuple[int,int]
    support: tuple[float,float]
    robot_path: tuple[tuple[float,float],...]


class PushSearch:
    def __init__(self,grid,objects,target,robot_pose,destination,config,max_expansions=2000):
        self.grid = semantic_grid(grid,objects,target.id)
        self.objects = dict(objects)
        self.target,self.config = target,config
        self.destination = destination
        self.max_expansions = max_expansions
        self.expansions = 0
        self.actions: list[PushAction] = []
        self.done = False
        self.reason = "planning"
        self.static_robot = (self.grid.classify() == grid.FREE) & ~inflated_obstacles(self.grid,config.radius,config.safety_margin)
        self.static_block = (self.grid.classify() == grid.FREE) & ~inflated_obstacles(self.grid,target.radius,0.005)
        self.queue,self.costs,self.parents = [],{},{}
        self.robot_positions = {}
        self.block_offset = (0.0,0.0)
        try:
            block_cell = self.grid.cell(*target.estimated_position)
            self.grid.cell(*destination)
            robot_cell = self.grid.cell(robot_pose.x,robot_pose.y)
        except ValueError:
            self.finish("unknown_destination")
            return
        center = self.grid.center(block_cell)
        self.block_offset = (target.estimated_position[0]-center[0],target.estimated_position[1]-center[1])
        if not disc_known_free(self.grid,destination,target.radius+0.005):
            self.finish("destination_unknown_or_blocked")
            return
        root = (*block_cell,4)
        self.costs[root] = 0.0
        self.robot_positions[root] = robot_cell
        heapq.heappush(self.queue,(self.heuristic(self.position(block_cell)),0.0,root))

    def position(self,cell):
        p = self.grid.center(cell)
        return p[0]+self.block_offset[0],p[1]+self.block_offset[1]

    def heuristic(self,p):
        return max(0,(abs(p[0]-self.destination[0])+abs(p[1]-self.destination[1])-0.025)/self.grid.resolution)

    def finish(self,reason):
        self.done,self.reason = True,reason

    def robot_mask(self,block_position):
        mask = self.static_robot.copy()
        for obj in self.objects.values():
            x,y = block_position if obj.id == self.target.id else obj.estimated_position
            mask &= np.hypot(self.grid.x-x,self.grid.y-y) >= self.config.radius+obj.radius+0.025
        return mask

    def advance(self,node_budget=3):
        if self.done:
            return
        directions = ((1,0),(-1,0),(0,1),(0,-1))
        for _ in range(node_budget):
            if not self.queue:
                self.finish("no_push_route_or_support_access")
                return
            _,cost,key = heapq.heappop(self.queue)
            if cost > self.costs[key]:
                continue
            self.expansions += 1
            if self.expansions > self.max_expansions:
                self.finish("push_search_budget_exhausted")
                return
            cell = key[:2]
            point = self.position(cell)
            if math.dist(point,self.destination) <= 0.025:
                actions = []
                while key in self.parents:
                    key,action = self.parents[key]
                    actions.append(action)
                self.actions = actions[::-1]
                self.finish("planned")
                return
            mask = self.robot_mask(point)
            robot_cell = self.robot_positions[key]
            # The robot can depart from contact with the target, never a wall.
            if self.static_robot[robot_cell[1],robot_cell[0]]:
                mask[robot_cell[1],robot_cell[0]] = True
            for side,(dx,dy) in enumerate(directions):
                nxt = (cell[0]+dx,cell[1]+dy)
                if not (0 <= nxt[0] < self.grid.n and 0 <= nxt[1] < self.grid.n):
                    continue
                endpoint = self.position(nxt)
                if not self.static_block[nxt[1],nxt[0]] or not disc_known_free(self.grid,endpoint,self.target.radius+0.005):
                    continue
                if any(o.id != self.target.id and math.dist(endpoint,o.estimated_position) < o.radius+self.target.radius+0.015
                       for o in self.objects.values()):
                    continue
                support_distance = self.config.radius+self.target.radius+0.07
                support = (point[0]-dx*support_distance,point[1]-dy*support_distance)
                try:
                    support_cell = self.grid.cell(*support)
                except ValueError:
                    continue
                route = astar(mask,robot_cell,support_cell)
                if not route or not disc_known_free(self.grid,support,self.config.radius):
                    continue
                new_key = (*nxt,side)
                new_cost = cost+1+0.03*len(route)
                if new_cost >= self.costs.get(new_key,math.inf):
                    continue
                path = tuple(self.grid.center(c) for c in route[1:])+(support,)
                action = PushAction(point,endpoint,(dx,dy),support,path)
                robot_after = (endpoint[0]-dx*(self.config.radius+self.target.radius),
                               endpoint[1]-dy*(self.config.radius+self.target.radius))
                self.robot_positions[new_key] = self.grid.cell(*robot_after)
                self.parents[new_key] = (key,action)
                self.costs[new_key] = new_cost
                heapq.heappush(self.queue,(new_cost+self.heuristic(endpoint),new_cost,new_key))
