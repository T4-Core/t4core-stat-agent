"""[NEW] 대화 Agent 조립 함수 (KOS-63) — run_chat 과 같은 흐름을 공개 함수·공개 인자로만 다시 조립

  run_turn_pipeline(question, …, analysis_state=, query_id=, search_fn=, on_ambiguous=, decision=, mods=)
      → run_chat 과 같은 모양의 dict (backend/agent/pipeline.py)

run_chat 은 run_modules_with_qa 에 decision · mods 를 넘기지 않아 Decision 수집 · 검색 기록 · 고정 표 경로가 없다.
기존 파일을 고치지 않으므로 응답 조립(_finish · _missing_notes · _first_option · _answer)은 여기서 같은 동작으로 다시 쓴다.
같은 입력·옵션에서 run_chat 과 결과가 같은지는 tests/conversation/test_pipeline_equivalence.py 가 고정한다.
"""
from __future__ import annotations

import time

from backend.agent.pipeline import OUT_OF_SCOPE_RESULT


def first_option(conf):
    return conf["options"][0]["option_id"] if conf.get("options") else None


def missing_notes(vs):
    from backend.rag.view.viewset import missing_indicator_note
    return [m for u in vs.get("units") or [] if (m := missing_indicator_note(u))]


def _answer_default(question, analysis, vs, max_rows):
    from backend.agent.answer import answer_from_records
    units = vs.get("units") or []
    missing = missing_notes(vs)
    if missing and not vs.get("records"):
        return {**OUT_OF_SCOPE_RESULT, "answer": f"{missing[0]}. 다른 지표의 값으로 대신 답하지 않았습니다.",
                "caveats": missing}
    by_view = {v["record"]["id"]: (u, v) for u in units for v in u["views"]}
    tbl_nm = {c["tbl_id"]: c.get("tbl_nm") for u in units for c in u.get("candidates") or []}
    records = vs.get("records") or []
    notes = {r["id"]: by_view[r["id"]][1]["notes"] for r in records if r["id"] in by_view}
    titles = {r["id"]: tbl_nm[t] for r in records if tbl_nm.get(t := (r.get("source") or {}).get("tbl_id"))}
    groups = {r["id"]: by_view[r["id"]][0]["unit_id"] for r in records if r["id"] in by_view}
    vb = (analysis or {}).get("view_bundle") or vs.get("view_bundle") or {}
    queries = [vb.get("search_text") or question] + list(vb.get("sub_questions") or [])
    return answer_from_records(question, records, notes, titles, max_rows, queries,
                               groups=groups if len(units) > 1 else None)


# [CHANGED KOS-69] 이전: def run_modules_step(out, vs, analysis, draw, max_rows, decision=None, mods=None)
def run_modules_step(out, vs, analysis, draw, max_rows, decision=None, mods=None, pick_views=False, trust_item=False):
    """모듈 2→3→5→6 (QA) → out["modules"] · out["result"]. run_chat 의 answer_mode=modules 와 같은 조립
    pick_views · trust_item: [NEW KOS-69] QA 에 그대로 — 실제 켬 · 끔은 switches.USE_VIEW_PICK · TRUST_LLM_ITEM 을 QA 노드가 본다"""
    from backend.agent.conversation import progress
    from backend.agent.modules import as_answer_result
    from backend.agent.qa import run_modules_with_qa
    p = progress.current()
    if p is not None:                                  # 진행 표시: 모듈 교체 키를 감싸 단계 기록 (기록기 없으면 mods 그대로)
        mods = progress.wrap_mods(mods, p, decision is not None)
    out["modules"] = run_modules_with_qa(vs, analysis=analysis, draw=draw, max_rows=max_rows, decision=decision,
                                         mods=mods, pick_views=pick_views, trust_item=trust_item)  # [CHANGED KOS-69] 이전: mods=mods)
    qa = out["modules"]["qa"]
    if p is not None:
        p.end("qa", progress.qa_summary(qa))
    if out["modules"].get("answer"):
        out["result"] = as_answer_result(out["modules"])
        if qa["message"]:
            out["result"]["caveats"] = list(out["result"]["caveats"]) + [qa["message"]]
    else:
        out["result"] = {**OUT_OF_SCOPE_RESULT, "answer": qa["message"] or "답변을 만들지 못했습니다.", "caveats": []}
    if missing := missing_notes(vs):
        out["result"]["caveats"] = list(dict.fromkeys(missing + out["result"]["caveats"]))
    out["notes"] += out["modules"]["notes"]


