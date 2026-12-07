"""직전 턴 참조 답변 (KOS-66) — HCX·Redis 없음

규칙(R6·R7) → 참조 해석 → 모듈 3 연산(실제 run_module3, 좌표 재조회만 대체) → 서버 템플릿 → 이력 보관·크기 상한 → 검증 코드
"""
import pytest

from backend.agent.conversation import actions, refs, rules
from backend.agent.conversation.plan_llm import Budget
from backend.agent.conversation.validate import validate
from backend.schemas.conversation import ConversationChatRequest, FactRef, RefSpec, TurnPlan
from tests.chart_calculate._views import view

ITEM = "혼인건수(건)"


def fact(year, value, turn=1, n=1, item=ITEM, region="전국", tbl="DT_1B8000G"):
    key = {"시점": str(year)}            # 모듈 3 CalcInput.key 는 고정한 열(지역)을 빼고 변하는 열만 가진다
    return FactRef(fact_id=f"t{turn}.{n}", turn_no=turn, label=f"{year}년 {region} {item.split('(')[0]}", item=item, key=key,
                   value=float(value), display=refs.display_of(float(value), "건"), unit="건", tbl_id=tbl, org_id="101",
                   prd_se="Y", kosis_url="https://kosis.kr/x", filters={"시점": [str(year)], "지역": [region]}, measure_sig="m")


def digest(facts, turn=1, kind="data", answer="답", results=None):
    return refs.digest_of({}, turn_no=turn, kind=kind, question="q", completed_question="cq", action="NEW",
                          analysis_state=None, tbl_ids=["DT_1B8000G"], facts=facts, results=results or [], answer=answer)


F23, F25 = fact(2023, 193657, n=1), fact(2025, 240326, n=2)


def spec(**kw):
    return RefSpec(**kw)


# ── 규칙 ─────────────────────────────────────────────────────────
@pytest.mark.parametrize("question,rule,expected", [
    ("두 값의 차이는?", "R6", {"ops": ["diff"], "count": 2, "scope": "pair"}),
    ("직전 값 증감률은?", "R6", {"ops": ["growth_rate"]}),
    ("직전 값 증감률 소수점 둘째 자리까지", "R6", {"ops": ["growth_rate"], "digits": 2}),
    ("그중 가장 큰 건?", "R6", {"ops": ["extreme_max"]}),
    ("방금 답변 한 문장으로 요약해줘", "R7", {"style": ["one_sentence", "brief"]}),
    ("방금 답변 쉽게 다시 설명해줘", "R7", {"style": ["plain"]}),
])
def test_reference_rules(question, rule, expected):
    plan, _ = rules.classify_reference(question, True)
    assert plan.rule == rule and plan.by == "rule"
    assert plan.refs.model_dump(exclude_defaults=True) == expected


@pytest.mark.parametrize("question", [
    "증감률은 얼마야?",                  # 참조 표현이 없다 → 새 질문일 수 있어 판별기로
    "서울이랑 대구 차이는?",              # 새 조건(슬롯 표면)이 있다
    "부산 빼고",                         # 제외 표현
    "그래프로 보여줘",                    # 차트 요청
    "방금 값 중 출생아수 차이는?",         # 설명되지 않는 내용어가 남는다
])
def test_reference_rules_defer_when_not_a_pure_reference(question):
    assert rules.classify_reference(question, True)[0] is None


def test_reference_rules_need_history():
    assert rules.classify_reference("두 값의 차이는?", False)[0] is None


# ── 값 표시 ──────────────────────────────────────────────────────
@pytest.mark.parametrize("value,unit,digits,text", [
    (193657.0, "건", None, "193,657건"), (4.7, "%", None, "4.7%"), (0.26, "%", 1, "0.3%"), (-3.0, "%p", None, "-3%p"),
])
def test_display_of(value, unit, digits, text):
    assert refs.display_of(value, unit, digits) == text


