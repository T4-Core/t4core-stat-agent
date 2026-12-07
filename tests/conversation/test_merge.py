"""[NEW] R5 이력 병합 — merge_key · merge_chain · classify_merge · 확인 경로 · 대화 수준 (HCX 없이)"""
import itertools
import json

import pytest

from backend.agent.conversation import actions, agent, refs, rules
from backend.agent.conversation.plan_llm import COMPOSE_SYSTEM, SYSTEM, Budget
from backend.agent.conversation.refs import MERGE_MAX_COMBOS, OMITTED, merge_chain, merge_key_of
from backend.agent.conversation.state import refilter_state
from backend.schemas.conversation import ConversationChatRequest, SlotChange, TurnPlan
from tests.conversation.test_api_contract import dialog  # noqa: F401


# ── 픽스처 도우미 ─────────────────────────────────────────────────
def state(raw, intent="값 조회", sub_slots=None, sub_intents=None):
    return {"raw_slots": raw, "intents": [intent], "sub_slots": sub_slots or [], "sub_intents": sub_intents or [],
            "bundle": {"intent": intent}}


def lo(turn_no, raw, intent="값 조회", units=None, sub_slots=None):
    return {"turn_no": turn_no, "completed_question": "q", "analysis_state": state(raw, intent, sub_slots),
            "units": units if units is not None else [{"unit_id": "main", "filters": dict(raw)}],
            "selected": [{"record_id": "r", "tbl_ids": ["T"]}], "query_id": "q1"}


def digest(turn_no, raw, key="K", kind="data"):
    slots = {k: [str(x) for x in v] for k, v in raw.items() if v and k in refs.MERGE_SLOTS + ("조건", "지표", "대상")}
    return {"turn_no": turn_no, "kind": kind, "question": "", "completed_question": "", "action": "REFILTER",
            "slots": slots if kind == "data" else {}, "merge_key": key if kind == "data" else None}


def chain(*raws, key="K"):
    """연속 데이터 턴 → (history, last_ok)"""
    hist = [digest(i, r, key) for i, r in enumerate(raws, 1)]
    return hist, lo(len(raws), raws[-1])


POP = {"지표": ["인구"]}


def R(**slots):
    return {**POP, **{k: list(v) for k, v in slots.items()}}


# ── merge_key_of ─────────────────────────────────────────────────
def test_merge_key_lookup_intents_share_key_but_other_intents_differ():
    base = merge_key_of(lo(1, R(지역=["서울"])))
    assert merge_key_of(lo(1, R(지역=["서울", "부산"]), intent="비교")) == base
    assert merge_key_of(lo(1, R(지역=["서울"]), intent="추이")) == base
    assert merge_key_of(lo(1, R(지역=["서울"]), intent="구성비")) != base


def test_merge_key_units_roles_and_empty_measure():
    raw = R(지역=["서울"])
    one = merge_key_of(lo(1, raw))
    two = merge_key_of(lo(1, raw, units=[{"filters": raw}, {"filters": {**raw, "역할": "분모"}}]))
    assert one != two
    other_sub = merge_key_of(lo(1, raw, units=[{"filters": raw}, {"filters": {**raw, "역할": "분모", "지표": ["가구"]}}]))
    assert other_sub != two
    assert merge_key_of(lo(1, {"지역": ["서울"]})) is None
    assert merge_key_of(lo(1, raw, units=[{"filters": raw}, {"filters": {"역할": "분모"}}])) is None


def test_merge_key_keeps_every_axis_including_year():
    base = merge_key_of(lo(1, R(지역=["서울"])))
    for axis in ("성별", "연령", "시도"):
        assert merge_key_of(lo(1, R(지역=["서울"], 비교축=[axis]))) != base
    year_a = merge_key_of(lo(1, R(지역=["서울"], 비교축=["연도"]), intent="추이"))
    year_b = merge_key_of(lo(2, R(지역=["부산"], 비교축=["연도"]), intent="추이"))
    assert year_a == year_b != base


def test_merge_key_breaks_when_refilter_adds_year_axis():
    before = state(R(시점=["2023"], 지역=["서울"]))
    after, codes = refilter_state(before, {"시점": SlotChange(op="replace", values=["2023", "2024", "2025"])})
    assert not codes and "연도" in after["raw_slots"]["비교축"]
    lo_before = lo(1, before["raw_slots"])
    lo_after = {**lo(2, after["raw_slots"]), "analysis_state": after}
    lo_after["units"] = [{"filters": after["raw_slots"]}]
    assert merge_key_of(lo_before) != merge_key_of(lo_after)


def test_merge_key_includes_condition_words():
    a = merge_key_of(lo(1, R(지역=["서울"], 조건=["1인"])))
    b = merge_key_of(lo(1, R(지역=["서울"], 조건=["2인"])))
    assert a != b


# ── merge_chain ─────────────────────────────────────────────────
def test_chain_scenario_a_unions_regions_in_order():
    hist, last = chain(R(시점=["2025년"], 지역=["전국"]), R(시점=["2025년"], 지역=["서울특별시"]),
                       R(시점=["2025년"], 지역=["서울특별시", "부산광역시"]))
    res = merge_chain(hist, last)
    assert res.error is None and res.turns == [1, 2, 3]
    assert res.chain_varied == ["지역"] and res.fixed == []
    assert res.apply["지역"].op == "replace" and res.apply["지역"].values == ["전국", "서울특별시", "부산광역시"]
    assert merge_chain(hist, last, {"지역"}).fixed == []


def test_chain_two_slots_where_last_turn_differs_in_one():
    hist, last = chain(R(시점=["2020"], 지역=["서울"]), R(시점=["2025"], 지역=["서울", "부산"]))
    res = merge_chain(hist, last)
    assert set(res.apply) == {"시점"} and res.chain_varied == ["시점", "지역"]
    assert res.combos == 4 and res.unseen == [{"시점": "2020", "지역": "부산"}]


def test_chain_all_combinations_already_requested():
    hist, last = chain(R(시점=["2020"], 지역=["서울"]), R(시점=["2025"], 지역=["서울"]),
                       R(시점=["2020", "2025"], 지역=["부산"]))
    res = merge_chain(hist, last)
    assert res.error is None and res.unseen == [] and res.combos == 4


def test_chain_target_unchanged_does_not_merge_other_slot():
    hist, last = chain(R(시점=["2024"], 지역=["서울"]), R(시점=["2025"], 지역=["서울"]))
    res = merge_chain(hist, last, {"지역"})
    assert res.error == "TARGET_UNCHANGED" and not res.apply
    text = rules.merge_error_text(res)
    assert "지역은 바뀌지 않았어요" in text and "바뀐 조건은 시점이에요" in text


def test_chain_target_with_fixed_slot_compares_past_with_original_state():
    hist, last = chain(R(시점=["2024"], 지역=["서울"]), R(시점=["2025"], 지역=["부산"]))
    res = merge_chain(hist, last, {"지역"})
    assert res.error is None and res.apply["지역"].values == ["서울", "부산"] and res.fixed == ["시점"]
    assert res.combos == 2 and res.unseen == [{"시점": "2025", "지역": "서울"}]


def test_chain_empty_target_slot_is_dropped_from_merge():
    hist, last = chain(R(시점=["2025"], 지역=["서울"]), R(시점=["2025"], 지역=["부산"]))
    res = merge_chain(hist, last, {"지역", "성별"})
    assert res.empty == ["성별"] and res.merged == ["지역"] and res.combos == 2
    only = merge_chain(hist, last, {"성별"})
    assert only.error == "TARGET_UNCHANGED" and "성별을 지정하지 않았어요" in rules.merge_error_text(only)


def test_chain_omitted_and_explicit_are_mixed():
    hist, last = chain(R(지역=["서울"], 성별=["여자"]), R(지역=["서울"]))
    res = merge_chain(hist, last)
    assert res.mixed == ["성별"] and res.error == "MIXED_SLOT"
    assert "여자" in rules.merge_error_text(res)
    hist, last = chain(R(지역=["서울"], 성별=["여자"]), R(지역=["부산"]))
    res = merge_chain(hist, last, {"지역"})
    assert res.error is None and res.fixed == ["성별"] and set(res.apply) == {"지역"}
    assert res.result_axes["성별"] == [OMITTED]


def test_chain_omitted_everywhere_is_not_varied():
    hist, last = chain(R(지역=["서울"]), R(지역=["부산"]))
    assert "성별" not in merge_chain(hist, last).chain_varied


