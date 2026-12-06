"""[NEW 12-05] LLM 이 맞게 고른 '다문화 이혼건수' 를 지표 확인이 '전체 이혼건수' 로 바꾸던 문제

  골든셋 12-05 '2018년 하동군에서 다문화 부부가 이혼한 건 몇 건이야?':
  질의 분석은 지표 '이혼건수' · 조건 '다문화 부부'. 모듈 3 LLM 은 View 에서 '다문화 이혼건수(건)'(11건)을 골랐다.
  그런데 지표 확인이 이름 앞의 '다문화' 를 '일부만 센 값' 으로 보아 다른 지표로 판정하고, 하나 남는 '전체 이혼건수(건)'(112건)로 바꿨다
  ('전체' 는 범위를 좁히지 않는 말이라 통과). 바꾼 것은 '참고' 가 아니라 결과 판정 LLM 도 불리지 않았고,
  답변은 '다문화 부부 이혼건수는 확인할 수 없습니다. 전체 이혼건수는 112건' 이었다.

  고침: 항목 = 앞말 + 지표 이고 그 앞말(두 글자 이상)이 이 하위 질문이 말한 문장에 있으면 같은 지표로 본다 (성별 수식어와 같은 자리).
  이 하위 질문이 말한 문장 = 하위 질문 문장 + 그 하위 질문의 조건 값 (하위 질문이 하나면 원 질문 · 재작성 문장 · 상위 조건 값도).
  하위 질문이 여럿이면 원 질문을 쓰지 않는다 — 다른 하위 질문의 말('1인가구가 가장 많은 구')이 섞여 LLM 의 잘못된 선택이 통과하지 않게.
  모듈 3 은 결정(decision)을 직접 넣는다. LLM 은 부르지 않는다.
"""
import pytest

from backend.agent.chart_calculate.indicator import matches
from backend.agent.chart_calculate.pipeline import run_module3
from backend.agent.chart_calculate.planner import ASKED, Decision, fixed_conditions
from backend.schemas.chart import ChartRequest, Module3Request
from backend.schemas.query import QueryBundle
from backend.schemas.record import Record

QID = "q"
SID = f"{QID}-1"

# ── 골든셋 질문: 하위 질문 하나 ────────────────────────────────────
ORIGINAL = "2018년 하동군에서 다문화 부부가 이혼한 건 몇 건이야?"
REWRITTEN = "2018년 하동군 다문화 부부 이혼건수"
RID = f"view::101_DT_1BB0004::Y::{SID}::value"
MULTI = "다문화 이혼건수(건)"
TOTAL = "전체 이혼건수(건)"
SWAPPED = f"요청한 지표(이혼건수)에 맞는 항목 '{TOTAL}' 으로 계산함 (고른 '{MULTI}' 은 다른 지표)"   # 바꿀 때 모듈 6 에 가는 메모


def divorce_record():
    return Record.model_validate({
        "id": RID, "lexical_text": f"지역별 다문화 이혼 인구동향조사 시점 2018 시군구별 하동군 {TOTAL} {MULTI} 건",
        "doc_type": "view", "parent_id": "table::101_DT_1BB0004",
        "table": {"columns": ["시점", "시군구별", "항목", "값"],
                  "rows": [["2018", "하동군", TOTAL, 112.0], ["2018", "하동군", MULTI, 11.0]]},
        "metadata": {"survey_nm": "인구동향조사", "view_type": "value", "prd_se": "Y", "unit": "건",
                     "n_points": 2, "items": [TOTAL, MULTI], "dims": []},
        "source": {"tbl_id": "DT_1BB0004", "kosis_url": "https://kosis.kr/statHtml/statHtml.do?orgId=101&tblId=DT_1BB0004"}})


def divorce_bundle(original=ORIGINAL, rewritten=REWRITTEN, cond=("다문화 부부",)):
    """질의 분석 결과 그대로: 지표 '이혼건수' · 대상 '이혼' · 조건 '다문화 부부' (하위 질문 없음)"""
    return QueryBundle.model_validate({
        "query_id": QID, "original": original, "rewritten": rewritten, "intent": "값 조회",
        "filters": {"시점": [2018], "지역": ["하동군"], "대상": ["이혼"], "지표": ["이혼건수"],
                    "조건": list(cond) or None, "의도": "값 조회"}})


