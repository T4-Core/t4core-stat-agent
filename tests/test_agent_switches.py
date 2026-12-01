"""[NEW 12-01] backend/agent/switches.py — 대화 모델 · 프롬프트 분기 (HCX · GPT 는 가짜 함수로 대신한다)

스위치 값은 테스트마다 직접 정한다 (switches.py 의 기본값을 바꿔도 이 테스트는 그대로 돈다).
"""
import pytest

import backend.core.llm as llm
from backend.agent import prompts_other, switches
from backend.agent.answer_compose import write
from backend.agent.chart_calculate.decide import decide_trace
from backend.agent.chart_decision.chart_decision_module import chart_type_measure as m2
from backend.agent.prompts import CHART_PLAN_SYS
from tests.chart_calculate._views import view
from tests.chart_calculate.test_decide import BUNDLE, CHARTS, REPLY


def capture(reply):
    """받은 messages · 인자를 seen 에 남기는 가짜 chat"""
    seen: dict = {}

    def chat(messages, schema=None, **kw):
        seen.update(messages=messages, schema=schema, kw=kw)
        return reply
    return chat, seen


def must_not_call(*_a, **_k):
    pytest.fail("이 분기에서는 부르면 안 되는 호출")


# ── switches.py ────────────────────────────────────────────────────
@pytest.mark.parametrize("use_hcx, env, want", [
    (True, None, "HCX-007"),          # HCX · .env 에 HCX_MODEL 없음
    (True, "HCX-005", "HCX-005"),     # HCX · .env 의 HCX_MODEL
    (False, "HCX-005", None),         # 다른 모델 = configs/llm.yaml 의 chat_model (core.llm 의 기본) → 이름을 넘기지 않음
])
def test_chat_model(monkeypatch, use_hcx, env, want):
    monkeypatch.setattr(switches, "USE_HCX", use_hcx)
    if env is None:
        monkeypatch.delenv("HCX_MODEL", raising=False)
    else:
        monkeypatch.setenv("HCX_MODEL", env)
    assert switches.chat_model() == want


def test_prompt_picks_the_hcx_or_the_other_model_prompt(monkeypatch):
    monkeypatch.setattr(prompts_other, "CHART_PLAN_SYS", "다른 모델용")
    monkeypatch.setattr(switches, "USE_HCX_PROMPT", True)
    assert switches.prompt("CHART_PLAN_SYS", CHART_PLAN_SYS) is CHART_PLAN_SYS
    monkeypatch.setattr(switches, "USE_HCX_PROMPT", False)
    assert switches.prompt("CHART_PLAN_SYS", CHART_PLAN_SYS) == "다른 모델용"


@pytest.mark.parametrize("name", ["ANSWER_SYS", "CHART_PLAN_SYS", "ANSWER_COMPOSE_SYS", "MEASURE_SYSTEM_PROMPT"])
def test_other_model_prompt_file_has_every_prompt(name):
    text = getattr(prompts_other, name)
    assert isinstance(text, str) and text.strip()


def test_summary_line(monkeypatch):
    monkeypatch.setattr(switches, "USE_HCX", True)
    monkeypatch.setattr(switches, "USE_HCX_PROMPT", False)
    monkeypatch.setattr(switches, "TRUST_VIEW_INDICATOR", False)
    monkeypatch.delenv("HCX_MODEL", raising=False)
    assert switches.summary() == "분기: 모델 HCX (HCX-007) · 프롬프트 다른 모델용 · View 신뢰 끔"


# ── 모듈 3 계산 계획 (decide.py) ─────────────────────────────────────
@pytest.mark.parametrize("use_hcx, model", [(True, "HCX-007"), (False, None)])
def test_module3_calls_the_model_from_switches(monkeypatch, use_hcx, model):
    chat, seen = capture(REPLY)
    monkeypatch.setattr(llm, "chat", chat)
    monkeypatch.setattr(switches, "USE_HCX", use_hcx)
    monkeypatch.delenv("HCX_MODEL", raising=False)
    decide_trace(BUNDLE, [view()], CHARTS)                 # chat 을 넣지 않음 = 실제 호출 경로
    assert seen["kw"]["model"] == model


def test_module3_keeps_an_injected_chat(monkeypatch):
    chat, seen = capture(REPLY)
    monkeypatch.setattr(llm, "chat", must_not_call)
    decide_trace(BUNDLE, [view()], CHARTS, chat=chat)      # 테스트 · 재실행처럼 chat 을 넣으면 그것을 쓴다 (모델 인자를 붙이지 않음)
    assert "model" not in seen["kw"]


