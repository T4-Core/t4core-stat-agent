"""[NEW 12-03] 모듈 6 주의사항 정리 · 결과 판정(review.py) · 합계 행 고르기 — 12-03 시험 답변 8개에서 나온 문제의 회귀 테스트

  ㉠ 같은 자료인데 '요청한 ○○ 자료를 찾지 못했어요. 대신 …' (이혼건수 ↔ 이혼건수-계)        → review: 규칙 · LLM 판정으로 참고 표시를 푼다
  ㉡ 표 고르기 메모가 답변 · 주의사항에 그대로 (연령 코드 · 지표 · 행수)                    → caveats: 숨기거나 사용자 말로 바꾼다
  ㉢ 질문과 상관없는 결과가 답변에 섞임 (선원 수를 물었는데 전국 이동자수)                   → review: 무관 판정은 모듈 6 에 넘기지 않는다
  ㉣ '조회값' · '이혼건수-계' 같은 내부 이름                                                → facts: 표시 이름 · 원래 값은 항목 이름만
  ㉤ 같은 값을 두 번 인용                                                                   → facts: 중복 결과는 답변에서 뺀다
  ㉥ 같은 시점의 '계' 와 구성 값이 겹쳐 계산 실패 (185 · 219 · 224 · 628)                    → calculate: 나머지의 합과 같은 값을 합계로 쓴다
  + 대화 모델 호출이 실패하면 HCX 여도 'AI 호출 실패' 안내를 붙인다

  LLM 은 부르지 않는다 (가짜 chat). 결과 판정 LLM 은 테스트에서 꺼져 있어(switches 기본값) 켜는 테스트는 monkeypatch 로 켠다
"""
import pytest

from backend.agent import switches
from backend.agent.answer_compose import placeholder
from backend.agent.answer_compose.caveats import HIDDEN_TAG, build_caveats, split_caveats
from backend.agent.answer_compose.facts import Facts, display_name
from backend.agent.answer_compose.graph import LLM_FAILED
from backend.agent.answer_compose.pipeline import run_module6
from backend.agent.answer_compose.review import (answer_results, norm_name, parse_substitution, run_review,
                                                 same_by_rule)
from backend.agent.answer_compose.write import build_prompt, shown_tokens
from backend.agent.chart_calculate.calculate import TOTAL_PICK, run_answer_steps
from backend.schemas.answer import Module6Request
from backend.schemas.chart import (CalcResult, ChartContent, ChartPlan, ChartRequest, Module3Output, Plan, Step,
                                   Withheld)
from backend.schemas.query import QueryBundle
from tests.answer_compose._data import fake, request
from tests.chart_calculate._views import VID, view


# ══ 공통 입력 ═══════════════════════════════════════════════════
def bundle(*subs, original="2024년 이혼 건수 알려줘"):
    return QueryBundle(query_id="q", original=original, sub_questions=list(subs) or ["2024년 이혼건수"])


def raw(step_id="a1", sid="q-1", item="이혼건수-계(건)", value=91151, year="2024", op="raw", unit="건"):
    return CalcResult.model_validate({
        "step_id": step_id, "sub_question_id": sid, "op": op, "value": value, "unit": unit, "record_ids": [VID],
        "inputs": [{"role": "value", "record_id": VID, "item": item, "key": {"시점": year}, "value": value, "unit": unit}]})


def sub_text(asked, shown):
    """모듈 3 (다른 LLM) 의 대체 문장"""
    return f"요청한 {asked} 자료를 찾지 못했어요. 대신, 요청하신 질문과 관련된 '{shown}' 자료가 있어 보여드릴게요."


def m3_out(results, held: dict | None = None, title="연도별 이혼건수 (참고)", measure="raw"):
    """held = {하위 질문 ID: 보류 사유 문장}. 차트 c1 은 q-1 의 차트"""
    held = held or {}
    plan = Plan(chart_id="c1", sub_question_ids=["q-1"], record_id=VID, chart_type="line", measure=measure, title=title)
    content = ChartContent(chart_id="c1", chart_type="line", measure=measure, title=title, encoding={"x": "시점", "y": "값"},
                           columns=["시점", "값"], rows=[["2024", 1]], warnings=list(held.values()))
    return Module3Output(query_id="q", chart_plan=ChartPlan(
        plans=[plan], warnings=list(held.values()),
        withheld=[Withheld(sub_question_id=sid, op="raw", text=t) for sid, t in held.items()]),
        chart_contents=[content], calc_results=list(results))