@pytest.mark.parametrize("explicit, omitted, slot", [
    (R(지역=["전국"]), R(), "지역"),                                   # 명시적 전체(전국) ≠ 지역 생략
    (R(지역=["서울"], 성별=["남자", "여자"]), R(지역=["서울"]), "성별"),   # 남녀(나눠 보기) ≠ 성별 생략(계)
])
def test_chain_explicit_total_differs_from_omitted(explicit, omitted, slot):
    hist, last = chain(explicit, omitted)
    assert slot in merge_chain(hist, last).mixed


def test_chain_all_nationwide_has_no_change():
    hist, last = chain(R(지역=["전국"], 시점=["2024"]), R(지역=["전국"], 시점=["2025"]))
    res = merge_chain(hist, last)
    assert res.chain_varied == ["시점"]


def test_chain_skips_derived_and_stops_at_other_key():
    hist = [digest(1, R(지역=["대구"]), key="OTHER"), digest(2, R(지역=["서울"])),
            digest(3, {}, kind="derived"), digest(4, R(지역=["부산"]))]
    res = merge_chain(hist, lo(4, R(지역=["부산"])))
    assert res.turns == [2, 4] and res.apply["지역"].values == ["서울", "부산"]
    hist[0]["merge_key"] = None
    assert merge_chain(hist, lo(4, R(지역=["부산"]))).turns == [2, 4]


def test_chain_errors():
    hist, last = chain(R(지역=["서울"]))
    assert merge_chain(hist, last).error == "NO_CHAIN"
    hist, last = chain(R(지역=["서울"]), R(지역=["부산"]))
    hist[-1]["merge_key"] = None
    assert merge_chain(hist, last).error == "NO_CHAIN"
    hist, last = chain(R(지역=["서울"]), R(지역=["서울", "부산"]))
    assert merge_chain(hist, last).error == "NOTHING_TO_MERGE"
    hist, last = chain(R(지역=["서울"]), R(지역=["부산"]))
    assert merge_chain(hist, lo(5, R(지역=["부산"]))).error == "STALE_HISTORY"


REGIONS = ["서울", "부산", "대구", "인천", "광주", "대전", "울산", "세종"]


def test_chain_too_wide_is_rejected_before_expanding():
    raws = [R(시점=[str(2010 + i)], 지역=[REGIONS[i]], 성별=[["남자", "여자"][i % 2]], 연령=[f"{20 + i}세"],
              국적=[f"N{i}"]) for i in range(8)]
    hist, last = chain(*raws)
    calls = []
    res = merge_chain(hist, last, _expand=lambda *a: calls.append(a) or itertools.product(*a))
    assert res.error == "MERGE_TOO_WIDE" and calls == []
    assert "최대 40개" in rules.merge_error_text(res)


@pytest.mark.parametrize("years, ok", [(5, True), (6, False)])
def test_chain_counts_common_multi_value_slots(years, ok):
    period = [str(2015 + i) for i in range(years)]
    hist, last = chain(*[R(시점=period, 지역=[r]) for r in REGIONS])
    res = merge_chain(hist, last, {"지역"})
    assert res.chain_varied == ["지역"] and res.combos == years * 8
    assert (res.error is None) is ok
    if ok:
        assert res.result_axes["시점"] == period and res.combos == MERGE_MAX_COMBOS


def test_chain_does_not_count_condition_words():
    period = [str(2015 + i) for i in range(5)]
    raws = [R(시점=period, 지역=[r], 조건=["1인", "가구"]) for r in REGIONS]
    hist, last = chain(*raws)
    res = merge_chain(hist, last, {"지역"})
    assert res.error is None and res.combos == 40 and "조건" not in res.result_axes
    new, codes = refilter_state(last["analysis_state"], res.apply)
    assert not codes and new["raw_slots"]["조건"] == ["1인", "가구"]


# ── 파서 경계 · classify_merge ──────────────────────────────────
@pytest.mark.parametrize("q, target", [
    ("해를 같이 비교해줘", {"시점"}), ("연도를 같이 비교해줘", {"시점"}), ("해마다 같이 비교", {"시점"}),
    ("나이대 같이 비교해줘", {"연령"}), ("지역과 성별을 같이 비교해줘", {"지역", "성별"}),
    ("지금까지 본 지역 같이 비교해줘", {"지역"}), ("연령대 다 같이 비교", {"연령"}),
    ("비교해줘", None), ("같이 해줘", None), ("다 같이 비교해줘", None),
])
def test_merge_targets(q, target):
    assert rules.merge_targets(q) == target


@pytest.mark.parametrize("q", ["해를 같이 비교해줘", "연도를 같이 비교해줘", "해마다 같이 비교", "나이대 같이 비교해줘",
                               "다 합쳐서 정리해줘", "지금까지 나온 지역 한꺼번에 보여줘", "다 모아서 보여줘"])
def test_merge_applicable(q):
    assert rules.merge_applicable(q, True)[0]


@pytest.mark.parametrize("q", ["서울 부산 다 합쳐서 합계", "다 더해줘", "서울이랑 같이 비교", "남녀 같이 비교", "남/여 같이 비교",
                               "고용률이랑 같이 비교해줘", "막대그래프로 같이 보여줘"])
def test_merge_not_applicable(q):
    assert not rules.merge_applicable(q, True)[0]


def test_merge_needs_history():
    hist, last = chain(R(지역=["서울"]), R(지역=["부산"]))
    assert rules.classify_merge("다 합쳐줘", last, [])[0] is None


SCEN_A = (R(시점=["2025년"], 지역=["전국"]), R(시점=["2025년"], 지역=["서울특별시"]),
          R(시점=["2025년"], 지역=["서울특별시", "부산광역시"]))


def test_classify_single_slot_clear_runs_directly():
    hist, last = chain(*SCEN_A)
    plan, _, res = rules.classify_merge("다 같이 비교해줘", last, hist)
    assert plan.action == "REFILTER" and plan.rule == "R5" and res.turns == [1, 2, 3]


def test_classify_single_slot_ambiguous_confirms():
    hist, last = chain(*SCEN_A)
    plan, _, _ = rules.classify_merge("다 합쳐줘", last, hist)
    assert plan.action == "CLARIFY" and plan.clarify.options[0]["id"] == "merge"
    assert plan.clarify.question == "전국·서울·부산 인구를 각각 나란히 비교해서 보여드릴까요? 합계 계산은 아직 지원하지 않아요."


def test_classify_rephrase_word_still_merges():
    hist, last = chain(*SCEN_A)
    assert rules.classify_merge("다 합쳐서 정리해줘", last, hist)[0].rule == "R5"


def test_classify_two_slots_with_unseen():
    hist, last = chain(R(시점=["2020"], 지역=["서울"]), R(시점=["2025"], 지역=["부산"]))
    plan, _, _ = rules.classify_merge("같이 비교해줘", last, hist)
    q = plan.clarify.question
    assert plan.action == "CLARIFY" and "2020년 부산" in q and "이전 요청에 없던 조합" in q and "4개 조합" in q


def test_classify_two_slots_without_unseen():
    hist, last = chain(R(시점=["2020"], 지역=["서울"]), R(시점=["2025"], 지역=["서울"]),
                       R(시점=["2020", "2025"], 지역=["부산"]))
    q = rules.classify_merge("같이 비교해줘", last, hist)[0].clarify.question
    assert q == "지금까지 요청한 4개 조합을 한 번에 보여드릴까요?"


def test_classify_one_applied_slot_but_two_varied_confirms():
    hist, last = chain(R(시점=["2020"], 지역=["서울"]), R(시점=["2025"], 지역=["서울", "부산"]))
    plan, _, res = rules.classify_merge("같이 비교해줘", last, hist)
    assert list(res.apply) == ["시점"] and plan.action == "CLARIFY"


def test_classify_target_with_fixed_slot():
    hist, last = chain(R(시점=["2024"], 지역=["서울"]), R(시점=["2025"], 지역=["부산"]))
    plan, _, _ = rules.classify_merge("지역 같이 비교해줘", last, hist)
    q = plan.clarify.question
    assert "직전 질문의 2025년으로 맞춰요" in q and "2025년 서울은 이전 요청에 없던 조합" in q


def test_classify_empty_target_slot():
    hist, last = chain(R(시점=["2025"], 지역=["서울"]), R(시점=["2025"], 지역=["부산"]))
    plan, _, _ = rules.classify_merge("지역과 성별을 같이 비교해줘", last, hist)
    assert plan.clarify.question.startswith("앞선 질문에서 성별을 지정하지 않았어요. 지역만 비교할까요?")
    assert set(plan.changed_slots) == {"지역"}


def test_classify_target_unchanged_is_notice_without_button():
    hist, last = chain(R(시점=["2024"], 지역=["서울"]), R(시점=["2025"], 지역=["서울"]))
    plan, _, _ = rules.classify_merge("지금까지 본 지역 같이 비교해줘", last, hist)
    assert plan.action == "CLARIFY" and plan.clarify.options == [] and plan.clarify.reason == "TARGET_UNCHANGED"


