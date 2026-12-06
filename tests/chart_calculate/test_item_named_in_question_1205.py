"""[NEW 12-05] 질문이 말한 항목인데 '참고' 로 나가던 문제 — 모듈 3 낱말 규칙 + 결과 판정 보강

  골든셋 12-05 '고용허가제로 사증발급인정서를 받은 여성은 2017년보다 2020년에 몇 명 늘거나 줄었어?':
  질의 분석이 '몇 명' 을 지표 '인구수' 로 바꿨고, 모듈 3 은 표 항목 '고용허가제 사증발급인정서 발급 현황' 을 인구수와 다른 자료로 보아
  '요청한 인구수 자료를 찾지 못했어요. 대신 …' · 차트 제목 '(참고)' 로 냈다. 결과 판정 LLM 은 '모름' 이었고,
  '답' 이라 했어도 차트 measure(raw) ≠ 결과(change) 라 참고 표시를 풀 수 없었다.

  ① 모듈 3 (planner._in_question): 항목 이름의 낱말(일반 낱말 '현황' 제외)이 질문에 모두 있으면 질문이 그 항목을 말한 것 → 참고 표시가 생기지 않는다
     승인은 지금처럼 측정 호환(인구수 ↔ 단위 명)일 때만. 낱말이 하나라도 없거나 단위가 맞지 않으면 지금처럼 참고
  ② 결과 판정 (review.py): LLM 에 계산 조건(성별: 여성 …) · 단위를 보이고, 차트가 값 그대로(raw)면 질문 의도의 계산(증감 → change)도 인정,
     판정 이유를 메모에 남긴다
  모듈 3 은 그 실행의 결정(decision)을 그대로 넣는다. LLM 은 부르지 않는다 (판정은 가짜 chat).
"""
import pytest

from backend.agent import switches
from backend.agent.answer_compose.review import judge_prompt, run_review
from backend.agent.chart_calculate.pipeline import run_module3
from backend.agent.chart_calculate.planner import Decision, _item_words_in
from backend.schemas.chart import ChartRequest, Module3Request
from backend.schemas.query import QueryBundle
from backend.schemas.record import Record
from tests.answer_compose._data import fake

pytestmark = pytest.mark.trust_view          # 그 회차 설정: 모듈 3 'View 신뢰' 켬 (테스트 기본은 끔 — tests/conftest.py)

QID = "q"
SID = f"{QID}-1"
ORIGINAL = "고용허가제로 사증발급인정서를 받은 여성은 2017년보다 2020년에 몇 명 늘거나 줄었어?"
RID = f"view::111_DT_091_111_2009_S019::Y::{SID}::trend"
ITEM = "고용허가제 사증발급인정서 발급 현황"
TITLE = "2017년과 2020년 여성 사증발급인정서 발급 현황"            # 모듈 3 HCX 가 지은 제목
SELECT = {"시점": ["2017", "2020"], "국적별": ["총계"], "성별": ["여성"], "체류자격별": ["합계"]}
SUBSTITUTED = f"요청한 인구수 자료를 찾지 못했어요. 대신, 요청하신 질문과 관련된 '{ITEM}' 자료가 있어 보여드릴게요."


def record():
    return Record.model_validate({
        "id": RID, "lexical_text": f"{ITEM} 출입국자및체류외국인통계 시점 2017~2020 국적별 총계 성별 여성 체류자격별 합계 명",
        "doc_type": "view", "parent_id": "table::111_DT_091_111_2009_S019",
        "table": {"columns": ["시점", "국적별", "성별", "체류자격별", "항목", "값"],
                  "rows": [["2017", "총계", "여성", "합계", ITEM, 4815.0], ["2020", "총계", "여성", "합계", ITEM, 4201.0]]},
        "metadata": {"survey_nm": "출입국자및체류외국인통계", "view_type": "trend", "prd_se": "Y", "unit": "명",
                     "n_points": 2, "items": [ITEM], "dims": []},
        "source": {"tbl_id": "DT_091_111_2009_S019", "kosis_url": "https://kosis.kr/statHtml/statHtml.do?orgId=111&tblId=DT_091_111_2009_S019"}})