def verdicts(*pairs):
    return {"results": [{"step_id": s, "relation": rel, "reason": f"{s} 이유"} for s, rel in pairs]}


@pytest.fixture
def judge_on(monkeypatch):
    monkeypatch.setattr(switches, "USE_RESULT_JUDGE", True)


# ══ ㉠ 결과 판정 ① 규칙 (LLM 없이) ════════════════════════════════
@pytest.mark.parametrize("name,norm", [("이혼건수-계(건)", "이혼건수"), ("인구(계)", "인구"), ("가구수 합계", "가구수"),
                                       ("이혼건수 - 계", "이혼건수"), ("생계급여", "생계급여"), ("합계출산율(명)", "합계출산율")])
def test_norm_name_strips_only_total_tails_and_units(name, norm):
    assert norm_name(name) == norm


def test_substitution_sentences_of_both_llm_modes_are_parsed():
    assert parse_substitution(sub_text("이혼건수", "이혼건수-계")) == (["이혼건수"], ["이혼건수-계"])
    hcx = "요청한 지표(이혼건수)와 같은 항목이 표 '인구동태'에 없어 '이혼건수(계)' 값으로 계산했습니다. 질문과 다른 값일 수 있습니다."
    assert parse_substitution(hcx) == (["이혼건수"], ["이혼건수(계)"])
    assert parse_substitution(sub_text("가구수", "가구수-계 외 2개")) is None          # 줄인 목록은 비교하지 않는다
    assert parse_substitution("2026년 자료가 없어 2025년으로 대체") is None


def test_same_by_rule_needs_every_shown_item_to_match():
    assert same_by_rule(["이혼건수"], ["이혼건수-계"])
    assert not same_by_rule(["이혼건수"], ["혼인건수"])
    assert not same_by_rule(["이혼건수"], ["이혼건수-계", "조이혼율"])
    assert not same_by_rule(["이혼건수 증감률"], ["이혼건수"])          # 계산어가 붙으면 계산이 다른 것 → 규칙으로 풀지 않는다
    assert not same_by_rule(["혼인건수 추이"], ["혼인건수-계"])


def test_rule_keeps_reference_when_the_operation_differs():
    text = sub_text("이혼건수", "이혼건수-계")
    charts = [ChartRequest(chart_id="c1", sub_question_ids=["q-1"], chart_type="line", measure="growth_rate")]
    out, rv = run_review(bundle(), m3_out([raw()], {"q-1": text}), charts=charts)
    assert not rv.changed and out.chart_plan.withheld[0].text == text
    assert any("계산 종류가 달라" in n for n in rv.notes)


def test_rule_releases_reference_mark_without_calling_the_llm(judge_on):
    text = sub_text("이혼건수", "이혼건수-계")
    m3 = m3_out([raw()], {"q-1": text})
    chat = fake()                                           # 부르면 빈 목록에서 꺼내다 터진다
    out, rv = run_review(bundle(), m3, chat=chat)
    assert chat.calls == [] and rv.released_subs == ["q-1"] and rv.released_texts == [text]
    assert out.chart_plan.withheld == [] and out.chart_plan.warnings == [] and out.chart_contents[0].warnings == []
    assert out.chart_plan.plans[0].title == "연도별 이혼건수" and out.chart_contents[0].title == "연도별 이혼건수"
    assert any("같은 자료 (규칙" in n for n in out.chart_plan.notes)
    assert m3.chart_plan.withheld and m3.chart_contents[0].title.endswith(" (참고)")      # 원본은 그대로 (사본을 고친다)


def test_rule_release_reaches_module6_as_a_normal_answer():
    """보류가 풀리면 모듈 6 은 '찾지 못했어요' 없이 정식 답으로 쓴다 (주의사항 칸에도 없다)"""
    m3, _ = run_review(bundle(), m3_out([raw()], {"q-1": sub_text("이혼건수", "이혼건수-계")}))
    req = Module6Request(query_bundle=bundle(), records=[view()], calc_results=m3.calc_results,
                         plan_warnings=m3.chart_plan.warnings, withheld=m3.chart_plan.withheld)
    out = run_module6(req, chat=fake({"answer": "2024년 이혼건수는 {a1}입니다."}))
    assert out.answer == "2024년 이혼건수는 91,151건입니다." and out.caveats == []
    assert "참고 결과" not in build_prompt(Facts(req), [])


