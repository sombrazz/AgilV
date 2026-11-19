"""Deliberately fail-closed stubs. No guessed pin assignments or GPIO side effects.

Implement MotorDriver, EncoderReader and DistanceSensor on the chosen hardware.
Synchronize counts/ranges with a monotonic clock, supply mounting calibration,
and keep a physical emergency stop/watchdog independent of the Python process.
"""


class RaspberryPiMotorDriver:
    def __init__(self, *args, **kwargs):
        raise NotImplementedError("Specify H-bridge, GPIO/PWM pins and electrical limits first")


class RaspberryPiEncoderReader:
    def __init__(self, *args, **kwargs):
        raise NotImplementedError("Specify encoder pins, quadrature and counting backend first")


class RaspberryPiDistanceSensor:
    def __init__(self, *args, **kwargs):
        raise NotImplementedError("Specify sensor model, voltage adaptation, pins and timing first")


class RaspberryPiCameraReader:
    def __init__(self,*args,**kwargs):
        raise NotImplementedError("Calibrate intrinsics/extrinsics, range estimation and tracking IDs; return VisualObservation")


class RaspberryPiDriveFeedbackReader:
    def __init__(self,*args,**kwargs):
        raise NotImplementedError("Specify motor-current/load sensor or a driver stall output and calibrate its threshold")
