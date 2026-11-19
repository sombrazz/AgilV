from pathlib import Path
from simulation.world import World

SCENARIOS = ("empty", "static", "complex")
MISSION_SCENARIOS = ("room_simple","room_hidden","room_unknown_goal","room_replan","room_impossible","room_negative")


def create_scenario(name="static", robot_radius=0.068):
    if name not in SCENARIOS+MISSION_SCENARIOS:
        raise ValueError(f"Unknown scenario: {name}")
    return World.load(Path(__file__).resolve().parents[1] / "scenarios" / f"{name}.json", robot_radius)