def test_signed_pct_marks_only_negative_and_never_shows_negative_zero():
    assert refs.signed_pct(24.1, 1) == "24.1%" and refs.signed_pct(-3.5, 1) == "−3.5%"
    assert refs.signed_pct(-0.01, 1) == "0.0%"


# ── 참조 해석 ────────────────────────────────────────────────────
def test_resolve_two_values_of_last_answer():
    r = refs.resolve(spec(ops=["growth_rate"]), [digest([F23, F25])])
    assert r.error is None and [f.fact_id for f in r.facts] == ["t1.1", "t1.2"]


def test_resolve_without_history_or_facts():
    assert refs.resolve(spec(ops=["diff"]), []).error == "NO_FACTS"
    assert refs.resolve(spec(ops=["diff"]), [digest([])]).error == "NO_FACTS"


def test_resolve_does_not_guess_when_more_values_than_requested():
    f3 = fact(2024, 222412, n=3)
    r = refs.resolve(spec(ops=["diff"], count=2), [digest([F23, F25, f3])])
    assert r.error == "REF_AMBIGUOUS" and len(r.candidates) == 3


def test_resolve_pair_of_two_single_value_turns():
    h = [digest([F23], turn=1), digest([fact(2025, 240326, turn=2)], turn=2)]
    r = refs.resolve(spec(ops=["diff"], count=2, scope="pair"), h)
    assert r.error is None and r.turns == [1, 2]


def test_resolve_pair_rejects_different_measure():
    other = fact(2025, 254341, turn=2, item="출생아수(명)")
    r = refs.resolve(spec(ops=["diff"], count=2, scope="pair"), [digest([F23]), digest([other], turn=2)])
    assert r.error == "REF_UNIT_MISMATCH"


def test_resolve_one_value_cannot_make_a_pair_alone():
    assert refs.resolve(spec(ops=["diff"], count=2, scope="pair"), [digest([F23])]).error == "REF_COUNT"


def test_check_series_rejects_unsupported_and_mixed_tables():
    assert refs.check_series(["median"], [F23, F25]) == "UNSUPPORTED_OP"
    assert refs.check_series(["diff"], [F23, fact(2025, 1, n=2, tbl="OTHER")]) == "REF_MULTI_TABLE"


# ── 이력 ─────────────────────────────────────────────────────────
def test_push_history_replaces_same_turn_and_limits():
    h = refs.push_history([], digest([F23], turn=1), 2)
    h = refs.push_history(h, digest([F23], turn=1, answer="재전송"), 2)
    assert len(h) == 1 and h[0]["answer"] == "재전송"                       # 멱등
    h = refs.push_history(h, digest([F25], turn=2), 2)
    h = refs.push_history(h, digest([F25], turn=3), 2)
    assert [d["turn_no"] for d in h] == [2, 3]
    assert refs.push_history(h, digest([F25], turn=4), 0) == []


def test_fit_history_drops_oldest_but_keeps_latest():
    h = [digest([F23], turn=i, answer="가" * 400) for i in range(1, 6)]
    fitted = refs.fit_history(h, other_bytes=0, state_limit=10**6, own_limit=2000)
    assert fitted and fitted[-1]["turn_no"] == 5 and len(fitted) < 5


# ── 연산 구성 / 템플릿 ───────────────────────────────────────────
def test_build_decision_is_answers_only_and_uses_resolved_coordinates():
    d = refs.build_decision(["growth_rate"], [F25, F23], "ref-1")
    assert d["charts"] == [] and d["answers"][0]["op"] == "growth_rate"
    assert (d["answers"][0]["from"], d["answers"][0]["to"]) == ("2023", "2025")      # 입력 순서와 무관하게 시간순


def test_render_growth_rate_sentence_comes_from_verified_values():
    text = refs.render_compute(["growth_rate"], [F23, F25], {"growth_rate": 24.10}, None)
    assert "193,657건" in text and "240,326건" in text and "24.1% 증가" in text and "증감률 24.1%" in text


