"""[NEW 12-06] 모듈 3 항목 신뢰 — LLM 이 고른 항목을 지표 이름 규칙으로 바꾸거나 막지 않는다 (첫 질문 경로만)

  골든 12-05 '최근 다문화 출생아는 몇 명이야?' (one_20261205_235252): 1순위 View '지역별 다문화 출생' 에
  '전체 출생아수(명)' 238,317 · '다문화 출생아수(명)' 13,416. 모듈 3 LLM 은 다문화 출생아수를 골랐는데, 지표 확인이
  지표 '출생아수' 와 다르다고 보고 전체 출생아수로 바꿨다 (12-05 '질문이 말한 앞말' 판정이 출생아수 → 출생아 동의어 때문에 빗나감).
  사용자 결정 (12-06): 규칙으로 잡지 않고 LLM 이 고른 것을 믿는다. 켜는 곳은 View 고르기와 같다 (첫 질문 경로만 ·
  switches.TRUST_LLM_ITEM — 경로 시험은 tests/test_view_pick_1205.py). 단독 API 는 넘기지 않아 지금 규칙 그대로.
  [CHANGED KOS-69] 멀티턴도 넘긴다 (경로 시험은 tests/conversation/test_switch_paths.py).
  모듈 3 은 결정(decision)을 직접 넣는다. LLM 은 부르지 않는다.
"""
import pytest

from backend.agent.chart_calculate.pipeline import run_module3
from backend.agent.chart_calculate.planner import Decision, make_plan
from backend.schemas.chart import ChartRequest, Module3Request
from backend.schemas.query import QueryBundle
from backend.schemas.record import Record
from tests.chart_calculate._views import VID, view

QID = "4f92b302"
SID = f"{QID}-1"
ORIGINAL = "최근 다문화 출생아는 몇 명이야?"
RID = f"view::101_DT_1BB0006::Y::{SID}::value"
TOTAL, MULTI = "전체 출생아수(명)", "다문화 출생아수(명)"
SWAPPED = f"요청한 지표(출생아수)에 맞는 항목 '{TOTAL}' 으로 계산함 (고른 '{MULTI}' 은 다른 지표)"   # 지금 규칙이 바꿀 때의 메모
TRUST_TAG = "[항목 신뢰]"


def birth_record():
    return Record.model_validate({
        "id": RID, "lexical_text": f"지역별 다문화 출생 인구동향조사 시점 2024 시군구별 전국 {TOTAL} {MULTI} 명",
        "doc_type": "view", "parent_id": "table::101_DT_1BB0006",
        "table": {"columns": ["시점", "시군구별", "항목", "값"],
                  "rows": [["2024", "전국", TOTAL, 238317.0], ["2024", "전국", MULTI, 13416.0]]},
        "metadata": {"survey_nm": "인구동향조사", "view_type": "value", "prd_se": "Y", "unit": "명",
                     "n_points": 2, "items": [TOTAL, MULTI], "dims": []},
        "source": {"tbl_id": "DT_1BB0006", "kosis_url": "https://kosis.kr/statHtml/statHtml.do?orgId=101&tblId=DT_1BB0006"}})


def birth_bundle():
    """질의 분석 결과 그대로: 대상 '다문화 출생아' · 지표 '출생아수' (하위 질문 없음)"""
    return QueryBundle.model_validate({
        "query_id": QID, "original": ORIGINAL, "rewritten": "2025년 다문화 출생아 출생아수", "intent": "값 조회",
        "filters": {"대상": ["다문화 출생아"], "지표": ["출생아수"], "의도": "값 조회"}})


def birth_module3(item=MULTI, trust=None, chart=False):
    """골든셋 실행의 모듈 3 결정 그대로 (질문용 계산 raw · 고른 항목). chart=True 면 항목을 정하지 않은 막대 차트도 하나"""
    charts = [ChartRequest(chart_id="c1", sub_question_ids=[SID], chart_type="bar" if chart else None, measure="raw",
                           view_ids=[RID], reason="출생아수 값 조회")]
    dec = {"charts": [{"chart_id": "c1", "record_id": RID, "select": {"시군구별": ["전국"]}}] if chart else [],
           "answers": [{"sub_question_id": SID, "op": "raw", "operands": [
               {"role": "value", "record_id": RID, "item": item, "select": {"시군구별": ["전국"]}, "unit": "명"}]}]}
    kw = {} if trust is None else {"trust_item": trust}
    return run_module3(Module3Request(records=[birth_record()], query_bundle=birth_bundle(), charts=charts),
                       decision=Decision.model_validate(dec), **kw)


def only(out, sid=SID):
    [r] = [r for r in out.calc_results if r.sub_question_id == sid]
    return r


# ══ 골든셋 질문 ══════════════════════════════════════════════════════
def test_without_trust_the_rule_still_swaps_the_item():
    """trust_item 을 넘기지 않는 경로(단독 API · run_modules)는 지금 규칙 그대로 — 전체 출생아수로 바뀐다"""
    a1 = only(birth_module3())
    assert (a1.value, [i.item for i in a1.inputs], a1.note) == (238317, [TOTAL], SWAPPED)