def bundle(original=ORIGINAL, indicator="인구수", intent="증감"):
    """질의 분석 결과 그대로: 지표 '인구수' (질문의 '몇 명'), 대상(사증발급인정서 발급자)은 지워짐"""
    return QueryBundle.model_validate({
        "query_id": QID, "original": original, "rewritten": "2017년, 2020년 여자 고용허가제 인구수 증감", "intent": intent,
        "filters": {"시점": [2017, 2020], "성별": ["여자"], "지표": [indicator], "조건": ["고용허가제"], "의도": "추이"}})


def charts():
    """모듈 2: 증감 결과가 하나라 차트는 두 해 값을 그대로 (measure raw), 답변은 change"""
    return [ChartRequest(chart_id="c1", sub_question_ids=[SID], chart_type="bar", measure="raw",
                         requirements=["max_categories_20", "min_categories_2"], view_ids=[RID],
                         reason="인구수 증감 · change 결과가 1개라 비교한 값을 그림 (답변은 change 계산)")]


def decision():
    """골든셋 실행의 모듈 3 결정 그대로 (id 만 바꿈)"""
    return Decision.model_validate({
        "charts": [{"chart_id": "c1", "chart_type": "bar", "title": TITLE, "record_id": RID, "select": SELECT, "operands": []}],
        "answers": [{"sub_question_id": SID, "op": "change", "from": "2017", "to": "2020",
                     "operands": [{"role": "value", "record_id": RID, "item": ITEM, "select": SELECT, "unit": "명"}]}]})


def module3(b=None):
    return run_module3(Module3Request(records=[record()], query_bundle=b or bundle(), charts=charts()), decision=decision())


@pytest.fixture
def other_llm(monkeypatch):
    """그 회차의 설정 (다른 LLM: '찾지 못했어요. 대신 …' · 제목 '(참고)')"""
    monkeypatch.setattr(switches, "other_llm", lambda: True)


@pytest.fixture
def judge_on(monkeypatch):
    monkeypatch.setattr(switches, "USE_RESULT_JUDGE", True)


def verdict(relation, reason="질문이 말한 고용허가제 사증발급인정서를 받은 여성의 수"):
    return {"results": [{"step_id": "a1", "relation": relation, "reason": reason}]}


# ══ ① 모듈 3: 항목 이름의 낱말이 질문에 모두 있으면 질문이 말한 항목 ═══════════════
@pytest.mark.parametrize("item,question,expected", [
    (ITEM, ORIGINAL, True),                                           # 고용허가제 · 사증발급인정서 · 발급 (현황은 일반 낱말)
    (ITEM, "사증발급인정서를 받은 여성은 몇 명이야?", False),          # '고용허가제' 가 질문에 없다
    ("인구 현황", "서울 인구는?", False),                              # 남는 낱말이 너무 짧다 (합쳐 네 글자 미만)
    ("현황", ORIGINAL, False),                                         # 일반 낱말뿐
    ("귀화허가자(명)", "귀화허가자는 몇 명이야?", True),               # 단위 괄호는 뗀다
])
def test_item_words_in_question(item, question, expected):
    assert _item_words_in(item, question.replace(" ", "")) is expected


@pytest.mark.parametrize("other", [True, False], ids=["다른 LLM", "HCX"])
def test_item_named_by_the_question_is_the_answer_not_a_reference(monkeypatch, other):
    monkeypatch.setattr(switches, "other_llm", lambda: other)
    out = module3()
    plan = out.chart_plan
    assert plan.withheld == [] and plan.warnings == []                      # 이전: '요청한 인구수 자료를 찾지 못했어요. 대신 …'
    assert [c.title for c in out.chart_contents] == [TITLE]                  # 이전: '2017~2020 고용허가제 … 발급 현황 (참고)'
    assert not any("View 신뢰" in n for n in plan.notes)
    [a1] = [r for r in out.calc_results if r.step_id == "a1"]
    assert (a1.op, a1.value, a1.unit) == ("change", -614, "명")


def test_item_named_by_the_question_is_not_withheld_when_view_trust_is_off(monkeypatch):
    """'View 신뢰' 를 끄면 이전에는 '요청한 지표(인구수)가 이 표에 없어 계산하지 못했습니다' 로 보류됐다 → 이제 계산한다"""
    monkeypatch.setattr(switches, "TRUST_VIEW_INDICATOR", False)
    out = module3()
    assert out.chart_plan.withheld == [] and [c.title for c in out.chart_contents] == [TITLE]
    assert [r.value for r in out.calc_results if r.step_id == "a1"] == [-614]


