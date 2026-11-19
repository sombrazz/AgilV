import math
import numpy as np
import pytest
from perception.observations import CameraSpec,VisualObservation
from perception.object_map import ObjectMap
from hardware.simulated_camera import SimulatedCamera
from robotics.models import Pose
from robotics.config import RobotConfig
from simulation.world import World,Obstacle
from simulation.blocks import Block
from simulation.physics import RobotPhysics


def test_camera_visibility_occlusion_and_rate():
    world = World(2,Pose(0.3,0.5))
    world.add_block(Block("blue1","blue","square",0.8,0.5))
    camera = SimulatedCamera(CameraSpec(range_noise=0,bearing_noise=0),np.random.default_rng(1))
    observations = camera.sample(0,world.start,world)
    assert observations[0].distance == pytest.approx(0.475)
    assert not hasattr(observations[0],"x")
    assert camera.sample(0.01,world.start,world) is None
    assert camera.sample(1,Pose(0.3,0.5,math.pi),world) == []
    world.add(Obstacle("rectangle",0.55,0.35,0.05,0.3))
    assert camera.sample(2,world.start,world) == []


def test_perception_uses_estimated_pose_and_rejects_weak_labels():
    objects = ObjectMap(CameraSpec(x=0,range_noise=0,bearing_noise=0))
    obs = VisualObservation("b","blue","square",0,0.45,0.95,(0.07,0.07),1)
    objects.update(Pose(-0.3,0.2,math.pi/2),[obs])
    found = objects.find("blue","square")
    assert found.estimated_position == pytest.approx((-0.3,0.65))
    assert objects.find("red","square") is None
    wrong = VisualObservation("b","red","square",0,0.45,0.45,(0.07,0.07),2)
    objects.update(Pose(0,0),[wrong])
    assert objects.find("blue","square") is found


def test_contact_push_is_continuous_and_cannot_pull():
    cfg = RobotConfig()
    world = World(2,Pose(0.3,0.5),cfg.radius)
    block = Block("b","blue","square",0.45,0.5)
    world.add_block(block)
    physics = RobotPhysics(world.start,cfg)
    previous = block.x
    for _ in range(100):
        physics.update(0.04,0.04,0.02,world)
        assert 0 <= block.x-previous <= block.max_push_speed*0.02+1e-6
        assert not block.collides(physics.pose.x,physics.pose.y,cfg.radius)
        previous = block.x
    assert block.x > 0.49
    previous = block.x
    for _ in range(100):
        physics.update(-0.04,-0.04,0.02,world)
    assert block.x == previous


@pytest.mark.parametrize("barrier",["wall","obstacle","block"])
def test_blocks_cannot_cross_geometry(barrier):
    cfg = RobotConfig()
    world = World(1.0,Pose(0.3,0.5),cfg.radius)
    block = Block("b","blue","square",0.45,0.5)
    world.add_block(block)
    if barrier == "obstacle":
        world.add(Obstacle("rectangle",0.65,0.4,0.04,0.2))
    elif barrier == "block":
        world.add_block(Block("c","red","circle",0.7,0.5))
    physics = RobotPhysics(world.start,cfg)
    for _ in range(700):
        physics.update(0.04,0.04,0.02,world)
    assert not world.collides(block.x,block.y,block.radius,ignore_block="b")
    assert not world.collides(physics.pose.x,physics.pose.y,cfg.radius)
    assert physics.collision_count > 0