def test_trust_keeps_the_item_the_llm_picked():
    out = birth_module3(trust=True)
    a1 = only(out)
    assert (a1.value, a1.unit, [i.item for i in a1.inputs], a1.note) == (13416, "명", [MULTI], None)
    assert not any("바꿈" in n for n in out.chart_plan.notes)
    assert out.chart_plan.withheld == [] and out.chart_plan.warnings == []      # 사용자 주의사항 · 보류 기록 없음
    assert any(TRUST_TAG in n and MULTI in n for n in out.chart_plan.notes)     # 개발자 메모만 남긴다


def test_trust_chart_rows_follow_the_item_the_llm_picked_for_the_answer():
    """차트 select 가 항목을 정하지 않은 경우. 지금 규칙은 이름 규칙으로 '전체 출생아수' 만 남긴다.
    항목 신뢰면 같은 하위 질문에서 LLM 이 질문용 계산에 고른 '다문화 출생아수' 만 남긴다 (trust_rows ① — 차트와 답이 같은 값)"""
    assert birth_module3(chart=True).chart_plan.plans[0].select.get("항목") == [TOTAL]
    out = birth_module3(trust=True, chart=True)
    assert out.chart_plan.plans[0].select.get("항목") == [MULTI]
    assert any("c1: [항목 신뢰]" in n and "LLM 이 질문용 계산에서 고른" in n for n in out.chart_plan.notes)
    assert out.chart_plan.withheld == [] and out.chart_plan.warnings == []


# ══ 규칙으로 잡던 다른 경우도 LLM 이 고른 대로 (사용자 결정 — 잘못 고른 것도 막지 않는다) ══════════════
def raw_plan(rec, item, filters, trust, year="2024"):
    b = QueryBundle(query_id="q", original="질문", filters=filters)
    dec = {"answers": [{"sub_question_id": "q-1", "op": "raw",
                        "operands": [{"record_id": VID, "item": item, "select": {"시점": [year]}}]}]}
    cp, _ = make_plan([], [rec], Decision.model_validate(dec), b, trust_item=trust)
    return cp


@pytest.mark.parametrize("rows, filters, picked, rule_item", [
    ([["2024", "전국", "출생아수(명)", 238317.0], ["2024", "전국", "사망자수(명)", 358569.0]],
     {"시점": [2024], "지표": ["출생아수"]}, "사망자수(명)", "출생아수(명)"),
    ([["2024", "전국", "남자인구수(명)", 25.0], ["2024", "전국", "여자인구수(명)", 26.0]],
     {"시점": [2024], "지표": ["인구수"], "성별": ["남자"]}, "여자인구수(명)", "남자인구수(명)"),
], ids=["다른 지표", "다른 성별"])
def test_trust_keeps_even_a_pick_the_rule_would_have_swapped(rows, filters, picked, rule_item):
    rec = view(rows, unit="명")
    old = raw_plan(rec, picked, filters, trust=False).answer_steps[0].operands[0]
    cp = raw_plan(rec, picked, filters, trust=True)
    new = cp.answer_steps[0].operands[0]
    assert old.item == rule_item and old.note                                  # 지금 규칙: 맞는 항목으로 바꾼다
    assert (new.item, new.note) == (picked, None)                              # 항목 신뢰: LLM 이 고른 그대로
    assert any(TRUST_TAG in n and picked in n for n in cp.notes)


def cond(field, value):
    return {"field": field, "op": "=", "value": value, "unit": None, "text": f"{field}={value}", "source": "slot"}


def test_trust_counts_a_condition_as_applied_by_the_picked_item():
    """조건 '점유형태=보증부월세' 를 LLM 이 항목 '보증부월세(명)' 으로 고른 경우 (표에 점유형태 열은 없다).
    지금 규칙: 지표 가구수 ↔ 원 단위 명 이 맞지 않아 별칭으로 승인하지 않고 보류.
    항목 신뢰: 고른 항목 그대로 + 조건은 그 항목으로 적용된 것으로 본다 (_trust_alias. 남기지 않으면 조건 검사가 '적용할 열이 없음' 으로 보류)"""
    rec = view([["1990", "화성군", "보증부월세(명)", 4000.0]], unit="명")
    filters = {"시점": [1990], "지표": ["가구수"], "조건식": [cond("점유형태", "보증부월세")]}
    old = raw_plan(rec, "보증부월세(명)", filters, trust=False, year="1990")
    assert old.answer_steps == [] and old.warnings
    cp = raw_plan(rec, "보증부월세(명)", filters, trust=True, year="1990")
    assert [o.item for o in cp.answer_steps[0].operands] == ["보증부월세(명)"]
    assert cp.withheld == [] and cp.warnings == []


