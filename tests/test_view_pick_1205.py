"""[NEW 12-05] View 고르기 — backend/agent/view_pick.py · QA prepare_m2 · pipeline.run_chat

  골든 12-05 ONE '2017년 한국인 아내와 외국인 남편의 결혼은 몇 건이야?':
  1순위 View(시도/시군구별 외국인과의 혼인)는 '남편-전체혼인건수 · 아내-전체혼인건수' 만 담아 264,455건(전체 혼인)으로 답했다.
  2순위(외국인 남편의 국적별 혼인) · 3순위(한국인 아내의 혼인종류/외국인 남편의 국적별 혼인)는 5,966건 (물은 값).
  [CHANGED 12-06] LLM 이 1 · 2 · 3순위를 모두 보고 가장 맞는 View(best)를 고른다. 이전: 1순위에 빠진 것이 있을 때만 규칙이 바꿨다.
  LLM 은 가짜 chat 으로 넣는다 (실제 LLM 을 부르지 않는다).
"""
import copy

import pytest

from backend.agent import switches, view_pick
from backend.agent.modules import view_input_of

QID = "b780ab26"
QUESTION = "2017년 한국인 아내와 외국인 남편의 결혼은 몇 건이야?"
R1, R2, R3 = (f"view::101_{t}::Y::{QID}-{i}::value" for i, t in ((1, "DT_1B83A24"), (2, "DT_1B83B30"), (3, "DT_1B83A22")))
T1, T2, T3 = "시도/시군구별 외국인과의 혼인", "시도/시군구/외국인 남편의 국적별 혼인", "한국인 아내의 혼인종류/외국인 남편의 국적별 혼인"
WHY = "표 이름에 한국인 아내와 외국인 남편이 그대로 있다"
ONE_VERDICT = {"units": [{"unit": "U1", "views": [{"view": 1, "missing": ["한국인 아내·외국인 남편 구분"]},
                                                  {"view": 2, "missing": []}, {"view": 3, "missing": []}],
                          "reason": WHY, "best": 3}]}


def verdict(best, missing=([], [], []), reason=WHY):
    return {"units": [{"unit": "U1", "views": [{"view": i, "missing": list(m)} for i, m in enumerate(missing, 1)],
                       "reason": reason, "best": best}]}


def record(rid, tbl, name, columns, row):
    return {"id": rid, "lexical_text": f"{name} 인구동향조사 시점 2017", "table": {"columns": columns, "rows": [row]},
            "doc_type": "view", "parent_id": f"table::101_{tbl}",
            "metadata": {"survey_nm": "인구동향조사", "view_type": "value", "prd_se": "Y", "prd_from": "2017", "prd_to": "2017",
                         "unit": "건"},
            "source": {"table_key": f"101_{tbl}", "org_id": "101", "tbl_id": tbl,
                       "kosis_url": f"https://kosis.kr/statHtml/statHtml.do?orgId=101&tblId={tbl}"},
            "notes": [], "match": {"rank": int(rid.split("-")[1].split("::")[0]), "cover": 1.0, "unmet": []}}


def records():
    r1 = record(R1, "DT_1B83A24", T1, ["시점", "시군구별", "항목", "값"], ["2017", "전국", "남편-전체혼인건수", 264455.0])
    r1["table"]["rows"].append(["2017", "전국", "아내-전체혼인건수", 264455.0])
    r2 = record(R2, "DT_1B83B30", T2, ["시점", "시군구별", "외국인 남편의 국적별", "항목", "값"], ["2017", "전국", "계", "혼인", 5966.0])
    r3 = record(R3, "DT_1B83A22", T3, ["시점", "외국인 남편의 국적별", "한국인 아내의 혼인종류별", "항목", "값"],
                ["2017", "계", "총계", "혼인", 5966.0])
    return [r1, r2, r3]


def viewset():
    recs = records()
    filters = {"시점": [2017], "대상": ["혼인"], "지표": ["혼인건수"], "조건": ["외국인"], "의도": "값 조회"}
    cands = [{"rank": i, "tbl_id": r["source"]["tbl_id"], "tbl_nm": t, "survey_nm": "인구동향조사", "score": s, "has_view": True}
             for i, (r, t, s) in enumerate(zip(recs, (T1, T2, T3), (0.116, 0.096, 0.114)), 1)]
    unit = {"unit_id": "main", "query": "외국인 혼인건수 한국인 아내 남편의", "filters": filters, "candidates": cands, "notes": [],
            "views": [{"record": r, "notes": [], "rank": i, "tbl_id": r["source"]["tbl_id"]} for i, r in enumerate(recs, 1)],
            "conflict": {"unit_id": "main", "status": "ok"}, "selected": None, "stitched": {}}
    vb = {"query_id": QID, "original": QUESTION, "rewritten": "2017년 외국인 혼인건수", "intent": "값 조회",
          "filters": filters, "sub_questions": []}
    return {"query_id": QID, "status": "ok", "original": QUESTION, "units": [unit], "records": recs, "view_bundle": vb}