def test_render_diff_names_larger_side():
    text = refs.render_compute(["diff"], [F23, F25], {"diff": 46669.0}, None)
    assert text.startswith("2025년") and "46,669건" in text and "더 많" in text


def test_render_rephrase_without_facts_returns_none():
    assert refs.render_rephrase(refs.TurnDigest.model_validate(digest([])), None) is None


# ── compute · rephrase (실제 모듈 3, 좌표 재조회만 대체) ──────────────
def rec(rows=None):
    return view(rows=rows).model_dump(mode="json")


def ctx_with(history, monkeypatch, record=None, question="증감률은?"):
    monkeypatch.setattr(actions, "_requery", lambda facts: record if record is not None else rec())
    body = ConversationChatRequest(question=question, conversation_id="conv-test-0001", chat_id="chat-test-0001")
    return actions.Ctx(body, None, None, Budget(), None, None, history=history)


def plan_of(**kw):
    return TurnPlan(action="COMPUTE", by="rule", rule="R6", refs=RefSpec(**kw))


def test_compute_growth_rate_uses_module3_and_template(monkeypatch):
    ctx = ctx_with([digest([F23, F25])], monkeypatch)
    res = actions.compute(ctx, plan_of(ops=["growth_rate"]), "증감률은?")
    assert res.derived and res.out["status"] == "ok"
    assert "24.1%" in res.out["result"]["answer"]
    assert res.out["modules"]["answer"]["method"] == "template"
    assert res.out["modules"]["module3"]["calc_results"][0]["op"] == "growth_rate"
    assert [r["op"] for r in res.derived["results"]] == ["growth_rate"]
    assert res.skipped and "module3_llm" in res.skipped                            # HCX 호출 없음


def test_compute_blocks_when_requeried_value_changed(monkeypatch):
    def stale(facts):
        raise actions.RefError("STALE_FACT")
    ctx = ctx_with([digest([F23, F25])], monkeypatch)
    monkeypatch.setattr(actions, "_requery", stale)
    res = actions.compute(ctx, plan_of(ops=["growth_rate"]), "증감률은?")
    assert res.derived is None and res.plan.action == "CLARIFY" and res.plan.clarify.reason == "STALE_FACT"


def test_compute_blocks_when_module3_input_differs_from_fact(monkeypatch):
    rows = [r[:] for r in view().table.rows]
    ctx = ctx_with([digest([F23, F25])], monkeypatch, record=rec(rows=[r for r in rows if r[0] != "2023"]))
    res = actions.compute(ctx, plan_of(ops=["growth_rate"]), "증감률은?")
    assert res.derived is None and res.plan.action == "CLARIFY"


def test_compute_without_history_asks_instead_of_guessing(monkeypatch):
    res = actions.compute(ctx_with([], monkeypatch), plan_of(ops=["diff"]), "차이는?")
    assert res.derived is None and res.plan.clarify.reason == "NO_FACTS"


def test_compute_ambiguous_offers_only_server_held_pairs(monkeypatch):
    f3 = fact(2024, 222412, n=3)
    res = actions.compute(ctx_with([digest([F23, F25, f3])], monkeypatch), plan_of(ops=["diff"], count=2), "차이는?")
    assert res.plan.clarify.reason == "REF_AMBIGUOUS" and len(res.plan.clarify.options) == 3
    choice = res.pending["resume"]["choices"]["pair1"]
    assert choice["action"] == "COMPUTE" and choice["fact_ids"] == ["t1.1", "t1.2"]


def test_compute_resumes_with_picked_facts(monkeypatch):
    f3 = fact(2024, 222412, n=3)
    ctx = ctx_with([digest([F23, F25, f3])], monkeypatch)
    picked = refs.pick_from_history(["t1.2", "t1.3"], ctx.history)
    res = actions.compute(ctx, plan_of(ops=["diff"], count=2), "차이는?", picked=picked)
    assert res.derived and "더 많" in res.out["result"]["answer"]
    assert refs.pick_from_history(["t9.9"], ctx.history) is None                     # 이력에 없는 ID 는 거부


