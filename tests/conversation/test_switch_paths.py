"""[NEW KOS-69] 멀티턴도 첫 질문 경로처럼 View 고르기(switches.USE_VIEW_PICK) · 모듈 3 항목 신뢰(switches.TRUST_LLM_ITEM)를 켜서 QA 에 넘긴다

실제 켬 · 끔은 QA 노드가 스위치로 정한다 (tests/test_view_pick_1205.py). 여기서는 멀티턴이 넘기는 인자와 Capture 전달만 본다.
"""
from types import SimpleNamespace

import pytest

from backend.agent import qa
from backend.agent.conversation.capture import Capture
from tests.conversation.test_api_contract import PIE, START, dialog  # noqa: F401


@pytest.fixture
def qa_kwargs(dialog, monkeypatch):  # noqa: F811
    """dialog 의 가짜 QA 를 감싸 호출마다 키워드 인자를 기록한다"""
    seen, inner = [], qa.run_modules_with_qa

    def spy(vs, **kw):
        seen.append(kw)
        return inner(vs, **kw)
    monkeypatch.setattr(qa, "run_modules_with_qa", spy)
    return seen


def flags(kw):
    return kw.get("pick_views"), kw.get("trust_item")


# ── 경로별 인자 ──────────────────────────────────────────────────
def test_new_and_refilter_turn_both_on(dialog, qa_kwargs):  # noqa: F811
    assert dialog.send(START)["conversation"]["action"] == "NEW"
    assert dialog.send("대구도 보여줘")["conversation"]["action"] == "REFILTER"
    assert len(qa_kwargs) == 2 and all(flags(kw) == (True, True) for kw in qa_kwargs)


def test_rechart_keeps_trust_item_but_turns_view_pick_off(dialog, qa_kwargs):  # noqa: F811
    """차트 표현만 바뀐 질문으로 View 를 다시 고르면 다른 표로 바뀔 수 있다 — RECHART 는 같은 자료로 차트만 바꾼다"""
    dialog.send(START)
    assert dialog.send(PIE)["conversation"]["action"] == "RECHART"
    assert flags(qa_kwargs[0]) == (True, True)
    assert qa_kwargs[1:] and all(flags(kw) == (False, True) for kw in qa_kwargs[1:])


def test_user_picked_table_turns_view_pick_off_but_keeps_trust_item(monkeypatch):
    import backend.rag.query_analyzer.analyze as analyze_mod
    import backend.rag.view.viewset as viewset_mod
    from backend.agent.conversation.pipeline import run_turn_pipeline
    calls = []

    def fake_qa(vs, **kw):
        calls.append(kw)
        return {"qa": {"message": None}, "answer": None, "notes": []}
    vs = {"status": "ok", "units": [], "records": []}
    monkeypatch.setattr(qa, "run_modules_with_qa", fake_qa)
    monkeypatch.setattr(analyze_mod, "analyze", lambda *a, **k: {"status": "ok", "notes": []})
    monkeypatch.setattr(viewset_mod, "build_viewset", lambda *a, **k: vs)
    monkeypatch.setattr(viewset_mod, "apply_selections", lambda views, sels: (views, None))
    run_turn_pipeline("서울 인구", answer_mode="modules")
    run_turn_pipeline("서울 인구", answer_mode="modules", previous={"views": vs, "analysis": {"status": "ok"}},
                      view_selections=[{"unit_id": "main", "record_id": "r1"}])
    assert [flags(c) for c in calls] == [(True, True), (False, True)]


def test_run_modules_step_default_stays_off(monkeypatch):
    """직접 부르는 쪽(RECHART)이 켜서 넘긴다. 기본값은 지금과 같이 끔"""
    from backend.agent.conversation.pipeline import run_modules_step
    calls = []
    monkeypatch.setattr(qa, "run_modules_with_qa", lambda vs, **kw: calls.append(kw) or
                        {"qa": {"message": None}, "answer": None, "notes": []})
    run_modules_step({"notes": []}, {"units": []}, {"status": "ok"}, False, 40)
    assert flags(calls[0]) == (False, False)


# ── Capture: 항목 신뢰를 모듈 3 까지 넘긴다 ──────────────────────────
def trace_run(log):
    def run(request, decision=None, chat=None, **kw):
        log.append(kw)
        return SimpleNamespace(decide=SimpleNamespace(decision={"d": 1}), output={"out": 1})
    return run


def test_capture_forwards_trust_item_and_still_records_decision():
    log = []
    cap = Capture(run=trace_run(log))
    out = cap("req", None, None, trust_item=True)
    assert log == [{"trust_item": True}] and cap.adopted(out) == {"d": 1}


def test_capture_without_trust_item_calls_run_with_three_arguments():
    def run(request, decision=None, chat=None):               # 테스트가 끼우는 run 은 trust_item 을 모른다
        return SimpleNamespace(decide=None, output={"out": 2})
    assert Capture(run=run)("req") == {"out": 2}
