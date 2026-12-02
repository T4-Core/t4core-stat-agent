"""[NEW 12-02] 다른 LLM(backend/agent/switches.py 의 other_llm — HCX 가 아닌 모델을 부를 때)일 때만 동작하는 것

  모듈 3  View 를 대신 보여 줄 때의 문장 '요청한 ○○ 자료를 찾지 못했어요. 대신, 요청하신 질문과 관련된 △△ 자료가 있어 보여드릴게요.'
          계산 질문은 '요청한 ○○ 증감률을 구하지 못했어요. …' · 권장 1(지표 대체)도 참고 · 성별 · 지역을 찾지 못하면 대신 보여 주지 않고
          '요청한 ○○ 자료를 찾지 못했어요.' 만 · 성별 열에서 다른 성별을 고르면 그 성별로 고친다
          비중의 조각(남자인구수 · 여자인구수)을 따로 적은 결정 → 하나로 합쳐 계산 (나누면 각각 100% 라 계산하지 못했다)
  모듈 6  호출이 실패해 규칙 문장으로 답하면 실패 안내 · 계산 결과가 없으면 '찾지 못했어요' 문장만 · 참고 흐름을 검사가 통과시킨다
HCX(other_llm 거짓)일 때는 지금 그대로다. 다른 LLM 은 monkeypatch 로 켠다 (테스트 기본은 HCX). HCX · GPT 는 부르지 않는다.
"""
import pytest

from backend.agent import prompts, prompts_other, switches
from backend.agent.answer_compose.graph import LLM_FAILED
from backend.agent.answer_compose.pipeline import run_module6
from backend.agent.chart_calculate.pipeline import run_module3
from backend.agent.chart_calculate.planner import AnswerDecision, Decision, _Planner, make_plan
from backend.schemas.answer import Module6Request
from backend.schemas.chart import ChartRequest, Module3Request, Withheld
from backend.schemas.query import QueryBundle
from tests.answer_compose._data import fake
from tests.answer_compose._data import request as m6_request
from tests.chart_calculate._views import VID, view
from tests.chart_calculate.test_view_fallback_1202 import MONTHLY, RID, VALUES, YEARS, bundle, chart, marriage, plan_of, planned
from tests.chart_calculate.test_view_trust_1201 import SEX_ASKED, SEX_ROWS, answer_plan, movers_plan

INSTEAD = "요청한 월별 혼인건수 자료를 찾지 못했어요. 대신, 요청하신 질문과 관련된 연도별 혼인건수 자료가 있어 보여드릴게요."


@pytest.fixture
def other(monkeypatch):
    monkeypatch.setattr(switches, "other_llm", lambda: True)


# ── switches.other_llm ──────────────────────────────────────────────
@pytest.mark.parametrize("use_hcx, model, want", [
    (True, "gpt-6.1-terra", False),      # USE_HCX=True 면 llm.yaml 이 gpt 여도 HCX 를 부른다
    (False, "gpt-6.1-terra", True),      # llm.yaml 의 chat_model 이 gpt
    (False, "HCX-007", False),           # chat_model 이 비어 있으면 결국 HCX
])
def test_other_llm_follows_the_model_actually_called(monkeypatch, use_hcx, model, want):
    import backend.core.llm as llm
    monkeypatch.setattr(switches, "USE_HCX", use_hcx)
    monkeypatch.setattr(llm, "CHAT_MODEL", model)
    assert switches.other_llm() is want


# ── 모듈 3: 대신 보여 줄 때의 문장 ─────────────────────────────────────
@pytest.mark.trust_view
def test_blocked_view_is_shown_with_the_not_found_and_instead_sentences(other):
    cp = plan_of(planned(), MONTHLY)
    assert cp.plans and cp.answer_steps
    assert {w.text for w in cp.withheld} == {INSTEAD}                       # 차트 · 질문용 계산의 보류 문장 모두
    assert INSTEAD in cp.warnings
    assert not any("답변할 수 없습니다" in w or "참고로 보여 드립니다" in w for w in cp.warnings)


@pytest.mark.trust_view
def test_shown_data_is_named_by_the_column_that_has_the_indicator(other):
    # 실제 View (인구동향조사): 항목 열은 표 이름 같은 값, 지표는 '기본항목별' 열 → '연도별 인구동태건수 및 동태율 추이' 가 아니라 '연도별 혼인건수'
    rows = [[y, "혼인건수(건)", "인구동태건수 및 동태율 추이", v] for y, v in zip(YEARS, VALUES)]
    cp = plan_of(planned(), MONTHLY, records=[marriage(rows, ("시점", "기본항목별", "항목", "값"))])
    assert cp.plans and {w.text for w in cp.withheld} == {INSTEAD}


