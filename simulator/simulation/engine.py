import copy
import csv
import math
from pathlib import Path
import numpy as np
from hardware.simulated_motors import SimulatedMotor
from hardware.simulated_encoders import SimulatedEncoder
from hardware.simulated_ultrasonic import SimulatedUltrasonic
from hardware.simulated_camera import SimulatedCamera
from hardware.simulated_drive_feedback import SimulatedDriveFeedback
from robotics.models import Velocity
from robotics.robot import Robot
from robotics.state_machine import State
from robotics.frames import LocalFrame
from robotics.models import Pose,SensorSpec
from robotics.missions import MissionRequest
from simulation.physics import RobotPhysics
from simulation.scenarios import create_scenario


class SimulationEngine:
    def __init__(self, config, scenario="static", world=None, mode="classic"):
        config.validate()
        self.config = copy.deepcopy(config)
        self.scenario = scenario
        if mode not in ("classic","unknown","mission"):
            raise ValueError("Invalid operating mode")
        self.mode = mode
        self._initial_world = copy.deepcopy(world or create_scenario(scenario, config.radius))
        self.reset()

    def reset(self):
        cfg = copy.deepcopy(self.config)
        if self.mode != "classic" and cfg.mission_rear_sensor and not any(abs(abs(s.angle)-math.pi)<0.2 for s in cfg.sensors):
            cfg.sensors.append(SensorSpec("rear",x=-0.045,angle=math.pi))
        self.world = copy.deepcopy(self._initial_world)
        self.world.robot_radius = cfg.radius
        if self.world.collides(self.world.start.x, self.world.start.y, cfg.radius):
            raise ValueError("Robot does not fit at scenario start")
        self.physics = RobotPhysics(self.world.start, cfg)
        self.frame = LocalFrame(self.world.start)
        self.robot = (Robot(cfg,self.world.start,self.world.size) if self.mode == "classic"
                      else Robot(cfg,mode=self.mode))
        streams = [np.random.default_rng(seed) for seed in np.random.SeedSequence(cfg.seed).spawn(4+len(cfg.sensors))]
        args = (cfg.max_speed/cfg.wheel_radius, cfg.max_acceleration/cfg.wheel_radius, cfg.motor_tau)
        self.motors = [SimulatedMotor(*args, gain, cfg.motor_noise, rng)
                       for gain, rng in zip((cfg.left_gain, cfg.right_gain), streams[:2])]
        self.encoders = [SimulatedEncoder(cfg.ticks_per_revolution, rng, cfg.encoder_noise, cfg.lost_pulse_probability)
                         for rng in streams[2:4]]
        self.sensors = [SimulatedUltrasonic(spec, rng) for spec, rng in zip(cfg.sensors, streams[4:])]
        self.camera = SimulatedCamera(cfg.camera,np.random.default_rng(np.random.SeedSequence([cfg.seed,9182])))
        self.drive_feedback = SimulatedDriveFeedback()
        self.time = self.accumulator = self.next_record = 0.0
        self.steps = 0
        self.speed = 1.0
        self.paused = self.manual_mode = False
        self.manual_command = Velocity()
        self.true_trail = [(self.world.start.x, self.world.start.y)]
        self.estimated_trail = [(self.robot.odometry.pose.x,self.robot.odometry.pose.y)]
        self.records = []
        self.pending_events = copy.deepcopy(self.world.events)
        self.event_log = []

    def select_scenario(self, scenario):
        self.scenario = scenario
        self._initial_world = create_scenario(scenario, self.config.radius)
        self.reset()

    def load_world(self, world):
        self._initial_world = copy.deepcopy(world)
        self.scenario = world.name
        self.reset()

    def set_mode(self,mode):
        if mode not in ("classic","unknown","mission"):
            raise ValueError("Invalid mode")
        self.mode = mode
        self.reset()

    def place_robot(self,pose):
        if self.world.collides(pose.x,pose.y,self.config.radius):
            raise ValueError("Robot placement overlaps physical geometry")
        self._initial_world = copy.deepcopy(self.world)
        self._initial_world.start = pose
        self.reset()

    def start(self):
        self.manual_mode = False
        if self.robot.mission.active:
            self.robot.mission.cancel()
        self.robot.controller.start()

    def start_mission(self,color="blue",shape="square",x=4,y=0):
        if self.mode == "classic":
            self.set_mode("mission")
        self.mode = self.robot.mode = "mission"
        self.manual_mode = False
        self.robot.mission.start(MissionRequest(color,shape,x,y),self.time)

    def cancel_mission(self):
        self.robot.mission.cancel()

    def resume_exploration(self):
        self.robot.mission.cancel()
        self.mode = self.robot.mode = "unknown"
        self.start()

    def toggle_manual(self):
        self.manual_mode = not self.manual_mode
        self.manual_command = Velocity()
        if self.manual_mode:
            self.robot.mission.cancel()
            self.robot.controller.stop()
        else:
            self.start()

    def step(self):
        if self.paused:
            return
        dt = self.config.timestep
        rotations = [motor.update(dt, measured) for motor, measured in zip(self.motors, self.robot.odometry.wheel_speeds)]
        self.physics.update(*rotations, dt, self.world)
        for encoder, rotation in zip(self.encoders, rotations):
            encoder.update(rotation)
        self.steps += 1
        self.time = self.steps * dt
        from simulation.world import Obstacle
        for event in list(self.pending_events):
            if self.time >= event["time"]:
                try:
                    self.world.add(Obstacle(**event["obstacle"]),self.physics.pose)
                    self.event_log.append((self.time,"obstacle_added"))
                except ValueError as exc:
                    self.event_log.append((self.time,"event_rejected:"+str(exc)))
                self.pending_events.remove(event)
        samples = []
        for sensor in self.sensors:
            reading = sensor.sample(self.time, self.physics.pose, self.world)
            if reading is not None:
                samples.append(reading)
        observations = self.camera.sample(self.time,self.physics.pose,self.world)
        feedback = self.drive_feedback.sample(self.time,dt,self.physics.collision)
        self.robot.observe(*(e.read() for e in self.encoders), samples, dt, observations or (),feedback)
        speeds = self.robot.control(dt, self.time, self.manual_command if self.manual_mode else None)
        for motor, speed in zip(self.motors, speeds):
            motor.set_speed(speed)
        if self.time + 1e-9 >= self.next_record:
            self.next_record = self.time + 0.2
            self.records.append(self.telemetry())
            self.true_trail.append((self.physics.pose.x, self.physics.pose.y))
            self.estimated_trail.append((self.robot.odometry.pose.x, self.robot.odometry.pose.y))

    def advance(self, elapsed):
        if elapsed < 0:
            raise ValueError("Elapsed time cannot be negative")
        if self.paused:
            return
        self.accumulator += elapsed * self.speed
        while self.accumulator + 1e-12 >= self.config.timestep:
            self.step()
            self.accumulator -= self.config.timestep

    def telemetry(self):
        truth, odom = self.physics.pose, self.robot.odometry
        reference = truth if self.mode == "classic" else self.frame.to_local(truth)
        controller = self.robot.controller
        result = {
            "time_s": self.time, "state": controller.state.value, "reason": controller.reason,
            "true_x_m": truth.x, "true_y_m": truth.y, "true_theta_rad": truth.theta,
            "estimated_x_m": odom.pose.x, "estimated_y_m": odom.pose.y, "estimated_theta_rad": odom.pose.theta,
            "position_error_m": math.hypot(reference.x-odom.pose.x, reference.y-odom.pose.y),
            "mode": self.mode,
            "linear_m_s": odom.velocity.linear, "angular_rad_s": odom.velocity.angular,
            "left_rad_s": self.motors[0].speed, "right_rad_s": self.motors[1].speed,
            "left_ticks": self.encoders[0].read(), "right_ticks": self.encoders[1].read(),
            "known_cells": self.robot.grid.known_count,
            "explored_percent": 100*self.robot.grid.known_count/self.robot.grid.n**2,
            "distance_m": odom.distance, "goal": str(controller.goal),
            "collisions": self.physics.collision_count, "replans": controller.replans,
            "goals_reached": controller.goals_reached, "emergency_stop": self.robot.emergency_stop,
        }
        for spec in self.robot.config.sensors:
            r = self.robot.readings.get(spec.name)
            result[f"sensor_{spec.name}_m"] = r.distance if r else None
            result[f"sensor_{spec.name}_status"] = r.status.value if r else "pending"
        mission = self.robot.mission
        target = mission.target
        from robotics.frames import metric_to_operator
        result.update(mission_state=mission.state.value,mission_reason=mission.reason,
                      operator_position=str(metric_to_operator(odom.pose.x,odom.pose.y)),
                      detected_objects=len(self.robot.objects.objects),
                      target_position=str(target.estimated_position) if target else "",
                      target_confidence=target.confidence if target else 0,
                      destination=str(mission.request.destination) if mission.request else "",
                      pushes_planned=len(mission.actions),pushes_done=mission.pushes_done,
                      mission_replans=mission.replans,support_distance_m=mission.support_distance,
                      map_side_cells=self.robot.grid.n)
        return result

    def export_csv(self, path):
        rows = self.records or [self.telemetry()]
        with Path(path).open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
            writer.writeheader()
            writer.writerows(rows)

    def run_headless(self, seconds=300, mission=None):
        if mission:
            self.start_mission(mission.color,mission.shape,mission.x,mission.y)
        else:
            self.start()
        for _ in range(math.ceil(seconds / self.config.timestep)):
            self.step()
            terminal = self.robot.mission.terminal if mission else self.robot.controller.state in (State.COMPLETED, State.ERROR)
            if terminal:
                # Let real motor dynamics settle after the stop command.
                for _ in range(math.ceil(0.5 / self.config.timestep)):
                    self.step()
                break
        result = self.telemetry()
        result["timed_out"] = not (self.robot.mission.terminal if mission else self.robot.controller.state in (State.COMPLETED, State.ERROR))
        return result
