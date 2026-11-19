import ast
from dataclasses import replace
import math
from pathlib import Path
import pytest
from robotics.config import RobotConfig
from robotics.models import Pose,Velocity,SensorSpec,RangeReading,Echo
from robotics.missions import MissionRequest,MissionState
from robotics.motion_controller import safety_filter
from perception.detector_interface import DetectedObject
from perception.observations import VisualObservation
from simulation.engine import SimulationEngine

ROOT = Path(__file__).resolve().parents[1]


def engine_for(scenario="room_simple",seed=42):
    config = RobotConfig.load(ROOT/"config/robot.json")
    config.seed = seed
    return SimulationEngine(config,scenario,mode="mission")


@pytest.mark.parametrize("scenario,destination",[("room_simple",(4,0)),("room_hidden",(5,2)),
    ("room_unknown_goal",(8,0)),("room_negative",(2,-2))])
def test_end_to_end_delivery_is_physically_true_and_visually_verified(scenario,destination):
    engine = engine_for(scenario)
    result = engine.run_headless(180,MissionRequest("blue","square",*destination))
    assert result["mission_state"] == "MISSION_COMPLETED",result
    assert result["mission_reason"] == "delivery_verified_by_three_camera_frames"
    assert not result["timed_out"] and result["collisions"] == 0
    block = engine.world.blocks[0]
    # Ground truth is allowed only in this independent test oracle.
    actual = engine.frame.to_local(Pose(block.x,block.y))
    desired = engine.robot.mission.request.destination
    assert math.dist((actual.x,actual.y),desired) < 0.025
    assert block.distance_moved > 0.10
    assert engine.robot.mission.confirmations >= 3
    assert engine.robot.mission.target.timestamp > engine.robot.mission.started
    states = {s for _,s,_ in engine.robot.mission.history}
    assert {"EXPLORING","APPROACHING_OBJECT","EXECUTING_PUSH","VERIFYING_OBJECT_POSITION"} <= states
    assert engine.robot.grid.n > engine.config.map_initial_cells


@pytest.mark.parametrize("seed",[1,7])
def test_simple_mission_different_seeds(seed):
    engine = engine_for(seed=seed)
    assert engine.run_headless(120,MissionRequest("blue","square",4,0))["mission_state"] == "MISSION_COMPLETED"


def test_new_hidden_obstacle_never_produces_false_delivery():
    engine = engine_for("room_replan")
    result = engine.run_headless(180,MissionRequest("blue","square",4,0))
    assert engine.event_log == [(15.0,"obstacle_added")]
    assert result["mission_state"] == "MISSION_BLOCKED"
    assert result["mission_reason"] == "drive_overload_localization_uncertain"
    block = engine.world.blocks[0]
    assert block.x+block.radius <= 1.020001
    assert not engine.world.collides(block.x,block.y,block.radius,ignore_block=block.id)
    assert not result["timed_out"]


def test_corner_blocked_with_explicit_reason_and_no_infinite_loop():
    engine = engine_for("room_impossible")
    result = engine.run_headless(180,MissionRequest("blue","square",4,0))
    assert result["mission_state"] == "MISSION_BLOCKED"
    assert "no_push_route_or_support_access" in result["mission_reason"]
    assert result["pushes_done"] == 0 and not result["timed_out"]


def test_absent_object_exhausts_search_without_success():
    engine = engine_for()
    result = engine.run_headless(180,MissionRequest("red","circle",4,0))
    assert result["mission_state"] == "MISSION_BLOCKED"
    assert result["mission_reason"] == "object_not_found_no_search_frontiers"


def test_cancel_resume_and_reset_mission():
    engine = engine_for()
    engine.start_mission()
    for _ in range(50):
        engine.step()
    assert engine.robot.mission.active
    engine.cancel_mission()
    assert not engine.robot.mission.active
    assert engine.robot.control(0.02,engine.time) == (0,0)
    engine.resume_exploration()
    assert engine.mode == "unknown"
    assert engine.robot.controller.state.value == "SCANNING"
    engine.reset()
    assert engine.robot.odometry.pose == Pose(0,0,0)
    assert not engine.robot.objects.objects and not engine.robot.mission.active