def run_turn_pipeline(question, *, today=None, top_k=None, n_views=None, max_rows=40, auto_select=True,
                      overrides=None, previous=None, selections=None, view_selections=None, answer_mode="default",
                      draw=True, analysis_state=None, query_id=None, search_fn=None, on_ambiguous=None,
                      decision=None, mods=None, pick_views=True, trust_item=True):
    """analysis_state 가 있으면 재작성 HCX 를 부르지 않는다(analyze(previous={"state": …})).
    search_fn · on_ambiguous 로 검색 기록·고정 표·이전 선택 유지를 끼운다. decision · mods 는 QA 에 그대로
    [NEW KOS-69] pick_views · trust_item: 첫 질문 경로(backend/agent/pipeline.run_chat)처럼 켜서 QA 에 넘긴다 (스위치가 꺼져 있으면 QA 가 끈다).
      사용자가 표를 직접 고른 경우(view_selections)는 그 선택을 따르도록 View 고르기만 끈다 — run_chat 과 같은 규칙"""
    from backend.agent.conversation import progress
    from backend.rag.query_analyzer.analyze import analyze
    from backend.rag.view.viewset import apply_selections, build_viewset
    timings, t0 = {}, time.time()
    prev = previous or {}
    out = {"question": question, "analysis": None, "views": None, "records": [], "result": None, "notes": [],
           "timings": timings, "saved": None}

    if view_selections and prev.get("views"):
        analysis = prev.get("analysis")
        t = time.time()
        sels = [s if isinstance(s, dict) else s.model_dump() for s in view_selections]
        with progress.step("search") as st:
            vs, _ = apply_selections(prev["views"], sels)
            st.summary = {**progress.search_summary(vs, False), "검색": "생략 (표 선택 이어가기)"}
        timings["select"] = round(time.time() - t, 2)
    else:
        t = time.time()
        if selections:
            prev_analysis = prev.get("analysis")
        else:
            prev_analysis = {"state": analysis_state} if analysis_state else None
        kw = {"query_id": query_id} if query_id else {}
        with progress.step("analyze") as st:
            analysis = analyze(question, today, overrides=overrides or None, previous=prev_analysis,
                               selections=selections, **kw)
            st.summary = progress.analysis_summary(analysis, bool(prev_analysis))
        timings["analyze"] = round(time.time() - t, 2)
        out["analysis"] = analysis
        out["notes"] += analysis.get("notes") or []
        if analysis["status"] != "ok":
            out["status"] = analysis["status"]
            if analysis["status"] == "out_of_scope":
                out["result"] = dict(OUT_OF_SCOPE_RESULT)
            return _finish(out, t0)
        t = time.time()
        vkw = {"search_fn": search_fn} if search_fn is not None else {}
        with progress.step("search") as st:
            vs = build_viewset(analysis, top_k=top_k, n_views=n_views, overrides=overrides or None,
                               on_ambiguous=on_ambiguous or (first_option if auto_select else None), **vkw)
            st.summary = progress.search_summary(vs, getattr(search_fn, "__name__", "") == "pinned")
        timings["views"] = round(time.time() - t, 2)

    out.update(analysis=analysis, views=vs, records=vs.get("records") or [])
    out["notes"] += [f"[{u['unit_id']}] {n}" for u in vs.get("units") or [] for n in u.get("notes") or []]
    if vs["status"] != "ok":
        out["status"] = vs["status"]
        return _finish(out, t0)
    t = time.time()
    if answer_mode == "none":                          # RECHART 복원: View 까지만 (답변은 차트 교체 뒤에)
        out["status"] = "ok"
        return _finish(out, t0)
    if answer_mode == "modules":
        run_modules_step(out, vs, analysis, draw, max_rows, decision, mods,      # [CHANGED KOS-69] 이전: (…, decision, mods)
                         pick_views=pick_views and not (view_selections and prev.get("views")), trust_item=trust_item)
    else:
        out["result"] = _answer_default(question, analysis, vs, max_rows)
    timings["answer"] = round(time.time() - t, 2)
    out["status"] = "ok"
    return _finish(out, t0)


def _finish(out, t0):
    out["timings"]["total"] = round(time.time() - t0, 2)
    return out