@pytest.mark.trust_view
def test_hcx_keeps_the_current_sentences():
    cp = plan_of(planned(), MONTHLY)
    assert not any("보여드릴게요" in w.text for w in cp.withheld)
    assert any("참고로 보여 드립니다" in w for w in cp.warnings)


@pytest.mark.trust_view
def test_calculation_question_says_it_could_not_compute(other):
    cp = plan_of(Decision(), charts=[chart(measure="growth_rate", chart_type="bar")])
    text = "요청한 혼인건수 증감률을 구하지 못했어요. 대신, 요청하신 질문과 관련된 연도별 혼인건수 자료가 있어 보여드릴게요."
    assert [(w.sub_question_id, w.text) for w in cp.withheld] == [("q-1", text)]


def test_asked_indicator_drops_the_unit_brackets():
    assert _Planner.indicator_words({"지표": ["인구구성비(%)"]}) == "인구구성비"           # '요청한 인구구성비(%) 자료' 가 되지 않게
    assert _Planner.indicator_words({"지표": ["남자", "인구수(명)"]}) == "인구수"           # 지표 칸의 성별 단어는 뺀다


@pytest.mark.trust_view
def test_no_plan_but_monthly_asked_with_a_yearly_view_says_not_found_first(other):
    # ③ (HCX 가 계획을 주지 않음) 이어도 주기가 다르면 ② 와 같은 흐름 — 정식 답처럼 보이지 않게
    cp = plan_of(Decision(), MONTHLY)
    assert [p.title for p in cp.plans] == ["2021~2025 혼인건수(건) (참고)"]
    assert {(w.chart_id, w.text) for w in cp.withheld} == {("c1", INSTEAD), (None, INSTEAD)}
    assert cp.warnings == [INSTEAD]


@pytest.mark.trust_view
def test_no_plan_table_only_set_with_a_yearly_view_says_not_found_first(other):
    sets = [ChartRequest(chart_id="x1", sub_question_ids=["q-1"], chart_type=None, view_ids=[RID])]
    cp = plan_of(Decision(), MONTHLY, charts=sets)
    assert [s.op for s in cp.answer_steps] == ["raw"]
    assert [(w.sub_question_id, w.chart_id, w.text) for w in cp.withheld] == [("q-1", None, INSTEAD)]


@pytest.mark.trust_view
def test_hcx_no_plan_monthly_case_is_unchanged():
    cp = plan_of(Decision(), MONTHLY)
    assert [p.title for p in cp.plans] == ["2021~2025 혼인건수(건)"] and cp.withheld == [] and cp.warnings == []


@pytest.mark.trust_view
def test_value_question_without_a_plan_is_a_normal_answer(other):
    cp = plan_of(Decision())
    assert cp.plans and cp.answer_steps and cp.withheld == [] and cp.warnings == []


@pytest.mark.trust_view
def test_substituted_indicator_is_a_reference(other):
    cp = movers_plan()
    text = "요청한 인구수 자료를 찾지 못했어요. 대신, 요청하신 질문과 관련된 '총전입' 자료가 있어 보여드릴게요."
    assert cp.plans[0].title == "2024 총전입 (참고)"
    assert text in cp.warnings
    assert [(w.sub_question_id, w.chart_id, w.text) for w in cp.withheld] == [("q-1", None, text)]   # 차트에서 옮긴 답도 참고


# ── 모듈 3: 성별 · 지역은 대신 보여 주지 않는다 ────────────────────────────
@pytest.mark.trust_view
def test_other_sex_is_not_shown_only_not_found(other):
    cp = answer_plan(SEX_ROWS, "여자인구수", SEX_ASKED)
    assert cp.answer_steps == []
    assert [w.text for w in cp.withheld] == ["요청한 남자 인구수 자료를 찾지 못했어요."]


REGION_COLS = ["시점", "행정구역별", "항목", "값"]
BUSAN = [["2024", "부산광역시", "인구(명)", 3.3e6]]
SEOUL_ASKED = {"지표": ["인구수"], "지역": ["서울특별시"], "시점": [2024]}


def seoul_bundle():
    return QueryBundle(query_id="q", original="2024년 서울 인구", sub_questions=["하위 질문"], sub_filters=[SEOUL_ASKED])