def test_different_name_is_left_for_the_llm_and_kept_when_the_judge_is_off():
    text = sub_text("가구수", "다문화가구_외국인(기타)")
    chat = fake()
    out, rv = run_review(bundle(), m3_out([raw(item="다문화가구_외국인(기타)(가구)")], {"q-1": text}), chat=chat)
    assert chat.calls == [] and not rv.changed and out.chart_plan.withheld[0].text == text
    assert any("꺼짐" in n for n in rv.notes)


# ══ ㉠ 결과 판정 ② LLM 1회 (가짜 chat) ═══════════════════════════
def test_llm_same_data_releases_reference_and_chart_title(judge_on):
    text = sub_text("가구수", "다문화가구_외국인(기타)")
    chat = fake(verdicts(("a1", "답")))
    out, rv = run_review(bundle(original="다문화 가구 수 알려줘"),
                         m3_out([raw(item="다문화가구_외국인(기타)(가구)")], {"q-1": text}), chat=chat)
    assert len(chat.calls) == 1
    prompt = chat.calls[0][1]["content"]
    assert "참고 표시 사유: " + text in prompt and "a1 | 하위 질문 q-1 | 계산: 원래 값" in prompt
    assert rv.released_subs == ["q-1"] and rv.relation_of("a1") == "답"
    assert out.chart_plan.withheld == [] and out.chart_contents[0].title == "연도별 이혼건수"


def test_llm_answer_is_not_trusted_when_the_operation_differs(judge_on):
    """증감률을 물었는데 원래 값 → LLM 이 답이라 해도 참고 표시를 풀지 않는다"""
    text = sub_text("이혼건수 증감률", "이혼건수")
    charts = [ChartRequest(chart_id="c1", sub_question_ids=["q-1"], chart_type="line", measure="growth_rate")]
    out, rv = run_review(bundle(), m3_out([raw(item="이혼건수(건)")], {"q-1": text}), charts=charts,
                         chat=fake(verdicts(("a1", "답"))))
    assert not rv.released_subs and out.chart_plan.withheld[0].text == text
    assert any("계산 종류가 달라" in n for n in rv.notes)


def test_llm_reference_verdict_keeps_the_reference_flow(judge_on):
    text = sub_text("월별 혼인건수", "혼인건수")
    out, rv = run_review(bundle(), m3_out([raw(item="혼인건수(건)")], {"q-1": text}), chat=fake(verdicts(("a1", "참고"))))
    assert not rv.changed and out.chart_plan.withheld[0].text == text and out.chart_contents[0].title.endswith(" (참고)")


def test_unrelated_result_is_dropped_from_the_answer_only(judge_on):
    """선원 수를 물었는데 질문 분석이 만든 다른 묶음(전국 이동자수)이 섞였다 (12-03 시험 8번)"""
    b = bundle("2024년 전국 이동자수", "2024년 선원 수", original="2024년 선원 수는?")
    results = [raw("a1", "q-1", "이동자수(명)", 6283000, unit="명"), raw("a2", "q-2", "선원수(명)", 58000, unit="명")]
    chat = fake(verdicts(("a1", "무관"), ("a2", "답")))
    m3, rv = run_review(b, m3_out(results, title="연도별 이동자수"), chat=chat)
    assert len(chat.calls) == 1 and rv.dropped == ["a1"]
    assert [r.step_id for r in m3.calc_results] == ["a1", "a2"]                      # 모듈 3 출력 · 차트는 그대로
    assert [r.step_id for r in answer_results(m3.calc_results, rv)] == ["a2"]       # 모듈 6 에는 답만
    assert any("무관한 결과를 답변에서 뺐습니다" in n for n in rv.notes)


def test_nothing_is_dropped_when_no_answer_would_remain(judge_on):
    b = bundle("이동자수", "총인구수")
    results = [raw("a1", "q-1", "이동자수(명)", 1), raw("a2", "q-2", "총인구수(명)", 2)]
    _, rv = run_review(b, m3_out(results), chat=fake(verdicts(("a1", "무관"), ("a2", "무관"))))
    assert rv.dropped == [] and any("빼지 않았습니다" in n for n in rv.notes)