# ── 확인 경로 (agent) ───────────────────────────────────────────
def ctx_of(last, hist, question="다 합쳐줘", pending=None, chat_fn=None):
    body = ConversationChatRequest(question=question, conversation_id="conv-merge-0001", chat_id="chat-merge-0001")
    return actions.Ctx(body, last, pending, Budget(), chat_fn, history=hist)


def test_button_not_created_when_plan_cannot_run():
    hist, last = chain(*SCEN_A)
    last["analysis_state"]["sub_slots"] = [{"지역": ["서울특별시"]}, {"지역": ["부산광역시"]}]
    ctx = ctx_of(last, hist)
    plan, _, mres = rules.classify_merge("다 합쳐줘", last, hist)
    res = agent._run_merge(ctx, plan, mres, "다 합쳐줘")
    assert res.pending["resume"]["choices"] == {} and res.plan.clarify.reason == "AMBIGUOUS_UNIT"


def _merge_pending(last, hist):
    ctx = ctx_of(last, hist)
    plan, _, mres = rules.classify_merge("다 합쳐줘", last, hist)
    return agent._run_merge(ctx, plan, mres, "다 합쳐줘").pending


@pytest.mark.parametrize("tamper, code", [("base", "STALE_CONFIRM"), ("history", "STALE_HISTORY")])
def test_confirm_rechecks_before_running(monkeypatch, tamper, code):
    hist, last = chain(*SCEN_A)
    p = _merge_pending(last, hist)
    spec = p["resume"]["choices"]["merge"]
    assert spec["rule"] == "R5" and spec["turns"] == [1, 2, 3] and spec["combos"] == 3
    if tamper == "base":
        p["base_turn_no"] = 1
    else:
        hist = hist[1:]
    monkeypatch.setattr(actions, "refilter", lambda *a, **k: pytest.fail("stale R5 plan must not run"))
    ctx = ctx_of(last, hist, question="", pending=p)
    res = agent._confirm_merge(ctx, p, spec, TurnPlan.model_validate(spec["plan"]))
    assert res.plan.action == "CLARIFY" and res.plan.clarify.reason == code


def test_pending_size_is_bounded():
    period = [str(2015 + i) for i in range(5)]
    hist, last = chain(*[R(시점=period, 지역=[r], 조건=["1인", "가구"]) for r in REGIONS])
    p = _merge_pending(last, hist)
    spec = p["resume"]["choices"]["merge"]
    assert spec["combos"] == 40 and len(list(itertools.product(*spec["result_axes"].values()))) == 40
    assert len(json.dumps(p, ensure_ascii=False).encode()) < 4096


# ── 대화 수준 (dialog fixture: 외부 LLM 호출 시 실패) ─────────────
def cells(dialog):
    rows = dialog.data.qa_calls[-1][0]["records"][0]["table"]["rows"]
    return {(str(r[0])[:4], refs.short_name(r[1])) for r in rows}


def classify_summary(body):
    return next(s["summary"] for s in body["conversation"]["progress"] if s["key"] == "classify")


def confirm(dialog, choice="merge"):
    pid = dialog.saved("pending")["pending_id"]
    return dialog.send("", confirm={"pending_id": pid, "choice": choice}, pending_id=pid)


def test_scenario_a_confirm_then_refilter(dialog):
    for q in ("작년 전국 인구수", "전국 말고 서울", "부산도"):
        dialog.send(q)
    asked = dialog.send("다 합쳐줘")
    info = asked["conversation"]
    assert info["action"] == "CLARIFY" and dialog.saved("pending")["kind"] == "choice"
    assert classify_summary(asked)["규칙"] == "R5" and classify_summary(asked)["판별 HCX 호출"] == 0
    done = confirm(dialog)
    assert done["conversation"]["action"] == "REFILTER" and done["conversation"]["last_ok_advanced"]
    assert dialog.saved("last_ok")["analysis_state"]["raw_slots"]["지역"] == ["전국", "서울특별시", "부산광역시"]
    assert dialog.saved_view_regions() == {"전국", "서울", "부산"}
    summary = classify_summary(done)
    assert summary["판별"] == "같은 턴 이어가기 (확인 응답)" and summary["규칙"] == "R5"
    assert summary["합친 턴"] == [1, 2, 3] and summary["판별 HCX 호출"] == 0


def test_scenario_a_cancel_keeps_last_ok(dialog):
    for q in ("작년 전국 인구수", "전국 말고 서울", "부산도"):
        dialog.send(q)
    before = dialog.saved("last_ok")
    dialog.send("다 합쳐줘")
    confirm(dialog, "cancel")
    assert dialog.saved("last_ok") == before


def test_scenario_b_runs_directly(dialog):
    for q in ("작년 전국 인구수", "전국 말고 서울", "부산도"):
        dialog.send(q)
    body = dialog.send("지금까지 본 지역 같이 비교해줘")
    assert body["conversation"]["action"] == "REFILTER" and body["conversation"]["by"] == "rule"
    assert classify_summary(body)["규칙"] == "R5" and "search" in body["conversation"]["skipped"]
    assert dialog.saved_view_regions() == {"전국", "서울", "부산"}


def test_scenario_c_cross_combinations(dialog):
    dialog.send("2020년 서울 인구")
    dialog.send("2025년 부산은?")
    asked = dialog.send("같이 비교해줘")
    assert asked["conversation"]["action"] == "CLARIFY"
    axes = dialog.saved("pending")["resume"]["choices"]["merge"]["result_axes"]
    expect = {(t[:4], refs.short_name(r)) for t, r in itertools.product(axes["시점"], axes["지역"])}
    confirm(dialog)
    assert cells(dialog) == expect == {("2020", "서울"), ("2020", "부산"), ("2025", "서울"), ("2025", "부산")}


def test_scenario_d_fixed_slot(dialog):
    dialog.send("2024년 서울 인구")
    dialog.send("2025년 부산은?")
    asked = dialog.send("지역 같이 비교해줘")
    assert "2025년 서울은 이전 요청에 없던 조합" in asked["conversation"]["confirm"]["question"]
    confirm(dialog)
    assert cells(dialog) == {("2025", "서울"), ("2025", "부산")}


def test_scenario_e_mixed_slot_is_notice(dialog, monkeypatch):
    from backend.agent.conversation import plan_llm
    # '2025년 부산 인구' 는 잔여 토큰(인구)이 있어 규칙으로 정하지 않는다 → 판별기가 새 완성 질문(NEW)으로 판단한 경우
    monkeypatch.setattr(plan_llm, "_default_chat", lambda *a, **k: {
        "action": "NEW", "completed_question": "2025년 부산 인구", "reason": "새 질문"})
    dialog.send("2025년 서울 여자 인구")
    dialog.send("2025년 부산 인구")
    body = dialog.send("다 같이 비교해줘")
    info = body["conversation"]
    assert info["action"] == "CLARIFY" and info["confirm"]["reason"] == "MIXED_SLOT" and not info["confirm"]["options"]


def test_compose_fallback_is_counted_separately(dialog, monkeypatch):
    from backend.agent.conversation import plan_llm
    seen = []

    def fake_chat(messages, schema=None, max_tokens=800):
        seen.append(messages[0]["content"])
        return {"question": "작년 전국, 서울, 부산 인구수"}

    monkeypatch.setattr(plan_llm, "_default_chat", fake_chat)
    for q in ("작년 전국 인구수", "전국 말고 서울", "부산도"):
        dialog.send(q)
    monkeypatch.setattr(actions, "compose_question", lambda *a, **k: None)
    body = dialog.send("지금까지 본 지역 같이 비교해줘")
    assert seen == [COMPOSE_SYSTEM] and SYSTEM not in seen
    assert classify_summary(body)["판별 HCX 호출"] == 0 and body["conversation"]["llm_calls"] == 1


def test_refilter_miss_falls_back_to_new(dialog):
    dialog.send("2023년 서울 인구")
    dialog.send("2024년은?")
    dialog.data.missing_period = True
    body = dialog.send("지금까지 본 시점 같이 비교해줘")
    info = body["conversation"]
    assert classify_summary(body)["규칙"] == "R5" and "search" in info["rerun"]
    assert any("NEW 전환" in n for n in info["notes"])


def test_widest_allowed_pending_commits(dialog):
    dialog.send("2021년 2022년 2023년 2024년 2025년 서울 인구")
    prev = "서울"
    for region in REGIONS[1:]:
        dialog.send(f"{prev} 말고 {region}")
        prev = region
    body = dialog.send("다 합쳐줘")
    p = dialog.saved("pending")
    assert p["resume"]["choices"]["merge"]["combos"] == 40, body["conversation"]
    assert len(json.dumps(p, ensure_ascii=False).encode()) < 4096
    assert body["conversation"]["commit_status"] == "committed"


