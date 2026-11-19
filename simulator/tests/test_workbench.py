"""Regressões de navegação, câmera e acesso ao conteúdo em janelas pequenas."""
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import numpy as np
import pygame
import pytest

from robotics.config import RobotConfig
from simulation.engine import SimulationEngine
from visualization.dashboard import Dashboard
from visualization.theme import DARK, LIGHT


@pytest.fixture
def dashboard(tmp_path):
    panel = Dashboard(SimulationEngine(RobotConfig(), "room_simple", mode="unknown"), tmp_path)
    yield panel
    panel.close()


@pytest.mark.parametrize("size", [(420,740), (800,900), (1440,960)])
@pytest.mark.parametrize("theme", [DARK,LIGHT], ids=["dark","light"])
def test_sections_fit_and_all_content_can_be_reached(dashboard, size, theme):
    d = dashboard
    d.window = pygame.display.set_mode(size)
    d.theme = theme
    # Capture the actual text extents, including wrapped explanatory notes.
    original = d.text
    drawn = []

    def capture(text, x, y, color=None, font=None):
        drawn.append(pygame.Rect(x,y,*(font or d.font).size(str(text))))
        original(text,x,y,color,font)

    d.text = capture
    for tab in ("overview","mission","telemetry","environment","help"):
        d.activate(("tab",tab))
        drawn.clear()
        d.draw()
        assert all(rect.bottom <= d.surface.get_height()-40 for rect in drawn)
        assert all(0 <= rect.x and rect.right <= d.surface.get_width() for rect in drawn)
        controls = [rect for rect,_,_ in d.buttons]
        assert all(d.surface.get_rect().contains(rect) for rect in controls)
        assert not any(a.colliderect(b) for i,a in enumerate(controls) for b in controls[i+1:])
        if tab == "mission":
            assert all(d.mission_rect.contains(rect) for rect,_ in d.mission_panel.widgets)
        if tab == "environment":
            assert all(d.environment_rect.contains(rect) for rect in controls if rect.y>=d.body_y and rect.y<d.truth_rect.y)
        d.scroll = d.max_scroll
        d.draw()
        # Bottom content can be scrolled above the fixed status line.
        assert d.content_bottom-d.scroll <= d.window.get_height()-40


def test_camera_input_is_visual_only_and_editing_returns_to_2d(dashboard, monkeypatch):
    d,e = dashboard,dashboard.engine
    d.draw()
    telemetry = e.telemetry()
    evidence = e.robot.grid.log_odds.copy()
    position = d.renderer.left.center
    scene = d.renderer.scene
    yaw = scene.yaw
    d.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN,pos=position,button=1))
    d.handle_event(pygame.event.Event(pygame.MOUSEMOTION,pos=position,rel=(40,-10),buttons=(1,0,0)))
    d.handle_event(pygame.event.Event(pygame.MOUSEBUTTONUP,pos=position,button=1))
    assert scene.yaw != yaw and d.drag_camera is None
    monkeypatch.setattr(pygame.mouse,"get_pos",lambda:position)
    d.handle_event(pygame.event.Event(pygame.MOUSEWHEEL,x=0,y=4))
    assert scene.zoom>1 and d.scroll==0
    d.key(pygame.K_h)
    assert scene.zoom==1 and scene.pan==pygame.Vector2()
    assert e.telemetry()==telemetry
    np.testing.assert_array_equal(evidence,e.robot.grid.log_odds)
    d.key(pygame.K_b)
    assert not d.renderer.isometric
    position = d.renderer.point(d.renderer.left,1.2,1.2)
    d.click(pygame.event.Event(pygame.MOUSEBUTTONDOWN,pos=position,button=1))
    assert len(e.world.obstacles)==1
    np.testing.assert_array_equal(evidence,e.robot.grid.log_odds)


def test_navigation_and_theme_mouse_actions_preserve_experiment(dashboard):
    d,e = dashboard,dashboard.engine
    e.start()
    e.advance(0.5)
    before = e.telemetry()
    d.draw()
    theme_rect = next(rect for rect,_,key in d.buttons if key=="theme")
    d.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN,pos=theme_rect.center,button=1))
    assert d.theme==LIGHT
    tab_rect = next(rect for rect,_,key in d.buttons if key==("tab","telemetry"))
    d.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN,pos=tab_rect.center,button=1))
    d.draw()
    assert d.active_tab=="telemetry" and e.telemetry()==before
    d.scroll = d.max_scroll
    d.draw()
    # Header controls remain clickable while the telemetry document is scrolled.
    theme_rect = next(rect for rect,_,key in d.buttons if key=="theme")
    d.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN,pos=theme_rect.center,button=1))
    assert d.theme==DARK
    # A hidden arena must not respond to spatial clicks on another section.
    d.edit_kind = "rectangle"
    d.click(pygame.event.Event(pygame.MOUSEBUTTONDOWN,pos=d.renderer.left.center,button=1))
    assert not e.world.obstacles
