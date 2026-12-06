"""[NEW 12-04] 같은 차트 · 같은 근거 표는 하나만 — backend/agent/modules.py merge_same_charts · answer_compose/tables.py merge_same_tables

  골든셋 12-04 '2025년에 경기도에서 아내가 죽고 재혼한 남자 중 75세 이상의 비율은?':
  질의 분석이 하위 질문 둘('…혼인건수' · '…재혼')로 나눴고, 두 하위 질문이 같은 표(DT_1B83A12)의 같은 두 줄을 가져왔다
  → 모듈 2 가 차트 c1 · c2 를 만들어 같은 도넛 2개 · 계산 요약의 같은 줄('경기도 75세 이상 남편 46건') 2개 · 같은 원본 표 2개가 나왔다.
  모듈 3 은 그 실행의 HCX 결정을 그대로 넣는다 (decision). HCX · 결과 판정 LLM 은 부르지 않는다 (모듈 6 은 실패하는 가짜 chat → 규칙 문장).
"""
import pytest

from backend.agent import modules, switches
from backend.agent.answer_compose.facts import Facts
from backend.agent.answer_compose.tables import build_tables
from backend.agent.chart_calculate.pipeline import run_module3
from backend.agent.chart_calculate.planner import Decision
from backend.schemas.answer import Module6Request
from backend.schemas.chart import ChartContent, ChartRequest, ChartRequestInfo, Module3Request
from backend.schemas.query import QueryBundle
from backend.schemas.record import Record

QID = "q"
ORIGINAL = "2025년에 경기도에서 아내가 죽고 재혼한 남자 중 75세 이상의 비율은?"
SUBS = ["2025년 경기도 남자 75세 이상 혼인건수", "2025년 경기도 남자 75세 이상 재혼"]
ROLE = "죽고 재혼한 남자"                                                          # 분모 역할 단위 (질의 분석이 붙임)
R1, R2, R3 = (f"view::101_DT_1B83A12::Y::{QID}-{i}-1::breakdown" for i in (1, 2, 3))
COLS = ["시점", "시도별", "연령별", "항목", "값"]
TOTAL, OLD = ["2025", "경기도", "계", "남편", 394.0], ["2025", "경기도", "75세 이상", "남편", 46.0]
TITLE = "2025년 경기도 사별 후 재혼 남자 연령 비율"
REQS = ["non_negative", "parts_sum_to_total", "max_categories_5", "min_categories_2"]
AGE = {"from": 75, "to": None}


def record(rid, rows):
    return Record.model_validate({
        "id": rid, "lexical_text": "시도/사별후 재혼연령별 혼인 인구동향조사 시점 2025 시도별 경기도 남편 건",
        "parent_id": "table::101_DT_1B83A12", "table": {"columns": COLS, "rows": [list(r) for r in rows]},
        "metadata": {"survey_nm": "인구동향조사", "view_type": "breakdown", "prd_se": "Y", "unit": "건"},
        "source": {"tbl_id": "DT_1B83A12", "kosis_url": "https://kosis.kr/statHtml/statHtml.do?orgId=101&tblId=DT_1B83A12"}})


def records(old2=46.0):
    """하위 질문 1 · 2 의 View (같은 표 · 같은 두 줄) + 분모 역할 단위의 View (계 한 줄). old2: 하위 질문 2 의 75세 이상 값"""
    return [record(R1, [TOTAL, OLD]), record(R2, [TOTAL, [*OLD[:4], old2]]), record(R3, [TOTAL])]


def sub_filters():
    base = {"시점": [2025], "지역": ["경기도"], "성별": ["남자"], "연령": AGE, "의도": "비교"}
    return [{**base, "지표": ["혼인건수"]}, {**base, "대상": ["재혼"]}]


def bundle():
    return QueryBundle.model_validate({
        "query_id": QID, "original": ORIGINAL, "intent": "구성비", "sub_questions": SUBS, "sub_filters": sub_filters(),
        "filters": {"시점": [2025], "지역": ["경기도"], "성별": ["남자"], "연령": AGE, "대상": ["재혼"], "지표": ["혼인건수"]}})


