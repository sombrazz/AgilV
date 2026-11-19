import math
import numpy as np
import pytest
from robotics.frames import LocalFrame,operator_to_metric,metric_to_operator,operator_to_navigation
from robotics.models import Pose,SensorSpec,RangeReading,Echo
from robotics.mapping import ExpandingOccupancyGrid,MapLimitError
from robotics.config import RobotConfig
from simulation.engine import SimulationEngine
from simulation.world import World


def test_local_frame_rotation_and_inverse():
    frame = LocalFrame(Pose(1.2,0.8,math.pi/2))
    assert frame.to_local(frame.origin) == Pose(0,0,0)
    p = frame.to_local(Pose(0.9,1.25,math.pi))
    assert (p.x,p.y,p.theta) == pytest.approx((0.45,0.3,math.pi/2))
    q = frame.to_global(p)
    assert (q.x,q.y) == pytest.approx((0.9,1.25))


def test_signed_operator_cells_and_ties():
    assert operator_to_metric(3,7) == pytest.approx((0.45,1.05))
    for x in range(-10,11):
        for y in range(-10,11):
            assert metric_to_operator(*operator_to_metric(x,y)) == (x,y)
    assert metric_to_operator(-0.075,0.075) == (0,1)
    assert metric_to_operator(-0.076,0.074) == (-1,0)
    grid = ExpandingOccupancyGrid()
    assert grid.center(operator_to_navigation(grid,-1,1)) == pytest.approx((-0.15,0.15))


def test_expansion_preserves_evidence_and_timestamps():
    grid = ExpandingOccupancyGrid()
    p = Pose(0,0)
    grid.update(p,[RangeReading(SensorSpec("front",x=0,noise=0),2,Echo.NO_ECHO,0.65)])
    col,row = grid.cell(0.2,0)
    old = grid.log_odds[row,col]
    assert old < 0 and grid.last_update[row,col] == 2
    grid.ensure_bounds(-1.2,-1.1,1.2,1.1)
    col,row = grid.cell(0.2,0)
    assert grid.log_odds[row,col] == old
    assert grid.last_update[row,col] == 2
    col,row = grid.cell(-0.9,-0.9)
    assert grid.classify()[row,col] == grid.UNKNOWN
    assert grid.layout_revision >= 2
    with pytest.raises(MapLimitError):
        grid.ensure_bounds(-100,-100,100,100)


def test_unknown_mode_does_not_receive_room_geometry():
    a = SimulationEngine(RobotConfig(),world=World(2,Pose(0.8,0.8,1.2)),mode="unknown")
    b = SimulationEngine(RobotConfig(),world=World(8,Pose(3,3,-1)),mode="unknown")
    assert a.robot.odometry.pose == b.robot.odometry.pose == Pose(0,0,0)
    assert a.robot.grid.n == b.robot.grid.n == 11
    np.testing.assert_array_equal(a.robot.grid.log_odds,b.robot.grid.log_odds)
    a.start()
    for _ in range(100):
        a.step()
    assert a.robot.grid.n > 11
    assert a.telemetry()["position_error_m"] < 0.01
    a.place_robot(Pose(1,1,2))
    assert a.robot.odometry.pose == Pose(0,0,0)
    assert a.robot.grid.known_count == 0