def fake_chat(reply, calls=None):
    def chat(messages, schema=None, **kw):
        if calls is not None:
            calls.append(messages)
        if isinstance(reply, Exception):
            raise reply
        return copy.deepcopy(reply)
    return chat


def no_llm(messages, schema=None, **kw):
    raise AssertionError("이 경로에서는 LLM 을 부르면 안 된다")


def first_view_ids(view_input):
    return [min(u["views"], key=lambda v: v["rank"])["record"]["id"] for u in view_input["units"]]


# ── view_pick: LLM 에 보이는 글 ──────────────────────────────────────
def test_prompt_shows_table_row_and_column_names_but_no_values():
    calls = []
    view_pick.pick_views(view_input_of(viewset()), QUESTION, [], chat=fake_chat(ONE_VERDICT, calls))
    system, user = calls[0][0]["content"], calls[0][1]["content"]
    assert f"[질문] {QUESTION}" in user and "[하위 질문 U1] 질문 전체" in user
    assert f"View 1 · 표 '{T1}' (조사 인구동향조사 · 단위 건)" in user
    assert "항목: 남편-전체혼인건수, 아내-전체혼인건수" in user and "외국인 남편의 국적별: 계" in user
    assert "264455" not in user and "5966" not in user                         # 값(숫자)은 보이지 않는다
    assert "best" in system and "View 번호 = 검색 순위" in system               # [CHANGED 12-06] 고르는 것도 LLM


def test_long_columns_put_question_words_first_and_are_cut():
    table = {"columns": ["시점", "시군구별", "값"],
             "rows": [[str(y), f"지역{i:02d}", 1.0] for i, y in enumerate(range(2000, 2020))] + [["2019", "이천시", 1.0]]}
    lines = view_pick._column_lines(table, view_pick.question_words("이천시의 인구"))
    assert lines[0] == "시점: 2000~2019 (20개)"
    assert lines[1].startswith("시군구별: 이천시, 지역00") and lines[1].endswith("… 외 6개")


# ── view_pick: LLM 이 고른 View 를 1순위로 ─────────────────────────────
def test_one_question_uses_the_view_the_llm_picked():
    vi = view_input_of(viewset())
    out, notes = view_pick.pick_views(vi, QUESTION, [], chat=fake_chat(ONE_VERDICT))
    assert first_view_ids(out) == [R3]
    assert [(v["record"]["id"], v["rank"]) for v in out["units"][0]["views"]] == [(R3, 1), (R1, 2), (R2, 3)]
    assert notes == [f"{view_pick.TAG} main: LLM 이 3순위 '{T3}' 를 고름 (1순위 '{T1}' 대신 · "
                     f"1순위에 없음: 한국인 아내·외국인 남편 구분 · 이유: {WHY})"]
    assert first_view_ids(vi) == [R1]                                           # 받은 입력은 그대로 (사본만 바꾼다)


def test_llm_may_pick_a_lower_view_even_when_the_first_lacks_nothing():
    """[CHANGED 12-06] 이전: 1순위에 빠진 것이 없으면 규칙이 그대로 뒀다. 이제 LLM 이 더 맞다고 고른 View 를 쓴다"""
    out, notes = view_pick.pick_views(view_input_of(viewset()), QUESTION, [], chat=fake_chat(verdict(2, reason="더 바로 답이 됨")))
    assert first_view_ids(out) == [R2]
    assert notes == [f"{view_pick.TAG} main: LLM 이 2순위 '{T2}' 를 고름 (1순위 '{T1}' 대신 · 이유: 더 바로 답이 됨)"]


def test_llm_picks_the_first_view():
    vi = view_input_of(viewset())
    out, notes = view_pick.pick_views(vi, QUESTION, [], chat=fake_chat(verdict(1, reason="")))
    assert out is vi and notes == [f"{view_pick.TAG} main: LLM 이 1순위 '{T1}' 를 고름 (검색 순서 그대로)"]