def region_answer_plan():
    dec = Decision.model_validate({"answers": [{"sub_question_id": "q-1", "op": "raw",
                                                "operands": [{"record_id": VID, "item": "인구(명)", "select": {}}]}]})
    sets = [ChartRequest(chart_id="x1", sub_question_ids=["q-1"], chart_type=None, view_ids=[VID])]
    return make_plan(sets, [view(BUSAN, REGION_COLS, unit="명")], dec, seoul_bundle())[0]


@pytest.mark.trust_view
def test_missing_region_is_not_shown_only_not_found(other):
    cp = region_answer_plan()
    assert cp.answer_steps == []
    assert [w.text for w in cp.withheld] == ["요청한 서울특별시 인구수 자료를 찾지 못했어요."]


@pytest.mark.trust_view
def test_hcx_still_shows_the_view_for_a_missing_region():
    cp = region_answer_plan()
    assert [s.op for s in cp.answer_steps] == ["raw"]                      # HCX 는 지금 그대로 (View 값 그대로 참고)


@pytest.mark.trust_view
def test_missing_plan_with_a_view_of_another_region_is_not_shown(other):
    charts = [ChartRequest(chart_id="c1", sub_question_ids=["q-1"], chart_type="bar", measure="raw", view_ids=[VID])]
    cp = make_plan(charts, [view(BUSAN, REGION_COLS, unit="명")], Decision(), seoul_bundle())[0]
    assert cp.plans == [] and cp.answer_steps == []
    assert [(w.sub_question_id, w.chart_id, w.text) for w in cp.withheld] == \
        [("q-1", None, "요청한 서울특별시 인구수 자료를 찾지 못했어요.")]


SEX_COLS = ["시점", "성별", "항목", "값"]
SEX_COL_ROWS = [["2024", "계", "인구(명)", 51217221.0], ["2024", "남자", "인구(명)", 25498324.0],
                ["2024", "여자", "인구(명)", 25718897.0]]


def sex_column_plan(rows):
    b = QueryBundle(query_id="q", original="2024년 남자 인구", sub_questions=["하위 질문"],
                    sub_filters=[{"지표": ["인구수"], "성별": ["남자"], "시점": [2024]}])
    dec = Decision.model_validate({"answers": [{"sub_question_id": "q-1", "op": "raw",
                                                "operands": [{"record_id": VID, "item": "인구(명)", "select": {"성별": ["여자"]}}]}]})
    sets = [ChartRequest(chart_id="x1", sub_question_ids=["q-1"], chart_type=None, view_ids=[VID])]
    return make_plan(sets, [view(rows, SEX_COLS, unit="명")], dec, b)[0]


def test_sex_column_is_fixed_to_the_requested_sex(other):
    cp = sex_column_plan(SEX_COL_ROWS)
    assert cp.answer_steps[0].operands[0].select["성별"] == ["남자"]


def test_hcx_leaves_the_sex_column_as_chosen():
    cp = sex_column_plan(SEX_COL_ROWS)
    assert cp.answer_steps[0].operands[0].select["성별"] == ["여자"]


@pytest.mark.trust_view
def test_sex_column_without_the_requested_sex_is_not_found(other):
    cp = sex_column_plan([r for r in SEX_COL_ROWS if r[1] != "남자"])
    assert cp.answer_steps == []
    assert [w.text for w in cp.withheld] == ["요청한 남자 인구수 자료를 찾지 못했어요."]


# ── 모듈 3: 비중의 조각을 따로 적은 결정 (12-02 GPT 실제 실행) ─────────────────
# '2024년 전국 남자 인구수와 여자 인구수의 비중을 원그래프로 보여줘': 차트는 항목 둘을 함께 골라 49.8% · 50.2% 로 그렸는데
# 질문용 계산은 조각마다 피연산자를 적어 항목마다 단계가 나뉘었다 → 단계마다 항목 하나 = 분모(고른 것들의 합)가 자기 자신 → 계산하지 못함
SHARE_COLS = ["시점", "행정구역(시군구)별", "항목", "값"]
SHARE_ROWS = [["2024", "전국", "남자인구수", 25498324.0], ["2024", "전국", "여자인구수", 25718897.0]]
WHERE = {"시점": ["2024"], "행정구역(시군구)별": ["전국"]}


def part(item, where=None):
    return {"role": "part", "record_id": VID, "item": item, "select": where or WHERE}


