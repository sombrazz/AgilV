import math
import numpy as np
import pytest
from robotics.config import RobotConfig
from robotics.coordinates import grid_to_world, world_to_grid, chess_to_world, world_to_chess
from robotics.kinematics import integrate, wheels_to_velocity, velocity_to_wheels
from robotics.models import Pose, Velocity, SensorSpec, Echo
from robotics.odometry import Odometry
from hardware.simulated_encoders import SimulatedEncoder
from hardware.simulated_motors import PID, SimulatedMotor
from hardware.simulated_ultrasonic import SimulatedUltrasonic
from simulation.physics import RobotPhysics
from simulation.world import World, Obstacle
from simulation.engine import SimulationEngine


def test_metric_grid_roundtrip():
    for row in range(30):
        for col in range(30):
            assert world_to_grid(*grid_to_world(col, row)) == (col, row)
    for x, y in ((-0.01,0), (1.5,0), (0,float("nan"))):
        with pytest.raises(ValueError):
            world_to_grid(x, y)


def test_board_roundtrip_and_centers():
    assert chess_to_world("A1") == pytest.approx((0.15,0.15))
    assert chess_to_world("E5") == pytest.approx((1.35,1.35))
    for col in "ABCDE":
        for row in "12345":
            assert world_to_chess(*chess_to_world(col+row)) == col+row
    with pytest.raises(ValueError):
        chess_to_world("F0")


def test_differential_straight_rotation_and_arc():
    assert wheels_to_velocity(4,4,0.025,0.1) == Velocity(0.1,0)
    assert wheels_to_velocity(-2,2,0.025,0.1) == Velocity(0,1)
    assert velocity_to_wheels(Velocity(0.1,0),0.025,0.1) == (4,4)
    pose = integrate(Pose(0,0), math.pi/2, math.pi/2)
    assert (pose.x,pose.y,pose.theta) == pytest.approx((1,1,math.pi/2))
    assert integrate(Pose(1,1),-0.2,0).x == pytest.approx(0.8)


def test_encoder_signed_discrete_counts_and_loss():
    encoder = SimulatedEncoder(1440,np.random.default_rng(1))
    for _ in range(100):
        encoder.update(2*math.pi/100)
    assert abs(encoder.read()-1440) <= 1
    encoder.update(-math.pi)
    assert abs(encoder.read()-720) <= 1
    lost = SimulatedEncoder(1440,np.random.default_rng(1),lost_probability=1)
    lost.update(math.pi)
    assert lost.read() == 0


def test_odometry_only_counts():
    odom = Odometry(Pose(0,0),0.025,0.1,1440)
    odom.update(1440,1440,1)
    assert odom.pose.x == pytest.approx(2*math.pi*0.025)
    assert odom.pose.y == 0
    odom.update(1080,1800,1)
    assert odom.pose.theta == pytest.approx(math.pi/4)
    assert odom.distance == pytest.approx(2*math.pi*0.025)


def test_motor_acceleration_limits_and_pid_antiwindup():
    motor = SimulatedMotor(8,10,0.1,0.95,0,np.random.default_rng(1))
    motor.set_speed(100)
    previous = 0
    for _ in range(100):
        motor.update(0.02,motor.speed)
        assert abs(motor.speed-previous) <= 0.200001
        assert abs(motor.speed) <= 8
        previous = motor.speed
    assert motor.speed > 6
    pid = PID()
    for _ in range(10000):
        assert pid.update(100,0,0.02) == 1
    assert pid.integral == 0
    assert pid.update(-100,0,0.02) == -1


def test_ultrasonic_cone_obstacles_no_echo_invalid_and_frequency():
    world = World()
    world.add(Obstacle("rectangle",0.7,0.15,0.1,0.2))
    spec = SensorSpec("test",x=0,noise=0,maximum=1)
    sensor = SimulatedUltrasonic(spec,np.random.default_rng(1))
    reading = sensor.sample(0,Pose(0.2,0.25),world)
    assert reading.status == Echo.HIT
    assert reading.distance == pytest.approx(0.5)
    assert sensor.sample(0.01,Pose(0.2,0.25),world) is None
    assert len(sensor.debug_rays) == 9
    short = SimulatedUltrasonic(SensorSpec("short",x=0,maximum=0.1,noise=0),np.random.default_rng(1))
    assert short.sample(0,Pose(0.2,0.25),world).status == Echo.NO_ECHO
    bad = SimulatedUltrasonic(SensorSpec("bad",invalid_probability=1),np.random.default_rng(1))
    assert bad.sample(0,Pose(0.2,0.25),world).status == Echo.INVALID


@pytest.mark.parametrize("obstacle", [Obstacle("rectangle",0.5,0.1,0.01,0.3), Obstacle("circle",0.6,0.225,radius=0.08)])
def test_swept_collision_cannot_tunnel(obstacle):
    world = World()
    world.add(obstacle)
    physics = RobotPhysics(world.start,RobotConfig())
    physics.update(100,100,1,world)
    assert physics.collision
    assert not world.collides(physics.pose.x,physics.pose.y,physics.config.radius)
    assert physics.pose.x < 0.5


def test_world_walls_and_start_validation(tmp_path):
    world = World()
    with pytest.raises(ValueError):
        world.add(Obstacle("circle",world.start.x,world.start.y,radius=0.1))
    world.add(Obstacle("circle",1,1,radius=0.1))
    world.save(tmp_path / "world.json")
    assert World.load(tmp_path / "world.json").to_dict() == world.to_dict()
    physics = RobotPhysics(world.start,RobotConfig())
    physics.update(-100,-100,1,world)
    assert physics.pose.x >= physics.config.radius


def test_engine_reset_and_fixed_timestep():
    engine = SimulationEngine(RobotConfig(),"empty")
    engine.start()
    engine.advance(0.2)
    assert engine.steps == 10
    engine.paused = True
    engine.advance(10)
    assert engine.steps == 10
    engine.reset()
    assert engine.time == 0 and engine.robot.grid.known_count == 0
    assert engine.encoders[0].read() == 0
    assert engine.robot.controller.state.value == "IDLE"
    a,b = SimulationEngine(RobotConfig()),SimulationEngine(RobotConfig())
    a.start(); b.start()
    for _ in range(20):
        a.advance(0.05)
    for _ in range(10):
        b.advance(0.1)
    assert a.steps == b.steps == 50
    assert a.physics.pose == b.physics.pose
    np.testing.assert_array_equal(a.robot.grid.log_odds,b.robot.grid.log_odds)
