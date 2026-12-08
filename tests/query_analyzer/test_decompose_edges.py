"""서브쿼리 분리 경계 사례 — 짧은 sub_intents 보정 및 재작성 잘림 사유 표기"""
from types import SimpleNamespace

from backend.rag.query_analyzer import decompose as D


def _patch_empty_ground(monkeypatch):
    monkeypatch.setattr(D, "ground_slots", lambda ss, lex: ({}, []))


def _settings(max_sub_queries=4):
    return SimpleNamespace(max_sub_queries=max_sub_queries, split_policy="always", split_when_no_common_table=True)


def test_short_sub_intents_falls_back_to_main_intent(monkeypatch):
    """sub_intents 가 sub_slots 보다 짧아도 IndexError 없이 남은 항목은 본 의도로 채움"""
    _patch_empty_ground(monkeypatch)
    sub_slots = [
        {"지역": ["서울"], "지표": ["출생아수"]},
        {"지역": ["부산"], "지표": ["사망자수"]},
        {"지역": ["대구"], "지표": ["혼인건수"]},
    ]
    subs, _ = D.decompose({}, {}, sub_slots, ["추이"], ["비교"], None, _settings())
    assert len(subs) == 3
    assert [x["intent"] for x in subs] == ["비교", "추이", "추이"]


def test_empty_or_falsy_sub_intents_fall_back_to_main_intent(monkeypatch):
    """sub_intents 가 비어 있거나 빈 항목을 포함해도 본 의도로 대체"""
    _patch_empty_ground(monkeypatch)
    sub_slots = [{"지표": ["출생아수"]}, {"지표": ["사망자수"]}, {"지표": ["혼인건수"]}]
    subs_empty, _ = D.decompose({}, {}, sub_slots, ["조회"], [], None, _settings())
    assert [x["intent"] for x in subs_empty] == ["조회", "조회", "조회"]

    subs_partial, _ = D.decompose({}, {}, sub_slots, ["조회"], ["", None], None, _settings())
    assert [x["intent"] for x in subs_partial] == ["조회", "조회", "조회"]


def test_rewrite_cut_reason_names_dropped_indicator(monkeypatch):
    """재작성 하위 질문이 max_sub_queries 로 잘리면 빠진 하위 질문의 지표를 reason 에 적음"""
    _patch_empty_ground(monkeypatch)
    sub_slots = [
        {"지표": ["출생아수"]},
        {"지표": ["사망자수"]},
        {"지표": ["이혼건수"]},
        {"지표": ["전입자수"]},
        {"지표": ["혼인건수"]},
    ]
    subs, reason = D.decompose({}, {}, sub_slots, ["추이"], [], None, _settings(max_sub_queries=4))
    assert len(subs) == 4
    assert "(최대 4개라 1개 빠짐: ['혼인건수'])" in reason


def test_rewrite_cut_reason_names_multiple_dropped_with_target(monkeypatch):
    """잘린 하위 질문이 여럿이고 대상·지표가 섞여 있어도 빠진 항목을 순서대로 적음"""
    _patch_empty_ground(monkeypatch)
    sub_slots = [
        {"지표": ["출생아수"]},
        {"지표": ["사망자수"]},
        {"지표": ["이혼건수"]},
        {"대상": ["외국인"], "지표": ["인구수"]},
        {"대상": ["1인가구"]},
    ]
    subs, reason = D.decompose({}, {}, sub_slots, ["비교"], [], None, _settings(max_sub_queries=3))
    assert len(subs) == 3
    assert "(최대 3개라 2개 빠짐: ['외국인 인구수', '1인가구'])" in reason


def test_rewrite_not_cut_has_no_drop_note(monkeypatch):
    """상한 이내이면 빠짐 문구를 붙이지 않음"""
    _patch_empty_ground(monkeypatch)
    sub_slots = [{"지표": ["출생아수"]}, {"지표": ["사망자수"]}]
    subs, reason = D.decompose({}, {}, sub_slots, ["추이"], [], None, _settings(max_sub_queries=4))
    assert len(subs) == 2
    assert "빠짐" not in reason