@pytest.mark.parametrize("best", [0, 4, "둘", None, True])
def test_unreadable_view_number_keeps_search_order(best):
    vi = view_input_of(viewset())
    out, notes = view_pick.pick_views(vi, QUESTION, [], chat=fake_chat(verdict(best)))
    assert out is vi and notes == [f"{view_pick.TAG} main: LLM 이 고른 View 번호를 읽지 못함 → 검색 순서 그대로"]


@pytest.mark.parametrize("reply, note_part", [
    (RuntimeError("timeout"), "LLM 호출 실패 → 검색 순서 그대로 (RuntimeError: timeout)"),
    ({"_raw": "모르겠어요"}, "LLM 응답을 읽지 못함 → 검색 순서 그대로"),
    ({"units": [{"unit": "U9", "views": [{"view": 1, "missing": ["x"]}], "best": 2}]}, "LLM 응답을 읽지 못함 → 검색 순서 그대로"),
])
def test_llm_failure_keeps_search_order(reply, note_part):
    vi = view_input_of(viewset())
    out, notes = view_pick.pick_views(vi, QUESTION, [], chat=fake_chat(reply))
    assert out is vi and notes == [f"{view_pick.TAG} {note_part}"]


def test_reads_json_written_as_text():
    import json
    out, _ = view_pick.pick_views(view_input_of(viewset()), QUESTION, [],
                                  chat=fake_chat({"_raw": "결과: " + json.dumps(ONE_VERDICT, ensure_ascii=False)}))
    assert first_view_ids(out) == [R3]


def test_role_units_selected_units_and_single_views_do_not_call_the_llm():
    vs = viewset()
    role = copy.deepcopy(vs)
    role["units"][0]["filters"]["역할"] = "분모"
    assert view_pick.pick_views(view_input_of(role), QUESTION, [], chat=no_llm)[1] == []
    assert view_pick.pick_views(view_input_of(vs), QUESTION, [], skip_units={"main"}, chat=no_llm)[1] == []
    one = copy.deepcopy(vs)
    one["units"][0]["views"] = one["units"][0]["views"][:1]
    assert view_pick.pick_views(view_input_of(one), QUESTION, [], chat=no_llm)[1] == []


def test_sub_question_text_goes_with_its_unit():
    vs = viewset()
    vs["units"][0]["unit_id"] = f"{QID}-2"
    calls = []
    view_pick.pick_views(view_input_of(vs), QUESTION, ["첫째", "2017년 한국인 아내 외국인 남편 혼인건수"],
                         chat=fake_chat(ONE_VERDICT, calls))
    assert "[하위 질문 U1] 2017년 한국인 아내 외국인 남편 혼인건수" in calls[0][1]["content"]


RATE_QUESTION = "2022년 서울과 경기의 1인가구 비율과 고령인구 비율을 함께 비교해줘"
RATE_SUBS = ["2022년 서울특별시 경기도 1인가구 가구수", "2022년 서울특별시 경기도 고령인구비율 비교"]


def rate_viewset(*, complete=False):
    cols = ["시점", "행정구역별(읍면동)", "항목", "값"]
    total = [["2022", "서울특별시", "일반가구_계", 4098818], ["2022", "경기도", "일반가구_계", 5406963]]
    part = [["2022", "서울특별시", "1인가구", 1564187], ["2022", "경기도", "1인가구", 1634147]]
    vs = viewset()
    first, second, elderly = vs["records"]
    for rec, rows, unit in ((first, total + ([r[:2] + ["1인", r[-1]] for r in part] if complete else []), "가구"),
                            (second, part, "가구"), (elderly, [["2022", "서울특별시", "고령인구비율(%)", 17.1]], "%")):
        rec["table"] = {"columns": cols, "rows": rows}
        rec["metadata"].update(unit=unit, prd_from="2022", prd_to="2022")
    shared = {"시점": [2022], "지역": ["서울특별시", "경기도"]}
    filters = [{**shared, "지표": ["가구수"]}, {**shared, "지표": ["고령인구비율"]}]
    u = vs["units"][0]
    vs["units"] = [{**u, "unit_id": f"{QID}-1", "query": RATE_SUBS[0], "filters": filters[0], "views": u["views"][:2]},
                   {**u, "unit_id": f"{QID}-2", "query": RATE_SUBS[1], "filters": filters[1], "views": u["views"][2:]}]
    vs["original"] = RATE_QUESTION
    vs["view_bundle"].update(original=RATE_QUESTION, rewritten=RATE_QUESTION, filters=shared,
                             sub_questions=RATE_SUBS, sub_filters=filters)
    return vs