def test_rephrase_uses_stored_facts_only(monkeypatch):
    h = [digest([F23, F25], answer="원래 답변")]
    res = actions.rephrase(ctx_with(h, monkeypatch), TurnPlan(action="REPHRASE", by="rule", rule="R7",
                                                              refs=RefSpec(style=["one_sentence"])), "한 문장으로")
    assert res.derived and "193,657건" in res.out["result"]["answer"] and "240,326건" in res.out["result"]["answer"]
    assert res.out["modules"]["answer"]["method"] == "template"


def test_rephrase_without_structured_facts_falls_back_to_previous_answer(monkeypatch):
    h = [digest([], answer="원래 답변")]
    res = actions.rephrase(ctx_with(h, monkeypatch), TurnPlan(action="REPHRASE", by="rule", rule="R7",
                                                              refs=RefSpec(style=["brief"])), "요약")
    assert res.derived is None and res.out["result"]["answer"] == "원래 답변"


# ── 검증 코드 ────────────────────────────────────────────────────
def test_validate_rejects_reference_without_history():
    plan = plan_of(ops=["diff"])
    assert validate(plan, [], None, "차이는?", history=[])


def test_validate_accepts_reference_with_history():
    plan = plan_of(ops=["diff"])
    assert validate(plan, [], {"x": 1}, "차이는?", history=[digest([F23, F25])]) == []


def test_verify_inputs_rejects_a_row_that_is_not_a_confirmed_fact():
    calc = [{"inputs": [{"item": ITEM, "key": {"시점": "2023"}, "value": 193657.0},
                        {"item": ITEM, "key": {"시점": "2024"}, "value": 222412.0}]}]
    assert refs.verify_inputs(calc, [F23, F25]) == ["INPUT_NOT_CONFIRMED:{'시점': '2024'}"]
    assert refs.verify_inputs(calc[:1][0:1] and [{"inputs": calc[0]["inputs"][:1]}], [F23, F25]) == []


# ── 대화 수준 (가짜 파이프라인 픽스처 재사용) ───────────────────────
from tests.conversation.test_api_contract import dialog  # noqa: E402,F401


def test_reference_turn_keeps_last_ok_and_records_history(dialog, monkeypatch):
    monkeypatch.setattr(refs, "extract_facts", lambda out, turn_no: (
        [f.model_copy(update={"fact_id": f"t{turn_no}.{i}", "turn_no": turn_no}) for i, f in enumerate([F23, F25], 1)], []))
    monkeypatch.setattr(actions, "_requery", lambda facts: rec())
    first = dialog.send("2024년 서울 인구")
    assert first["conversation"]["history_turns"] == 1
    second = dialog.send("직전 값 증감률은?")
    info = second["conversation"]
    assert (info["action"], info["by"]) == ("COMPUTE", "rule")
    assert info["last_ok_advanced"] is False and info["turn_no"] == 2 and info["history_turns"] == 2
    assert [r["fact_id"] for r in info["refs"]] == ["t1.1", "t1.2"]
    assert "24.1%" in second["result"]["answer"] and info["llm_calls"] == 0
    third = dialog.send("서울 2023년은?")                       # 파생 턴 뒤에도 기준은 마지막 데이터 턴
    assert third["conversation"]["action"] in ("REFILTER", "NEW") and third["conversation"]["turn_no"] == 3


def test_verify_inputs_requires_the_same_coordinate_not_just_the_same_number():
    calc = [{"inputs": [{"item": ITEM, "key": {"시점": "2024"}, "value": 193657.0}]}]       # 값은 같지만 다른 시점의 행
    assert refs.verify_inputs(calc, [F23, F25])