def charts():
    """모듈 2 의 세트 (역할 단위의 View R3 를 붙인 뒤)"""
    return [ChartRequest(chart_id=f"c{i}", sub_question_ids=[f"{QID}-{i}"], chart_type="donut", measure="share",
                         requirements=list(REQS), fallback_chart="bar", fallback_charts=["bar", "pie"], view_ids=[rid, R3])
            for i, rid in ((1, R1), (2, R2))]


def m2_plan():
    """모듈 2 출력 chart_plan (역할 단위의 View 를 붙이기 전)"""
    return {"query_id": QID, "overlays": [], "charts": [
        {"chart_id": f"c{i}", "sub_question_ids": [f"{QID}-{i}"], "view_ids": [rid], "chart_type": "donut",
         "requirements": list(REQS), "fallback_charts": ["bar", "pie"], "measure": "share", "reason": "구성비",
         "warnings": [], "request": None} for i, rid in ((1, R1), (2, R2))]}


def sel(age, item=False):
    s = {"시점": ["2025"], "시도별": ["경기도"], "연령별": [age]}
    return {**s, "항목": ["남편"]} if item else s


def decision():
    """골든셋 실행의 모듈 3 HCX 결정 그대로 (id 만 바꿈)"""
    den = {"scope": "question", "basis": "아내가 죽고 재혼한 남자", "label": "사별 후 재혼 남자 대비 비율",
           "operand": {"record_id": R3, "item": "남편", "select": sel("계")}}
    chart = lambda cid, rid: {"chart_id": cid, "chart_type": "donut", "title": TITLE, "record_id": rid,   # noqa: E731
                              "select": sel("75세 이상", item=True), "operands": [], "denominator": den}
    value = lambda role, rid: {"role": role, "record_id": rid, "item": "남편", "select": sel("75세 이상"), "unit": "건"}  # noqa: E731
    return Decision.model_validate({
        "charts": [chart("c1", R1), chart("c2", R2)],
        "answers": [{"sub_question_id": f"{QID}-1", "op": "raw", "operands": [value("value", R1)]},
                    {"sub_question_id": f"{QID}-2", "op": "raw", "operands": [value("value", R2)]},
                    {"sub_question_id": f"{QID}-2", "op": "share", "denominator": den, "operands": [value("part", R2)]}]})


def module3(recs=None):
    return run_module3(Module3Request(records=recs or records(), query_bundle=bundle(), charts=charts()), decision=decision())


@pytest.fixture(scope="module")
def m3():
    out = module3()
    c1, c2 = out.chart_contents                                     # 고치기 전 문제: 같은 도넛 2개
    assert (c1.chart_id, c2.chart_id) == ("c1", "c2")
    assert (c1.chart_type, c1.title, c1.rows) == (c2.chart_type, c2.title, c2.rows) and c1.record_ids != c2.record_ids
    return out


def with_content(m3, cid, **update):
    out = m3.model_copy(deep=True)
    out.chart_contents = [c.model_copy(update=update) if c.chart_id == cid else c for c in out.chart_contents]
    return out


# ── 모듈 3 뒤: 같은 차트 합치기 ─────────────────────────────────────
def test_same_donut_twice_becomes_one_chart_for_both_sub_questions(m3):
    plan = m2_plan()
    cs, out, draw_plan, notes = modules.merge_same_charts(charts(), m3, plan)
    assert [c.chart_id for c in out.chart_contents] == ["c1"] and out.chart_contents[0].title == TITLE
    assert [(c.chart_id, c.sub_question_ids, c.view_ids) for c in cs] == [("c1", [f"{QID}-1", f"{QID}-2"], [R1, R3, R2])]
    assert [(p.chart_id, p.sub_question_ids) for p in out.chart_plan.plans] == [("c1", [f"{QID}-1", f"{QID}-2"])]
    assert list(out.validation) == ["c1"]
    assert [(c["chart_id"], c["sub_question_ids"], c["view_ids"]) for c in draw_plan["charts"]] == \
        [("c1", [f"{QID}-1", f"{QID}-2"], [R1, R2])]                 # 모듈 5 에 넘길 사본
    assert [c["chart_id"] for c in plan["charts"]] == ["c1", "c2"]    # 모듈 2 출력(응답의 chart_plan)은 그대로
    assert len(notes) == 1 and notes[0].startswith(f"{modules.MERGE_TAG} c2 → c1") and notes[-1] in out.chart_plan.notes
    assert out.calc_results == m3.calc_results                       # 계산 결과는 그대로 (답변 · 근거 표는 모듈 6)
    assert [c.chart_id for c in m3.chart_contents] == ["c1", "c2"]  # 받은 모듈 3 출력은 바꾸지 않는다


