"""run_turn_pipeline ↔ run_chat 동등성 — 같은 입력·모의·옵션이면 응답 구조와 값이 같다 (timings 제외)"""
import copy

import pytest

import backend.agent.answer as answer_mod
import backend.agent.modules as modules_mod
import backend.agent.pipeline as chat_pipeline
import backend.agent.qa as qa_mod
import backend.rag.query_analyzer.analyze as analyze_mod
import backend.rag.view.viewset as viewset_mod
from backend.agent.conversation.pipeline import run_turn_pipeline


def _analysis(q, status="ok"):
    return {"status": status, "question": q, "query_id": "q1", "notes": ["분석 메모"], "state": {"s": 1},
            "clarifications": [{"slot": "시점", "options": []}] if status == "needs_clarification" else [],
            "view_bundle": {"query_id": "q1", "original": q, "search_text": q, "sub_questions": []}}


def _vs(status="ok", missing=False):
    rec = {"id": "view::T1::A::q1-1::v", "source": {"tbl_id": "T1"}}
    unit = {"unit_id": "main", "notes": ["단위 메모"], "views": [{"record": rec, "notes": ["n"]}],
            "candidates": [{"tbl_id": "T1", "tbl_nm": "표1"}], "_missing": missing}
    return {"status": status, "query_id": "q1", "units": [unit], "records": [] if missing else [rec],
            "pending": [{"unit_id": "main", "selection_token": "tok", "options": [{"option_id": "opt-1"}]}]
            if status == "needs_selection" else []}


@pytest.fixture
def mocks(monkeypatch):
    calls = {"analyze": [], "build": [], "apply": [], "qa": []}
    state = {"analysis_status": "ok", "vs_status": "ok", "missing": False}

    def analyze(q, today=None, *, overrides=None, previous=None, selections=None, **kw):
        calls["analyze"].append((q, previous, selections))
        return _analysis(q, state["analysis_status"])

    def build_viewset(analysis, *, on_ambiguous=None, **kw):
        calls["build"].append(on_ambiguous)
        return _vs(state["vs_status"], state["missing"])

    def apply_selections(vs, sels):
        calls["apply"].append(sels)
        out = copy.deepcopy(vs)
        out["status"], out["pending"] = "ok", []
        return out, []

    def run_qa(vs, analysis=None, draw=True, max_rows=50, decision=None, mods=None, **kw):
        calls["qa"].append((decision, mods))
        return {"answer": {"text": "답"}, "qa": {"message": "경고"}, "notes": ["모듈 메모"]}

    monkeypatch.setattr(analyze_mod, "analyze", analyze)
    monkeypatch.setattr(viewset_mod, "build_viewset", build_viewset)
    monkeypatch.setattr(viewset_mod, "apply_selections", apply_selections)
    monkeypatch.setattr(viewset_mod, "missing_indicator_note", lambda u: "지표 없음" if u.get("_missing") else None)
    monkeypatch.setattr(qa_mod, "run_modules_with_qa", run_qa)
    monkeypatch.setattr(modules_mod, "as_answer_result", lambda m: {"answer": m["answer"]["text"], "caveats": []})
    fake_answer = lambda q, recs, *a, **kw: {"answer": f"{q}:{len(recs)}", "caveats": []}  # noqa: E731
    monkeypatch.setattr(answer_mod, "answer_from_records", fake_answer)
    monkeypatch.setattr(chat_pipeline, "answer_from_records", fake_answer)
    return calls, state


def _strip(out):
    out = copy.deepcopy(out)
    out.pop("timings", None)
    return out


CASES = [
    ("ok_modules_soft_auto", {}, {"answer_mode": "modules", "auto_select": True}),
    ("ok_modules_strict_manual", {}, {"answer_mode": "modules", "auto_select": False}),
    ("ok_default", {}, {"answer_mode": "default"}),
    ("needs_clarification", {"analysis_status": "needs_clarification"}, {"answer_mode": "modules"}),
    ("out_of_scope", {"analysis_status": "out_of_scope"}, {"answer_mode": "modules"}),
    ("needs_selection", {"vs_status": "needs_selection"}, {"answer_mode": "modules", "auto_select": False}),
    ("missing_indicator_modules", {"missing": True}, {"answer_mode": "modules"}),
    ("missing_indicator_default", {"missing": True}, {"answer_mode": "default"}),
]


@pytest.mark.parametrize("name,st,opts", CASES, ids=[c[0] for c in CASES])
def test_first_turn_equivalent(mocks, name, st, opts):
    calls, state = mocks
    state.update(st)
    old = chat_pipeline.run_chat("2024년 서울 인구", "2026-11-02", **opts)
    new = run_turn_pipeline("2024년 서울 인구", today="2026-11-02", **opts)
    assert _strip(new) == _strip(old)
    if calls["build"]:                                                   # 자동 선택 여부도 같음
        assert (calls["build"][0] is None) == (calls["build"][1] is None)


def test_selections_continuation_equivalent(mocks):
    calls, state = mocks
    state["analysis_status"] = "needs_clarification"
    prev = run_turn_pipeline("서울 인구", answer_mode="modules")
    state["analysis_status"] = "ok"
    sel = {"시점": ["2024"]}
    old = chat_pipeline.run_chat("서울 인구", previous=prev, selections=sel, answer_mode="modules")
    new = run_turn_pipeline("서울 인구", previous=prev, selections=sel, answer_mode="modules")
    assert _strip(new) == _strip(old)
    assert calls["analyze"][-1][1] == calls["analyze"][-2][1] == prev["analysis"]


def test_view_selections_continuation_equivalent(mocks):
    calls, state = mocks
    state["vs_status"] = "needs_selection"
    prev = run_turn_pipeline("서울 인구", answer_mode="modules", auto_select=False)
    sels = [{"selection_token": "tok", "option_id": "opt-1"}]
    old = chat_pipeline.run_chat("서울 인구", previous=prev, view_selections=sels, answer_mode="modules")
    new = run_turn_pipeline("서울 인구", previous=prev, view_selections=sels, answer_mode="modules")
    assert _strip(new) == _strip(old) and new["status"] == "ok"


def test_state_path_and_injections_are_passed(mocks):
    calls, _ = mocks
    marker = object()
    run_turn_pipeline("q", analysis_state={"s": 2}, query_id="qid-1", decision={"charts": []},
                      mods={"module3": marker}, answer_mode="modules")
    assert calls["analyze"][-1][1] == {"state": {"s": 2}}
    assert calls["qa"][-1] == ({"charts": []}, {"module3": marker})
