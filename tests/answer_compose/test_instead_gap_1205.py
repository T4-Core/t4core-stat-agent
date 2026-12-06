"""[NEW 12-05] 모듈 6 답변: '대신, 요청하신 질문과 관련된 △△ 자료가 있어 보여드릴게요.' 는 줄을 세 번 바꾼 아래에서 시작한다

  이전 (골든셋 12-05): '요청한 여성 인구수 증감을 구하지 못했어요. 대신, 요청하신 질문과 관련된 고용허가제 사증발급인정서 발급 현황
        자료가 있어 보여드릴게요. 여성의 사증발급인정서 발급 현황은 …' 이 한 문단으로 이어졌다.
  이제: '…구하지 못했어요.' + 줄바꿈 세 번 + '대신, … 보여드릴게요. 여성의 …' (안내 문장 뒤 수치 문장은 같은 줄에 그대로)
  대화 모델 답변 · 규칙 문장(호출 실패) · 계산 결과 없음 답변 모두 (assemble 에서 한 번). HCX · GPT 는 부르지 않는다.
"""
import pytest

from backend.agent import switches
from backend.agent.answer_compose.graph import INSTEAD_GAP, LLM_FAILED, break_before_instead
from backend.agent.answer_compose.pipeline import run_module6
from backend.agent.chart_calculate.pipeline import run_module3
from backend.schemas.answer import Module6Request
from backend.schemas.chart import Module3Request, Withheld
from tests.answer_compose._data import fake
from tests.answer_compose._data import request as m6_request
from tests.chart_calculate._views import view
from tests.chart_calculate.test_other_llm_1202 import FLOW, INSTEAD
from tests.chart_calculate.test_view_fallback_1202 import MONTHLY, bundle, chart, marriage, planned

NOT_FOUND = "요청한 월별 혼인건수 자료를 찾지 못했어요."
SHOWN = "대신, 요청하신 질문과 관련된 연도별 혼인건수 자료가 있어 보여드릴게요."


@pytest.fixture
def other(monkeypatch):
    """다른 LLM 일 때만 '찾지 못했어요 → 대신, … 보여드릴게요' 흐름이 나온다"""
    monkeypatch.setattr(switches, "other_llm", lambda: True)


def module3_then_6(chat):
    """월별 혼인건수를 물었는데 연도별 View 만 와서 그것을 대신 보여 주는 경우 (모듈 3 → 6)"""
    req = Module3Request(records=[marriage()], query_bundle=bundle(MONTHLY), charts=[chart()])
    out = run_module3(req, decision=planned())
    return run_module6(Module6Request(query_bundle=req.query_bundle, records=req.records, calc_results=out.calc_results,
                                      displays=out.displays, answer_steps=out.chart_plan.answer_steps,
                                      plan_warnings=out.chart_plan.warnings, withheld=out.chart_plan.withheld), chat=chat)


# ══ 문장 나누기 ═══════════════════════════════════════════════════
def test_gap_is_three_line_breaks():
    assert INSTEAD_GAP == "\n\n\n"


def test_golden_answer_starts_the_instead_sentence_three_lines_below():
    before = ("요청한 여성 인구수 증감을 구하지 못했어요. 대신, 요청하신 질문과 관련된 고용허가제 사증발급인정서 발급 현황 자료가 있어 "
              "보여드릴게요. 여성의 사증발급인정서 발급 현황은 2017년 4,815명에서 2020년 4,201명으로 614명 감소했습니다.")
    assert break_before_instead(before) == (
        "요청한 여성 인구수 증감을 구하지 못했어요.\n\n\n"
        "대신, 요청하신 질문과 관련된 고용허가제 사증발급인정서 발급 현황 자료가 있어 보여드릴게요. "
        "여성의 사증발급인정서 발급 현황은 2017년 4,815명에서 2020년 4,201명으로 614명 감소했습니다.")


@pytest.mark.parametrize("text,expected", [
    (f"{NOT_FOUND}\n{SHOWN}", f"{NOT_FOUND}\n\n\n{SHOWN}"),                               # 이미 한 줄 바꿨어도 세 번으로
    ("요청한 월별 혼인건수 자료는 찾지 못해 대신 연도별 혼인건수 자료를 보여드릴게요.", None),    # 사유와 안내가 한 문장 → 그대로
    ("서울 인구는 9,386,034명입니다. 대신 부산은 3,293,362명입니다.", None),                   # '보여드' 가 없는 '대신' 문장 → 그대로
    (f"{SHOWN} 연도별 혼인건수는 1.5배 늘었습니다.", None),                                     # 답변 맨 앞이면 띄울 것이 없다
], ids=["줄바꿈 하나", "한 문장", "보여 주지 않음", "맨 앞"])
def test_only_a_sentence_that_starts_with_instead_and_shows_data_moves(text, expected):
    assert break_before_instead(text) == (text if expected is None else expected)


def test_each_instead_sentence_of_two_sub_questions_moves():
    text = ("요청한 A 자료를 찾지 못했어요. 대신, 요청하신 질문과 관련된 B 자료가 있어 보여드릴게요. B는 10건입니다. "
            "요청한 C 자료를 찾지 못했어요. 대신, 요청하신 질문과 관련된 D 자료가 있어 보여드릴게요. D는 20건입니다.")
    assert break_before_instead(text) == (
        "요청한 A 자료를 찾지 못했어요.\n\n\n대신, 요청하신 질문과 관련된 B 자료가 있어 보여드릴게요. B는 10건입니다. "
        "요청한 C 자료를 찾지 못했어요.\n\n\n대신, 요청하신 질문과 관련된 D 자료가 있어 보여드릴게요. D는 20건입니다.")


# ══ 모듈 6: 답변을 만드는 세 갈래 모두 ═════════════════════════════════
@pytest.mark.trust_view
def test_llm_answer(other):
    out = module3_then_6(fake({"answer": FLOW}))
    assert out.method == "hcx"
    assert out.answer == (f"{NOT_FOUND}\n\n\n{SHOWN} 연도별 혼인건수는 2021년 192,507건, 2025년 240,326건입니다.")


@pytest.mark.trust_view
def test_rule_answer_after_a_call_failure(other):
    out = module3_then_6(fake(RuntimeError("HTTP 500 / boom")))
    assert out.method == "template"
    assert out.answer.startswith(f"{LLM_FAILED}\n{NOT_FOUND}\n\n\n{SHOWN} 참고로 전국 혼인건수는 2021년 192,507건, ")


def test_answer_without_results(other):
    out = run_module6(m6_request(results=[], records=[view()], withheld=[Withheld(sub_question_id="q-1", text=INSTEAD)]),
                      chat=fake())
    assert (out.method, out.answer) == ("none", f"{NOT_FOUND}\n\n\n{SHOWN}")


def test_not_found_sentence_alone_is_unchanged(other):
    """대신 보여 주는 자료가 없으면 ('요청한 남자 인구수 자료를 찾지 못했어요.' 만) 그대로"""
    only = "요청한 남자 인구수 자료를 찾지 못했어요."
    out = run_module6(m6_request(results=[], records=[view()], withheld=[Withheld(sub_question_id="q-1", text=only)]),
                      chat=fake())
    assert out.answer == only
