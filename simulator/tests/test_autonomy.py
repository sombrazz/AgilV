import ast
import csv
import math
from pathlib import Path
import numpy as np
import pytest
from robotics.config import RobotConfig
from robotics.models import Pose, SensorSpec, RangeReading, Echo, Velocity
from robotics.mapping import OccupancyGrid
from robotics.pathfinding import astar, navigation_mask, inflated_obstacles, path_is_valid
from robotics.exploration import frontier_groups
from robotics.motion_controller import safety_filter
from robotics.state_machine import AutonomousController, State
from simulation.engine import SimulationEngine


def test_mapping_unknown_invalid_and_no_echo_limits():
    grid = OccupancyGrid()
    pose = Pose(0.225,0.225)
    spec = SensorSpec("front",x=0,noise=0,maximum=0.4)
    assert grid.known_count == 0
    grid.update(pose,[RangeReading(spec,0,Echo.INVALID,None)])
    assert grid.known_count == 0
    grid.update(pose,[RangeReading(spec,0,Echo.NO_ECHO,0.4)])
    assert grid.classify()[4,8] == grid.FREE
    assert grid.classify()[4,15] == grid.UNKNOWN
    assert grid.classify()[15,4] == grid.UNKNOWN
    assert not np.any(grid.classify() == grid.OCCUPIED)
    assert np.max(np.hypot(grid.x[grid.observed]-pose.x,grid.y[grid.observed]-pose.y)) <= spec.maximum


def test_mapping_hit_arc_and_log_odds_clamp():
    grid = OccupancyGrid()
    spec = SensorSpec("front",x=0,noise=0,aperture=0.5)
    for _ in range(100):
        grid.update(Pose(0.225,0.225),[RangeReading(spec,0,Echo.HIT,0.4)])
    assert grid.classify()[4,8] == grid.FREE
    assert grid.classify()[4,12] == grid.OCCUPIED
    assert grid.classify()[4,16] == grid.UNKNOWN
    assert np.count_nonzero(grid.classify()[:,12] == grid.OCCUPIED) >= 3
    assert np.max(grid.log_odds) <= 4 and np.min(grid.log_odds) >= -4


def test_astar_optimality_detour_and_unreachable():
    walkable = np.ones((7,7),dtype=bool)
    path = astar(walkable,(0,0),(6,6))
    assert len(path) == 7
    assert sum(math.dist(a,b) for a,b in zip(path,path[1:])) == pytest.approx(6*math.sqrt(2))
    walkable[1:6,3] = False
    path = astar(walkable,(0,3),(6,3))
    assert path[0] == (0,3) and path[-1] == (6,3)
    assert all(walkable[y,x] for x,y in path)
    walkable[:,3] = False
    assert astar(walkable,(0,3),(6,3)) == []
    assert astar(walkable,(-1,0),(6,3)) == []


def test_no_diagonal_corner_cutting():
    walkable = np.array([[True,False],[False,True]])
    assert astar(walkable,(0,0),(1,1)) == []
    open_grid = np.ones((3,3),dtype=bool)
    path = [(0,0),(1,1),(2,2)]
    assert path_is_valid(open_grid,path)
    open_grid[0,1] = False
    assert not path_is_valid(open_grid,path)


def test_inflation_respects_chassis_and_unknown_space():
    grid = OccupancyGrid()
    grid.observed[:] = True
    grid.log_odds[:] = -2
    grid.log_odds[15,15] = 4
    mask = navigation_mask(grid,0.07,0.01)
    assert not mask[15,15] and not mask[15,16] and not mask[15,17]
    assert mask[15,20]
    assert not mask[0,10]
    grid.observed[10,10] = False
    assert not navigation_mask(grid,0.07,0.01)[10,10]


def test_frontiers_are_free_adjacent_to_unknown_and_connected():
    grid = OccupancyGrid(size=0.5)
    grid.observed[3:7,3:7] = True
    grid.log_odds[3:7,3:7] = -2
    groups = frontier_groups(grid)
    assert len(groups) == 1 and len(groups[0]) == 12
    assert (4,4) not in groups[0]
    assert (3,3) in groups[0]


def test_planner_and_autonomy_have_no_ground_truth_dependency():
    # Architecture regression guard, including imports added to helper modules.
    root = Path(__file__).resolve().parents[1]/"robotics"
    for source in root.glob("*.py"):
        tree = ast.parse(source.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node,ast.Import):
                modules = [n.name for n in node.names]
            elif isinstance(node,ast.ImportFrom):
                modules = [node.module or ""]
            else:
                continue
            assert all(not m.startswith(("simulation","pygame","hardware.simulated")) for m in modules), source
    # Same internal map => same route independently of external world mutations.
    engine = SimulationEngine(RobotConfig(),"empty")
    grid = engine.robot.grid
    grid.observed[:] = True
    grid.log_odds[:] = -2
    mask = navigation_mask(grid,engine.config.radius,0.01)
    before = astar(mask,(4,4),(20,20))
    from simulation.world import Obstacle
    engine.world.add(Obstacle("circle",0.8,0.8,radius=0.2))
    after = astar(navigation_mask(grid,engine.config.radius,0.01),(4,4),(20,20))
    assert before == after


