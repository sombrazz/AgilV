"""Repeatable multi-seed robustness check; no prescribed robot motion."""
import argparse
import json
from pathlib import Path
from robotics.config import RobotConfig
from simulation.engine import SimulationEngine
from simulation.scenarios import SCENARIOS


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--seeds",type=int,nargs="+",default=[1,7,42])
    parser.add_argument("--seconds",type=float,default=180)
    args = parser.parse_args()
    root = Path(__file__).resolve().parent
    results = []
    for seed in args.seeds:
        for scenario in SCENARIOS:
            cfg = RobotConfig.load(root/"config/robot.json")
            cfg.seed = seed
            result = SimulationEngine(cfg,scenario).run_headless(args.seconds)
            row = {"scenario":scenario,"seed":seed,**{k:result[k] for k in
                   ("state","reason","time_s","explored_percent","distance_m","collisions","goals_reached","replans","timed_out")}}
            results.append(row)
            print(json.dumps(row))
    (root/"outputs").mkdir(exist_ok=True)
    (root/"outputs/validation.json").write_text(json.dumps(results,indent=2),encoding="utf-8")
    return int(any(r["state"] != "COMPLETED" or r["collisions"] or r["timed_out"] for r in results))


if __name__ == "__main__":
    raise SystemExit(main())
