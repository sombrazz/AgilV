"""Approximate current-limit/load alarm from resisted chassis motion.

This is an extra simulated physical sensor, NOT a pose correction. Real hardware
must supply a calibrated current/stall alarm; encoders alone cannot detect slip.
"""
from hardware.drive_feedback import DriveFeedback


class SimulatedDriveFeedback:
    def __init__(self):
        self.resisted_time = 0.0
        self.latest = DriveFeedback(0,False)

    def sample(self,time,dt,resisted_motion):
        self.resisted_time = self.resisted_time+dt if resisted_motion else 0
        self.latest = DriveFeedback(time,self.resisted_time >= 0.06)
        return self.latest

    def read(self):
        return self.latest
