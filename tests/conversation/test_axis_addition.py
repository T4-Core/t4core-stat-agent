"""분류 축 추가 규칙 (R4) — 직전 비교축 유지 + 새 축, 차트 변경·조건 변경과 구분"""
import pytest

from backend.agent.conversation.actions import axis_addition
from backend.agent.conversation.rules import parse


def _last_ok(axes, completed="2025년 서울 연령별 인구 비율", sex=None):
    raw = {"시점": ["2025년"], "지역": ["서울특별시"], "지표": ["인구"], "비교축": axes}
    if sex:
        raw["성별"] = sex
    return {"completed_question": completed,
            "analysis_state": {"raw_slots": raw, "sub_slots": [], "intents": ["비교"], "sub_intents": [],
                               "bundle": {"original": completed, "rewritten": completed, "sub_questions": []}}}


def test_sex_axis_added_after_age_axis():
    completed, state = axis_addition(_last_ok(["연령"]), parse("성별도 나눠서 보여줘"))
    assert completed == "2025년 서울 연령별·성별 인구 비율"
    raw = state["raw_slots"]
    assert raw["비교축"] == ["연령", "성별"] and raw["성별"] == ["남자", "여자"]
    assert raw["시점"] == ["2025년"] and raw["지역"] == ["서울특별시"]
    assert state["bundle"]["filters"]["비교축"] == ["연령", "성별"]


def test_age_axis_added_after_sex_axis_keeps_sex_values():
    lo = _last_ok(["성별"], completed="2025년 서울 성별 인구 비율", sex=["남자", "여자"])
    completed, state = axis_addition(lo, parse("연령별로도 나눠줘"))
    assert completed == "2025년 서울 성별·연령별 인구 비율"
    assert state["raw_slots"]["비교축"] == ["성별", "연령"] and state["raw_slots"]["성별"] == ["남자", "여자"]


@pytest.mark.parametrize("question,last_ok", [
    ("성별도 누적 막대로 나눠서 보여줘", _last_ok(["연령"])),     # 차트 표현 → 규칙 아님
    ("여자만 나눠서 보여줘", _last_ok(["연령"])),                 # 조건 값(성별=여자) → REFILTER 쪽
    ("성별도 나눠서 고용률로 보여줘", _last_ok(["연령"])),         # 다른 내용어가 남음
    ("성별도 나눠서 보여줘", _last_ok([])),                       # 직전 비교축 없음 → 표현 위치 모름
    ("성별도 나눠서 보여줘", _last_ok(["성별"], completed="2025년 서울 성별 인구 비율")),  # 이미 있는 축
    ("성별도 나눠서 보여줘", _last_ok(["연령"], completed="2025년 서울 나이 인구 비율")),  # 완성 질문에 축 표현 없음
])
def test_not_axis_addition(question, last_ok):
    assert axis_addition(last_ok, parse(question)) is None


def test_no_last_ok():
    assert axis_addition(None, parse("성별도 나눠서 보여줘")) is None