@pytest.mark.parametrize("env", [("CONVERSATION_HISTORY_TURNS", "0"), ("CONVERSATION_REFERENCE", "off")])
def test_disabled_settings_skip_r5(dialog, monkeypatch, env):
    monkeypatch.setenv(*env)
    from backend.agent.conversation import plan_llm
    monkeypatch.setattr(plan_llm, "_default_chat", lambda *a, **k: {
        "action": "CLARIFY", "clarify": {"kind": "choice", "question": "무엇을 볼까요?", "options": []}})
    for q in ("작년 전국 인구수", "전국 말고 서울", "부산도"):
        dialog.send(q)
    monkeypatch.setattr(rules, "classify_merge", lambda *a, **k: pytest.fail("R5 must be off"))
    body = dialog.send("다 합쳐줘")
    assert classify_summary(body).get("규칙") != "R5"


# ── [12차] 국적 행 확인 · 월 표시 ────────────────────────────────
def nat_out(names, columns=("시점", "국적", "항목", "값"), nat_filter=("중국", "베트남"), support=False):
    rows = [["2025", n, "인구", 1] for n in names] if "국적" in columns else [["2025", "인구", 1]]
    rec = {"id": "view::T::A::q-1::value", "table": {"columns": list(columns), "rows": rows}, "notes": [],
           "match": {"rank": 1}}
    units = [{"unit_id": "main", "filters": {"지표": ["인구"], "국적": list(nat_filter)}, "views": [{"record": rec}]}]
    records = [rec]
    if support:                                        # 국적 필터가 없는 분모 단위 — 검사 제외
        sup = {**rec, "id": "view::T::A::q-2::value", "table": {"columns": ["시점", "항목", "값"], "rows": [["2025", "인구", 9]]}}
        units.append({"unit_id": "q-2", "filters": {"지표": ["인구"], "역할": "분모"}, "views": [{"record": sup}]})
        records.append(sup)
    return {"status": "ok", "views": {"units": units, "records": records}, "records": records,
            "result": {"answer": "fixture"}}


NAT = {"국적": SlotChange(op="replace", values=["중국", "베트남"])}


@pytest.mark.parametrize("names, columns, verdict", [
    (["중국"], ("시점", "국적", "항목", "값"), "fallback"),
    (["중국", "베트남"], ("시점", "국적", "항목", "값"), "ok"),
    ([], ("시점", "항목", "값"), "fallback"),                   # 국적 분류가 없는 표
])
def test_check_refilter_reads_nationality_rows(names, columns, verdict):
    assert actions.check_refilter(nat_out(names, columns), NAT)[0] == verdict


def test_check_refilter_nationality_only_when_changed_and_filtered():
    out = nat_out(["중국"])
    assert actions.check_refilter(out, {"지역": SlotChange(op="replace", values=["서울"])})[0] == "ok"
    assert actions.check_refilter(nat_out(["중국", "베트남"], support=True), NAT)[0] == "ok"


def _nat_chain():
    return chain(R(시점=["2025"], 국적=["중국"]), R(시점=["2025"], 국적=["베트남"]))


@pytest.mark.parametrize("names, merged", [(["중국"], False), (["중국", "베트남"], True)])
def test_r5_nationality_result_is_checked_by_rows(monkeypatch, names, merged):
    from backend.agent.conversation.state import promotable
    hist, last = _nat_chain()
    plan, _, mres = rules.classify_merge("다 같이 비교해줘", last, hist)
    assert plan.action == "REFILTER" and plan.changed_slots["국적"].values == ["중국", "베트남"]
    # REFILTER 의 NEW 전환까지 거친 최종 결과를 흉내 낸다
    monkeypatch.setattr(actions, "refilter", lambda c, p, q: actions.TurnResult(nat_out(names), p, "2025년 중국 베트남 인구"))
    res = agent._run_merge(ctx_of(last, hist, "다 같이 비교해줘"), plan, mres, "다 같이 비교해줘")
    assert promotable(res.out)[0] is merged
    if not merged:
        assert res.plan.clarify.reason == "MERGE_MISSING_VALUE" and "2025년 베트남 값을 찾을 수 있는 표가 없어" in res.plan.clarify.question
        assert res.pending is None and res.merge["turns"] == [1, 2]


def test_month_values_keep_period_text():
    hist, last = chain(R(시점=["2025년 1월"], 지역=["서울"]), R(시점=["2025년 2월"], 지역=["서울"]))
    q = rules.classify_merge("다 합쳐줘", last, hist)[0].clarify.question
    assert q.startswith("2025년 1월·2025년 2월 인구를 각각") and "월년" not in q
    hist, last = chain(R(시점=["2025년 1월"], 지역=["서울"]), R(시점=["2025년 2월"], 지역=["부산"]))
    q = rules.classify_merge("같이 비교해줘", last, hist)[0].clarify.question
    assert "시점(2025년 1월·2025년 2월)" in q and "2025년 1월 부산" in q


# ── [13차] 국적 분류 열 특정 · 개별 행 · 기준 단위 ─────────────────
def nat_view(columns, rows, unit_filters=None):
    rec = {"id": "view::T::A::q-1::value", "table": {"columns": columns, "rows": rows}, "notes": [], "match": {"rank": 1}}
    f = {"지표": ["인구"], "국적": ["중국", "베트남"]} if unit_filters is None else unit_filters
    return {"status": "ok", "views": {"units": [{"unit_id": "main", "filters": f, "views": [{"record": rec}]}],
                                      "records": [rec]}, "records": [rec], "result": {"answer": "fixture"}}


BASE = {"units": [{"unit_id": "main", "filters": {"지표": ["인구"], "국적": ["중국"]}}]}


@pytest.mark.parametrize("columns, rows, unit_filters, verdict", [
    (["시점", "출생국", "항목", "값"], [["2025", "중국", "인구", 1], ["2025", "베트남", "인구", 2]], None, "fallback"),
    (["시점", "국적", "항목", "값"], [["2025", "중국 및 베트남", "인구", 1]], None, "fallback"),
    (["시점", "항목", "값"], [["2025", "인구", 1]], {"지표": ["인구"]}, "fallback"),       # 재검색이 국적 필터를 잃음
    (["시점", "국적별", "항목", "값"], [["2025", "중국", "인구", 1], ["2025", "베트남", "인구", 2]], None, "ok"),
    (["시점", "국적", "항목", "값"], [["2025", "중국(Chinese)", "인구", 1], ["2025", "베트남", "인구", 2]], None, "ok"),
    (["시점", "국적", "항목", "값"], [["2025", "중국인", "인구", 1], ["2025", "베트남", "인구", 2]], None, "ok"),
    (["시점", "국적", "항목", "값"], [["2025", "한국계 중국인", "인구", 1], ["2025", "베트남", "인구", 2]], None, "fallback"),
    (["시점", "국적", "항목", "값"], [["2025", "인구", "중국", 1], ["2025", "인구", "베트남", 2]], None, "fallback"),
])
def test_nationality_needs_nationality_column_and_individual_rows(columns, rows, unit_filters, verdict):
    assert actions.check_refilter(nat_view(columns, rows, unit_filters), NAT, BASE)[0] == verdict


def test_nationality_missing_lists_values_and_lost_unit():
    out = nat_view(["시점", "국적", "항목", "값"], [["2025", "한국계 중국인", "인구", 1], ["2025", "베트남", "인구", 2]])
    assert actions.nationality_missing(out, NAT, BASE) == ["중국"]
    support_base = {"units": [*BASE["units"], {"unit_id": "s", "filters": {"역할": "분모", "국적": ["중국"]}}]}
    ok_rows = [["2025", "중국", "인구", 1], ["2025", "베트남", "인구", 2]]
    assert actions.nationality_missing(nat_view(["시점", "국적", "항목", "값"], ok_rows), NAT,
                                       support_base) == ["분모 중국", "분모 베트남"]      # 분모 역할 단위가 결과에 없음 (17차: 요청 단위 2개 → 측정 이름 접두)


def test_r5_post_check_catches_lost_filter(monkeypatch):
    hist, last = _nat_chain()
    # 18차: 기대 셀은 단위가 실행한 filters 기준 — 실제 단위 filters 처럼 시점 포함
    last["units"] = [{"unit_id": "main", "filters": {"시점": ["2025"], "지표": ["인구"], "국적": ["베트남"]}}]
    plan, _, mres = rules.classify_merge("다 같이 비교해줘", last, hist)
    lost = nat_view(["시점", "항목", "값"], [["2025", "인구", 1]], {"지표": ["인구"]})
    monkeypatch.setattr(actions, "refilter", lambda c, p, q: actions.TurnResult(lost, p, "q"))
    res = agent._run_merge(ctx_of(last, hist, "다 같이 비교해줘"), plan, mres, "다 같이 비교해줘")
    assert res.plan.clarify.reason == "MERGE_MISSING_VALUE" and "2025년 중국, 2025년 베트남" in res.plan.clarify.question