def test_module3_uses_the_other_model_prompt_when_switched(monkeypatch):
    chat, seen = capture(REPLY)
    monkeypatch.setattr(prompts_other, "CHART_PLAN_SYS", "다른 모델용 계획 프롬프트")
    monkeypatch.setattr(switches, "USE_HCX_PROMPT", False)
    decide_trace(BUNDLE, [view()], CHARTS, chat=chat)
    assert seen["messages"][0]["content"] == "다른 모델용 계획 프롬프트"


# ── 모듈 6 답변 (answer_compose/write.py) ────────────────────────────
@pytest.mark.parametrize("use_hcx, model", [(True, "HCX-007"), (False, None)])
def test_module6_calls_the_model_from_switches(monkeypatch, use_hcx, model):
    chat, seen = capture({"answer": "답"})
    monkeypatch.setattr(llm, "chat", chat)
    monkeypatch.setattr(switches, "USE_HCX", use_hcx)
    monkeypatch.delenv("HCX_MODEL", raising=False)
    _, draft, err = write.ask([{"role": "system", "content": "s"}, {"role": "user", "content": "u"}])
    assert err is None and draft == "답" and seen["kw"]["model"] == model


def test_module6_uses_the_other_model_prompt_when_switched(monkeypatch):
    from backend.agent.answer_compose.pipeline import run_module6
    from tests.answer_compose._data import fake, request
    good = {"answer": "혼인건수는 {a1.in0.key} {a1.in0}에서 {a1.in1.key} {a1.in1}으로 {a1.abs} 증가했습니다."}
    monkeypatch.setattr(prompts_other, "ANSWER_COMPOSE_SYS", "다른 모델용 답변 프롬프트")
    monkeypatch.setattr(switches, "USE_HCX_PROMPT", False)
    chat = fake(good, good)
    run_module6(request(), chat=chat)
    assert chat.calls[0][0]["content"] == "다른 모델용 답변 프롬프트"


# ── 모듈 2 measure (chart_type_measure.py) ───────────────────────────
def test_module2_measure_uses_its_own_hcx_call_when_hcx(monkeypatch):
    chat, seen = capture({"measure": "raw", "reason": "값 조회"})
    monkeypatch.setattr(m2, "hcx_chat", chat)
    monkeypatch.setattr(llm, "chat", must_not_call)
    monkeypatch.setattr(switches, "USE_HCX", True)
    monkeypatch.setattr(switches, "USE_HCX_PROMPT", True)
    assert m2.decide_measure_llm("서울 인구", {"original": "서울 인구"}, [])[0] == "raw"
    assert "model" not in seen["kw"] and seen["messages"][0]["content"] == m2.MEASURE_SYSTEM_PROMPT


def test_module2_measure_goes_to_the_llm_yaml_model_when_not_hcx(monkeypatch):
    chat, seen = capture({"measure": "rank", "reason": "순위"})
    monkeypatch.setattr(llm, "chat", chat)
    monkeypatch.setattr(m2, "hcx_chat", must_not_call)
    monkeypatch.setattr(switches, "USE_HCX", False)
    monkeypatch.setattr(switches, "USE_HCX_PROMPT", False)
    monkeypatch.setattr(prompts_other, "MEASURE_SYSTEM_PROMPT", "다른 모델용 measure 프롬프트")
    assert m2.decide_measure_llm("시도별 인구 순위", {"original": "시도별 인구 순위"}, [])[0] == "rank"
    assert seen["kw"]["model"] is None and seen["messages"][0]["content"] == "다른 모델용 measure 프롬프트"


# ── 기본 답변 (answer.py) ─────────────────────────────────────────────
@pytest.mark.parametrize("use_hcx, model", [(True, "HCX-007"), (False, None)])
def test_default_answer_calls_the_model_from_switches(monkeypatch, use_hcx, model):
    from backend.agent import answer
    reply = {"answer": "답", "summary": "", "key_points": [], "used_ids": [], "chart_id": "", "insufficient": False}
    chat, seen = capture(reply)
    monkeypatch.setattr(answer, "chat", chat)
    monkeypatch.setattr(switches, "USE_HCX", use_hcx)
    monkeypatch.delenv("HCX_MODEL", raising=False)
    out = answer.answer_from_records("혼인건수 추이", [view().model_dump(mode="json")])
    assert out["answer"] == "답" and seen["kw"]["model"] == model
