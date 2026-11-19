import math
from perception.detector_interface import DetectedObject
from robotics.models import sensor_pose


class ObjectMap:
    """Estimated object memory. Input contains no true position or room geometry."""
    def __init__(self,camera):
        self.camera = camera
        self.objects: dict[str,DetectedObject] = {}
        self.revision = 0

    def update(self,pose,observations):
        origin = sensor_pose(pose,self.camera)
        for observation in observations:
            if observation.confidence < 0.65 or observation.distance <= 0:
                continue
            previous = self.objects.get(observation.id)
            if previous and observation.timestamp <= previous.timestamp:
                continue
            a = origin.theta+observation.bearing
            position = (origin.x+observation.distance*math.cos(a),
                        origin.y+observation.distance*math.sin(a))
            path = previous.observed_path if previous else ()
            if not path or math.dist(position,path[-1][:2]) > 0.012:
                path = (*path[-499:],(*position,observation.timestamp))
            self.objects[observation.id] = DetectedObject(
                observation.id,observation.color,observation.shape,position,
                observation.confidence,observation.dimensions,observation.timestamp,
                observation.bearing,observation.distance,path)
            self.revision += 1

    def find(self,color,shape,minimum_confidence=0.75):
        candidates = [o for o in self.objects.values() if o.color == color and o.shape == shape
                      and o.confidence >= minimum_confidence]
        return max(candidates,key=lambda o:(o.timestamp,o.confidence,o.id),default=None)
