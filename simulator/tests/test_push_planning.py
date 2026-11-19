import numpy as np
from robotics.config import RobotConfig
from robotics.models import Pose
from robotics.mapping import ExpandingOccupancyGrid
from robotics.push_planning import PushSearch
from perception.detector_interface import DetectedObject


def known_grid():
    grid = ExpandingOccupancyGrid(initial_cells=41)
    grid.log_odds[:] = -2
    grid.observed[:] = True
    return grid


def solve(search):
    while not search.done:
        search.advance(8)
    return search


def test_push_search_checks_support_and_turns():
    grid = known_grid()
    block = DetectedObject("b","blue","square",(0.3,0),0.96,(0.07,0.07))
    search = solve(PushSearch(grid,{"b":block},block,Pose(0,0),(0.45,0.15),RobotConfig()))
    assert search.reason == "planned"
    assert len(search.actions) >= 5
    assert {a.direction for a in search.actions} >= {(1,0),(0,1)}
    for action in search.actions:
        assert action.robot_path[-1] == action.support
        assert np.dot(np.subtract(action.start,action.support),action.direction) > 0.15


def test_push_search_cannot_push_out_of_corner():
    grid = known_grid()
    block = DetectedObject("b","blue","square",(0.3,0.3),0.96,(0.07,0.07))
    grid.log_odds[(grid.x > 0.36) | (grid.y > 0.36)] = 4
    search = solve(PushSearch(grid,{"b":block},block,Pose(0,0),(0,0),RobotConfig()))
    assert search.reason != "planned" and search.actions == []


def test_push_search_rejects_unknown_destination():
    grid = ExpandingOccupancyGrid(initial_cells=41)
    block = DetectedObject("b","blue","square",(0.3,0),0.96,(0.07,0.07))
    search = solve(PushSearch(grid,{"b":block},block,Pose(0,0),(0.45,0.15),RobotConfig()))
    assert search.reason == "destination_unknown_or_blocked"