def test_titles_are_not_compared_and_the_first_title_stays(m3):
    _, out, _, notes = modules.merge_same_charts(charts(), with_content(m3, "c2", title="2025 남편"), m2_plan())
    assert [(c.chart_id, c.title) for c in out.chart_contents] == [("c1", TITLE)] and notes


@pytest.mark.parametrize("update", [
    {"rows": [["2025", "75세 이상", "남편 비중", 12.0], ["2025", "그 외", "남편 비중", 88.0]]},   # 값 하나라도 다르면
    {"chart_type": "pie"},                                                                      # 차트 종류가 다르면
    {"measure": "raw"},                                                                         # 계산 종류가 다르면
])
def test_different_content_is_not_merged(m3, update):
    changed = with_content(m3, "c2", **update)
    cs, out, draw_plan, notes = modules.merge_same_charts(charts(), changed, m2_plan())
    assert notes == [] and out is changed and [c.chart_id for c in cs] == ["c1", "c2"]


def test_user_requested_chart_and_overlay_chart_are_not_merged(m3):
    asked = charts()
    asked[1] = asked[1].model_copy(update={"request": ChartRequestInfo.model_validate(
        {"preferred": [{"text": "도넛", "code": "donut", "supported": True}], "scope": ["c2"]})})
    assert modules.merge_same_charts(asked, m3, m2_plan())[3] == []
    overlay = {**m2_plan(), "overlays": [{"overlay_id": "o1", "charts": ["c1", "c2"]}]}
    assert modules.merge_same_charts(charts(), m3, overlay)[3] == []


def test_source_charts_must_match_too_and_leave_with_their_chart(m3):
    def src(of, value=46.0):
        return ChartContent(chart_id=f"{of}-v", chart_type="bar", measure="raw", title="원래 수치",
                            encoding={"x": "연령별", "y": "값"}, columns=["연령별", "값"],
                            rows=[["계", 394.0], ["75세 이상", value]], options={"source_of": of})
    both = m3.model_copy(deep=True)
    both.chart_contents = [src("c1"), both.chart_contents[0], src("c2"), both.chart_contents[1]]
    _, out, _, notes = modules.merge_same_charts(charts(), both, m2_plan())
    assert [c.chart_id for c in out.chart_contents] == ["c1-v", "c1"] and notes
    only_c2 = m3.model_copy(deep=True)
    only_c2.chart_contents = [only_c2.chart_contents[0], src("c2"), only_c2.chart_contents[1]]
    assert modules.merge_same_charts(charts(), only_c2, m2_plan())[3] == []      # 한쪽에만 원래 수치 차트 → 같은 그림이 아니다


# ── 모듈 6: 같은 줄 · 같은 표 ───────────────────────────────────────
def tables_of(m3, recs=None):
    req = Module6Request(query_bundle=bundle(), records=recs or records(), calc_results=m3.calc_results,
                         displays=m3.displays, answer_steps=m3.chart_plan.answer_steps)
    return build_tables(Facts(req))


def test_summary_row_and_view_table_appear_once(m3):
    ts = tables_of(m3)
    summary, views = ts[0], [t for t in ts if t.kind == "view"]
    assert [r[3] for r in summary.rows] == ["46건", "11.7%"]                     # 이전: 46건 · 46건 · 11.7%
    assert summary.step_ids == ["a1", "a3"] and len(summary.raw_rows) == 2        # 줄과 계산 번호가 짝 (평가 도구가 zip 으로 본다)
    assert [(t.table_id, t.record_ids) for t in views] == [("t_view_1", [R1, R2]), ("t_view_2", [R3])]   # 이전: 같은 표 2개 + 분모 표
    assert views[0].highlight_rows == [1] and views[1].highlight_rows == [0]