# ── [14차] 셀 단위 확인 · 한글 괄호 보존 · 표 선택 재개 ───────────────
def base_with(raw):
    return {"units": [{"unit_id": "main", "filters": {**raw}}], "analysis_state": state(raw)}


SB = base_with(R(시점=["2025"], 지역=["서울특별시", "부산광역시"], 국적=["중국"]))
CR = ["시점", "행정구역별", "국적별", "항목", "값"]
FULL = [["2025", r, n, "인구", 1] for r in ("서울특별시", "부산광역시") for n in ("중국", "베트남")]


@pytest.mark.parametrize("columns, rows, base, missing", [
    (CR, [["2025", "서울특별시", "중국", "인구", 1], ["2025", "부산광역시", "베트남", "인구", 2]], SB,
     ["2025년 서울 베트남", "2025년 부산 중국"]),
    (CR, [*FULL[:1], ["2025", "서울특별시", "베트남", "인구", None], *FULL[2:]], SB, ["2025년 서울 베트남"]),
    (CR, [*FULL[:1], ["2025", "서울특별시", "베트남", "인구", float("nan")], *FULL[2:]], SB, ["2025년 서울 베트남"]),
    (CR, FULL, SB, []),
    (["시점", "국적", "항목", "값"], [["2025", "중국", "인구", 1], ["2025", "베트남", "인구", 2]],
     base_with(R(시점=["2025"], 지역=["서울특별시"], 국적=["중국"])),
     ["2025년 서울 중국", "2025년 서울 베트남"]),                                        # [15차] 지역 1개 + 지역 열 없음 → 확인 불가
    (["시점", "국적", "항목", "값"], [["2025", "중국", "인구", 1], ["2025", "베트남", "인구", 2]], SB,
     ["2025년 서울 중국", "2025년 서울 베트남", "2025년 부산 중국", "2025년 부산 베트남"]),   # 지역 2개 + 지역 열 없음
    (["시점", "국적", "항목", "값"], [["2025", "중국(한국계)", "인구", 1], ["2025", "베트남", "인구", 2]],
     base_with(R(시점=["2025"], 국적=["중국"])), ["2025년 중국"]),
    (["시점", "국적", "항목", "값"], [["2025", "중국(Chinese)", "인구", 1], ["2025", "베트남", "인구", 2]],
     base_with(R(시점=["2025"], 국적=["중국"])), []),
    (["시점", "국적", "항목", "값"], [["2025.01", "중국", "인구", 1], ["2025.02", "베트남", "인구", 2]],
     base_with(R(시점=["2025년 1월"], 국적=["중국"])), ["2025년 1월 베트남"]),
])
def test_nationality_cells(columns, rows, base, missing):
    out = nat_view(columns, rows, base["units"][0]["filters"] | {"국적": ["중국", "베트남"]})
    assert actions.nationality_missing(out, NAT, base) == missing
    assert actions.check_refilter(out, NAT, base)[0] == ("ok" if not missing else "fallback")


@pytest.mark.parametrize("rule, blocked", [("R5", True), ("R2", False)])
def test_selection_resume_applies_merge_check(monkeypatch, rule, blocked):
    hist, last = _nat_chain()
    plan = TurnPlan(action="REFILTER", by="rule", rule=rule, changed_slots=NAT)
    pending = {"pending_id": "p1", "kind": "selection", "question": "다 같이 비교해줘", "completed_question": "q",
               "plan": plan.model_dump(mode="json"), "base_turn_no": 2, "resume": {}}
    lost = nat_view(["시점", "국적", "항목", "값"], [["2025", "중국", "인구", 1]])
    monkeypatch.setattr(actions, "continue_selection", lambda c, s, prev: actions.TurnResult(lost, plan, "q"))
    sel = {"selection_token": "t", "option_id": "o"}
    body = ConversationChatRequest(question="", conversation_id="conv-merge-0001", chat_id="chat-merge-0002",
                                   pending_id="p1", view_selections=[sel], previous={"views": {"units": []}})
    ctx = actions.Ctx(body, last, pending, Budget(), history=hist)
    res, _ = agent._route(ctx)
    assert (res.plan.clarify is not None and res.plan.clarify.reason == "MERGE_MISSING_VALUE") is blocked
    body = body.model_copy(update={"view_selections": None, "compare": [body.view_selections[0]] * 2})
    res, summary = agent._route(actions.Ctx(body, last, pending, Budget(), history=hist))
    assert (res.plan.action == "CLARIFY") is blocked and len(summary) == 2


# ── [15차] 지역 열 없는 표 · 성별·연령 축 ───────────────────────────
def cells_missing(columns, rows, raw):
    b = base_with(raw)
    out = nat_view(columns, rows, {**raw, "국적": ["중국", "베트남"]})
    return actions.nationality_missing(out, NAT, b)


NC = ["시점", "국적", "항목", "값"]
BOTH = [["2025", "중국", "인구", 1], ["2025", "베트남", "인구", 2]]


def test_region_without_column_only_for_nationwide():
    assert cells_missing(NC, BOTH, R(시점=["2025"], 지역=["전국"], 국적=["중국"])) == []
    assert cells_missing(NC, BOTH, R(시점=["2025"], 지역=["서울특별시"], 국적=["중국"])) == [
        "2025년 서울 중국", "2025년 서울 베트남"]
    out = nat_view(NC, BOTH, {"지역": ["전국"], "국적": ["중국", "베트남"]})      # 재검색이 지역=전국 으로 바뀐 결과
    assert actions.nationality_missing(out, NAT, base_with(R(시점=["2025"], 지역=["서울특별시"], 국적=["중국"])))


SEXR = R(시점=["2025"], 성별=["남자", "여자"], 국적=["중국"])
SC = ["시점", "성별", "국적", "항목", "값"]


def test_sex_axis():
    partial = [["2025", "남자", "중국", "인구", 1], ["2025", "여자", "베트남", "인구", 2]]
    assert cells_missing(SC, partial, SEXR) == ["2025년 남자 베트남", "2025년 여자 중국"]
    full = [["2025", s, n, "인구", 1] for s in ("남자", "여자") for n in ("중국", "베트남")]
    assert cells_missing(SC, full, SEXR) == []
    by_item = [["2025", n, f"{s}인구", 1] for s in ("남자", "여자") for n in ("중국", "베트남")]
    assert cells_missing(NC, by_item, SEXR) == []                                     # 성별이 항목 이름에만
    assert len(cells_missing(NC, BOTH, SEXR)) == 4                                    # 성별 표시 없음


AC = ["시점", "연령별", "국적", "항목", "값"]


@pytest.mark.parametrize("age, bands, missing", [
    ("20~29세", ["20~24세", "25~29세"], []),
    ("20~29세", ["20~24세"], ["2025년 20~29세 중국", "2025년 20~29세 베트남"]),
    ("20대", ["20~24세", "25~29세"], []),
    ("65세 이상", ["65~69세", "70세 이상"], []),
    ("65세 이상", ["65~69세", "65세 이상"], []),                                   # 상한 없는 구간과 겹침 (정렬 예외 회귀)
    ("60세 이상", ["65~69세", "65세 이상"], ["2025년 60세 이상 중국", "2025년 60세 이상 베트남"]),
    ("20~29세", [], ["2025년 20~29세 중국", "2025년 20~29세 베트남"]),             # 연령 열 없음 (아래에서 NC 사용)
])
def test_age_axis(age, bands, missing):
    raw = R(시점=["2025"], 연령=[age], 국적=["중국"])
    if not bands:
        assert cells_missing(NC, BOTH, raw) == missing
        return
    rows = [["2025", b, n, "인구", 1] for b in bands for n in ("중국", "베트남")]
    assert cells_missing(AC, rows, raw) == missing


def test_omitted_sex_and_age_keep_previous_result():
    assert cells_missing(NC, BOTH, R(시점=["2025"], 국적=["중국"])) == []


def test_covers_sorts_open_ended_ranges():
    assert actions._covers([(65, 69), (65, None)], 65, None)
    assert actions._covers([(65, None), (20, 24), (25, 29)], 20, 29)
    assert not actions._covers([(70, None), (65, 69)], 60, None)