def test_safe_stop_for_hit_stale_missing_invalid_and_reverse():
    cfg = RobotConfig()
    spec = cfg.sensors[0]
    command = Velocity(0.18,0)
    for readings in ([],[RangeReading(spec,0,Echo.INVALID,None)],
                     [RangeReading(spec,0,Echo.HIT,0.025)],
                     [RangeReading(spec,-10,Echo.NO_ECHO,spec.maximum)]):
        safe, stopped = safety_filter(command,readings,cfg,0)
        assert stopped and safe.linear == 0
    good = [RangeReading(spec,0,Echo.NO_ECHO,spec.maximum)]
    assert safety_filter(command,good,cfg,0)[0] == command
    assert safety_filter(Velocity(-0.1,0),good,cfg,0)[1]
    assert safety_filter(Velocity(0,1),[],cfg,0)[0].angular == 1


def test_termination_distinguishes_unreachable_from_full_mapping():
    grid = OccupancyGrid()
    controller = AutonomousController(grid,RobotConfig())
    controller.explorer.scanned = [(0.225,0.225)]
    controller.transition(State.SELECTING_FRONTIER)
    controller.update(Pose(0.225,0.225),[],0.02)
    assert controller.state == State.COMPLETED
    assert grid.known_count == 0
    assert controller.reason == "no_frontiers"


@pytest.mark.parametrize("scenario,minimum",[("empty",90),("static",65),("complex",45)])
def test_end_to_end_sensor_driven_exploration(scenario,minimum):
    cfg = RobotConfig.load(Path(__file__).resolve().parents[1]/"config/robot.json")
    engine = SimulationEngine(cfg,scenario)
    result = engine.run_headless(180)
    assert result["state"] == "COMPLETED", result
    assert not result["timed_out"]
    assert result["explored_percent"] >= minimum
    assert result["distance_m"] > 0.8
    assert result["collisions"] == 0
    assert result["position_error_m"] < 0.01
    states = {state for _,state in engine.robot.controller.history}
    assert {"SCANNING","MAPPING","PLANNING","NAVIGATING"} <= states


def test_encoder_slip_demonstrates_uncompensated_drift():
    cfg = RobotConfig(slip_left=0.8,slip_right=0.8)
    engine = SimulationEngine(cfg,"empty")
    engine.manual_mode = True
    engine.manual_command = Velocity(0.1,0)
    for _ in range(150):
        engine.step()
    assert engine.telemetry()["position_error_m"] > 0.04
    assert engine.robot.odometry.pose.x > engine.physics.pose.x


def test_new_obstacle_triggers_replanning():
    grid = OccupancyGrid()
    grid.observed[:] = True
    grid.log_odds[:] = -2
    controller = AutonomousController(grid,RobotConfig())
    controller.goal = (20,20)
    controller.transition(State.PLANNING)
    pose = Pose(0.225,0.225)
    controller.update(pose,[],0.02)
    assert controller.state == State.NAVIGATING
    grid.log_odds[10,10] = 4
    grid.revision += 1
    assert controller.update(pose,[],0.02) == Velocity()
    assert controller.state == State.REPLANNING and controller.replans == 1


def test_failed_sensors_produce_explicit_error():
    from dataclasses import replace
    cfg = RobotConfig()
    cfg.sensors = [replace(s,invalid_probability=1) for s in cfg.sensors]
    result = SimulationEngine(cfg).run_headless(20)
    assert result["state"] == "ERROR"
    assert result["reason"] == "no_valid_mapping_measurements"
    assert result["known_cells"] == 0
    assert result["collisions"] == 0


def test_determinism_with_noise_and_export(tmp_path):
    cfg = RobotConfig(motor_noise=0.04,encoder_noise=0.2,lost_pulse_probability=0.03)
    a,b = SimulationEngine(cfg),SimulationEngine(cfg)
    a.start(); b.start()
    for _ in range(200):
        a.step(); b.step()
    assert a.telemetry() == b.telemetry()
    np.testing.assert_array_equal(a.robot.grid.log_odds,b.robot.grid.log_odds)
    a.export_csv(tmp_path/"telemetry.csv")
    with (tmp_path/"telemetry.csv").open(encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == len(a.records)
    assert "sensor_front_status" in rows[0]
