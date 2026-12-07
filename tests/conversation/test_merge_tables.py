"""[NEW KOS-69] 통계가 다른 이전 턴들의 표를 합쳐 달라는 후속 질문 — 판별 LLM 지시문 · MERGE_AS_REF 검사 · R5 NO_CHAIN 넘김"""
import pytest

from backend.agent.conversation import plan_llm, rules
from backend.agent.conversation.plan_llm import SYSTEM, Budget, build_messages, classify_llm
from backend.agent.conversation.validate import validate
from backend.schemas.conversation import RefSpec, TurnPlan
from tests.conversation.test_api_contract import dialog  # noqa: F401
from tests.conversation.test_merge import R, digest, lo

MERGE_Q = "위 두 개의 표를 하나로 합쳐줘"


def data_turn(n, key):
    return {**digest(n, R(지역=["부산"]), key=key), "answer": "답", "completed_question": f"q{n}"}


TWO_MEASURES = [data_turn(1, "BIRTH"), data_turn(2, "DEATH")]


def rephrase(by="hcx"):
    return TurnPlan(action="REPHRASE", by=by, refs=RefSpec(style=["brief"]))


# ── 판별 지시문 ──────────────────────────────────────────────────
def test_system_prompt_routes_multi_table_merge_to_new():
    assert "MERGE_AS_REF" in SYSTEM and "합쳐" in SYSTEM


def test_merge_few_shot_carries_recent_history_block():
    msgs = build_messages("질문", None, None)
    merge_shots = [m["content"] for m in msgs if m["role"] == "user" and "합쳐" in m["content"]]
    assert merge_shots and all("[최근 대화]" in c for c in merge_shots)


# ── MERGE_AS_REF 검사 ────────────────────────────────────────────
@pytest.mark.parametrize("question", [MERGE_Q, "두 표를 합쳐서 보여줘", "앞의 결과 같이 보여줘"])
def test_llm_rephrase_of_multi_turn_merge_is_rejected(question):
    assert validate(rephrase(), [], {"x": 1}, question, history=TWO_MEASURES) == ["MERGE_AS_REF"]


def test_llm_compute_of_multi_turn_merge_is_rejected():
    plan = TurnPlan(action="COMPUTE", by="hcx", refs=RefSpec(ops=["diff"]))
    assert "MERGE_AS_REF" in validate(plan, [], {"x": 1}, "두 표 합쳐서 비교해줘", history=TWO_MEASURES)


@pytest.mark.parametrize("plan,question,history", [
    (rephrase(), "한 문장으로 짧게 정리해줘", TWO_MEASURES),          # 병합 표현 없음
    (rephrase(), MERGE_Q, TWO_MEASURES[-1:]),                        # 합칠 이전 데이터 턴 없음
    (rephrase(), "두 값 합쳐서 합산해줘", TWO_MEASURES),              # 합산은 병합 보기 아님
    (rephrase(by="rule"), "합쳐서 한 문장으로 정리해줘", TWO_MEASURES),  # 규칙(R7) 출력은 검사하지 않음
])
def test_merge_as_ref_controls(plan, question, history):
    assert "MERGE_AS_REF" not in validate(plan, [], {"x": 1}, question, history=history)


def test_derived_turns_do_not_count_as_merge_targets():
    hist = [TWO_MEASURES[-1], {**digest(3, {}, kind="derived"), "answer": "요약"}]
    assert "MERGE_AS_REF" not in validate(rephrase(), [], {"x": 1}, MERGE_Q, history=hist)


# ── 재요청 경로 ──────────────────────────────────────────────────
def test_classify_llm_retries_rephrase_with_merge_code_then_accepts_new():
    calls = []

    def chat(messages, schema=None, max_tokens=800):
        calls.append(messages[-1]["content"])
        if len(calls) == 1:
            return {"action": "REPHRASE", "refs": {"style": ["brief"]}}
        return {"action": "NEW", "completed_question": "2020년 부산 출생아수와 사망자수"}

    check = lambda pl: validate(pl, [], lo(2, R(지역=["부산"])), MERGE_Q, history=TWO_MEASURES)  # noqa: E731
    plan, errs = classify_llm(MERGE_Q, lo(2, R(지역=["부산"])), None, check, Budget(), chat, history=TWO_MEASURES)
    assert plan.action == "NEW" and errs == [] and len(calls) == 2
    assert "MERGE_AS_REF" in calls[1] and "MERGE_AS_REF" not in calls[0]


def test_classify_llm_gives_up_after_two_rephrase_outputs():
    chat = lambda *a, **k: {"action": "REPHRASE", "refs": {"style": ["brief"]}}  # noqa: E731
    check = lambda pl: validate(pl, [], {"x": 1}, MERGE_Q, history=TWO_MEASURES)  # noqa: E731
    plan, errs = classify_llm(MERGE_Q, {"x": 1}, None, check, Budget(), chat, history=TWO_MEASURES)
    assert plan.action == "CLARIFY" and plan.by == "fallback" and errs == ["MERGE_AS_REF"]


# ── R5 NO_CHAIN ──────────────────────────────────────────────────
def test_r5_defers_to_llm_when_recent_turns_measure_differently():
    plan, _, res = rules.classify_merge("두 표를 합쳐줘", lo(2, R(지역=["부산"])), TWO_MEASURES)
    assert plan is None and res is None


@pytest.mark.parametrize("hist", [
    [data_turn(2, "DEATH")],                         # 이전 데이터 턴 1개
    [data_turn(1, None), data_turn(2, "DEATH")],     # 앞 턴 측정 미확정
])
def test_r5_keeps_no_chain_notice_without_a_different_measure_turn(hist):
    plan, _, res = rules.classify_merge("두 표를 합쳐줘", lo(2, R(지역=["부산"])), hist)
    assert plan.rule == "R5" and plan.action == "CLARIFY" and res.error == "NO_CHAIN"


# ── 대화 수준 ────────────────────────────────────────────────────
@pytest.mark.parametrize("question", [MERGE_Q, "두 표를 합쳐줘"])
def test_reported_flow_ends_with_new_question_holding_both_measures(dialog, monkeypatch, question):
    merged = "2020년 부산 출생아수와 사망자수"
    seen = []

    def chat(messages, schema=None, max_tokens=800):
        user = messages[-1]["content"]
        q = user.rsplit("\n", 1)[-1]
        if "합쳐" not in q:
            return {"action": "NEW", "completed_question": "2020년 부산 사망자수", "reason": "새 통계"}
        seen.append(user)
        if len(seen) == 1:
            return {"action": "REPHRASE", "refs": {"style": ["brief"]}}
        return {"action": "NEW", "completed_question": merged, "reason": "두 통계 함께"}

    monkeypatch.setattr(plan_llm, "_default_chat", chat)
    dialog.send("2020년 부산 출생아수")
    dialog.send("2020년 부산 사망자수")
    body = dialog.send(question)
    info = body["conversation"]
    assert info["action"] == "NEW" and info["by"] == "hcx"
    assert info["completed_question"] == merged
    assert len(seen) == 2 and "MERGE_AS_REF" in seen[1]