# ══ LLM 이 항목을 비워 둔 선택: 비워 둔 칸만 지금 규칙으로 채운다 (trust_rows ②③). 보류 · 참고 표시는 없다 ══════════════
DEP = "인구구조 부양비별"


def dependency_record():
    """골든 15유형 T2-treemap 의 View 모양: 항목은 '인구항목' 하나뿐이고 지표 이름은 분류 열 '인구구조 부양비별' 에 있다"""
    rows = [["2020", sido, kind, "인구항목", value]
            for sido, total in (("서울특별시", 9586195.0), ("부산광역시", 3349016.0))
            for kind, value in (("총인구(명)", total), ("인구성장률(%)", -0.5), ("인구(명): 65세 이상", round(total * 0.17)))]
    return view(rows, columns=["시점", "시도별", DEP, "항목", "값"], unit="명")


def chart_plan(rec, select, filters, trust, answers=()):
    """항목을 정하지 않은 값 조회 막대 차트 하나 (피연산자 없음 → plan 의 check_rows_indicator)"""
    b = QueryBundle(query_id="q", original="질문", filters=filters)
    charts = [ChartRequest(chart_id="c1", sub_question_ids=["q-1"], chart_type="bar", measure="raw",
                           view_ids=[rec.id], reason="차트")]
    dec = {"charts": [{"chart_id": "c1", "record_id": rec.id, "select": select}], "answers": list(answers)}
    cp, _ = make_plan(charts, [rec], Decision.model_validate(dec), b, trust_item=trust)
    return cp


POP = {"시점": [2020], "지표": ["인구수"], "비교축": "시도"}


def test_trust_still_narrows_the_column_the_llm_left_open():
    """T2-treemap: LLM 이 '인구구조 부양비별' 을 고르지 않음 → 규칙처럼 '총인구(명)' 만 남긴다.
    12-06 첫 구현은 이것까지 껐다가 지표 9가지(총인구 · 성장률 · 구성비 …)가 한 계산에 섞여 차트가 비었다"""
    for trust in (False, True):
        cp = chart_plan(dependency_record(), {"시점": ["2020"]}, POP, trust)
        assert cp.plans[0].select.get(DEP) == ["총인구(명)"], trust
        assert cp.withheld == [] and cp.warnings == []


def test_trust_leaves_a_column_the_llm_chose():
    """LLM 이 '인구구조 부양비별' 값을 직접 고른 경우: 규칙은 맞는 값만 남기지만, 항목 신뢰면 LLM 이 고른 그대로"""
    sel = {"시점": ["2020"], DEP: ["총인구(명)", "인구(명): 65세 이상"]}
    assert chart_plan(dependency_record(), sel, POP, trust=False).plans[0].select.get(DEP) == ["총인구(명)"]
    cp = chart_plan(dependency_record(), sel, POP, trust=True)
    assert cp.plans[0].select.get(DEP) == ["총인구(명)", "인구(명): 65세 이상"]
    assert cp.withheld == [] and cp.warnings == []


def test_trust_keeps_rows_it_cannot_narrow_without_a_warning():
    """맞는 항목이 하나도 없고 좁힐 열도 없음 (자동차 등록대수를 물었는데 세대수 표). 규칙은 보류하거나 '찾지 못했어요. 대신 …' 을 붙인다.
    항목 신뢰면 고른 행 그대로 · 사용자 주의사항 없음 · 개발자 메모만"""
    rec = view([["2025", "서울특별시", "세대수(세대)", 4.4e6]], unit="세대")
    filters = {"시점": [2025], "지표": ["등록대수"]}
    old = chart_plan(rec, {"시점": ["2025"]}, filters, trust=False)
    assert old.warnings
    cp = chart_plan(rec, {"시점": ["2025"]}, filters, trust=True)
    assert [p.select for p in cp.plans] == [{"시점": ["2025"]}]
    assert cp.withheld == [] and cp.warnings == []
    assert any(TRUST_TAG in n and "세대수(세대)" in n for n in cp.notes)


def test_trust_fills_an_answer_operand_without_an_item_like_the_rule():
    """질문용 계산의 피연산자가 항목을 비운 경우도 규칙처럼 맞는 항목 하나만 남긴다 (trust_check → check_rows_indicator ②)"""
    rec = view([["2024", "전국", "출생아수(명)", 238317.0], ["2024", "전국", "사망자수(명)", 358569.0]], unit="명")
    dec = {"answers": [{"sub_question_id": "q-1", "op": "raw", "operands": [{"record_id": VID, "select": {"시점": ["2024"]}}]}]}
    b = QueryBundle(query_id="q", original="질문", filters={"시점": [2024], "지표": ["출생아수"]})
    for trust in (False, True):
        cp, _ = make_plan([], [rec], Decision.model_validate(dec), b, trust_item=trust)
        assert cp.answer_steps[0].operands[0].select.get("항목") == ["출생아수(명)"], trust
