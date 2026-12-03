"""[NEW 12-01] 모듈 3 막는 규칙 — 권장 2 (나눔 표) · 구성 차트의 총계 빼기 · 권장 1 ('View 신뢰' 스위치, backend/agent/switches.py)

  권장 2  표의 '항목' 열이 질문의 비교축(나눔)인 표는 지표 확인을 하지 않는다 (골든 ONE '1990~2017년 이혼사유별 히트맵').
          스위치와 관계없이 항상 적용
  총계    히트맵 · 누적 막대 · 원 · 도넛 · 트리맵의 범주 열에 섞인 '계' 는 조각 · 칸이 아니라서 뺀다
  권장 1  스위치가 켜져 있으면 표에 질문 지표와 맞는 항목이 하나도 없어도 보류하지 않고 그 표의 값으로 계산한다
          (제목은 실제 항목 이름, 주의사항에 '질문과 다른 값일 수 있음'). 성별 · 맞는 항목이 따로 있는 경우는 그대로 보류
스위치 값은 테스트마다 직접 정한다 (trust_view_on · trust_view_off).
"""
import pytest

from backend.agent import switches
from backend.agent.chart_calculate.planner import ChartDecision, Decision, make_plan
from backend.schemas.chart import ChartRequest
from backend.schemas.query import QueryBundle
from backend.schemas.record import Record
from tests.chart_calculate._views import VID, view

RID = "view::101_DT_1B85004::Y::q-1::trend"
DIV_COLS = ["시점", "시도별", "항목", "값"]
REASONS = [("계", 100.0), ("경제문제", 10.0), ("성격차이", 50.0), ("기타", 40.0)]
YEARS = ["2016", "2017"]


@pytest.fixture
def trust_view_on(monkeypatch):
    monkeypatch.setattr(switches, "TRUST_VIEW_INDICATOR", True)


def record(rows, columns, name, survey="인구동향조사", unit="건", rid=RID) -> Record:
    """설명 글(lexical_text) = 표 이름 · 조사명 · 조건 … (backend/rag/view/build.py 와 같은 순서)"""
    return Record.model_validate({
        "id": rid, "lexical_text": f"{name} {survey} 시점 {YEARS[0]}~{YEARS[-1]} {unit}", "parent_id": "table::x",
        "table": {"columns": columns, "rows": rows},
        "metadata": {"prd_se": "Y", "view_type": "trend", "survey_nm": survey, "unit": unit}})


def divorce_view(name="시도/이혼사유별 이혼", unit="건") -> Record:
    rows = [[y, "전국", item, v + i] for i, y in enumerate(YEARS) for item, v in REASONS]
    return record(rows, DIV_COLS, name, unit=unit)


def bundle(axis="이혼사유", original="2016~2017년 이혼사유별 이혼건수 히트맵") -> QueryBundle:
    f = {"지표": ["이혼건수"], "비교축": axis, "시점": [int(y) for y in YEARS]}
    return QueryBundle(query_id="q", original=original, sub_questions=["하위 질문"], sub_filters=[f])


def chart_plan(rec, b=None, chart_type="heatmap", select=None, title=None):
    chart = ChartRequest(chart_id="c1", sub_question_ids=["q-1"], chart_type=chart_type, measure="raw", view_ids=[rec.id])
    dec = Decision(charts=[ChartDecision(chart_id="c1", record_id=rec.id, title=title,
                                         select=select or {"시도별": ["전국"], "시점": YEARS})], answers=[])
    return make_plan([chart], [rec], dec, b or bundle())[0]


# ── 권장 2: 나눔 표 ──────────────────────────────────────────────────
@pytest.mark.usefixtures("trust_view_off")          # 스위치와 관계없이 적용된다
def test_table_whose_items_are_the_comparison_axis_is_not_withheld():
    cp = chart_plan(divorce_view())
    assert cp.plans and not cp.withheld and not cp.warnings
    assert any("[나눔 표]" in n and "이혼사유" in n for n in cp.notes)


@pytest.mark.usefixtures("trust_view_off")
@pytest.mark.parametrize("rec", [
    divorce_view(name="시도별 이혼"),          # 표 이름에 '이혼사유별' 이 없다
    divorce_view(unit="%"),                   # 표 단위가 건수와 맞지 않는다 (구성비 표)
], ids=["no-axis-in-table-name", "unit-mismatch"])
def test_axis_table_needs_the_table_name_and_a_matching_unit(rec):
    cp = chart_plan(rec)
    assert not cp.plans and cp.withheld


@pytest.mark.usefixtures("trust_view_off")
def test_axis_in_its_own_column_means_the_items_are_indicators():
    rows = [[y, r, "조이혼율", 1.0] for y in YEARS for r in ("경제문제", "성격차이")]
    rec = record(rows, ["시점", "이혼사유별", "항목", "값"], "시도/이혼사유별 이혼")
    cp = chart_plan(rec, select={"시점": YEARS})
    assert not cp.plans and cp.withheld


@pytest.mark.usefixtures("trust_view_off")
def test_axis_table_is_not_assumed_without_a_comparison_axis():
    b = QueryBundle(query_id="q", original="이혼건수", sub_questions=["하위 질문"],
                    sub_filters=[{"지표": ["이혼건수"], "시점": [int(y) for y in YEARS]}])
    cp = chart_plan(divorce_view(), b)
    assert not cp.plans and cp.withheld