def share_run(answers, rows=SHARE_ROWS, chart=True):
    b = QueryBundle(query_id="q", original="2024년 전국 남자 인구수와 여자 인구수의 비중을 원그래프로 보여줘", sub_questions=["하위 질문"],
                    sub_filters=[{"지표": ["인구수"], "성별": ["남자", "여자"], "시점": [2024]}])
    sets = ([ChartRequest(chart_id="c1", sub_question_ids=["q-1"], chart_type="pie", measure="share", view_ids=[VID])] if chart else
            [ChartRequest(chart_id="x1", sub_question_ids=["q-1"], chart_type=None, view_ids=[VID])])
    plans = ([{"chart_id": "c1", "record_id": VID, "select": {**WHERE, "항목": ["남자인구수", "여자인구수"]},
               "denominator": {"scope": "selected"}}] if chart else [])
    req = Module3Request(records=[view(rows, SHARE_COLS, unit="명")], query_bundle=b, charts=sets)
    return run_module3(req, decision=Decision.model_validate({"charts": plans, "answers": answers}))


def answer_values(out):
    return {r.step_id: r.value for r in out.calc_results if r.sub_question_id}


GPT_SHARE = [{"sub_question_id": "q-1", "op": "share", "operands": [part("남자인구수"), part("여자인구수")],
              "denominator": {"scope": "selected"}}]


def test_share_parts_in_two_operands_are_one_share(other):
    out = share_run(GPT_SHARE)
    steps = out.chart_plan.answer_steps
    assert [(s.step_id, s.op) for s in steps] == [("a1", "share"), ("a1v", "raw")]          # 비중 + 분자 값 (기존 규칙)
    assert steps[0].operands[0].item is None and steps[0].operands[0].select["항목"] == ["남자인구수", "여자인구수"]
    values = answer_values(out)
    assert [round(p["value"], 1) for p in values["a1"]] == [49.8, 50.2]                     # 차트와 같은 값
    assert [p["value"] for p in values["a1v"]] == [25498324.0, 25718897.0]


def test_share_parts_in_two_answers_are_one_share(other):
    out = share_run([{"sub_question_id": "q-1", "op": "share", "operands": [part(i)], "denominator": {"scope": "selected"}}
                     for i in ("남자인구수", "여자인구수")])
    assert [(s.step_id, s.op) for s in out.chart_plan.answer_steps] == [("a1", "share"), ("a1v", "raw")]
    assert [round(p["value"], 1) for p in answer_values(out)["a1"]] == [49.8, 50.2]


def test_hcx_still_splits_share_parts_per_item():
    assert [s.step_id for s in share_run(GPT_SHARE).chart_plan.answer_steps] == ["a1-1", "a1-2"]   # HCX 는 지금 그대로


def test_share_within_each_part_is_not_merged(other):
    # 조각마다 시도가 여럿 → 남자 안에서 · 여자 안에서 시도별 비중을 낸다 (합치면 뜻이 바뀐다)
    rows = [["2024", r, i, v] for r, i, v in (("서울특별시", "남자인구수", 4.6e6), ("부산광역시", "남자인구수", 1.6e6),
                                            ("서울특별시", "여자인구수", 4.8e6), ("부산광역시", "여자인구수", 1.7e6))]
    where = {"시점": ["2024"], "행정구역(시군구)별": ["서울특별시", "부산광역시"]}
    out = share_run([{"sub_question_id": "q-1", "op": "share", "operands": [part("남자인구수", where), part("여자인구수", where)],
                      "denominator": {"scope": "selected"}}], rows=rows, chart=False)
    assert [s.step_id for s in out.chart_plan.answer_steps if s.op == "share"] == ["a1-1", "a1-2"]
    assert all(v is not None for k, v in answer_values(out).items() if k in ("a1-1", "a1-2"))


def test_share_with_a_question_denominator_is_left_alone(other):
    a = AnswerDecision.model_validate({"sub_question_id": "q-1", "op": "share", "operands": [part("남자인구수")],
                                       "denominator": {"scope": "question", "basis": "전국 대비"}})
    assert not _Planner.share_parts(a)                          # 질문이 분모를 정했으면 건드리지 않는다
    assert _Planner.share_parts(a.model_copy(update={"denominator": None}))