def test_rate_selection_keeps_the_complete_view_despite_llm_pick():
    view_input = view_input_of(rate_viewset(complete=True))
    out, notes = view_pick.pick_views(view_input, RATE_QUESTION, RATE_SUBS, chat=fake_chat(verdict(2)))
    assert first_view_ids(out) == [R1, R3]
    assert "분자·분모" in notes[0]


def test_rate_selection_prefers_a_complete_view_below_both_incomplete_choices():
    view_input = view_input_of(rate_viewset(complete=True))
    views = view_input["units"][0]["views"]
    complete = views[0]
    other = copy.deepcopy(views[1])
    other["record"]["id"] = "other"
    views[:] = [{**other, "rank": 1}, {**views[1], "rank": 2}, {**complete, "rank": 3}]
    out, _ = view_pick.pick_views(view_input, RATE_QUESTION, RATE_SUBS, chat=fake_chat(verdict(1)))
    assert first_view_ids(out) == [R1, R3]


@pytest.mark.parametrize("as_role", [False, True])
def test_qa_keeps_a_compatible_household_total_in_the_rate_chart_set(monkeypatch, as_role):
    from backend.agent.chart_calculate.pipeline import run_module3
    from backend.agent.chart_calculate.planner import Decision
    from backend.agent.qa import run_modules_with_qa

    vs = rate_viewset()
    if as_role:
        u = vs["units"][0]
        total = u["views"][0]
        role = {"역할": "분모", "지표": ["일반가구"]}
        vs["view_bundle"].update(sub_questions=[*RATE_SUBS, "일반가구"],
                                 sub_filters=[*vs["view_bundle"]["sub_filters"], role])
        vs["units"].append({**u, "unit_id": f"{QID}-3", "query": "일반가구", "filters": role, "views": [total]})
        # 두 대상을 견주는 경로에서도 이미 넘겨 줄 분모를 다시 붙이지 않는지 본다.
        old = copy.deepcopy(total)
        old["record"]["id"] = "stale"
        old["record"]["table"]["rows"] = [["2021", *r[1:]] for r in old["record"]["table"]["rows"]]
        vs["records"].append(old["record"])
        u["views"][0] = old
    monkeypatch.setattr(switches, "USE_VIEW_PICK", True)
    seen = {}
    mods = capture_mods(seen)

    def capture(request, **kwargs):
        seen["request"] = request
        raise RuntimeError("모듈 3 입력만 확인")

    mods["module3"] = capture
    run_modules_with_qa(vs, use_llm_chart=False, draw=False, pick_views=True, chat=fake_chat(verdict(2)), mods=mods)
    req = seen["request"]
    assert seen["m2"] == R2
    assert req.charts[0].view_ids == [R2, R1]
    assert [r.id for r in req.records].count(R1) == 1
    output = run_module3(req, decision=Decision())
    result = next(r for r in output.calc_results if r.op == "share")
    assert [r["value"] for r in result.value] == pytest.approx([38.1619, 30.2230], abs=0.0001)


# ── QA: 모듈 2 · 3 이 같은 View 를 받는다 ─────────────────────────────────
def capture_mods(seen):
    def module2(query_bundle, view_input, use_llm=True):
        rid = first_view_ids(view_input)[0]
        seen["m2"] = rid
        return {"chart_plan": {"query_id": QID, "overlays": [], "charts": [
            {"chart_id": "c1", "sub_question_ids": [f"{QID}-1"], "view_ids": [rid], "chart_type": "bar",
             "requirements": [], "fallback_charts": [], "measure": "raw", "reason": "값 조회", "warnings": [],
             "request": None}]}, "filtered_views": None, "errors": []}

    def module3(request, decision=None, chat=None, **kw):
        seen.setdefault("m3", []).append(([r.id for r in request.records], [c.view_ids for c in request.charts]))
        seen.setdefault("m3_kw", []).append(kw)
        raise RuntimeError("테스트: 모듈 3 입력만 본다")
    return {"chart_decision": module2, "module3": module3}


def run_qa(monkeypatch, pick, switch=True, chat=None):
    from backend.agent.qa import run_modules_with_qa
    monkeypatch.setattr(switches, "USE_VIEW_PICK", switch)
    seen = {}
    kw = {} if pick is None else {"pick_views": pick}
    out = run_modules_with_qa(viewset(), use_llm_chart=False, draw=False, chat=chat or no_llm, mods=capture_mods(seen), **kw)
    return seen, out


