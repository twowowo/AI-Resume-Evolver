"""评分 JSON 解析 —— Evaluator / PreEvaluator 的容错回退与 6-3-1 维度字段"""

import json

from src.nodes.evaluator import _parse_evaluator_json
from src.nodes.pre_evaluator import _parse_pre_eval_json


def _fenced(payload: dict) -> str:
    return "评审结果如下：\n```json\n" + json.dumps(payload, ensure_ascii=False) + "\n```\n以上。"


# ── Evaluator ──

def test_evaluator_parse_valid_scores_and_defaults():
    payload = {
        "score": 68,
        "dimension_scores": {"jd_match": 36, "star_completion": 23, "verb_quality": 8},
        "feedback": "补充缓存细节",
    }

    data = _parse_evaluator_json(_fenced(payload))

    assert data["score"] == 68
    assert data["dimension_scores"]["jd_match"] == 36
    assert data["dimension_scores"]["star_completion"] == 23
    assert data["dimension_scores"]["verb_quality"] == 8
    assert data["passed"] is False
    assert data["hallucination_detected"] is False
    assert data["feedback"] == "补充缓存细节"


def test_evaluator_parse_maps_detail_fields():
    payload = {
        "score": 80,
        "jd_matched_skills": ["Redis", "MySQL"],
        "weak_verbs_found": ["负责"],
    }

    data = _parse_evaluator_json(json.dumps(payload, ensure_ascii=False))

    dims = data["dimension_scores"]
    assert dims["matched_skills"] == ["Redis", "MySQL"]
    assert dims["weak_verbs"] == ["负责"]
    assert data["passed"] is True
    assert dims["jd_match"] == 20  # 缺失维度回填默认值


def test_evaluator_parse_malformed_fallback():
    data = _parse_evaluator_json("模型抽风，没有返回 JSON")

    assert data["score"] == 50
    assert data["dimension_scores"] == {
        "jd_match": 20,
        "star_completion": 15,
        "verb_quality": 5,
    }
    assert data["passed"] is False


def test_evaluator_parse_custom_default_score():
    data = _parse_evaluator_json("oops", default_score=33)
    assert data["score"] == 33


# ── PreEvaluator ──

def test_pre_eval_parse_valid_normal_flag():
    payload = {
        "score": 65,
        "dimension_scores": {"jd_match": 40, "star_completion": 18, "verb_quality": 7},
    }

    data = _parse_pre_eval_json(_fenced(payload))

    assert data["score"] == 65
    assert data["difficulty_flag"] == "NORMAL"
    assert data["dimension_scores"]["jd_match"] == 40
    assert "jd_tool_coverage" in data["dimension_scores"]


def test_pre_eval_parse_low_score_extreme_gap():
    data = _parse_pre_eval_json(json.dumps({"score": 12, "dimension_scores": {}}))

    assert data["score"] == 12
    assert data["difficulty_flag"] == "EXTREME_GAP"
    # 缺 jd_match 时由工具覆盖 + 深度溢价合成
    assert data["dimension_scores"]["jd_match"] == 18


def test_pre_eval_parse_malformed_fallback():
    data = _parse_pre_eval_json("not json at all")

    assert data["score"] == 20
    assert data["difficulty_flag"] == "EXTREME_GAP"