def divorce_module3(b=None, item=MULTI):
    """모듈 2: 값 하나를 묻는 질문이라 차트 없음 (질문용 계산만). 모듈 3 결정은 골든셋 실행 그대로 (고른 항목만 바꿀 수 있게)"""
    charts = [ChartRequest(chart_id="c1", sub_question_ids=[SID], chart_type=None, measure="raw", view_ids=[RID],
                           reason="이혼건수 값 조회")]
    decision = Decision.model_validate({"charts": [], "answers": [{
        "sub_question_id": SID, "op": "raw",
        "operands": [{"role": "value", "record_id": RID, "item": item,
                      "select": {"시점": ["2018"], "시군구별": ["하동군"]}, "unit": "건"}]}]})
    return run_module3(Module3Request(records=[divorce_record()], query_bundle=b or divorce_bundle(), charts=charts),
                       decision=decision)


def only(out, sid=SID):
    [r] = [r for r in out.calc_results if r.sub_question_id == sid]
    return r


# ── 하위 질문이 둘인 질문: 다른 하위 질문의 말이 섞이면 안 되는 경우 ─────────────
HH_ORIGINAL = "1인가구가 가장 많은 구는 어디고, 그 구의 전체 가구수는 몇 가구야?"
HH_SUBS = ["1인가구가 가장 많은 구는 어디야?", "그 구의 전체 가구수는 몇 가구야?"]
HH_SID = f"{QID}-2"
HH_RID = f"view::101_DT_1JC1501::Y::{HH_SID}::value"
HOUSEHOLDS = "가구수(가구)"
SINGLE = "1인가구수(가구)"


def household_bundle(cond2=None):
    return QueryBundle.model_validate({
        "query_id": QID, "original": HH_ORIGINAL, "rewritten": "2020년 1인가구수 최다 자치구, 그 자치구의 가구수",
        "sub_questions": HH_SUBS,
        "filters": {"시점": [2020], "대상": ["1인가구", "가구"], "지표": ["1인가구수", "가구수"], "조건": ["1인가구"]},
        "sub_filters": [{"시점": [2020], "대상": ["1인가구"], "지표": ["1인가구수"], "비교축": "시군구", "의도": "순위"},
                        {"시점": [2020], "대상": ["가구"], "지표": ["가구수"], "조건": cond2, "의도": "값 조회"}]})


def household_module3(item):
    """하위 질문 2 '그 구의 전체 가구수' 에 LLM 이 item 을 고른 경우"""
    rec = Record.model_validate({
        "id": HH_RID, "lexical_text": f"가구 인구총조사 시점 2020 행정구역별 강남구 {HOUSEHOLDS} {SINGLE} 가구",
        "doc_type": "view", "parent_id": "table::101_DT_1JC1501",
        "table": {"columns": ["시점", "행정구역별", "항목", "값"],
                  "rows": [["2020", "강남구", HOUSEHOLDS, 230000.0], ["2020", "강남구", SINGLE, 80000.0]]},
        "metadata": {"survey_nm": "인구총조사", "view_type": "value", "prd_se": "Y", "unit": "가구",
                     "n_points": 2, "items": [HOUSEHOLDS, SINGLE], "dims": []},
        "source": {"tbl_id": "DT_1JC1501", "kosis_url": "https://kosis.kr/statHtml/statHtml.do?orgId=101&tblId=DT_1JC1501"}})
    charts = [ChartRequest(chart_id="c2", sub_question_ids=[HH_SID], chart_type=None, measure="raw", view_ids=[HH_RID],
                           reason="가구수 값 조회")]
    decision = Decision.model_validate({"charts": [], "answers": [{
        "sub_question_id": HH_SID, "op": "raw",
        "operands": [{"role": "value", "record_id": HH_RID, "item": item,
                      "select": {"시점": ["2020"], "행정구역별": ["강남구"]}, "unit": "가구"}]}]})
    return run_module3(Module3Request(records=[rec], query_bundle=household_bundle(), charts=charts), decision=decision)


# ══ 지표 대응 (indicator.matches 의 asked) ═══════════════════════════════
ASKED_TEXT = ORIGINAL.replace(" ", "")


@pytest.mark.parametrize("item,indicator,asked,expected", [
    (MULTI, "이혼건수", ASKED_TEXT, True),                         # 질문이 '다문화' 를 말했다
    (MULTI, "이혼건수", "", False),                                # 질문이 말한 문장이 없으면 지금처럼 다른 지표
    (MULTI, "이혼건수", "2018년하동군의이혼건수는?", False),          # '다문화' 를 말하지 않은 질문
    ("남자인구수(명)", "인구수", "2023년총인구는?", False),            # 총인구를 물었는데 남자인구수 (지금처럼)
    ("다문화 이혼율", "이혼율", "다문화이혼율은?", False),            # 비율 지표는 지금처럼 이름이 같을 때만
], ids=["말함", "문장 없음", "말하지 않음", "성별 그대로", "비율 지표"])
def test_prefix_said_by_the_question(item, indicator, asked, expected):
    assert matches(item, indicator, asked=asked) is expected


