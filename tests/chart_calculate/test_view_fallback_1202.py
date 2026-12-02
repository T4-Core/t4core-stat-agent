"""[NEW 12-02] 'View 신뢰' 대체 (backend/agent/switches.py 의 TRUST_VIEW_INDICATOR · planner._Planner.view_fallback)

스위치가 켜져 있으면 모듈 3 이 차트나 질문용 계산을 비울 때 받은 View 를 값 그대로(raw) 넘긴다 → 모듈 5 가 그리고 모듈 6 이 답한다.
  ② 막는 규칙에 걸림                         → 참고 (차트 제목 '(참고)', 질문용 계산은 모듈 6 의 '참고 결과')
  ③ 계획 없음 · 쓸 표 없음 · 질문용 계산 없음 → 값 조회(raw) 질문이면 정식, 계산을 물은 질문이면 참고
스위치가 꺼져 있으면 지금처럼 비운다. 테스트 기본은 끔이고(tests/conftest.py), 켬은 @pytest.mark.trust_view 로 켠다. HCX 는 부르지 않는다.
"""
import pytest

from backend.agent.chart_calculate.planner import Decision, make_plan
from backend.agent.chart_calculate.pipeline import run_module3
from backend.schemas.chart import ChartRequest, Module3Request
from backend.schemas.query import QueryBundle
from backend.schemas.record import Record

RID = "view::101_INH_1B8000F_03::Y::q-1::trend"
YEARS = ["2021", "2022", "2023", "2024", "2025"]
VALUES = [192507.0, 191690.0, 193657.0, 222412.0, 240326.0]
TABLE = "혼인건수, 조혼인율"
MONTHLY = "최근 12개월 월별 혼인건수 추이"        # 월별을 물었는데 연도 자료 → 주기 불일치로 막힌다 (②)
TREND = "최근 5년 혼인건수 추이"


def marriage(rows=None, columns=("시점", "행정구역별", "항목", "값"), unit="건") -> Record:
    """설명 글(lexical_text) = 표 이름 · 조사명 · 조건 … (backend/rag/view/build.py 와 같은 순서)"""
    rows = rows if rows is not None else [[y, "전국", "혼인건수(건)", v] for y, v in zip(YEARS, VALUES)]
    return Record.model_validate({
        "id": RID, "lexical_text": f"{TABLE} 인구동향조사 시점 {YEARS[0]}~{YEARS[-1]} 전국 {unit}", "parent_id": "table::x",
        "table": {"columns": list(columns), "rows": rows},
        "metadata": {"prd_se": "Y", "view_type": "trend", "survey_nm": "인구동향조사", "unit": unit}})


def bundle(original=TREND) -> QueryBundle:
    return QueryBundle(query_id="q", original=original, sub_questions=["하위 질문"],
                       sub_filters=[{"지표": ["혼인건수"], "시점": [int(y) for y in YEARS]}])


def chart(measure="raw", chart_type="line", view_ids=(RID,)) -> ChartRequest:
    return ChartRequest(chart_id="c1", sub_question_ids=["q-1"], chart_type=chart_type, measure=measure,
                        view_ids=list(view_ids), fallback_charts=["bar"])


def planned(charts=None) -> Decision:
    """HCX 가 차트와 질문용 계산을 모두 정한 결정"""
    return Decision.model_validate({
        "charts": [{"chart_id": c.chart_id, "record_id": RID, "select": {"시점": YEARS}} for c in charts or [chart()]],
        "answers": [{"sub_question_id": "q-1", "op": "raw",
                     "operands": [{"record_id": RID, "item": "혼인건수(건)", "select": {}}]}]})


def plan_of(decision, original=TREND, charts=None, records=None):
    return make_plan(charts or [chart()], records or [marriage()], decision, bundle(original))[0]


def fallback_notes(cp):
    return [n for n in cp.notes if "[View 신뢰 · 대체]" in n]


# ── 스위치 끔: 지금처럼 비운다 ──────────────────────────────────────
def test_switch_off_leaves_a_blocked_set_empty():
    cp = plan_of(planned(), MONTHLY)
    assert cp.plans == [] and cp.answer_steps == [] and len(cp.withheld) == 2 and not fallback_notes(cp)


def test_switch_off_leaves_a_missing_plan_empty():
    cp = plan_of(Decision())
    assert cp.plans == [] and cp.answer_steps == [] and not fallback_notes(cp)


# ── ② 막는 규칙에 걸림 → 참고 ────────────────────────────────────────
@pytest.mark.trust_view
def test_blocked_chart_and_answer_show_the_view_as_reference():
    cp = plan_of(planned(), MONTHLY)
    pl = cp.plans[0]
    assert (pl.chart_id, pl.measure, pl.select, [s.op for s in pl.steps]) == ("c1", "raw", {}, ["raw"])
    assert pl.title == "2021~2025 혼인건수(건) (참고)"
    assert pl.chart_type == "line" and pl.fallback_charts == ["bar"]
    assert [(s.op, s.sub_question_id) for s in cp.answer_steps] == [("raw", "q-1")]
    assert {(w.sub_question_id, w.chart_id) for w in cp.withheld} == {("q-1", "c1"), ("q-1", None)}   # 사유(보류 기록)는 그대로
    assert f"받은 표 '{TABLE}'의 값을 그대로 참고로 보여 드립니다." in cp.warnings
    assert cp.answer_reuse == {cp.answer_steps[0].step_id: "c1.s1"}       # 차트와 같은 계산 — 다시 계산하지 않는다