# ── 구성 · 격자 차트의 총계 빼기 ─────────────────────────────────────
def test_total_row_is_dropped_from_a_heatmap_of_the_axis_items():
    cp = chart_plan(divorce_view())
    assert cp.plans[0].select["항목"] == ["경제문제", "성격차이", "기타"]
    assert any("총계 ['계']" in n for n in cp.notes)


def test_total_row_is_kept_when_the_question_names_it():
    cp = chart_plan(divorce_view(), bundle(original="2016~2017년 이혼사유별 이혼건수를 계와 함께 히트맵으로"))
    assert "항목" not in cp.plans[0].select


def test_total_row_is_kept_for_a_bar_chart():
    cp = chart_plan(divorce_view(), chart_type="bar")
    assert "항목" not in cp.plans[0].select


# ── 권장 1: View 신뢰 ────────────────────────────────────────────────
MOVERS_COLS = ["시점", "행정구역(시군구)별", "항목", "값"]
MOVERS = [["2024", "수원시", "총전입", 151826.0], ["2024", "용인시", "총전입", 144893.0]]


def movers_plan():
    rec = record(MOVERS, MOVERS_COLS, "시군구별 이동자수", survey="국내인구이동통계", unit="명")
    b = QueryBundle(query_id="q", original="2024년 시군구별 인구수", sub_questions=["하위 질문"],
                    sub_filters=[{"지표": ["인구수"], "시점": [2024]}])
    chart = ChartRequest(chart_id="c1", sub_question_ids=["q-1"], chart_type="bar", measure="raw", view_ids=[rec.id])
    dec = Decision(charts=[ChartDecision(chart_id="c1", record_id=rec.id, title="2024년 시군구별 인구수",
                                         select={"시점": ["2024"]})], answers=[])
    return make_plan([chart], [rec], dec, b)[0]


@pytest.mark.usefixtures("trust_view_on")
def test_trust_on_computes_with_the_table_values_and_shows_the_real_item():
    cp = movers_plan()
    assert cp.plans and not cp.withheld
    assert cp.plans[0].title == "2024 총전입"                       # HCX 제목(질문의 말) 대신 실제 항목 이름
    assert any("총전입" in w and "시군구별 이동자수" in w and "질문과 다른 값일 수 있습니다" in w for w in cp.warnings)


@pytest.mark.usefixtures("trust_view_off")
def test_trust_off_withholds_as_before():
    cp = movers_plan()
    assert not cp.plans and cp.withheld


def answer_plan(rows, item, filters):
    """질문용 계산 하나. 세트는 모듈 2 가 '표만' 으로 정한 세트 (차트 없음 · View 있음 — 실제 실행처럼 세트가 View 를 알려 준다)"""
    rec = view(rows, ["시점", "행정구역별", "항목", "값"], unit="명")
    b = QueryBundle(query_id="q", original="질문", sub_questions=["하위 질문"], sub_filters=[filters])
    dec = Decision.model_validate({"answers": [{"sub_question_id": "q-1", "op": "raw",
                                                "operands": [{"record_id": VID, "item": item, "select": {}}]}]})
    sets = [ChartRequest(chart_id="x1", sub_question_ids=["q-1"], chart_type=None, view_ids=[VID])]
    return make_plan(sets, [rec], dec, b)[0]


SEX_ROWS = [["2024", "전국", "여자인구수", 25718897.0]]
SEX_ASKED = {"지표": ["남자", "인구수"], "시점": [2024]}
WRONG_PICK_ROWS = [["2023", "서울특별시", "총출생성비", 105.0], ["2023", "서울특별시", "인구(명)", 9.0e6],
                   ["2023", "서울특별시", "인구(천명)", 9000.0]]


@pytest.mark.usefixtures("trust_view_on")
def test_trust_on_still_withholds_the_other_sex_and_shows_the_view_as_reference():
    """[CHANGED 12-02] 성별 불일치는 켬이어도 막는다 (보류 기록). 대신 받은 View 를 값 그대로 '참고' 로 계산한다 (② 대체 — view_fallback)"""
    cp = answer_plan(SEX_ROWS, "여자인구수", SEX_ASKED)
    assert cp.withheld and "성별" in cp.withheld[0].text
    assert [(s.op, s.sub_question_id, s.operands[0].item) for s in cp.answer_steps] == [("raw", "q-1", None)]
    assert any("참고로 보여 드립니다" in w for w in cp.warnings)


@pytest.mark.usefixtures("trust_view_on")
def test_trust_on_still_withholds_a_wrong_pick_and_shows_the_view_as_reference():
    """[CHANGED 12-02] 맞는 항목이 따로 있는데 다른 항목을 고르면 켬이어도 막는다. 대신 받은 View 를 값 그대로 '참고' 로 계산한다"""
    cp = answer_plan(WRONG_PICK_ROWS, "총출생성비", {"지표": ["인구수"], "시점": [2023]})
    assert cp.withheld
    assert [(s.op, s.sub_question_id) for s in cp.answer_steps] == [("raw", "q-1")]


@pytest.mark.usefixtures("trust_view_off")
@pytest.mark.parametrize("rows, item, filters", [
    (SEX_ROWS, "여자인구수", SEX_ASKED),
    (WRONG_PICK_ROWS, "총출생성비", {"지표": ["인구수"], "시점": [2023]}),
], ids=["other-sex", "wrong-pick"])
def test_trust_off_leaves_the_withheld_answer_empty(rows, item, filters):
    cp = answer_plan(rows, item, filters)
    assert cp.answer_steps == [] and cp.withheld
