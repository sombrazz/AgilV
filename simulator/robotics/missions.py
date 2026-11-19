from dataclasses import dataclass
from enum import Enum
import math
from robotics.models import Pose,Velocity,wrap
from robotics.frames import operator_to_metric
from robotics.state_machine import State
from robotics.motion_controller import MotionController
from robotics.push_planning import PushSearch,semantic_grid,disc_known_free
from robotics.pathfinding import navigation_mask
from perception.observations import COLORS,SHAPES


class MissionState(str,Enum):
    IDLE="IDLE"
    INITIALIZING="INITIALIZING"
    SEARCHING_OBJECT="SEARCHING_OBJECT"
    OBJECT_DETECTED="OBJECT_DETECTED"
    CHECKING_DESTINATION="CHECKING_DESTINATION"
    EXPLORING="EXPLORING"
    PLANNING_PUSHES="PLANNING_PUSHES"
    APPROACHING_OBJECT="APPROACHING_OBJECT"
    ALIGNING_FOR_PUSH="ALIGNING_FOR_PUSH"
    EXECUTING_PUSH="EXECUTING_PUSH"
    VERIFYING_OBJECT_POSITION="VERIFYING_OBJECT_POSITION"
    REPLANNING="REPLANNING"
    RECOVERING="RECOVERING"
    REPOSITIONING="REPOSITIONING"
    MISSION_COMPLETED="MISSION_COMPLETED"
    MISSION_BLOCKED="MISSION_BLOCKED"
    MISSION_FAILED="MISSION_FAILED"


TERMINAL = {MissionState.MISSION_COMPLETED,MissionState.MISSION_BLOCKED,MissionState.MISSION_FAILED}


@dataclass(frozen=True)
class MissionRequest:
    color: str
    shape: str
    x: int
    y: int

    def __post_init__(self):
        if self.color not in COLORS or self.shape not in SHAPES:
            raise ValueError("Unsupported block color/shape")
        operator_to_metric(self.x,self.y)

    @property
    def destination(self):
        return operator_to_metric(self.x,self.y)


