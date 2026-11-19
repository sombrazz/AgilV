import math
from robotics.models import sensor_pose,wrap
from perception.observations import VisualObservation,COLORS


class SimulatedCamera:
    def __init__(self,spec,rng):
        self.spec,self.rng = spec,rng
        self.next_update = 0.0
        self.latest = []

    def sample(self,time,pose,world):
        if time+1e-9 < self.next_update:
            return None
        self.next_update = time+1/self.spec.frequency
        camera = sensor_pose(pose,self.spec)
        observations = []
        for block in world.blocks:
            dx,dy = block.x-camera.x,block.y-camera.y
            distance = math.hypot(dx,dy)
            bearing = wrap(math.atan2(dy,dx)-camera.theta)
            if distance > self.spec.maximum or abs(bearing) > self.spec.fov/2:
                continue
            obstacle_distance = world.raycast(camera.x,camera.y,camera.theta+bearing,
                                              distance,ignore_block=block.id)
            if obstacle_distance < distance-block.radius:
                continue
            wrong = self.rng.random() < self.spec.incorrect_probability
            color = COLORS[(COLORS.index(block.color)+1)%len(COLORS)] if wrong else block.color
            observations.append(VisualObservation(block.id,color,block.shape,
                bearing+self.rng.normal(0,self.spec.bearing_noise),
                max(0.001,distance+self.rng.normal(0,self.spec.range_noise)),
                0.45 if wrong else 0.96,(block.width,block.height),time))
        self.latest = observations
        return observations

    def read(self):
        return list(self.latest)
