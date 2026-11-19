"""CLI and optional graphical entry point; headless runs do not import Pygame."""
import argparse
import json
import logging
import os
from pathlib import Path
import sys
from robotics.config import RobotConfig
from simulation.engine import SimulationEngine
from simulation.scenarios import SCENARIOS,MISSION_SCENARIOS
from robotics.missions import MissionRequest
from robotics.models import Pose
from simulation.world import World

ROOT = Path(__file__).resolve().parent


def main(argv=None):
    parser = argparse.ArgumentParser(description="Simulador AGV: sensores, odometria e exploração")
    parser.add_argument("--config", type=Path, default=ROOT / "config/robot.json")
    parser.add_argument("--scenario", choices=SCENARIOS+MISSION_SCENARIOS)
    parser.add_argument("--mode", choices=("classic","unknown","mission"),default="classic")
    parser.add_argument("--color",default="blue")
    parser.add_argument("--shape",default="square")
    parser.add_argument("--destination",type=int,nargs=2,default=(4,0),metavar=("X","Y"))
    parser.add_argument("--start-pose",type=float,nargs=3,metavar=("X_M","Y_M","THETA_RAD"))
    parser.add_argument("--load-scenario", type=Path)
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--all", action="store_true", help="Run all scenarios headlessly")
    parser.add_argument("--seconds", type=float, default=300)
    parser.add_argument("--seed", type=int)
    parser.add_argument("--output", type=Path, default=ROOT / "outputs")
    parser.add_argument("--screenshot", type=Path, help="Save final/initial view using a dummy display")
    parser.add_argument("--theme", choices=("dark","light"), default="dark", help="Tema da interface")
    parser.add_argument("--view", choices=("2d","3d"), default="3d", help="Vista inicial do ambiente")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args(argv)
    args.scenario = args.scenario or ("static" if args.mode == "classic" else "room_simple")
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING,
                        format="%(levelname)s %(name)s: %(message)s")
    if args.seconds <= 0:
        parser.error("--seconds must be positive")
    try:
        config = RobotConfig.load(args.config)
        if args.seed is not None:
            config.seed = args.seed
        args.output.mkdir(parents=True, exist_ok=True)
        names = SCENARIOS if args.all else [args.scenario]
        summaries = []
        engine = None
        for name in names:
            world = World.load(args.load_scenario, config.radius) if args.load_scenario else None
            engine = SimulationEngine(config, name, world,mode=args.mode)
            if args.start_pose:
                engine.place_robot(Pose(*args.start_pose))
            if args.headless or args.all:
                mission = MissionRequest(args.color,args.shape,*args.destination) if args.mode == "mission" else None
                result = engine.run_headless(args.seconds,mission)
                summaries.append({"scenario": name, "seed": config.seed, **result})
                engine.export_csv(args.output / f"{name}_telemetry.csv")
                engine.robot.grid.save(args.output / f"{name}_map.json")
                (args.output / f"{name}_states.json").write_text(json.dumps(engine.robot.controller.history,indent=2),encoding="utf-8")
                (args.output / f"{name}_mission_states.json").write_text(json.dumps(engine.robot.mission.history,indent=2),encoding="utf-8")
        if summaries:
            report = json.dumps(summaries, indent=2, ensure_ascii=False)
            (args.output / "summary.json").write_text(report, encoding="utf-8")
            print(report)
        if args.screenshot:
            os.environ["SDL_VIDEODRIVER"] = "dummy"
            os.environ["SDL_AUDIODRIVER"] = "dummy"
            from visualization.dashboard import Dashboard
            dashboard = Dashboard(engine, args.output,theme=args.theme,view=args.view)
            dashboard.draw()
            dashboard.save_screenshot(args.screenshot)
            dashboard.close()
        elif not (args.headless or args.all):
            from visualization.dashboard import Dashboard
            from perception.observations import COLORS,SHAPES
            dashboard = Dashboard(engine,args.output,theme=args.theme,view=args.view)
            dashboard.mission_panel.values = dict(zip(("x","y"),map(str,args.destination)))
            dashboard.mission_panel.color_index = COLORS.index(args.color)
            dashboard.mission_panel.shape_index = SHAPES.index(args.shape)
            dashboard.run()
        return 1 if any(r["state"] == "ERROR" or r["timed_out"] or r["mission_state"] in ("MISSION_FAILED","MISSION_BLOCKED") for r in summaries) else 0
    except (ValueError, OSError, KeyError, TypeError) as exc:
        logging.error("Não foi possível executar: %s", exc)
        return 2


if __name__ == "__main__":
    sys.exit(main())