def test_different_values_keep_every_row_and_table():
    recs = records(old2=47.0)
    m3 = module3(recs)
    assert modules.merge_same_charts(charts(), m3, m2_plan())[3] == []             # 차트 값이 달라 합치지 않음
    ts = tables_of(m3, recs)
    assert [r[3] for r in ts[0].rows] == ["46건", "47건", "11.9%"]
    assert [t.table_id for t in ts if t.kind == "view"] == ["t_view_1", "t_view_2", "t_view_3"]


# ── 두 경로(일반 run_modules · QA run_modules_with_qa)가 같은 결과 ─────────────────
def viewset():
    role = {"시점": [2025], "지역": ["경기도"], "성별": ["남자"], "의도": "비교", "지표": [ROLE], "역할": "분모"}
    subs, sfs = [*SUBS, ROLE], [*sub_filters(), role]
    vb = {**bundle().model_dump(mode="json", by_alias=True, exclude_none=True), "sub_questions": subs, "sub_filters": sfs}
    recs = [r.model_dump(mode="json") for r in records()]
    units = [{"unit_id": f"{QID}-{i}", "query": q, "filters": f, "candidates": [], "notes": [],
              "views": [{"record": r, "notes": [], "rank": 1, "tbl_id": "DT_1B83A12"}],
              "conflict": {"unit_id": f"{QID}-{i}", "status": "ok"}}
             for i, (q, f, r) in enumerate(zip(subs, sfs, recs), 1)]
    return {"query_id": QID, "status": "ok", "original": ORIGINAL, "units": units, "records": recs, "view_bundle": vb}


def fake_module2(query_bundle, view_input, use_llm=True):
    return {"chart_plan": m2_plan(), "filtered_views": None, "errors": []}


def no_llm(messages, schema=None, **kw):
    raise RuntimeError("테스트: LLM 을 부르지 않는다")


def shape(out):
    return {"drawn": [(d["chart_id"], d["status"], d["title"]) for d in out["drawn"]],
            "charts": [(c["chart_id"], c["sub_question_ids"], c["view_ids"]) for c in out["charts"]],
            "module2": [c["chart_id"] for c in out["chart_plan"]["charts"]],
            "contents": [c["chart_id"] for c in out["module3"]["chart_contents"]],
            "tables": [(t["table_id"], t["record_ids"], t["step_ids"], t["rows"]) for t in out["answer"]["tables"]],
            "render": sorted(out["render_status"]),
            "merged": [n for n in out["notes"] if n.startswith(modules.MERGE_TAG)]}


def test_general_and_qa_paths_draw_one_chart(monkeypatch):
    import backend.agent.chart_decision as m2
    from backend.agent.qa import run_modules_with_qa
    monkeypatch.setattr(m2, "run_chart_decision", fake_module2)
    monkeypatch.setattr(switches, "USE_RESULT_JUDGE", False)                   # 결과 판정 LLM 을 부르지 않는다
    general = modules.run_modules(viewset(), use_llm_chart=False, decision=decision(), chat=no_llm)
    qa = run_modules_with_qa(viewset(), use_llm_chart=False, decision=decision(), chat=no_llm,
                             mods={"chart_decision": fake_module2})
    assert qa["qa"]["stopped_at"] is None
    got = shape(general)
    assert got == shape(qa)
    assert got["drawn"] == [("c1", "drawn", TITLE)]                              # 이전: 같은 도넛 c1 · c2
    assert got["charts"] == [("c1", [f"{QID}-1", f"{QID}-2"], [R1, R3, R2])]
    assert got["module2"] == ["c1", "c2"] and got["contents"] == ["c1"] and got["render"] == ["c1"]
    assert [(t[0], t[1]) for t in got["tables"][1:]] == [("t_view_1", [R1, R2]), ("t_view_2", [R3])]
    assert [r[3] for r in got["tables"][0][3]] == ["46건", "11.7%"] and len(got["merged"]) == 1
