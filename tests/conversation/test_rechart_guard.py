"""RECHART 는 질문에 차트 표현이 있을 때만 — '성별도 나눠서 보여줘' 를 HCX 가 누적 막대 RECHART 로 읽은 회귀"""
from backend.agent.conversation.plan_llm import Budget, build_messages, classify_llm
from backend.agent.conversation.validate import validate
from backend.schemas.conversation import ChartRequestNorm, TurnPlan

LAST_OK = {"selected": [{"record_id": "r1"}], "completed_question": "2025년 서울 연령별 인구 비율",
           "analysis_state": {"raw_slots": {"시점": ["2025년"], "지역": ["서울특별시"]}}}


def _rechart(target, phrase):
    return TurnPlan(action="RECHART", by="hcx", chart=ChartRequestNorm(target=target, phrase=phrase))


def test_rechart_without_chart_words_rejected():
    errs = validate(_rechart("stacked_bar", "누적 막대"), ["성별", "나눠서"], LAST_OK, "성별도 나눠서 보여줘")
    assert "NO_CHART_IN_QUESTION" in errs


def test_real_chart_change_still_passes():
    assert validate(_rechart("pie", "원그래프"), [], LAST_OK, "막대그래프 말고 원으로") == []
    assert validate(_rechart("line", "꺾은선그래프"), [], LAST_OK, "꺾은선으로 바꿔줘") == []


def test_chart_target_must_match_question():
    errs = validate(_rechart("bar", "막대그래프"), [], LAST_OK, "막대그래프 말고 원으로")
    assert "CHART_MISMATCH:pie" in errs


def test_without_question_keeps_previous_behavior():
    assert validate(_rechart("stacked_bar", "누적 막대"), [], LAST_OK) == []


def test_classifier_retries_and_takes_new_with_completed_question():
    outs = iter([
        {"action": "RECHART", "chart": {"target": "stacked_bar", "removed": []}},
        {"action": "NEW", "changed_slots": {}, "completed_question": "2025년 서울 연령별 성별 인구 비율"},
    ])
    seen = []

    def chat(messages, schema=None, max_tokens=800):
        seen.append(messages[-1]["content"])
        return next(outs)

    q = "성별도 나눠서 보여줘"
    budget = Budget()
    plan, errs = classify_llm(q, LAST_OK, None, lambda pl: validate(pl, ["성별", "나눠서"], LAST_OK, q), budget, chat)
    assert plan.action == "NEW" and errs == [] and budget.used == 2
    assert "NO_CHART_IN_QUESTION" in seen[1]                      # 재요청에 실패 코드가 붙음
    assert plan.model_dump().get("completed_question") == "2025년 서울 연령별 성별 인구 비율"


def test_prompt_has_axis_addition_example():
    text = " ".join(m["content"] for m in build_messages("성별도 나눠서 보여줘", LAST_OK, None))
    assert "성별도 나눠서 보여줘" in text and "2025년 서울 연령별 성별 인구 비율" in text
    assert "차트 요청이 아니다" in text
