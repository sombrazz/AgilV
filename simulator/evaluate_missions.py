"""End-to-end mission evaluation. Ground truth is used ONLY by this evaluator."""
import argparse
import json
import math
from pathlib import Path
from robotics.config import RobotConfig
from robotics.models import Pose
from robotics.missions import MissionRequest
from simulation.engine import SimulationEngine

DESTINATIONS = {"room_simple":(4,0),"room_hidden":(5,2),"room_unknown_goal":(8,0),
                "room_replan":(4,0),"room_impossible":(4,0),"room_negative":(2,-2)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--seeds",type=int,nargs="+",default=[1,7,42])
    parser.add_argument("--scenarios",nargs="+",choices=tuple(DESTINATIONS),default=list(DESTINATIONS))
    args = parser.parse_args()
    root = Path(__file__).resolve().parent
    output = root/"outputs/missions"
    output.mkdir(parents=True,exist_ok=True)
    rows = []
    for seed in args.seeds:
        for scenario in args.scenarios:
            cfg = RobotConfig.load(root/"config/robot.json")
            cfg.seed = seed
            engine = SimulationEngine(cfg,scenario,mode="mission")
            request = MissionRequest("blue","square",*DESTINATIONS[scenario])
            result = engine.run_headless(250,request)
            block = engine.world.blocks[0]
            estimated_truth = engine.frame.to_local(Pose(block.x,block.y))
            error = math.dist((estimated_truth.x,estimated_truth.y),request.destination)
            row = {"scenario":scenario,"seed":seed,**{key:result[key] for key in
                   ("mission_state","mission_reason","time_s","pushes_done","mission_replans","known_cells","collisions","timed_out")},
                   "true_delivery_error_m":error,"block_distance_moved":block.distance_moved,"events":engine.event_log}
            rows.append(row)
            print(json.dumps(row),flush=True)
            prefix = f"{scenario}_{seed}"
            engine.export_csv(output/f"{prefix}.csv")
            (output/f"{prefix}_states.json").write_text(json.dumps(engine.robot.mission.history,indent=2),encoding="utf-8")
    (output/"validation.json").write_text(json.dumps(rows,indent=2),encoding="utf-8")
    # Never silently accept false success or a mission that loops past its budget.
    return int(any(r["timed_out"] or
        r["mission_state"] != ("MISSION_BLOCKED" if r["scenario"] in ("room_replan","room_impossible") else "MISSION_COMPLETED") or
        (r["mission_state"] == "MISSION_COMPLETED" and (r["true_delivery_error_m"] > 0.025 or r["collisions"] > 0))
        for r in rows))


if __name__ == "__main__":
    raise SystemExit(main())