# ── [16차] 선택지 없는 안내도 응답 confirm 으로 ─────────────────────
def test_missing_nationality_notice_reaches_response(dialog, monkeypatch):
    from backend.agent.conversation import plan_llm
    monkeypatch.setattr(plan_llm, "_default_chat", lambda *a, **k: {
        "action": "NEW", "completed_question": "2025년 서울 베트남 국적 인구", "reason": "새 질문"})
    first = dialog.send("2025년 서울 중국 국적 인구")
    assert dialog.saved("last_ok")["analysis_state"]["raw_slots"].get("국적") == ["중국"], first["conversation"]
    dialog.send("2025년 서울 베트남 국적 인구는?")
    before = dialog.saved("last_ok")
    # 완성 질문은 규칙 생성이 국적 표면을 바꾸지 못해 확인 질문으로 빠지므로 고정한다 (이 테스트는 결과 검사·응답 조립만 본다)
    monkeypatch.setattr(actions, "compose_question", lambda *a, **k: "2025년 서울 중국, 베트남 국적 인구")
    monkeypatch.setattr(actions, "verify", lambda *a, **k: [])
    body = dialog.send("다 같이 비교해줘")              # fixture View 에는 국적 열이 없다 → REFILTER·NEW 모두 확인 불가
    info = body["conversation"]
    assert body["status"] == "needs_clarification" and info["action"] == "CLARIFY"
    assert info["confirm"]["reason"] == "MERGE_MISSING_VALUE" and info["confirm"]["options"] == []
    assert "2025년 서울 중국" in info["confirm"]["question"] and info["pending_id"] is None
    assert dialog.saved("pending") is None and dialog.saved("last_ok") == before


def test_confirm_with_buttons_is_unchanged(dialog):
    for q in ("작년 전국 인구수", "전국 말고 서울", "부산도"):
        dialog.send(q)
    info = dialog.send("다 합쳐줘")["conversation"]
    assert info["pending_id"] and info["confirm"]["options"][0]["id"] == "merge"
    assert info["confirm"] == dialog.saved("pending")["confirm"]


# ── [17차] 요청 단위(역할 + 측정)별 국적 셀 검사 ─────────────────────
def two_measure_out(units):
    """units: [(unit_id, filters, rows)] — 단위마다 채택 Record 하나"""
    us, recs = [], []
    for i, (uid, f, rows) in enumerate(units):
        rec = {"id": f"view::T{i}::A::q-1::value", "table": {"columns": NC, "rows": rows}, "notes": [], "match": {"rank": 1}}
        us.append({"unit_id": uid, "filters": f, "views": [{"record": rec}]})
        recs.append(rec)
    return {"status": "ok", "views": {"units": us, "records": recs}, "records": recs, "result": {"answer": "fixture"}}


MRAW = R(시점=["2025"], 국적=["중국"])
MBASE = {"units": [{"unit_id": "u1", "filters": {**MRAW}},
                   {"unit_id": "u2", "filters": {**MRAW, "지표": ["가구"]}}],
         # 19차: 기대 셀은 갱신 상태의 하위 슬롯 기준 — 단위 2개인 실제 상태처럼 sub_slots 를 둔다
         "analysis_state": {**state({**MRAW, "지표": ["인구", "가구"]}), "sub_slots": [{**MRAW}, {**MRAW, "지표": ["가구"]}]}}
NV = ["중국", "베트남"]


def test_measures_are_checked_separately():
    out = two_measure_out([("u1", {"지표": ["인구"], "국적": NV}, [["2025", "중국", "인구", 1]]),
                           ("u2", {"지표": ["가구"], "국적": NV}, [["2025", "베트남", "가구", 2]])])
    assert actions.nationality_missing(out, NAT, MBASE) == ["인구 2025년 베트남", "가구 2025년 중국"]
    assert actions.check_refilter(out, NAT, MBASE)[0] == "fallback"
    full = two_measure_out([("u1", {"지표": ["인구"], "국적": NV}, BOTH),
                            ("u2", {"지표": ["가구"], "국적": NV}, [["2025", n, "가구", 1] for n in NV])])
    assert actions.nationality_missing(full, NAT, MBASE) == []
    assert actions.check_refilter(full, NAT, MBASE)[0] == "ok"


def test_unit_matched_by_role_and_measure_not_id():
    renamed = two_measure_out([("n1", {"지표": ["인구"], "국적": NV}, BOTH),       # NEW 재검색: 단위 id 가 바뀜
                               ("n2", {"지표": ["가구"], "국적": NV}, [["2025", n, "가구", 1] for n in NV])])
    assert actions.nationality_missing(renamed, NAT, MBASE) == []
    changed = two_measure_out([("u1", {"지표": ["인구"], "국적": NV}, BOTH),       # 재검색이 가구 → 주택 으로 바꿈
                               ("u2", {"지표": ["주택"], "국적": NV}, [["2025", n, "주택", 1] for n in NV])])
    assert actions.nationality_missing(changed, NAT, MBASE) == ["가구 2025년 중국", "가구 2025년 베트남"]


def test_same_key_units_are_pooled():
    base = base_with(MRAW)
    out = two_measure_out([("a", {"지표": ["인구"], "국적": NV}, [["2025", "중국", "인구", 1]]),
                           ("b", {"지표": ["인구"], "국적": NV}, [["2025", "베트남", "인구", 2]])])
    assert actions.nationality_missing(out, NAT, base) == []


def test_r5_post_check_reports_measure_label(monkeypatch):
    hist, last = _nat_chain()
    last["units"], last["analysis_state"] = MBASE["units"], MBASE["analysis_state"]
    plan, _, mres = rules.classify_merge("다 같이 비교해줘", last, hist)
    out = two_measure_out([("u1", {"지표": ["인구"], "국적": NV}, [["2025", "중국", "인구", 1]]),
                           ("u2", {"지표": ["가구"], "국적": NV}, [["2025", "베트남", "가구", 2]])])
    monkeypatch.setattr(actions, "refilter", lambda c, p, q: actions.TurnResult(out, p, "q"))
    res = agent._run_merge(ctx_of(last, hist, "다 같이 비교해줘"), plan, mres, "다 같이 비교해줘")
    assert res.plan.clarify.reason == "MERGE_MISSING_VALUE"
    assert "인구 2025년 베트남" in res.plan.clarify.question


# ── [18차] 요청 단위가 실행한 슬롯으로 기대 셀 ──────────────────────
RC = ["시점", "행정구역별", "국적", "항목", "값"]
S1 = {"시점": ["2025"], "지역": ["서울특별시"], "지표": ["인구"], "국적": ["중국"]}
S2 = {"시점": ["2025"], "지역": ["부산광역시"], "지표": ["가구"], "국적": ["중국"]}


def sub_base(*subs):
    raw = {"시점": ["2025"], "지역": list(dict.fromkeys(r for s in subs for r in s["지역"])),
           "지표": list(dict.fromkeys(m for s in subs for m in s["지표"])), "국적": ["중국"]}
    st = state(raw)
    st["sub_slots"] = [dict(s) for s in subs]
    return {"units": [{"unit_id": f"q-{i + 1}", "filters": dict(s)} for i, s in enumerate(subs)], "analysis_state": st}


def region_out(units):
    """units: [(unit_id, filters, rows)] — 지역 열이 있는 표"""
    us, recs = [], []
    for i, (uid, f, rows) in enumerate(units):
        rec = {"id": f"view::T{i}::A::q-1::value", "table": {"columns": RC, "rows": rows}, "notes": [], "match": {"rank": 1}}
        us.append({"unit_id": uid, "filters": f, "views": [{"record": rec}]})
        recs.append(rec)
    return {"status": "ok", "views": {"units": us, "records": recs}, "records": recs, "result": {"answer": "fixture"}}


def rows_for(region, measure, nats=NV):
    return [["2025", region, n, measure, 1] for n in nats]


def test_sub_question_cells_follow_each_unit():
    base = sub_base(S1, S2)
    out = region_out([("q-1", {**S1, "국적": NV}, rows_for("서울특별시", "인구")),
                      ("q-2", {**S2, "국적": NV}, rows_for("부산광역시", "가구"))])
    assert actions.nationality_missing(out, NAT, base) == []
    assert actions.check_refilter(out, NAT, base)[0] == "ok"
    lost = region_out([("q-1", {**S1, "국적": NV}, rows_for("서울특별시", "인구")),
                       ("q-2", {**S2, "국적": NV}, rows_for("부산광역시", "가구", ["중국"]))])
    assert actions.nationality_missing(lost, NAT, base) == ["가구 2025년 부산 베트남"]