def test_fresh_camera_frames_required_for_success():
    engine = engine_for()
    mission = engine.robot.mission
    mission.start(MissionRequest("blue","square",4,0),0)
    mission.target_id = "b"
    mission.transition(MissionState.VERIFYING_OBJECT_POSITION)
    engine.robot.objects.objects["b"] = DetectedObject("b","blue","square",(0.6,0),0.95,(0.07,0.07),timestamp=0)
    for time in (0.2,0.3,0.4):
        mission.update(Pose(0,0),[],0.1,time)
    assert mission.state != MissionState.MISSION_COMPLETED
    for time in (0.5,0.6,0.7):
        engine.robot.objects.objects["b"] = replace(mission.target,timestamp=time)
        mission.update(Pose(0,0),[],0.1,time)
    assert mission.state == MissionState.MISSION_COMPLETED


def test_contact_exception_never_ignores_unrelated_or_stale_echo():
    cfg = RobotConfig()
    target = DetectedObject("b","blue","square",(0.12,0),0.96,(0.07,0.07),timestamp=1)
    spec = cfg.sensors[0]
    expected = 0.12-spec.x-target.radius
    good = RangeReading(spec,1,Echo.HIT,expected)
    assert not safety_filter(Velocity(0.04,0),[good],cfg,1,contact_object=target,pose=Pose(0,0))[1]
    obstruction = replace(good,distance=0.015)
    assert safety_filter(Velocity(0.04,0),[obstruction],cfg,1,contact_object=target,pose=Pose(0,0))[1]
    assert safety_filter(Velocity(0.04,0),[good],cfg,2,contact_object=target,pose=Pose(0,0))[1]


def test_approach_replans_when_new_evidence_blocks_route():
    engine = engine_for()
    engine.start_mission()
    for _ in range(3000):
        engine.step()
        if engine.robot.mission.state == MissionState.APPROACHING_OBJECT:
            break
    mission = engine.robot.mission
    assert mission.state == MissionState.APPROACHING_OBJECT
    waypoint = mission.motion.path[-1]
    x,y = engine.robot.grid.cell(*waypoint)
    engine.robot.grid.log_odds[y,x] = 4
    engine.robot.grid.observed[y,x] = True
    engine.robot.grid.revision += 1
    command = mission.update(engine.robot.odometry.pose,list(engine.robot.readings.values()),0.02,engine.time+0.02)
    assert command == Velocity()
    assert mission.state == MissionState.RECOVERING
    assert mission.reason == "new_obstacle_on_approach"


def test_autonomy_and_perception_do_not_import_simulation_or_graphics():
    for folder in ("robotics","perception"):
        for path in (ROOT/folder).glob("*.py"):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                names = [n.name for n in node.names] if isinstance(node,ast.Import) else [node.module or ""] if isinstance(node,ast.ImportFrom) else []
                assert all(not n.startswith(("simulation","pygame","hardware.simulated")) for n in names),path


def test_mission_and_map_limits_stop_safely():
    cfg = RobotConfig(map_max_cells=11)
    engine = SimulationEngine(cfg,"room_simple",mode="mission")
    result = engine.run_headless(5,MissionRequest("blue","square",4,0))
    assert result["mission_state"] == "MISSION_FAILED"
    assert result["mission_reason"] == "map_memory_limit"
    cfg = RobotConfig(mission_time_limit=0.5)
    result = SimulationEngine(cfg,"room_simple",mode="mission").run_headless(2,MissionRequest("blue","square",4,0))
    assert result["mission_state"] == "MISSION_BLOCKED"
    assert result["mission_reason"] == "mission_time_budget_exhausted"
