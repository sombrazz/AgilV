from enum import Enum
import logging
import math
from robotics.models import Velocity, wrap
from robotics.pathfinding import navigation_mask, astar, path_is_valid
from robotics.exploration import FrontierExplorer
from robotics.motion_controller import MotionController, safety_filter

log = logging.getLogger(__name__)


class State(str, Enum):
    IDLE = "IDLE"
    SCANNING = "SCANNING"
    MAPPING = "MAPPING"
    SELECTING_FRONTIER = "SELECTING_FRONTIER"
    PLANNING = "PLANNING"
    NAVIGATING = "NAVIGATING"
    REPLANNING = "REPLANNING"
    STUCK = "STUCK"
    COMPLETED = "COMPLETED"
    ERROR = "ERROR"


class AutonomousController:
    def __init__(self, grid, config):
        self.grid, self.config = grid, config
        self.explorer = FrontierExplorer()
        self.motion = MotionController(config)
        self.state = State.IDLE
        self.reason = "waiting_for_start"
        self.goal = None
        self.path_cells = []
        self.scan_rotation = 0.0
        self.previous_theta = None
        self.elapsed = self.state_time = self.blocked_time = 0.0
        self.last_progress_time = 0.0
        self.best_distance = math.inf
        self.plan_revision = -1
        self.history = [(0.0, State.IDLE.value)]
        self.replans = self.goals_reached = 0
        self.consecutive_failures = 0
        self.layout_revision = grid.layout_revision
        self.last_known = 0
        self.last_map_progress = 0.0

    def transition(self, state, reason=""):
        self.state, self.state_time = state, 0.0
        if reason:
            self.reason = reason
        self.history.append((self.elapsed, state.value))
        log.info("t=%.2f state=%s reason=%s", self.elapsed, state.value, self.reason)

    def start(self):
        self.scan_rotation = 0.0
        self.previous_theta = None
        self.transition(State.SCANNING, "observing_with_ultrasonic")

    def stop(self):
        self.motion.set_path([])
        self.path_cells = []
        self.goal = None
        self.transition(State.IDLE, "manual_control")

    def update(self, pose, readings, dt):
        self.elapsed += dt
        self.state_time += dt
        if self.grid.dynamic:
            if self.grid.known_count > self.last_known:
                self.last_known = self.grid.known_count
                self.last_map_progress = self.elapsed
            if self.state not in (State.IDLE,State.ERROR,State.COMPLETED) and (
                self.elapsed > self.config.exploration_time_limit or
                self.elapsed-self.last_map_progress > self.config.no_progress_limit):
                self.transition(State.COMPLETED,"exploration_budget_exhausted")
                return Velocity()
        if self.layout_revision != self.grid.layout_revision:
            self.layout_revision = self.grid.layout_revision
            self.explorer.failed.clear()
            self.explorer.groups = []
            self.goal = None
            self.path_cells = []
            self.motion.set_path([])
            if self.state in (State.NAVIGATING,State.PLANNING,State.REPLANNING):
                self.transition(State.SELECTING_FRONTIER,"map_expanded")
        if self.previous_theta is not None and self.state == State.SCANNING:
            self.scan_rotation += abs(wrap(pose.theta-self.previous_theta))
        self.previous_theta = pose.theta
        try:
            start = self.grid.cell(pose.x, pose.y)
        except ValueError:
            self.transition(State.ERROR, "estimated_pose_outside_arena")
            return Velocity()
        if self.state in (State.IDLE, State.COMPLETED, State.ERROR):
            return Velocity()
        if self.state == State.SCANNING:
            if self.scan_rotation >= 2*math.pi + 0.12:
                if self.grid.known_count == 0:
                    self.transition(State.ERROR, "no_valid_mapping_measurements")
                    return Velocity()
                self.explorer.scanned.append((pose.x, pose.y))
                self.explorer.failed.clear()
                self.transition(State.MAPPING, "scan_finished")
                return Velocity()
            if self.state_time > 30:
                self.transition(State.ERROR, "scan_encoder_timeout")
                return Velocity()
            return Velocity(0, 0.9)
        if self.state == State.MAPPING:
            # Mapping is incremental on fresh sensor samples; allow motor settling.
            if self.state_time >= 0.3:
                self.transition(State.SELECTING_FRONTIER)
            return Velocity()
        if self.state == State.SELECTING_FRONTIER:
            walkable = navigation_mask(self.grid, self.config.radius, self.config.safety_margin, start)
            self.goal = self.explorer.select(self.grid, walkable, start)
            if self.goal is None:
                self.path_cells = []
                self.motion.set_path([])
                # A route may become invalid before its frontier is reached.
                # Inspect the new viewpoint before declaring exploration over.
                if all(math.dist((pose.x, pose.y), p) > 0.09 for p in self.explorer.scanned):
                    self.start()
                else:
                    self.transition(State.COMPLETED, self.explorer.reason)
            else:
                self.transition(State.PLANNING, "frontier_selected")
            return Velocity()
        if self.state in (State.PLANNING, State.REPLANNING):
            walkable = navigation_mask(self.grid, self.config.radius, self.config.safety_margin, start)
            self.path_cells = astar(walkable, start, self.goal) if self.goal else []
            if not self.path_cells:
                if self.goal:
                    self.explorer.failed.add(self.goal)
                self.transition(State.SELECTING_FRONTIER, "goal_unreachable")
            else:
                self.motion.set_path([self.grid.center(c) for c in self.path_cells[1:]])
                self.plan_revision = self.grid.revision
                self.best_distance = math.inf
                self.last_progress_time = self.elapsed
                self.blocked_time = 0
                self.transition(State.NAVIGATING, "following_astar_path")
            return Velocity()
        if self.state == State.STUCK:
            if self.state_time > 0.4:
                if self.goal:
                    self.explorer.failed.add(self.goal)
                self.consecutive_failures += 1
                if self.consecutive_failures >= 5:
                    self.transition(State.ERROR, "repeated_unsafe_or_stalled_paths")
                else:
                    self.start()
            return Velocity()
        if self.state == State.NAVIGATING:
            if self.plan_revision != self.grid.revision:
                walkable = navigation_mask(self.grid, self.config.radius, self.config.safety_margin, start)
                remaining = self.path_cells[self.motion.index:]
                if not path_is_valid(walkable, remaining):
                    self.replans += 1
                    self.transition(State.REPLANNING, "map_changed_on_path")
                    return Velocity()
                self.plan_revision = self.grid.revision
            old_index = self.motion.index
            command = self.motion.update(pose, readings, dt)
            if self.motion.arrived:
                self.goals_reached += 1
                self.consecutive_failures = 0
                self.start()
                return Velocity()
            distance = math.dist((pose.x, pose.y), self.motion.path[self.motion.index])
            if self.motion.index != old_index or distance < self.best_distance - 0.005:
                self.best_distance = distance
                self.last_progress_time = self.elapsed
            safe, blocked = safety_filter(command, readings, self.config, self.elapsed)
            self.blocked_time = self.blocked_time + dt if blocked else 0.0
            if self.blocked_time > 1.0 or self.elapsed-self.last_progress_time > 12:
                self.transition(State.STUCK, "range_stop_or_no_progress")
                return Velocity()
            return safe
        return Velocity()