# ── 리뷰 지적 (계획서 §9) ────────────────────────────────────────
def test_turns_selects_values_of_the_named_turn_only():
    """지정한 1턴(100→110) 대신 직전 2턴(200→230)으로 계산하던 결함 — 10% 가 아니라 15%"""
    a = [fact(2023, 100, turn=1, n=1), fact(2025, 110, turn=1, n=2)]
    b = [fact(2023, 200, turn=2, n=1), fact(2025, 230, turn=2, n=2)]
    h = [digest(a, 1), digest(b, 2)]
    r = refs.resolve(spec(ops=["growth_rate"], turns=[1]), h)
    assert r.error is None and [f.fact_id for f in r.facts] == ["t1.1", "t1.2"] and r.turns == [1]
    assert [f.fact_id for f in refs.resolve(spec(ops=["growth_rate"]), h).facts] == ["t2.1", "t2.2"]    # 지정 없으면 직전 턴


@pytest.mark.parametrize("turns,error", [([7], "NO_FACTS"), ([1, 7], "NO_FACTS")])
def test_turns_never_falls_back_to_the_latest_turn(turns, error):
    h = [digest([fact(2023, 100, turn=1, n=1), fact(2025, 110, turn=1, n=2)], 1),
         digest([fact(2023, 200, turn=2, n=1), fact(2025, 230, turn=2, n=2)], 2)]
    assert refs.resolve(spec(ops=["growth_rate"], turns=turns), h).error == error


def test_turns_with_wrong_value_count_asks():
    h = [digest([fact(2023, 100, turn=1, n=1)], 1), digest([F23, F25], 2)]
    assert refs.resolve(spec(ops=["growth_rate"], turns=[1]), h).error == "REF_COUNT"


def test_validate_checks_named_turns_exist():
    plan = plan_of(ops=["growth_rate"], turns=[5])
    assert validate(plan, [], {"x": 1}, "증감률은?", history=[digest([F23, F25])]) == ["NO_FACTS"]
    assert validate(plan_of(ops=["growth_rate"], turns=[1]), [], {"x": 1}, "증감률은?", history=[digest([F23, F25])]) == []


def shown_out(answer, tables=None):
    calc = {"op": "growth_rate", "value": 24.1, "unit": "%", "inputs": [
        {"record_id": "r1", "item": ITEM, "key": {"시점": "2024"}, "value": 2024.0, "unit": "건"},
        {"record_id": "r1", "item": ITEM, "key": {"시점": "2025"}, "value": 7.0, "unit": "건"}]}
    return {"result": {"answer": answer}, "records": [{"id": "r1", "source": {"tbl_id": "T1"}}],
            "modules": {"module3": {"calc_results": [calc]}, "answer": {"answer": answer, "tables": tables or []}}}


def test_year_in_text_does_not_register_a_hidden_value_with_the_same_number():
    """본문 `2024년 값은 7명` 의 연도 2024 가 내부 계산값 2024 를 표시된 값으로 만들던 결함"""
    facts, _ = refs.extract_facts(shown_out("2024년 값은 7명입니다."), 1)
    assert [f.value for f in facts] == []                        # 7 은 시점 2025 와 같은 문장에 없어 등록 안 됨


def test_value_registers_only_with_its_coordinate_in_the_same_sentence():
    facts, _ = refs.extract_facts(shown_out("2025년 혼인건수는 7건입니다. 2024년 혼인건수는 2,024건입니다."), 1)
    assert sorted(f.value for f in facts) == [7.0, 2024.0]
    other, _ = refs.extract_facts(shown_out("혼인건수는 7건입니다. 2024년은 별도로 집계했습니다."), 1)
    assert other == []                                           # 좌표가 값과 다른 문장


