import math
from robotics.models import Pose, Velocity
from robotics.kinematics import integrate, wheels_to_velocity


class RobotPhysics:
    def __init__(self, pose: Pose, config):
        self.pose, self.config = pose, config
        self.velocity = Velocity()
        self.collision = False
        self.collision_count = 0

    def update(self, left_rotation, right_rotation, dt, world):
        cfg = self.config
        motion = wheels_to_velocity(left_rotation * cfg.slip_left, right_rotation * cfg.slip_right,
                                    cfg.wheel_radius, cfg.track_width)
        # Sweep at <= 2 mm increments, including curved motion.
        steps = max(1, math.ceil(abs(motion.linear) / 0.002), math.ceil(abs(motion.angular) / 0.03))
        collided = False
        traveled = rotated = 0.0
        for block in world.blocks:
            block.moving = False
        for _ in range(steps):
            candidate = integrate(self.pose, motion.linear / steps, motion.angular / steps)
            if not world.try_robot_motion(self.pose,candidate,cfg.radius,dt/steps):
                collided = True
                break
            self.pose = candidate
            traveled += motion.linear / steps
            rotated += motion.angular / steps
        if collided and not self.collision:
            self.collision_count += 1
        self.collision = collided
        self.velocity = Velocity(traveled / dt, rotated / dt)
        # Encoders still measure wheels during contact: no secret odometry correction.