def test_reference_result_is_never_dropped_even_if_unrelated(judge_on):
    """참고 결과를 빼면 '찾지 못했어요. 대신 …' 사유 문장과 어긋난다"""
    b = bundle("월별 혼인건수", "출생아수")
    results = [raw("a1", "q-1", "혼인건수(건)", 1), raw("a2", "q-2", "출생아수(명)", 2, unit="명")]
    _, rv = run_review(b, m3_out(results, {"q-1": sub_text("월별 혼인건수", "혼인건수")}),
                       chat=fake(verdicts(("a1", "무관"), ("a2", "답"))))
    assert rv.dropped == []


@pytest.mark.parametrize("reply", [RuntimeError("timeout"), {"_raw": "판단하기 어렵습니다"}, {"results": [{"step_id": "zz", "relation": "답"}]}])
def test_llm_failure_or_unreadable_reply_changes_nothing(judge_on, reply):
    text = sub_text("가구수", "다문화가구_외국인(기타)")
    m3 = m3_out([raw(item="다문화가구_외국인(기타)(가구)")], {"q-1": text})
    out, rv = run_review(bundle(), m3, chat=fake(reply))
    assert not rv.changed and out.chart_plan.withheld[0].text == text and out.chart_contents[0].title.endswith(" (참고)")
    assert any(("LLM 호출 실패" in n) or ("읽지 못함" in n) for n in rv.notes)


def test_single_question_without_reference_does_not_call_the_llm(judge_on):
    chat = fake()
    out, rv = run_review(bundle(), m3_out([raw()]), chat=chat)
    assert chat.calls == [] and not rv.changed and not rv.notes and out.chart_plan.notes == []


# ══ ㉡ 주의사항: 보일 것 · 숨길 것 ════════════════════════════════
AGE_PARTIAL = {"slot": "연령", "type": "partial", "requested": {"from": 65, "to": None},
               "text": "인구: 연령 65~ 을 정확히 덮는 코드 없음 (가까운 코드 3개 사용)"}


def test_age_partial_note_is_rewritten_for_users():
    shown, hidden = split_caveats(Facts(request(records=[view(notes=[AGE_PARTIAL])])))
    assert [c.text for c in shown] == ["요청하신 연령(65세 이상)과 딱 맞는 연령 구간이 표에 없어, 그 범위 안의 구간 값만 사용했습니다."]
    assert not hidden


def test_age_note_is_hidden_when_the_item_already_names_that_age():
    """'가구원 모두 65세이상' 항목을 골랐으면 연령 코드가 없다는 메모는 의미가 없다 (12-03 시험)"""
    r = raw(item="가구원 모두 65세이상(가구)", value=100)
    shown, hidden = split_caveats(Facts(request(results=[r], records=[view(notes=[AGE_PARTIAL])])))
    assert not shown and [c.text for c in hidden] == [AGE_PARTIAL["text"]]


def test_internal_view_notes_are_hidden_and_reach_module6_notes():
    notes = [{"slot": "지표", "type": "default", "text": "항목: 지표·대상과 맞는 항목 없음 → 항목 전체"},
             {"slot": "연령", "type": "axis", "text": "연령으로 나눠 봄"},
             {"slot": "시점", "type": "latest_shift", "requested": [2026], "applied": [2025], "text": "2026년 자료가 없어 2025년으로 대체"}]
    req = request(records=[view(notes=notes)])
    out = run_module6(req, chat=fake({"answer": "혼인건수는 {a1} 증가했습니다. 2025년 기준입니다."}))
    assert [c.text for c in out.caveats] == ["2026년 자료가 없어 2025년으로 대체"]
    hidden = [n for n in out.notes if n.startswith(HIDDEN_TAG)]
    assert len(hidden) == 2 and "항목 전체" in hidden[0] and "연령으로 나눠 봄" in hidden[1]
    assert "항목 전체" not in build_prompt(Facts(req), build_caveats(Facts(req)))     # 모델에게도 보이지 않는다


# ══ ㉣ 내부 이름 · ㉤ 중복 결과 ════════════════════════════════════
@pytest.mark.parametrize("name,shown", [("이혼건수-계", "이혼건수"), ("다문화가구_외국인(기타)", "다문화가구 중 외국인(기타)"),
                                        ("인구 (계)", "인구"), ("합계출산율", "합계출산율")])
def test_display_name(name, shown):
    assert display_name(name) == shown


def test_raw_result_is_named_by_its_item_without_internal_words():
    f = Facts(request(results=[raw()]))
    assert f.label(raw()) == "이혼건수"
    prompt = build_prompt(f, [])
    assert "조회값" not in prompt and "이혼건수-계" not in prompt
    assert "계산에 쓴 값" not in prompt and "기준: 2024" in prompt                  # 결과와 같은 입력값은 다시 보여 주지 않는다