def test_same_key_units_union_cells_without_cross():
    p2 = {**S2, "지표": ["인구"], "시점": ["2024"]}
    base = sub_base(S1, p2)                                             # 서울 2025 인구 · 부산 2024 인구 (같은 키)
    rows = rows_for("서울특별시", "인구") + [["2024", "부산광역시", n, "인구", 1] for n in NV]
    out = region_out([("q-1", {**S1, "국적": NV}, rows)])
    assert actions.nationality_missing(out, NAT, base) == []            # 서울 2024 · 부산 2025 는 요구하지 않음
    out = region_out([("q-1", {**S1, "국적": NV}, rows_for("서울특별시", "인구"))])
    assert actions.nationality_missing(out, NAT, base) == ["2024년 부산 중국", "2024년 부산 베트남"]


def test_unit_slots_apply_merge_change():
    assert actions._unit_slots(S1, NAT, {})["국적"] == NV
    rm = {"지역": SlotChange(op="remove", values=["서울"])}
    assert actions._unit_slots({"지표": ["인구"]}, rm, {}) == {"지표": ["인구"]}   # 제거할 슬롯이 없는 단위는 건너뜀


def test_r5_post_check_keeps_sub_question_result(monkeypatch):
    hist, last = _nat_chain()
    base = sub_base(S1, S2)
    last["units"], last["analysis_state"] = base["units"], base["analysis_state"]
    plan, _, mres = rules.classify_merge("다 같이 비교해줘", last, hist)
    out = region_out([("q-1", {**S1, "국적": NV}, rows_for("서울특별시", "인구")),
                      ("q-2", {**S2, "국적": NV}, rows_for("부산광역시", "가구"))])
    monkeypatch.setattr(actions, "refilter", lambda c, p, q: actions.TurnResult(out, p, "q"))
    monkeypatch.setattr(agent, "promotable", lambda o: (True, ""))
    res = agent._run_merge(ctx_of(last, hist, "다 같이 비교해줘"), plan, mres, "다 같이 비교해줘")
    assert res.out is out and res.plan.action != "CLARIFY"


# ── [19차] 국적 변경의 하위 질문 적용 범위 ──────────────────────────
from backend.agent.conversation import scope  # noqa: E402

# 기준: "2025년 서울의 중국 국적 인구와 부산의 전체 가구 수"
SC1 = {"시점": ["2025"], "지역": ["서울특별시"], "지표": ["인구"], "국적": ["중국"]}
SC2 = {"시점": ["2025"], "지역": ["부산광역시"], "지표": ["가구"]}
SC_RAW = {"시점": ["2025"], "지역": ["서울특별시", "부산광역시"], "지표": ["인구", "가구"], "국적": ["중국"]}
Q_SEOUL = "서울 인구를 베트남 국적과도 비교해줘"
Q_BOTH = "서울 인구와 부산 가구 수를 둘 다 중국·베트남 국적별로 비교해줘"
Q_VAGUE = "베트남도 같이 비교해줘"
ADD_VN = {"국적": SlotChange(op="add", values=["베트남"])}
BOTH_NV = {"국적": SlotChange(op="replace", values=NV)}


def scope_state(subs=(SC1, SC2), raw=SC_RAW):
    return state(dict(raw), sub_slots=[dict(s) for s in subs])


def scope_base(subs=(SC1, SC2), raw=SC_RAW):
    return {"turn_no": 1, "completed_question": "q", "selected": [{"unit_id": "q-1"}],
            "units": [{"unit_id": f"q-{i + 1}", "filters": dict(s)} for i, s in enumerate(subs)],
            "analysis_state": scope_state(subs, raw)}


@pytest.mark.parametrize("question, changes, expected", [
    (Q_SEOUL, ADD_VN, [0]),
    (Q_BOTH, BOTH_NV, [0, 1]),
    (Q_VAGUE, ADD_VN, "ambiguous"),
    ("서울 가구도 베트남 국적으로", ADD_VN, "ambiguous"),            # 지목어가 서로 다른 하위 질문 → 확정 불가
])
def test_scope_resolution(question, changes, expected):
    r = scope.resolve(changes, scope_state(), question)
    if expected == "ambiguous":
        assert r.ambiguous and [o["label"] for o in r.options] == ["서울 인구", "부산 가구", "모두"]
    else:
        assert not r.ambiguous and r.changes["국적"].scope == expected


def test_scope_defaults():
    uniform = scope_state((SC1, {**SC2, "국적": ["중국"]}))
    assert scope.resolve(ADD_VN, uniform, Q_VAGUE).changes["국적"].scope is None        # 모든 하위 질문에 국적 → 전체
    assert scope.resolve(ADD_VN, state(dict(SC_RAW)), Q_VAGUE).changes == ADD_VN       # 하위 질문 1개 이하 → 대상 아님
    assert scope.resolve(ADD_VN, scope_state(), "모두 같이 비교해줘", merge=True).ambiguous  # R5 의 '모두' 는 범위 표지 아님


def test_refilter_state_applies_scope_only():
    st = scope_state()
    new, codes = refilter_state(st, {"국적": ADD_VN["국적"].model_copy(update={"scope": [0]})})
    assert not codes and new["sub_slots"][0]["국적"] == NV and "국적" not in new["sub_slots"][1]
    new, codes = refilter_state(st, {"국적": BOTH_NV["국적"].model_copy(update={"scope": [0, 1]})})
    assert not codes and [s["국적"] for s in new["sub_slots"]] == [NV, NV]


def scoped(changes, sc):
    return {k: v.model_copy(update={"scope": sc}) for k, v in changes.items()}


def test_case1_busan_unchanged_and_not_checked():
    out = region_out([("q-1", {**SC1, "국적": NV}, rows_for("서울특별시", "인구")),
                      ("q-2", dict(SC2), [["2025", "부산광역시", "계", "가구", 9]])])        # 부산 가구 = 전체
    assert actions.nationality_missing(out, scoped(ADD_VN, [0]), scope_base()) == []
    assert actions.check_refilter(out, scoped(ADD_VN, [0]), scope_base())[0] == "ok"


def test_case2_busan_missing_value_is_reported():
    out = region_out([("q-1", {**SC1, "국적": NV}, rows_for("서울특별시", "인구")),
                      ("q-2", {**SC2, "국적": NV}, rows_for("부산광역시", "가구", ["중국"]))])
    assert actions.nationality_missing(out, scoped(BOTH_NV, [0, 1]), scope_base()) == ["가구 2025년 부산 베트남"]


def test_case3_wrong_region_from_research_is_missing():
    subs = ({k: v for k, v in SC1.items() if k != "국적"}, SC2)
    base = scope_base(subs, {k: v for k, v in SC_RAW.items() if k != "국적"})
    out = region_out([("q-1", {**subs[0], "지역": ["부산광역시"], "국적": NV}, rows_for("부산광역시", "인구"))])
    assert actions.nationality_missing(out, scoped(BOTH_NV, [0]), base) == ["2025년 서울 중국", "2025년 서울 베트남"]


def test_ambiguous_scope_asks_then_runs_chosen_scope(monkeypatch):
    seen = []
    monkeypatch.setattr(actions, "refilter", lambda c, p, q: seen.append(p) or actions.TurnResult({"status": "ok"}, p, q))
    last = scope_base()
    plan = TurnPlan(action="REFILTER", by="hcx", changed_slots=ADD_VN)
    res = agent._refilter(ctx_of(last, [], Q_VAGUE), plan, Q_VAGUE)
    assert not seen and res.plan.clarify.reason == "AMBIGUOUS_SCOPE"
    assert [o["id"] for o in res.plan.clarify.options] == ["scope-0", "scope-1", "scope-all"]
    pend = res.pending
    body = ConversationChatRequest(question="", conversation_id="conv-merge-0001", chat_id="chat-merge-0003",
                                   pending_id=pend["pending_id"], confirm={"pending_id": pend["pending_id"], "choice": "scope-0"})
    agent._route(actions.Ctx(body, last, pend, Budget(), history=[]))
    assert seen[-1].changed_slots["국적"].scope == [0]
    res = agent._refilter(ctx_of(last, [], Q_SEOUL), plan, Q_SEOUL)                    # 지목 → 확인 없이 실행
    assert seen[-1].changed_slots["국적"].scope == [0] and res.plan.action == "REFILTER"


def test_r5_scope_choice_goes_through_confirm_merge(monkeypatch):
    called = []
    monkeypatch.setattr(agent, "_confirm_merge", lambda c, p, spec, plan: called.append((spec, plan)) or "merged")
    last = scope_base()
    plan = TurnPlan(action="REFILTER", by="rule", rule="R5", changed_slots=ADD_VN)
    res = agent._refilter(ctx_of(last, [], "다 같이 비교해줘"), plan, "다 같이 비교해줘",
                          {"rule": "R5", "turns": [1], "reason": "없음"})
    pend = res.pending
    assert pend["resume"]["choices"]["scope-1"]["rule"] == "R5"
    body = ConversationChatRequest(question="", conversation_id="conv-merge-0001", chat_id="chat-merge-0004",
                                   pending_id=pend["pending_id"], confirm={"pending_id": pend["pending_id"], "choice": "scope-1"})
    assert agent._route(actions.Ctx(body, last, pend, Budget(), history=[]))[0] == "merged"
    assert called[0][1].changed_slots["국적"].scope == [1]