# ── ③ 계획 없음 · 쓸 표 없음 · 질문용 계산 없음 ─────────────────────────
@pytest.mark.trust_view
def test_missing_plan_for_a_value_question_is_a_normal_answer():
    cp = plan_of(Decision())
    pl = cp.plans[0]
    assert pl.title == "2021~2025 혼인건수(건)" and pl.select == {}
    assert [(s.op, s.sub_question_id) for s in cp.answer_steps] == [("raw", "q-1")]
    assert cp.withheld == [] and cp.warnings == []                         # ① 값 조회와 같은 정식 답
    assert fallback_notes(cp)


@pytest.mark.trust_view
def test_missing_plan_for_a_calculation_question_is_a_reference():
    cp = plan_of(Decision(), charts=[chart(measure="growth_rate", chart_type="bar")])
    text = f"요청한 증감률을 계산하지 못해 받은 표 '{TABLE}'의 값을 그대로 참고로 보여 드립니다."
    assert cp.plans[0].title.endswith("(참고)") and cp.plans[0].measure == "raw"
    assert [(w.sub_question_id, w.chart_id, w.text) for w in cp.withheld] == [("q-1", None, text)]   # 모듈 6 의 '참고 결과'
    assert text in cp.warnings


@pytest.mark.trust_view
def test_chart_decision_without_a_table_falls_back_too():
    cp = plan_of(Decision.model_validate({"charts": [{"chart_id": "c1"}], "answers": []}))
    assert [p.chart_id for p in cp.plans] == ["c1"] and cp.plans[0].measure == "raw"
    assert any("record_id 가 없어" in n for n in cp.notes) and fallback_notes(cp)


@pytest.mark.trust_view
def test_table_only_set_without_an_answer_gets_the_view_as_its_answer():
    sets = [ChartRequest(chart_id="x1", sub_question_ids=["q-1"], chart_type=None, view_ids=[RID])]
    cp = plan_of(Decision(), charts=sets)
    assert cp.plans == []                                                  # 모듈 2 가 차트 없음(표만)으로 정한 세트는 그리지 않는다
    assert [(s.op, s.sub_question_id, s.operands[0].record_id, s.operands[0].item) for s in cp.answer_steps] == \
        [("raw", "q-1", RID, None)]


@pytest.mark.trust_view
def test_set_without_a_view_stays_empty():
    cp = plan_of(Decision(), charts=[chart(view_ids=())])
    assert cp.plans == [] and cp.answer_steps == []
    assert any("세트에 받은 View 가 없어 대체하지 않음" in n for n in cp.notes)


@pytest.mark.trust_view
def test_charts_and_answers_that_have_a_plan_are_untouched():
    cp = plan_of(planned())
    assert cp.plans and cp.answer_steps and not fallback_notes(cp)
    assert not cp.plans[0].title or "(참고)" not in cp.plans[0].title


@pytest.mark.trust_view
def test_summary_rows_are_left_out_of_the_view_fallback():
    rows = [["2024", "만족", 61.2], ["2024", "불만족", 38.8], ["2024", "사례수", 1000.0]]
    cp = plan_of(Decision(), charts=[chart(chart_type="bar")], records=[marriage(rows, ("시점", "항목", "값"), unit="%")])
    assert cp.plans[0].select == {"항목": ["만족", "불만족"]}


# ── 모듈 3 → 모듈 6: 차트가 그려지고, 답변은 '참고 결과' 로 ─────────────────
@pytest.mark.trust_view
def test_module3_draws_the_reference_chart_and_module6_writes_it_as_reference():
    from backend.agent.answer_compose.pipeline import run_module6
    from backend.schemas.answer import Module6Request
    from tests.answer_compose._data import fake

    req = Module3Request(records=[marriage()], query_bundle=bundle(MONTHLY), charts=[chart()])
    out = run_module3(req, decision=planned())
    assert out.validation["c1"].content_built and out.chart_contents[0].title.endswith("(참고)")
    assert [(r.step_id, r.op, r.sub_question_id) for r in out.calc_results] == [("a1", "raw", "q-1")]

    reply = {"answer": "요청한 월별 자료가 없어 답변할 수 없습니다. 참고로 혼인건수는 {a1.r0.key} {a1.r0}입니다."}
    chat = fake(reply, reply)
    m6 = run_module6(Module6Request(query_bundle=req.query_bundle, records=req.records, calc_results=out.calc_results,
                                    displays=out.displays, answer_steps=out.chart_plan.answer_steps,
                                    plan_warnings=out.chart_plan.warnings, withheld=out.chart_plan.withheld), chat=chat)
    user = chat.calls[0][1]["content"]
    assert "참고 결과" in user                                              # 모듈 6 이 대체(참고) 값으로 본다
    assert any("참고로 보여 드립니다" in c.text for c in m6.caveats)
    assert [t.kind for t in m6.tables][-1] == "view"                        # 근거 표: 쓴 View
