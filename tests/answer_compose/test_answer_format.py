import pytest

from backend.agent import answer
from backend.agent.answer_compose import placeholder
from backend.agent.answer_compose.pipeline import run_module6_trace
from backend.agent.qa.qa_rules import rule_issues
from tests.answer_compose._data import fake, request
from tests.chart_calculate._views import view

PLAIN_DRAFT = "혼인건수는 {a1.in0.key} {a1.in0}에서 {a1.in1.key} {a1.in1}으로 {a1.abs} 증가했습니다."
TABLE_DRAFT = "| 항목 | 증감률 |\n| --- | --- |\n| 혼인건수 | {a1} |"


@pytest.mark.parametrize("draft, kind", [
    ("혼인건수 | 증감률\n---|:---:", "표"),
    ("지역 | 항목 | 값\n서울 | 혼인건수 | 증가", "표"),
    ("```text\n혼인건수\n```", "코드 블록"),
    ("~~~text\n혼인건수\n~~~", "코드 블록"),
    (" ## 결과", "제목"),
    (" > 혼인건수 추이", "인용문"),
    ("---", "가로줄"),
    ("**혼인건수**가 늘었습니다.", "굵은 글씨"),
    ("[출처](https://example.invalid)", "링크·이미지"),
    ("![출처](plot.png)", "링크·이미지"),
    ("<table><tr><td>값</td></tr></table>", "HTML"),
    ("혼인건수<br />추이", "HTML"),
])
def test_qa_flags_markup_in_the_answer(draft, kind):
    issues = rule_issues("M6-out", {"answer": draft})
    assert any(loc == ("answer",) and code == "format" and kind in message for loc, code, message, _ in issues)


def test_plain_lists_and_statistical_notation_pass():
    text = "- 혼인건수(전국)\n1. 2021~2025년 → 24.8% 증가\n2. 100 > 90입니다."
    assert placeholder.format_problems(text) == []
    assert rule_issues("M6-out", {"answer": text, "tables": [{"table_id": "t1", "columns": ["항목", "값"]}]}) == []


@pytest.mark.parametrize("retry_draft, method", [(PLAIN_DRAFT, "hcx_retry"), (TABLE_DRAFT, "template")])
def test_module6_retries_table_then_returns_plain_text(retry_draft, method):
    chat = fake({"answer": TABLE_DRAFT}, {"answer": retry_draft})
    trace = run_module6_trace(request(), chat=chat)
    assert len(chat.calls) == 2
    assert "표" in trace.attempts[0].problems[0]
    assert trace.output.method == method and "|" not in trace.output.answer
    assert "24.8%" in trace.output.answer and trace.output.tables


@pytest.mark.parametrize("retry_draft", ["혼인건수가 증가했습니다.", TABLE_DRAFT, None])
def test_default_retries_table_and_uses_plain_fallback_if_needed(monkeypatch, retry_draft):
    table = "| 항목 | 방향 |\n| --- | --- |\n| 혼인건수 | 증가 |"
    retry = {"answer": retry_draft} if retry_draft else RuntimeError("재시도 실패")
    chat = fake({"answer": table}, retry)
    monkeypatch.setattr(answer, "chat", chat)
    out = answer.answer_from_records("혼인건수 데이터 표 하나를 만들어줘", [view().model_dump()])
    assert len(chat.calls) == 2
    assert "표" in chat.calls[1][-1]["content"]
    assert "|" not in out["answer"] and out["sources"]
    if retry_draft in (None, TABLE_DRAFT):
        assert out["insufficient"] and "정리하지 못했습니다" in out["answer"]
    else:
        assert out["answer"] == retry_draft and not out["insufficient"]
