"""流水线循环终止 —— eval_condition / pre_eval_routing 路由规则"""

import pytest

from src.graph import (
    CRITICAL_LOW_THRESHOLD,
    MAX_ITERATIONS,
    PASS_THRESHOLD,
    eval_condition,
    pre_eval_routing,
)


@pytest.mark.parametrize(
    "score,expected",
    [
        (PASS_THRESHOLD, "interviewer"),
        (95, "interviewer"),
        (PASS_THRESHOLD - 1, "polisher"),
        (CRITICAL_LOW_THRESHOLD, "polisher"),
    ],
)
def test_one_click_route_by_score(score, expected):
    state = {"score": score, "iteration_count": 0, "difficulty_flag": "NORMAL"}
    assert eval_condition(state) == expected


def test_one_click_polisher_until_max_iterations():
    state = {"score": 67, "iteration_count": MAX_ITERATIONS - 1, "difficulty_flag": "NORMAL"}
    assert eval_condition(state) == "polisher"

    state["iteration_count"] = MAX_ITERATIONS
    assert eval_condition(state) == "interviewer"


def test_low_score_safety_net_routes_polisher():
    state = {"score": 10, "iteration_count": 0, "difficulty_flag": "NORMAL"}
    assert eval_condition(state) == "polisher"


def test_extreme_gap_goes_to_interviewer():
    state = {"score": 65, "iteration_count": 0, "difficulty_flag": "EXTREME_GAP"}
    assert eval_condition(state) == "interviewer"


def test_interactive_session_goes_to_interviewer():
    state = {
        "score": 40,
        "iteration_count": 0,
        "turn_count": 1,
        "session_id": "pipeline::admin::abc123",
    }
    assert eval_condition(state) == "interviewer"


def test_pre_eval_routing_never_terminates():
    assert pre_eval_routing({"difficulty_flag": "EXTREME_GAP", "score": 10}) == "editor"
    assert pre_eval_routing({"difficulty_flag": "NORMAL", "score": 65}) == "editor"