# ── 모듈 6 ──────────────────────────────────────────────────────────
def test_llm_call_failure_is_announced_only_for_other_llm(monkeypatch):
    hcx = run_module6(m6_request(), chat=fake(RuntimeError("HTTP 500 / boom")))
    assert hcx.method == "template" and not hcx.answer.startswith(LLM_FAILED)
    monkeypatch.setattr(switches, "other_llm", lambda: True)
    out = run_module6(m6_request(), chat=fake(RuntimeError("HTTP 500 / boom")))
    assert out.method == "template" and out.answer.startswith(LLM_FAILED + "\n")
    assert out.answer[len(LLM_FAILED) + 1:] == hcx.answer                     # 그 뒤는 기존 규칙 문장 그대로


def test_check_failures_are_not_called_a_call_failure(other):
    raw = {"answer": "혼인건수는 24.8% 증가했습니다."}                         # 자리표시자 밖 숫자 → 두 번 다 검사에서 떨어짐
    out = run_module6(m6_request(), chat=fake(raw, raw))
    assert out.method == "template" and not out.answer.startswith(LLM_FAILED)


NOT_FOUND = "요청한 남자 인구수 자료를 찾지 못했어요."
NOTE = {"slot": "시점", "type": "latest_shift", "requested": [2026], "applied": [2025], "text": "2026년 자료가 없어 2025년으로 대체"}


def not_found_request():
    return m6_request(results=[], records=[view(notes=[NOTE])], withheld=[Withheld(sub_question_id="27077dec-1", text=NOT_FOUND)])


def test_no_result_answer_is_only_the_not_found_sentence(other):
    out = run_module6(not_found_request(), chat=fake())
    assert (out.answer, out.method) == (NOT_FOUND, "none")
    assert any(c.text == NOTE["text"] for c in out.caveats)                   # 주의사항 목록에는 그대로 남는다


def test_hcx_no_result_answer_keeps_the_caveat_lines():
    out = run_module6(not_found_request(), chat=fake())
    assert out.answer.startswith(NOT_FOUND) and f"※ {NOTE['text']}" in out.answer


FLOW = ("요청한 월별 혼인건수 자료를 찾지 못했어요. 대신, 요청하신 질문과 관련된 연도별 혼인건수 자료가 있어 보여드릴게요. "
        "연도별 혼인건수는 {a1.r0.key} {a1.r0}, {a1.r4.key} {a1.r4}입니다.")
NO_REASON = "참고 자료는 아래 표에 있습니다. 연도별 혼인건수는 {a1.r0.key} {a1.r0}입니다."       # M6-2 의 나쁜 예와 같은 모양


def module3_then_6(reply):
    req = Module3Request(records=[marriage()], query_bundle=bundle(MONTHLY), charts=[chart()])
    out = run_module3(req, decision=planned())
    return run_module6(Module6Request(query_bundle=req.query_bundle, records=req.records, calc_results=out.calc_results,
                                      displays=out.displays, answer_steps=out.chart_plan.answer_steps,
                                      plan_warnings=out.chart_plan.warnings, withheld=out.chart_plan.withheld),
                       chat=fake({"answer": reply}, {"answer": reply}))


@pytest.mark.trust_view
def test_new_reference_flow_passes_the_check_for_other_llm(other):
    m6 = module3_then_6(FLOW)
    assert m6.method == "hcx" and "보여드릴게요" in m6.answer and "192,507" in m6.answer


@pytest.mark.trust_view
def test_new_reference_flow_is_not_accepted_on_the_hcx_path():
    assert module3_then_6(FLOW).method == "template"


@pytest.mark.trust_view
def test_reference_without_a_reason_is_still_rejected(other):
    assert module3_then_6(NO_REASON).method == "template"


# ── 프롬프트 ─────────────────────────────────────────────────────────
def test_other_model_prompt_has_the_flow_and_the_hcx_prompt_is_unchanged():
    other_sys = prompts_other.ANSWER_COMPOSE_SYS
    assert "찾지 못했어요" in other_sys and "보여드릴게요" in other_sys and "구하지 못했어요" in other_sys
    assert "다른 성별 · 다른 지역 · 전체의 값을 대신 쓰지 않는다" in other_sys
    assert "보여드릴게요" not in prompts.ANSWER_COMPOSE_SYS


def test_other_model_plan_prompt_puts_share_parts_in_one_operand():
    assert "[비중 예시]" in prompts_other.CHART_PLAN_SYS and "조각마다 operands 나 answers 를 따로 적지 않는다" in prompts_other.CHART_PLAN_SYS
    assert "[비중 예시]" not in prompts.CHART_PLAN_SYS