def test_qa_gives_modules_2_and_3_the_picked_view(monkeypatch):
    vs_before = viewset()
    seen, out = run_qa(monkeypatch, True, chat=fake_chat(ONE_VERDICT))
    assert seen["m2"] == R3
    assert seen["m3"][0] == ([R3], [[R3]])                                     # 모듈 3: 표 데이터 · 차트 모두 고른 View
    assert any(n.startswith(f"{view_pick.TAG} main:") for n in out["notes"])
    assert viewset() == vs_before                                              # 검색 결과는 그대로


@pytest.mark.parametrize("pick, switch", [(None, True), (False, True), (True, False)])
def test_qa_without_the_option_or_with_the_switch_off_keeps_rank_one(monkeypatch, pick, switch):
    seen, out = run_qa(monkeypatch, pick, switch=switch)                       # no_llm: LLM 을 부르면 실패
    assert seen["m2"] == R1 and seen["m3"][0] == ([R1], [[R1]])
    assert not any(n.startswith(view_pick.TAG) for n in out["notes"])         # 메모도 남기지 않는다


# ── 경로: 첫 질문 경로가 켠다 (View 고르기 · [NEW 12-06] 모듈 3 항목 신뢰) ────────────
# [CHANGED KOS-69] 이전: 첫 질문만 켜고 멀티턴은 넘기지 않는다 — 멀티턴 경로 시험은 tests/conversation/test_switch_paths.py.
#   run_modules_step 의 기본값은 여전히 끔이다 (부르는 쪽이 켜서 넘긴다)
def fake_qa(calls):
    def run(vs, **kw):
        calls.append(kw)
        return {"qa": {"message": None}, "answer": None, "notes": []}
    return run


def test_run_chat_turns_it_on_but_not_when_the_user_picked_a_table(monkeypatch):
    import backend.agent.qa as qa_pkg
    import backend.rag.query_analyzer.analyze as analyze_mod
    import backend.rag.view.viewset as viewset_mod
    from backend.agent.pipeline import run_chat
    calls = []
    monkeypatch.setattr(qa_pkg, "run_modules_with_qa", fake_qa(calls))
    monkeypatch.setattr(analyze_mod, "analyze", lambda *a, **k: {"status": "ok", "notes": []})
    monkeypatch.setattr(viewset_mod, "build_viewset", lambda *a, **k: viewset())
    monkeypatch.setattr(viewset_mod, "apply_selections", lambda views, sels: (views, None))
    run_chat(QUESTION, answer_mode="modules")
    run_chat(QUESTION, answer_mode="modules", previous={"views": viewset(), "analysis": {"status": "ok"}},
             view_selections=[{"unit_id": "main", "record_id": R1}])
    assert [c["pick_views"] for c in calls] == [True, False]
    assert [c["trust_item"] for c in calls] == [True, True]                    # 항목 신뢰는 표를 직접 골라도 켠다


@pytest.mark.parametrize("trust, switch, expected", [
    (True, True, {"trust_item": True}),       # 첫 질문 경로 + 스위치 켬 → 모듈 3 에 넘긴다
    (True, False, {}),                        # 스위치 끔 → 지금과 같은 인자
    (None, True, {}),                         # 넘기지 않은 경로(멀티턴 · /agent/modules) → 지금과 같은 인자
])
def test_qa_passes_trust_item_to_module3_only_when_asked(monkeypatch, trust, switch, expected):
    from backend.agent.qa import run_modules_with_qa
    monkeypatch.setattr(switches, "TRUST_LLM_ITEM", switch)
    seen = {}
    kw = {} if trust is None else {"trust_item": trust}
    run_modules_with_qa(viewset(), use_llm_chart=False, draw=False, chat=no_llm, mods=capture_mods(seen), **kw)
    assert seen["m3_kw"][0] == expected


def test_multiturn_step_does_not_turn_it_on(monkeypatch):
    import backend.agent.qa as qa_pkg
    from backend.agent.conversation.pipeline import run_modules_step
    calls = []
    monkeypatch.setattr(qa_pkg, "run_modules_with_qa", fake_qa(calls))
    run_modules_step({"notes": []}, viewset(), {"status": "ok"}, False, 40)
    assert len(calls) == 1 and not calls[0].get("pick_views") and not calls[0].get("trust_item")