def test_prefix_is_not_accepted_when_strict():
    """View 가 '지표와 맞는 항목 없음' 이라고 한 경우(strict)는 지금처럼 이름이 같을 때만"""
    assert matches(MULTI, "이혼건수", strict=True, asked=ASKED_TEXT) is False


# ══ 이 하위 질문이 말한 문장 (fixed_conditions 의 ASKED) ══════════════════════
def test_said_words_of_a_single_question():
    """하위 질문이 없으면 원 질문 · 재작성 문장 · 조건 값"""
    assert fixed_conditions(divorce_bundle())[SID][ASKED] == [ORIGINAL, REWRITTEN, "다문화 부부"]


def test_said_words_of_each_sub_question_leave_out_the_whole_question():
    """하위 질문이 여럿이면 그 하위 질문 문장 (+ 그 하위 질문의 조건 값)만. 원 질문 · 상위 조건('1인가구')은 넣지 않는다"""
    fixed = fixed_conditions(household_bundle())
    assert fixed[SID][ASKED] == [HH_SUBS[0]]
    assert fixed[HH_SID][ASKED] == [HH_SUBS[1]]
    assert fixed_conditions(household_bundle(cond2=["맞벌이"]))[HH_SID][ASKED] == [HH_SUBS[1], "맞벌이"]


# ══ 모듈 3 ══════════════════════════════════════════════════════
def test_item_narrowed_by_the_question_is_kept():
    """골든셋: LLM 이 고른 다문화 이혼건수 11건 그대로. 이전: 전체 이혼건수 112건 + '고른 다문화 이혼건수(건) 은 다른 지표' 메모"""
    out = divorce_module3()
    a1 = only(out)
    assert (a1.value, a1.unit, [i.item for i in a1.inputs]) == (11, "건", [MULTI])
    assert a1.note is None
    assert not any("바꿈" in n for n in out.chart_plan.notes)
    assert out.chart_plan.withheld == [] and out.chart_plan.warnings == []


def test_prefix_said_only_in_the_condition_is_also_kept():
    """질문 문장에 '다문화' 가 없어도 질의 분석이 조건 칸에 '다문화 부부' 를 넣었으면 질문이 말한 것"""
    b = divorce_bundle(original="2018년 하동군에서 국제결혼 부부가 이혼한 건 몇 건이야?", rewritten="2018년 하동군 국제결혼 부부 이혼건수")
    a1 = only(divorce_module3(b))
    assert (a1.value, [i.item for i in a1.inputs], a1.note) == (11, [MULTI], None)


def test_item_is_still_swapped_when_the_question_did_not_say_the_prefix():
    """'다문화' 를 말하지 않은 질문에서 LLM 이 다문화 이혼건수를 고르면 지금처럼 전체 이혼건수로 바꾼다"""
    b = divorce_bundle(original="2018년 하동군에서 이혼한 건 몇 건이야?", rewritten="2018년 하동군 이혼건수", cond=())
    a1 = only(divorce_module3(b))
    assert (a1.value, [i.item for i in a1.inputs], a1.note) == (112, [TOTAL], SWAPPED)


def test_word_of_another_sub_question_does_not_let_a_wrong_pick_pass():
    """원 질문에는 '1인' 이 있지만 하위 질문 2 '그 구의 전체 가구수' 는 말하지 않았다.
    LLM 이 하위 질문 2 에 1인가구수를 잘못 고르면 지금처럼 가구수로 바꾼다 (원 질문 전체로 판단하면 통과해 버린다)"""
    assert "1인" in HH_ORIGINAL
    a1 = only(household_module3(SINGLE), HH_SID)
    assert (a1.value, [i.item for i in a1.inputs]) == (230000, [HOUSEHOLDS])
    assert a1.note == f"요청한 지표(가구수)에 맞는 항목 '{HOUSEHOLDS}' 으로 계산함 (고른 '{SINGLE}' 은 다른 지표)"


def test_right_pick_of_the_sub_question_is_kept():
    a1 = only(household_module3(HOUSEHOLDS), HH_SID)
    assert (a1.value, [i.item for i in a1.inputs], a1.note) == (230000, [HOUSEHOLDS], None)
