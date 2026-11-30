"""인용 라벨 범위 · 미확정 판정 분리(confirmed) · 격리 평가의 입력 결손 표시 (HCX 없음)"""
import json

import pytest

from eval.generator import export as E
from eval.generator import v2
from eval.generator.checks.m6 import cited_labels
from eval.generator.report import markdown, summarize
from eval.generator.schema import Rule
from eval.generator.schema_v2 import Case, to_question
from eval.generator.verdict import RunVerdict, _finish, judge, merge

FX = json.loads(v2.FIXTURE.read_text(encoding="utf-8"))
CASE = Case.model_validate(FX["cases"]["R01"])
Q = to_question(CASE, version=FX["dataset_version"])
ANSWER = "2024년 전국 출생아 수는 238,317명입니다."


def _run(answer=ANSWER, condition="isolated"):
    r = v2.gold_run(CASE, FX["inputs"]["R01"], answer)
    r["condition"] = condition
    return r


# ── 인용 라벨 ────────────────────────────────────────────────────
@pytest.mark.parametrize("text", [
    "1세대 비중을 계산하지 못했습니다(사할린동포 세대에 없는 값: ['4세대 이상']; '총합' 항목이 자료에 없습니다).",
    "[질문] 두 지역을 비교합니다. [답변] 서울이 많습니다.",
    "[1966년 유배우·사별·이혼·미혼 인구 비교]\n유배우: 9,911,414명"])
def test_non_label_brackets_are_not_citations(text):
    assert cited_labels(text) == set()


@pytest.mark.parametrize("text,labels", [
    ("서울은 100명입니다 [E9].", {"E9"}),
    ("서울은 100명입니다. [E1, hidden-record]", {"E1", "hidden-record"}),
    ("[질문] 값은 100명입니다 [E1].", {"E1"})])
def test_label_groups_are_citations(text, labels):
    assert cited_labels(text) == labels


# ── confirmed ────────────────────────────────────────────────────
def test_confirmed_pass_without_unresolved_check():
    v = judge(Q, _run())
    assert (v.verdict, v.confirmed) == ("통과", True)


def test_pass_with_unresolved_stage1_is_not_confirmed():
    v = judge(Q, _run(ANSWER + " 이는 지원 정책 때문일 수 있습니다."))          # 가능성 표현의 인과 → 수동 판정(ok=None)
    assert any(f["stage"] == "stage1" and f["ok"] is None for f in v.findings)
    assert v.verdict == "통과" and v.confirmed is False and "needs_review" in v.tags


def test_manual_review_confirms_verdict():
    v = judge(Q, _run(ANSWER + " 이는 지원 정책 때문일 수 있습니다."))
    assert _finish(v, {"verdict": "통과"}).confirmed is True


def _verdict(verdict, confirmed, run=1, qid="X"):
    return RunVerdict(id=qid, run=run, verdict=verdict, expected="answer", observed="answer", a0_expected="continue",
                      a0_observed="continue", confirmed=confirmed, group="chart")


def test_merge_uses_runs_of_final_verdict():
    assert merge([_verdict("통과", True), _verdict("통과", False, run=2)])["confirmed"] is False
    assert merge([_verdict("미달", True), _verdict("통과", False, run=2)])["confirmed"] is True


def test_report_splits_confirmed_and_review():
    s = summarize([_verdict("통과", True, qid="A"), _verdict("통과", False, qid="B"), _verdict("보류", False, qid="C"),
                   _verdict("미달", True, qid="D")])
    e = s["e2e"]
    assert (e["pass"], e["pass_confirmed"], e["pass_review"], e["hold_review"]) == (2, 1, 1, 1)
    md = markdown(s, "t")
    assert "| 확정 통과 · 검토 필요 통과 | 1 · 1 |" in md and "통과 (검토 필요)" in md and "First Failure" not in md


def test_old_verdict_records_default_to_confirmed():
    d = {"id": "X", "run": 1, "verdict": "통과", "expected": "answer", "observed": "answer", "a0_expected": "continue",
         "a0_observed": "continue"}
    assert RunVerdict(**d).confirmed is True


def test_export_label_marks_review():
    base = dict(dataset="d", version="1", id="A", group="chart", verdict="통과", first_failure=[], tags=[], question="q",
                answer="a", caveats=[], charts=[])
    item = E.Item(**base, confirmed=False)
    assert item.label == "통과 (검토 필요)" and "badge review" in E.build_html([("d", "1", [item])], "t")
    assert "### A · chart · 통과 (검토 필요)" in E.build_md([("d", "1", [item])], "t")
    assert "통과 중 검토 필요 1" in E._summary([item]) and E.Item(**base).label == "통과"


# ── 입력에 주입한 결손 ───────────────────────────────────────────
def _held(condition):
    sub = Q.sub_questions[0].model_copy(update={"answerable_when": [Rule(expect="hold", hold_reason="missing_operand")], "values": []})
    q = Q.model_copy(update={"sub_questions": [sub]})
    r = _run("해당 자료가 없습니다.", condition)
    r["modules"]["module3"]["calc_results"] = []
    return judge(q, r)


def test_isolated_expected_gap_is_not_upstream_failure():
    v = _held("isolated")
    assert v.verdict == "통과" and "M1+R" not in v.first_failure and "injected_gap" in v.tags


def test_live_expected_gap_keeps_m1r():
    v = _held("live")
    assert "M1+R" in v.first_failure and "injected_gap" not in v.tags
