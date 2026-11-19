"""Reusable robot stack: measured inputs in, wheel-speed commands out."""
from robotics.kinematics import velocity_to_wheels
from robotics.mapping import OccupancyGrid, ExpandingOccupancyGrid, MapLimitError
from robotics.odometry import Odometry
from robotics.state_machine import AutonomousController
from robotics.motion_controller import safety_filter
from robotics.models import Velocity, Pose
from robotics.state_machine import State
from perception.object_map import ObjectMap
from robotics.missions import MissionController
from robotics.models import Echo,sensor_pose,wrap
from dataclasses import replace
import math


class Robot:
    def __init__(self, config, initial_pose=None, arena_size=1.5, mode="classic"):
        self.config = config
        self.mode = mode
        initial_pose = initial_pose if mode == "classic" else Pose(0,0,0)
        self.odometry = Odometry(initial_pose, config.wheel_radius * config.odometry_radius_scale,
                                 config.track_width * config.odometry_track_scale,
                                 config.ticks_per_revolution)
        self.grid = (OccupancyGrid(arena_size, config.resolution) if mode == "classic" else
                     ExpandingOccupancyGrid(config.resolution,config.map_initial_cells,config.map_max_cells))
        self.controller = AutonomousController(self.grid, config)
        self.readings = {}
        self.emergency_stop = False
        self.command = Velocity()
        self.objects = ObjectMap(config.camera)
        self.mission = MissionController(self.grid,self.objects,self.controller,config)

    def observe(self, left_count, right_count, samples, dt, visual_observations=(),drive_feedback=None):
        self.odometry.update(left_count, right_count, dt)
        self.objects.update(self.odometry.pose,visual_observations)
        self.grid.dynamic_obstacles = list(self.objects.objects.values())
        map_samples = []
        for reading in samples:
            associated = False
            if reading.status == Echo.HIT:
                origin = sensor_pose(self.odometry.pose,reading.sensor)
                for obj in self.objects.objects.values():
                    if reading.timestamp-obj.timestamp > 1.0:
                        continue
                    dx,dy = obj.estimated_position[0]-origin.x,obj.estimated_position[1]-origin.y
                    distance = math.hypot(dx,dy)
                    bearing = abs(wrap(math.atan2(dy,dx)-origin.theta))
                    if bearing <= reading.sensor.aperture/2+math.asin(min(1,obj.radius/max(distance,1e-9))) and abs(reading.distance-(distance-obj.radius)) < 0.02:
                        associated = True
                        break
            map_samples.append(replace(reading,status=Echo.MOVABLE) if associated else reading)
        try:
            self.grid.update(self.odometry.pose, map_samples)
        except MapLimitError:
            self.controller.transition(State.ERROR,"map_memory_limit")
        self.readings.update({r.sensor.name: r for r in samples})
        if drive_feedback and drive_feedback.overloaded and self.mission.active and not self.mission.terminal:
            from robotics.missions import MissionState
            self.mission.transition(MissionState.MISSION_BLOCKED,"drive_overload_localization_uncertain")

    def control(self, dt, time, manual: Velocity | None = None):
        readings = list(self.readings.values())
        auto = (self.mission.update(self.odometry.pose,readings,dt,time) if self.mission.active and manual is None
                else self.controller.update(self.odometry.pose, readings, dt))
        command = auto if manual is None else manual
        command = Velocity(max(-self.config.max_speed, min(self.config.max_speed, command.linear)),
                           max(-self.config.max_angular, min(self.config.max_angular, command.angular)))
        self.command, self.emergency_stop = safety_filter(command, readings, self.config, time,
                                                         self.odometry.velocity.linear,
                                                         self.mission.contact_object if manual is None else None,
                                                         self.odometry.pose)
        left, right = velocity_to_wheels(self.command, self.config.wheel_radius, self.config.track_width)
        maximum = self.config.max_speed / self.config.wheel_radius
        scale = max(1.0, abs(left) / maximum, abs(right) / maximum)
        return left / scale, right / scale