def test_internal_word_in_the_draft_is_a_problem():
    f = Facts(request(results=[raw()]))
    draft = "이혼건수 조회값은 {a1}입니다."
    problems = placeholder.check(draft, placeholder.fill(draft, f), f, [])
    assert any("내부 용어" in p and "조회값" in p for p in problems)


def test_duplicate_raw_result_is_shown_and_cited_once():
    """같은 값(항목 · 시점 · 값)을 두 결과로 받으면 답변에는 하나만 — '…2,965,170가구이며, 조회값은 2,965,170가구입니다' (12-03 시험)"""
    a1, a2 = raw("a1", item="다문화가구(가구)", value=2965170, unit="가구"), raw("a2", item="다문화가구(가구)", value=2965170, unit="가구")
    f = Facts(request(results=[a1, a2]))
    assert [r.step_id for r in f.answer_results] == ["a1"] and f.is_duplicate(a2)
    assert "a2 |" not in build_prompt(f, []) and "a2" not in shown_tokens(f)
    draft = "다문화가구는 {a1}입니다."
    assert placeholder.check(draft, placeholder.fill(draft, f, shown_tokens(f)), f, []) == []     # a2 를 인용하지 않아도 된다


# ══ AI 호출 실패 안내 (HCX 도) ════════════════════════════════════
def test_llm_failure_notice_is_shown_in_hcx_mode_too():
    assert switches.USE_HCX and not switches.other_llm()             # 테스트 기본값 = HCX
    out = run_module6(request(), chat=fake(RuntimeError("HCX 503")))
    assert out.method == "template" and out.answer.startswith(LLM_FAILED + "\n")


def test_no_failure_notice_when_only_the_checks_failed():
    """모델은 답했지만 검사에서 두 번 떨어진 경우는 호출 실패가 아니다"""
    bad = {"answer": "혼인건수는 25% 증가했습니다."}                     # 자리표시자 밖 숫자 → 두 번 다 걸린다
    out = run_module6(request(), chat=fake(bad, bad))
    assert out.method == "template" and not out.answer.startswith(LLM_FAILED)


# ══ ㉥ 같은 시점에 '계' 와 구성 값이 겹치면 합계 값을 쓴다 (모듈 3) ══════
def _answer(rows, op="raw", **kw):
    v = view(rows)
    st = Step.model_validate({"step_id": "a1", "sub_question_id": "q-1", "op": op,
                              "operands": [{"role": "value", "record_id": VID, "item": "오피스텔(호)", "select": {"행정구역별": ["전국"]}}], **kw})
    return v, st, run_answer_steps([st], [v])[0]


def _row(y, v):
    return [y, "전국", "오피스텔(호)", float(v)]


def test_total_is_picked_when_it_equals_the_sum_of_the_others():
    v, st, r = _answer([_row("2024", 185), _row("2024", 219), _row("2024", 224), _row("2024", 628)])
    assert r.value == 628 and TOTAL_PICK in (r.note or "")
    out = run_module6(Module6Request(query_bundle=bundle(), records=[v], calc_results=[r], answer_steps=[st]),
                      chat=fake({"answer": "2024년 오피스텔은 {a1}입니다."}))
    assert out.answer == "2024년 오피스텔은 628호입니다." and out.caveats == []            # 합계를 고른 메모는 보이지 않는다
    assert any(n.startswith(HIDDEN_TAG) and TOTAL_PICK in n for n in out.notes)


def test_growth_uses_the_picked_totals():
    rows = [_row("2023", 10), _row("2023", 20), _row("2023", 30), _row("2024", 15), _row("2024", 25), _row("2024", 40)]
    _, _, r = _answer(rows, op="growth_rate", **{"from": "2023", "to": "2024"})
    assert r.value == pytest.approx(100 * (40 - 30) / 30)
    assert [i.value for i in r.inputs] == [30, 40]


@pytest.mark.parametrize("values", [(100, 125), (100, 125, 300), (185, 219, 224, 629)])
def test_values_that_do_not_add_up_still_conflict(values):
    _, _, r = _answer([_row("2024", x) for x in values])
    assert r.value is None and "값이 둘 이상" in (r.note or "") and TOTAL_PICK not in (r.note or "")