# ── [20차] 범위 밖 단위 보존 · 사전 검증 범위 ───────────────────────
from backend.agent.conversation import validate as V  # noqa: E402

SEOUL_ONLY = scoped(BOTH_NV, [0])
SEOUL_OK = ("q-1", {**SC1, "국적": NV}, rows_for("서울특별시", "인구"))
BUSAN_TOTAL = ("q-2", dict(SC2), [["2025", "부산광역시", "계", "가구", 9]])


@pytest.mark.parametrize("busan, drift", [
    (("q-2", {**SC2, "국적": NV}, rows_for("부산광역시", "가구")), ["부산 가구"]),   # 리뷰 재현: 부산까지 국적별
    (BUSAN_TOTAL, []),                                                              # 국적 열은 있지만 계 행만
    (("q-2", dict(SC2), rows_for("부산광역시", "가구")), ["부산 가구"]),             # 필터는 그대로, 행이 국적별
    (("q-2", {**SC2, "지역": ["대구광역시"]}, [["2025", "대구광역시", "계", "가구", 9]]), ["부산 가구"]),  # 지역 변경
    (None, ["부산 가구"]),                                                           # 범위 밖 단위가 결과에 없음
])
def test_scope_drift_outside_units(busan, drift):
    out = region_out([SEOUL_OK, *([busan] if busan else [])])
    assert actions.scope_drift(out, SEOUL_ONLY, scope_base()) == drift
    assert actions.check_refilter(out, SEOUL_ONLY, scope_base())[0] == ("fallback" if drift else "ok")


def test_scope_drift_not_checked_for_full_scope():
    out = region_out([SEOUL_OK, ("q-2", {**SC2, "국적": NV}, rows_for("부산광역시", "가구"))])
    assert actions.scope_drift(out, scoped(BOTH_NV, None), scope_base()) == []


def test_r5_post_check_reports_scope_change(monkeypatch):
    last = scope_base()
    plan = TurnPlan(action="REFILTER", by="rule", rule="R5", changed_slots=SEOUL_ONLY)
    out = region_out([SEOUL_OK, ("q-2", {**SC2, "국적": NV}, rows_for("부산광역시", "가구"))])
    monkeypatch.setattr(agent, "promotable", lambda o: (True, ""))
    res = agent._merge_result_check(ctx_of(last, []), plan, actions.TurnResult(out, plan, "q"), "다 같이 비교해줘")
    assert res.plan.clarify.reason == "MERGE_SCOPE_CHANGED" and "부산 가구" in res.plan.clarify.question
    assert res.pending is None and res.clear_pending


VN_BUSAN = scope_base((SC1, {**SC2, "국적": ["베트남"]}), {**SC_RAW, "국적": ["중국", "베트남"]})
JP = {"국적": SlotChange(op="replace", values=["일본"])}


def test_validate_limits_ambiguous_unit_to_scope():
    plan = TurnPlan(action="REFILTER", by="hcx", changed_slots=JP)
    assert V.validate(plan, [], VN_BUSAN, "서울 인구는 일본 국적으로 바꿔줘") == []          # 리뷰 재현
    assert "AMBIGUOUS_UNIT" in V.validate(plan, [], VN_BUSAN, "일본으로 바꿔줘")           # 범위 전체 + 값이 다름 (기존 동작)
    assert "AMBIGUOUS_UNIT" not in V.validate(plan, [], scope_base(), "일본으로 바꿔줘")   # 범위 모호 → 실행 단계에서 확인
    res = agent._refilter(ctx_of(scope_base(), [], "일본으로 바꿔줘"), plan, "일본으로 바꿔줘")
    assert res.plan.clarify.reason == "AMBIGUOUS_SCOPE"


def test_validate_region_ambiguous_unit_unchanged():
    st = scope_base((SC1, SC2))
    plan = TurnPlan(action="REFILTER", by="hcx", changed_slots={"지역": SlotChange(op="replace", values=["대구"])})
    assert "AMBIGUOUS_UNIT" in V.validate(plan, [], st, "대구로 바꿔줘")                   # 범위 지정 대상 아닌 슬롯 (회귀)


# ── [21차] 범위 밖 단위의 행 대조 · 같은 키 단위 대응 ─────────────────
def busan(rows, f=None):
    return ("q-2", dict(f or SC2), rows)


@pytest.mark.parametrize("rows, drift", [
    ([["2024", "대구광역시", "계", "가구", 9]], ["부산 가구"]),      # 리뷰 재현: filters 는 2025 부산, 표는 2024 대구
    ([["2024", "부산광역시", "계", "가구", 9]], ["부산 가구"]),      # 시점 불일치
    ([["2025", "부산광역시", "계", "가구", None]], ["부산 가구"]),   # 값 없음
    ([], ["부산 가구"]),                                               # 채택 행 없음
    ([["2025", "부산광역시", "계", "가구", 9]], []),                   # 대조군
])
def test_scope_drift_checks_adopted_rows(rows, drift):
    out = region_out([SEOUL_OK, busan(rows)])
    assert actions.scope_drift(out, SEOUL_ONLY, scope_base()) == drift
    assert actions.check_refilter(out, SEOUL_ONLY, scope_base())[0] == ("fallback" if drift else "ok")


P2 = {"시점": ["2025"], "지역": ["부산광역시"], "지표": ["인구"]}
SAME_KEY = scope_base((SC1, P2), {**SC_RAW, "지표": ["인구"]})


@pytest.mark.parametrize("units, drift", [
    ([SEOUL_OK, busan([["2025", "부산광역시", "계", "인구", 9]], P2)], []),          # 리뷰 재현: 정상 결과
    ([SEOUL_OK, busan(rows_for("부산광역시", "인구"), P2)], ["부산"]),               # 부산까지 국적별
    ([SEOUL_OK], ["부산"]),                                                           # 부산 단위 없음 (서울 단위와 대응하지 않음)
])
def test_scope_drift_matches_same_key_unit_by_cells(units, drift):
    out = region_out(units)
    assert actions.scope_drift(out, SEOUL_ONLY, SAME_KEY) == drift
    assert actions.check_refilter(out, SEOUL_ONLY, SAME_KEY)[0] == ("fallback" if drift else "ok")
    assert actions.nationality_missing(out, SEOUL_ONLY, SAME_KEY) == []               # 범위 안 검사는 그대로


def mixed_out(units):
    """units: [(unit_id, filters, columns, rows)] — 표마다 열 구성이 다른 결과"""
    us, recs = [], []
    for i, (uid, f, cols, rows) in enumerate(units):
        rec = {"id": f"view::T{i}::A::q-1::value", "table": {"columns": list(cols), "rows": rows}, "notes": [], "match": {"rank": 1}}
        us.append({"unit_id": uid, "filters": f, "views": [{"record": rec}]})
        recs.append(rec)
    return {"status": "ok", "views": {"units": us, "records": recs}, "records": recs, "result": {"answer": "fixture"}}


@pytest.mark.parametrize("region, drift", [("전국", []), ("부산광역시", ["부산 가구"])])
def test_scope_drift_table_without_region_column(region, drift):
    sub2 = {**SC2, "지역": [region]}
    base = scope_base((SC1, sub2), {**SC_RAW, "지역": ["서울특별시", region]})
    out = mixed_out([("q-1", {**SC1, "국적": NV}, RC, rows_for("서울특별시", "인구")),
                     ("q-2", dict(sub2), ("시점", "국적", "항목", "값"), [["2025", "계", "가구", 9]])])
    assert actions.scope_drift(out, SEOUL_ONLY, base) == drift


def test_r5_post_check_reports_wrong_rows(monkeypatch):
    last = scope_base()
    plan = TurnPlan(action="REFILTER", by="rule", rule="R5", changed_slots=SEOUL_ONLY)
    out = region_out([SEOUL_OK, busan([["2024", "대구광역시", "계", "가구", 9]])])
    monkeypatch.setattr(agent, "promotable", lambda o: (True, ""))
    res = agent._merge_result_check(ctx_of(last, []), plan, actions.TurnResult(out, plan, "q"), "다 같이 비교해줘")
    assert res.plan.clarify.reason == "MERGE_SCOPE_CHANGED" and "부산 가구" in res.plan.clarify.question
    assert res.pending is None and res.clear_pending