def test_table_value_needs_the_coordinate_in_the_same_row():
    same = [{"kind": "calc_list", "title": "혼인건수 근거", "columns": ["시점", "값"], "rows": [["2025", "7"], ["2024", "2,024"]]}]
    facts, _ = refs.extract_facts(shown_out("요약", same), 1)
    assert sorted(f.value for f in facts) == [7.0, 2024.0]
    swapped = [{"kind": "calc_list", "title": "혼인건수 근거", "columns": ["시점", "값"], "rows": [["2025", "2,024"], ["2024", "7"]]}]
    assert refs.extract_facts(shown_out("요약", swapped), 1)[0] == []     # 값은 보이지만 좌표가 다른 행


@pytest.mark.parametrize("digits", [7, 9, 10])
def test_unsupported_digits_ask_instead_of_raising(digits):
    plan, _ = rules.classify_reference(f"방금 두 값으로 증감률 소수점 {digits}자리", True)
    assert plan.refs.digits == digits                                   # 규칙 판별은 예외 없이 계획을 만든다
    assert validate(plan, [], {"x": 1}, "q", history=[digest([F23, F25])]) == ["UNSUPPORTED_DIGITS"]


def test_supported_digits_pass_and_model_value_is_checked_too():
    plan, _ = rules.classify_reference("방금 두 값으로 증감률 소수점 6자리", True)
    assert validate(plan, [], {"x": 1}, "q", history=[digest([F23, F25])]) == []
    assert validate(plan_of(ops=["diff"], digits=-1), [], {"x": 1}, "q", history=[digest([F23, F25])]) == ["UNSUPPORTED_DIGITS"]


# ── 2차 리뷰 (계획서 §10) ────────────────────────────────────────
def multi_out(answer, items=((ITEM, "2025", 7.0),), regions=None):
    calcs = [{"op": "diff", "value": 1.0, "unit": "명", "inputs": [
        {"record_id": "r1", "item": it, "key": {"시점": yr, **({"지역": rg} if rg else {})}, "value": v, "unit": "명"}
        for it, yr, v, rg in items]}]
    return {"result": {"answer": answer}, "records": [{"id": "r1", "source": {"tbl_id": "T1"}}],
            "modules": {"module3": {"calc_results": calcs}, "answer": {"answer": answer, "tables": []}}}


def test_value_of_another_region_in_the_same_sentence_is_not_registered():
    out = multi_out("2025년 출생아수는 서울 7명이고 부산 9명입니다.", items=[("출생아수(명)", "2025", 7.0, "서울"), ("출생아수(명)", "2025", 9.0, "부산"),
                                                                     ("출생아수(명)", "2025", 7.0, "부산")][:2])
    facts, _ = refs.extract_facts(out, 1)
    assert sorted((f.key["지역"], f.value) for f in facts) == [("부산", 9.0), ("서울", 7.0)]
    wrong = multi_out("2025년 출생아수는 서울 7명이고 부산 9명입니다.", items=[("출생아수(명)", "2025", 7.0, "부산"), ("출생아수(명)", "2025", 9.0, "서울")])
    assert refs.extract_facts(wrong, 1)[0] == []          # 부산 7 · 서울 9 는 본 적이 없다


def test_value_of_another_item_in_the_same_year_is_not_registered():
    out = multi_out("2025년 혼인 건수는 7건입니다.", items=[("출생아수(명)", "2025", 7.0, None), ("혼인건수(건)", "2025", 99.0, None)])
    assert refs.extract_facts(out, 1)[0] == []
    ok = multi_out("2025년 출생아 수는 7명입니다.", items=[("출생아수(명)", "2025", 7.0, None), ("혼인건수(건)", "2025", 99.0, None)])
    assert [f.value for f in refs.extract_facts(ok, 1)[0]] == [7.0]       # 공백 차이는 같은 항목


def test_table_row_must_carry_the_item():
    tables = [{"kind": "calc_list", "title": "혼인건수", "columns": ["시점", "값"], "rows": [["2025", "7"]]}]
    out = multi_out("요약", items=[("출생아수(명)", "2025", 7.0, None), ("혼인건수(건)", "2025", 99.0, None)])
    out["modules"]["answer"]["tables"] = tables
    assert refs.extract_facts(out, 1)[0] == []


