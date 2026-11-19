import os
os.environ.setdefault("SDL_VIDEODRIVER","dummy")
os.environ.setdefault("SDL_AUDIODRIVER","dummy")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT","1")
import pygame
from robotics.config import RobotConfig
from simulation.engine import SimulationEngine
from visualization.dashboard import Dashboard


def test_dashboard_controls_editing_exports_and_render(tmp_path):
    engine = SimulationEngine(RobotConfig(),"empty")
    dashboard = Dashboard(engine,tmp_path)
    try:
        dashboard.key(pygame.K_e)
        assert engine.robot.controller.state.value == "SCANNING"
        dashboard.key(pygame.K_SPACE)
        assert engine.paused
        dashboard.key(pygame.K_SPACE)
        dashboard.key(pygame.K_m)
        assert engine.manual_mode
        dashboard.key(pygame.K_b)
        position = dashboard.renderer.point(dashboard.renderer.left,1,1)
        dashboard.click(pygame.event.Event(pygame.MOUSEBUTTONDOWN,pos=position,button=1))
        assert len(engine.world.obstacles) == 1
        assert engine.robot.grid.known_count == 0
        dashboard.key(pygame.K_F5)
        dashboard.click(pygame.event.Event(pygame.MOUSEBUTTONDOWN,pos=position,button=3))
        assert len(engine.world.obstacles) == 0
        dashboard.key(pygame.K_F9)
        assert len(engine.world.obstacles) == 1
        dashboard.key(pygame.K_s)
        dashboard.key(pygame.K_t)
        dashboard.draw()
        dashboard.save_screenshot(tmp_path/"screen.png")
        assert (tmp_path/"screen.png").stat().st_size > 5000
        assert (tmp_path/"map.json").exists() and (tmp_path/"telemetry.csv").exists()
        dashboard.key(pygame.K_3)
        assert engine.scenario == "complex"
        dashboard.key(pygame.K_r)
        assert engine.robot.controller.state.value == "IDLE"
    finally:
        dashboard.close()


def test_mission_widgets_signed_input_placement_and_destination_click(tmp_path):
    from robotics.models import Pose
    engine = SimulationEngine(RobotConfig(),"empty")
    dashboard = Dashboard(engine,tmp_path)
    try:
        dashboard.key(pygame.K_F2)
        assert engine.mode == "unknown" and engine.world.blocks
        dashboard.draw()
        panel = dashboard.mission_panel
        panel.action(("input","x"))
        panel.values["x"] = ""
        for ch in "-3":
            panel.input_key(pygame.event.Event(pygame.KEYDOWN,key=ord(ch),unicode=ch))
        panel.input_key(pygame.event.Event(pygame.KEYDOWN,key=pygame.K_RETURN,unicode="\r"))
        assert panel.destination() == (-3,0)
        dashboard.key(pygame.K_o)
        panel.angle = 1.0
        pixel = dashboard.renderer.point(dashboard.renderer.left,0.5,0.9)
        dashboard.click(pygame.event.Event(pygame.MOUSEBUTTONDOWN,pos=pixel,button=1))
        assert engine.robot.odometry.pose == Pose(0,0,0)
        assert engine.physics.pose.theta == 1.0
        engine.robot.grid.ensure_bounds(-0.5,-0.5,0.5,0.5)
        engine.robot.grid.log_odds[:] = -2
        engine.robot.grid.observed[:] = True
        pixel = dashboard.renderer.point(dashboard.renderer.right,-0.3,0.15)
        dashboard.click(pygame.event.Event(pygame.MOUSEBUTTONDOWN,pos=pixel,button=1))
        assert panel.destination() == (-2,1)
        dashboard.key(pygame.K_g)
        assert engine.robot.mission.request.x == -2
        dashboard.key(pygame.K_u)
        assert not engine.robot.mission.active
        dashboard.key(pygame.K_F1)
        assert engine.mode == "classic"
        dashboard.draw()
    finally:
        dashboard.close()