def test_reference_stays_when_a_word_of_the_item_is_not_in_the_question(other_llm):
    """'고용허가제' 를 말하지 않은 질문 → 표가 질문보다 좁은 자료일 수 있다 → 지금처럼 참고"""
    out = module3(bundle(original="사증발급인정서를 받은 여성은 2017년보다 2020년에 몇 명 늘거나 줄었어?"))
    assert [w.text for w in out.chart_plan.withheld] == [SUBSTITUTED]
    assert out.chart_contents[0].title.endswith(" (참고)")


def test_reference_stays_when_the_unit_does_not_fit_the_indicator(other_llm):
    """낱말이 모두 있어도 세는 대상이 다르면(지표 '발급건수' = 건 ↔ 표 단위 명) 승인하지 않는다"""
    out = module3(bundle(original=ORIGINAL.replace("몇 명", "몇 건"), indicator="발급건수"))
    assert out.chart_plan.withheld and out.chart_contents[0].title.endswith(" (참고)")


# ══ ② 결과 판정: 조건 · 단위를 보이고, 차트가 값 그대로면 질문 의도의 계산도 인정 ═════════
@pytest.fixture
def held(other_llm):
    """낱말 규칙이 걸리지 않는 질문으로 만든 참고 결과 (판정이 풀어야 하는 경우). 판정이 보는 질문 원문은 bundle 로 따로 준다"""
    out = module3(bundle(original="사증발급인정서를 받은 여성은 2017년보다 2020년에 몇 명 늘거나 줄었어?"))
    assert out.chart_plan.withheld
    return out


def test_judge_prompt_shows_the_conditions_and_unit_of_the_result(held):
    prompt = judge_prompt(bundle(), [r for r in held.calc_results if r.step_id == "a1"], held, {RID: record()})
    line = next(x for x in prompt.splitlines() if x.startswith("- a1 | "))
    assert "계산: 증감" in line and f"항목: {ITEM}" in line
    assert "성별: 여성" in line and "국적별: 총계" in line and "시점: 2017, 2020" in line and line.endswith("단위: 명")
    assert "참고 표시 사유: " in prompt                                       # 기존 줄은 그대로


def test_judge_answer_releases_a_change_result_when_the_chart_shows_the_values(held, judge_on):
    """차트는 두 해 값(raw), 결과는 증감(change), 질문 의도는 증감 → 계산 종류가 맞다. 이전: raw 만 보아 '계산 종류가 달라' 로 막혔다"""
    chat = fake(verdict("답"))
    out, rv = run_review(bundle(), held, charts=charts(), chat=chat, records=[record()])
    assert len(chat.calls) == 1 and rv.released_subs == [SID]
    assert out.chart_plan.withheld == [] and out.chart_plan.warnings == []
    assert not out.chart_contents[0].title.endswith(" (참고)")
    assert any("a1 답 (질문이 말한 고용허가제 사증발급인정서를 받은 여성의 수)" in n for n in rv.notes)   # 판정 이유도 남긴다


@pytest.mark.parametrize("intent", ["증감률", None], ids=["증감률을 물음", "의도 없음"])
def test_judge_answer_is_still_blocked_when_the_operation_differs(held, judge_on, intent):
    """질문 의도가 증감률이거나 없으면 증감 결과는 요청한 계산이 아니다 → 지금처럼 참고 표시를 남긴다"""
    out, rv = run_review(bundle(intent=intent), held, charts=charts(), chat=fake(verdict("답")), records=[record()])
    assert not rv.released_subs and out.chart_plan.withheld
    assert any("계산 종류가 달라" in n for n in rv.notes)


def test_judge_unknown_keeps_the_reference_and_records_the_reason(held, judge_on):
    out, rv = run_review(bundle(), held, charts=charts(), chat=fake(verdict("모름", "판단할 근거가 부족함")), records=[record()])
    assert not rv.released_subs and out.chart_plan.withheld
    assert any("a1 모름 (판단할 근거가 부족함)" in n for n in rv.notes)