def test_decimal_point_is_not_a_sentence_boundary():
    assert refs.SENTENCE_SPLIT.split("평균은 12.34명입니다. 다음") == ["평균은 12.34명입니다", " 다음"]
    out = multi_out("2025년 출생아수는 12.34명입니다.", items=[("출생아수(명)", "2025", 12.34, None)])
    assert [f.value for f in refs.extract_facts(out, 1)[0]] == [12.34]
    for stray in (12.0, 34.0):                                   # 잘린 토큰이 독립 후보로 통과하지 않는다
        o = multi_out("2025년 출생아수는 12.34명입니다.", items=[("출생아수(명)", "2025", stray, None)])
        assert refs.extract_facts(o, 1)[0] == []


# ── 3차 리뷰 (계획서 §11) ────────────────────────────────────────
def table_out(table, items=(("출생아수(명)", "2025", 7.0),)):
    out = multi_out("요약", items=[(i, y, v, None) for i, y, v in items])
    out["modules"]["answer"]["tables"] = [table]
    return out


def test_table_title_with_several_items_does_not_vouch_for_another_items_row():
    t = {"kind": "view", "title": "출생아 수 및 혼인 건수", "columns": ["시점", "항목", "값"], "rows": [["2025", "혼인 건수", "7"]]}
    out = table_out(t, items=[("출생아수(명)", "2025", 7.0), ("혼인건수(건)", "2025", 99.0)])
    assert refs.extract_facts(out, 1)[0] == []
    good = {**t, "rows": [["2025", "출생아수", "7"]]}
    assert [f.value for f in refs.extract_facts(table_out(good, items=[("출생아수(명)", "2025", 7.0), ("혼인건수(건)", "2025", 99.0)]), 1)[0]] == [7.0]


def test_table_rank_column_is_never_a_value():
    t = {"kind": "calc_list", "title": "출생아수 결과", "columns": ["순위", "시점", "값"], "rows": [["7", "2025", "9"]]}
    assert refs.extract_facts(table_out(t, items=[("출생아수(명)", "2025", 7.0)]), 1)[0] == []
    assert [f.value for f in refs.extract_facts(table_out(t, items=[("출생아수(명)", "2025", 9.0)]), 1)[0]] == [9.0]


def test_table_without_value_column_or_with_summary_kind_is_not_registered():
    no_value = {"kind": "calc_list", "title": "출생아수", "columns": ["시점", "수치"], "rows": [["2025", "7"]]}
    summary = {"kind": "calc_summary", "title": "출생아수", "columns": ["시점", "값"], "rows": [["2025", "7"]]}
    for t in (no_value, summary):
        assert refs.extract_facts(table_out(t), 1)[0] == []


def test_text_does_not_inherit_a_time_that_was_replaced_by_a_later_one():
    text = "2024년 출생아 수를 집계했습니다. 2025년 출생아 수는 9명이고 7명은 잠정치입니다."
    out = multi_out(text, items=[("출생아수(명)", "2024", 7.0, None), ("출생아수(명)", "2025", 9.0, None)])
    assert [(f.key["시점"], f.value) for f in refs.extract_facts(out, 1)[0]] == [("2025", 9.0)]


def test_text_time_inherited_from_the_latest_mention_only():
    out = multi_out("2025년 출생아수를 봤습니다. 서울은 7명입니다.", items=[("출생아수(명)", "2025", 7.0, "서울")])
    assert [f.value for f in refs.extract_facts(out, 1)[0]] == [7.0]
    none = multi_out("출생아수는 7명입니다.", items=[("출생아수(명)", "2025", 7.0, None)])
    assert refs.extract_facts(none, 1)[0] == []                             # 값 앞에 시점이 없다