class MissionController:
    def __init__(self,grid,objects,explorer,config):
        self.grid,self.objects,self.explorer,self.config = grid,objects,explorer,config
        self.motion = MotionController(config)
        self.motion.final_tolerance = 0.004
        self.motion.waypoint_tolerance = 0.006
        self.state = MissionState.IDLE
        self.request = None
        self.reason = "waiting_for_mission"
        self.target_id = None
        self.search = None
        self.actions = []
        self.action_index = 0
        self.pushes_done = self.replans = self.recoveries = 0
        self.time = self.state_since = self.started = self.last_check = 0.0
        self.history = []
        self.last_progress = self.best_error = 0.0
        self.confirmations = 0
        self.last_confirmation = -1.0
        self.failed_at_known = -1
        self.last_plan_position = None
        self.contact_object = None
        self.support_distance = None
        self.plan_layout = grid.layout_revision
        self.approach_revision = -1

    @property
    def active(self):
        return self.request is not None

    @property
    def terminal(self):
        return self.state in TERMINAL

    @property
    def target(self):
        return self.objects.objects.get(self.target_id)

    def transition(self,state,reason=None):
        self.state,self.state_since = state,self.time
        if reason:
            self.reason = reason
        self.history.append((self.time,state.value,self.reason))
        if state != MissionState.EXECUTING_PUSH:
            self.contact_object = None

    def start(self,request,time):
        self.request,self.started,self.time = request,time,time
        self.target_id = None
        self.actions = []
        self.action_index = self.pushes_done = self.replans = self.recoveries = 0
        self.failed_at_known = -1
        self.last_plan_position = None
        self.confirmations = 0
        self.explorer.explorer.preference = request.destination
        self.explorer.start()
        self.transition(MissionState.INITIALIZING,"establishing_local_observations")

    def cancel(self):
        self.request = None
        self.contact_object = None
        self.actions = []
        self.motion.set_path([])
        self.explorer.stop()
        self.transition(MissionState.IDLE,"cancelled_by_operator")

    def explore(self,pose,readings,dt):
        if self.explorer.state == State.ERROR:
            self.transition(MissionState.MISSION_FAILED,self.explorer.reason)
            return Velocity()
        if self.explorer.state == State.COMPLETED:
            self.transition(MissionState.MISSION_BLOCKED,
                            "object_not_found_no_search_frontiers" if not self.target else self.reason+":no_more_safe_frontiers")
            return Velocity()
        if self.explorer.state == State.IDLE:
            self.explorer.start()
        return self.explorer.update(pose,readings,dt)

    def update(self,pose,readings,dt,time):
        self.time = time
        self.contact_object = None
        if not self.active or self.terminal:
            return Velocity()
        if time-self.started > self.config.mission_time_limit:
            self.transition(MissionState.MISSION_BLOCKED,"mission_time_budget_exhausted")
            return Velocity()
        if self.explorer.state == State.ERROR:
            self.transition(MissionState.MISSION_FAILED,self.explorer.reason)
            return Velocity()
        age = time-self.state_since
        if self.state == MissionState.INITIALIZING:
            self.transition(MissionState.SEARCHING_OBJECT,"searching_visual_match")
        if self.state in (MissionState.SEARCHING_OBJECT,MissionState.EXPLORING):
            found = self.objects.find(self.request.color,self.request.shape)
            if found:
                self.target_id = found.id
                if self.state == MissionState.SEARCHING_OBJECT:
                    self.transition(MissionState.OBJECT_DETECTED,"visual_match_confirmed")
                    return Velocity()
                # Retry only after new information or a new observer position.
                progress = self.grid.known_count-self.failed_at_known >= 5
                displaced = self.last_plan_position is None or math.dist((pose.x,pose.y),self.last_plan_position) > 0.12
                if time-self.last_check >= 0.6 and (progress or displaced):
                    self.last_check = time
                    self.transition(MissionState.CHECKING_DESTINATION)
                    return Velocity()
            return self.explore(pose,readings,dt)
        if self.state == MissionState.OBJECT_DETECTED:
            self.transition(MissionState.CHECKING_DESTINATION)
            return Velocity()
        target = self.target
        if target is None:
            self.transition(MissionState.SEARCHING_OBJECT,"object_track_missing")
            return Velocity()
        if self.state in (MissionState.CHECKING_DESTINATION,MissionState.REPLANNING):
            self.failed_at_known = self.grid.known_count
            self.last_plan_position = (pose.x,pose.y)
            view = semantic_grid(self.grid,self.objects.objects,target.id)
            if not disc_known_free(view,self.request.destination,target.radius+0.005):
                self.transition(MissionState.EXPLORING,"destination_unknown_or_blocked")
                return Velocity()
            self.search = PushSearch(self.grid,self.objects.objects,target,pose,self.request.destination,self.config)
            self.plan_layout = self.grid.layout_revision
            self.transition(MissionState.PLANNING_PUSHES,"searching_block_and_support_states")
            return Velocity()
        if self.state == MissionState.PLANNING_PUSHES:
            self.search.advance(2)
            if not self.search.done:
                return Velocity()
            if self.search.reason != "planned":
                self.transition(MissionState.EXPLORING,self.search.reason)
                return Velocity()
            self.actions,self.action_index = self.search.actions,0
            self.explorer.stop()
            if not self.actions:
                self.confirmations = 0
                self.transition(MissionState.VERIFYING_OBJECT_POSITION,"checking_delivery_from_camera")
            else:
                self.begin_approach(pose)
            return Velocity()
        if self.state == MissionState.APPROACHING_OBJECT:
            if self.approach_revision != self.grid.revision:
                self.approach_revision = self.grid.revision
                view = semantic_grid(self.grid,self.objects.objects,target.id)
                mask = navigation_mask(view,self.config.radius,self.config.safety_margin)
                for waypoint in self.motion.path[self.motion.index:]:
                    try:
                        x,y = view.cell(*waypoint)
                    except ValueError:
                        return self.recover("approach_left_allocated_map")
                    if not mask[y,x] and math.dist((pose.x,pose.y),waypoint) > 0.06:
                        return self.recover("new_obstacle_on_approach")
            if age > 50:
                return self.recover("support_approach_timeout")
            self.support_distance = math.dist((pose.x,pose.y),self.actions[self.action_index].support)
            command = self.motion.update(pose,readings,dt)
            if self.motion.arrived:
                self.transition(MissionState.ALIGNING_FOR_PUSH,"aligning_with_push_direction")
            return command
        if self.state == MissionState.ALIGNING_FOR_PUSH:
            action = self.actions[self.action_index]
            heading = math.atan2(target.estimated_position[1]-pose.y,target.estimated_position[0]-pose.x)
            error = wrap(heading-pose.theta)
            if age > 8:
                return self.recover("alignment_or_camera_timeout")
            if abs(error) < 0.035 and time-target.timestamp < 0.3:
                self.best_error = math.dist(target.estimated_position,action.end)
                self.last_progress = time
                self.transition(MissionState.EXECUTING_PUSH,"controlled_contact_with_observed_block")
                return Velocity()
            return Velocity(0,max(-1.0,min(1.0,3*error)))
        if self.state == MissionState.EXECUTING_PUSH:
            action = self.actions[self.action_index]
            if time-target.timestamp > 0.4 or target.confidence < 0.75:
                return self.recover("block_observation_stale")
            view = semantic_grid(self.grid,self.objects.objects,target.id)
            if not disc_known_free(view,action.end,target.radius+0.005):
                return self.recover("new_obstacle_or_unknown_push_cell")
            error = math.dist(target.estimated_position,action.end)
            direction = action.direction
            remaining = ((action.end[0]-target.estimated_position[0])*direction[0]+
                         (action.end[1]-target.estimated_position[1])*direction[1])
            lateral = abs((target.estimated_position[0]-action.end[0])*direction[1] -
                          (target.estimated_position[1]-action.end[1])*direction[0])
            if remaining < 0.010 and error < 0.025:
                self.confirmations = 0
                self.last_confirmation = -1
                self.transition(MissionState.VERIFYING_OBJECT_POSITION,"checking_push_from_fresh_camera_frames")
                return Velocity()
            if error < self.best_error-0.003:
                self.best_error,self.last_progress = error,time
            if time-self.last_progress > 5 or age > 12:
                return self.recover("block_stuck_or_no_visual_progress")
            # Track the contact normal; no direct actuation of a block is possible.
            heading = math.atan2(target.estimated_position[1]-pose.y,target.estimated_position[0]-pose.x)
            angular_error = wrap(heading-pose.theta)
            if lateral > 0.025 or remaining < -0.015:
                return self.recover("block_deviated_from_push_corridor")
            self.contact_object = target
            speed = min(0.045,max(0.012,error*0.8)) if abs(angular_error) < 0.15 else 0
            return Velocity(speed,max(-0.7,min(0.7,3*angular_error)))
        if self.state == MissionState.VERIFYING_OBJECT_POSITION:
            desired = self.request.destination if not self.actions else self.actions[self.action_index].end
            if time-target.timestamp > 0.5:
                return self.look_for_target(pose,target,age)
            if target.timestamp > self.state_since+0.15 and target.timestamp > self.last_confirmation:
                self.last_confirmation = target.timestamp
                self.confirmations = self.confirmations+1 if math.dist(target.estimated_position,desired) < 0.025 else 0
            if self.confirmations >= 3:
                if self.actions:
                    self.pushes_done += 1
                if math.dist(target.estimated_position,self.request.destination) < 0.025:
                    self.transition(MissionState.MISSION_COMPLETED,"delivery_verified_by_three_camera_frames")
                else:
                    self.action_index += 1
                    if self.action_index >= len(self.actions):
                        self.replans += 1
                        self.transition(MissionState.REPLANNING,"residual_delivery_error")
                    else:
                        previous,next_action = self.actions[self.action_index-1],self.actions[self.action_index]
                        if previous.direction == next_action.direction:
                            self.best_error = math.dist(target.estimated_position,next_action.end)
                            self.last_progress = time
                            self.transition(MissionState.EXECUTING_PUSH,"continuing_push_line")
                        else:
                            self.replans += 1
                            self.transition(MissionState.REPOSITIONING,"release_contact_before_changing_direction")
            elif age > 3:
                return self.recover("delivery_not_confirmed")
            return Velocity()
        if self.state == MissionState.REPOSITIONING:
            separation = math.dist((pose.x,pose.y),target.estimated_position)
            if separation >= self.config.radius+target.radius+0.08:
                self.transition(MissionState.REPLANNING,"reposition_for_next_push_direction")
                return Velocity()
            if age > 5:
                return self.recover("cannot_release_contact_safely")
            return Velocity(-0.04,0)
        if self.state == MissionState.RECOVERING:
            if self.recoveries >= 4:
                self.transition(MissionState.MISSION_BLOCKED,self.reason+":recovery_limit")
                return Velocity()
            if age > 0.5 and time-target.timestamp < 0.3:
                self.replans += 1
                self.transition(MissionState.REPLANNING)
                return Velocity()
            return self.look_for_target(pose,target,age)
        return Velocity()

    def begin_approach(self,pose):
        self.motion.set_path(self.actions[self.action_index].robot_path)
        self.transition(MissionState.APPROACHING_OBJECT,"moving_to_reachable_support_pose")

    def recover(self,reason):
        self.recoveries += 1
        self.transition(MissionState.RECOVERING,reason)
        return Velocity()

    def look_for_target(self,pose,target,age):
        if age > 5:
            self.transition(MissionState.MISSION_BLOCKED,"cannot_reacquire_block")
            return Velocity()
        heading = math.atan2(target.estimated_position[1]-pose.y,target.estimated_position[0]-pose.x)
        return Velocity(0,max(-0.6,min(0.6,2*wrap(heading-pose.theta))))
