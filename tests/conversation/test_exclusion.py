"""제외 표현(빼고·제외하고·말고·대신) 처리 (KOS-65) — HCX·Redis 없음

규칙 판별 → 상태 차집합 → 완성 질문 → 검증 코드 → 대화 수준(가짜 KOSIS 픽스처, test_api_contract 의 dialog)
"""
import json

import pytest

from backend.agent.conversation import plan_llm, rules
from backend.agent.conversation.compose import compose_question, verify
from backend.agent.conversation.state import refilter_state
from backend.agent.conversation.validate import explain_codes, is_deterministic, validate
from backend.agent.conversation.values import normalize_value
from backend.schemas.conversation import SlotChange, TurnPlan
from tests.conversation.test_api_contract import Conversation, dialog  # noqa: F401  (픽스처 재사용)

BP = ["부산광역시", "인천광역시"]


def last_ok(region=None, subs=None):
    raw = {"시점": ["2023년"], "지역": list(region or BP), "지표": ["출생아수"]}
    return {"selected": [{"x": 1}], "completed_question": "2023년 부산, 인천 출생아수", "turn_no": 1,
            "analysis_state": {"raw_slots": raw, "sub_slots": subs or [], "intents": ["비교"], "sub_intents": [],
                               "bundle": {"intent": "비교", "rewritten": "2023년 부산 인천 출생아수", "sub_questions": []}}}


def classify(q, lo=None, pending=None):
    return rules.classify(q, lo if lo is not None else last_ok(), pending, grounded=lambda tokens: False,
                          today="2026-11-02")


def ops(plan):
    return {k: (v.op, v.values) for k, v in plan.changed_slots.items()}


# ── 규칙 (§5.1) ──────────────────────────────────────────────────
@pytest.mark.parametrize("question,expected", [
    ("부산은 빼고 인천만", {"지역": ("replace", ["인천광역시"])}),
    ("부산 빼고", {"지역": ("remove", ["부산광역시"])}),
    ("부산 말고 인천만", {"지역": ("replace", ["인천광역시"])}),
    ("부산 대신 인천", {"지역": ("replace", ["인천광역시"])}),
    ("2020년은 빼고 2021년만", {"시점": ("replace", ["2021년"])}),
    ("서울 제외하고 보여줘", {"지역": ("remove", ["서울특별시"])}),
    ("부산 쪽은 좀 빼줘", {"지역": ("remove", ["부산광역시"])}),
    ("부산은 제외해줘", {"지역": ("remove", ["부산광역시"])}),
])
def test_exclusion_is_decided_by_rule_without_residual_tokens(question, expected):
    plan, parsed = classify(question)
    assert (plan.action, plan.rule, plan.by) == ("REFILTER", "R2", "rule")
    assert ops(plan) == expected
    assert parsed.residual == []                    # `빼고` 가 잔여 토큰으로 남아 UNEXPLAINED_TOKEN 이 되던 문제
    assert parsed.exclusions


def test_excluded_value_is_not_part_of_the_new_values():
    """`부산 말고 인천만` 이 지역 replace [부산, 인천] 으로 실행되던 결함"""
    plan, _ = classify("부산 말고 인천만")
    assert "부산광역시" not in plan.changed_slots["지역"].values
    assert plan.changed_slots["지역"].surfaces == ["인천"]


@pytest.mark.parametrize("question,hint", [
    ("부산 빼고 대구도", "빼면서 다른 값을 더하는"),
    ("부산 말고", "대신 볼 지역을"),
    ("부산 말고 대구도 같이", "빼면서 다른 값을 더하는"),
])
def test_undecidable_combinations_ask_instead_of_guessing(question, hint):
    plan, _ = classify(question)
    assert (plan.action, plan.by, plan.rule) == ("CLARIFY", "rule", "R2")
    assert hint in plan.clarify.question and not plan.changed_slots


def test_other_measure_word_keeps_the_sentence_out_of_the_rule():
    plan, parsed = classify("부산 빼고 출생아수도")
    assert plan is None and parsed.residual == ["출생아수"]


@pytest.mark.parametrize("question,slot,op", [
    ("대구도 보여줘", "지역", "add"), ("남자만", "성별", "replace"), ("2020년은?", "시점", "replace"),
])
def test_existing_refilter_rules_are_unchanged(question, slot, op):
    plan, _ = classify(question)
    assert plan.rule == "R2" and plan.changed_slots[slot].op == op


def test_chart_negation_is_still_rechart():
    plan, _ = classify("막대그래프 말고 원으로")
    assert (plan.action, plan.rule) == ("RECHART", "R1")


def test_exclusion_never_becomes_a_supplement_answer():
    """확인 대기(slot) 중 `부산 빼고` 를 지역 보충 답변(부산)으로 처리하지 않는다 (P0 차단)"""
    pending = {"kind": "slot", "resume": {"asked_slots": ["지역"]}}
    plan, parsed = classify("부산 빼고", pending=pending)
    assert (plan.rule, plan.by) == ("P1", "pending") and ops(plan) == {"지역": ("remove", ["부산광역시"])}
    assert rules.supplement(parsed, pending) is None
    plain, _ = classify("부산", pending=pending)                    # 일반 보충 답변은 그대로
    assert plain.rule == "P0"


# ── 상태 차집합 (§5.2) ───────────────────────────────────────────
def test_refilter_state_removes_by_normalized_difference_and_updates_intent():
    state = last_ok()["analysis_state"]
    new, codes = refilter_state(state, {"지역": SlotChange(op="remove", values=["부산"])})   # 별칭도 같은 값
    assert codes == [] and new["raw_slots"]["지역"] == ["인천광역시"]
    assert new["intents"][0] == "값 조회"                           # 비교 → 값 조회
    assert new["bundle"]["filters"]["지역"] == ["인천광역시"]


def test_remove_keeps_existing_order_and_all_sub_slots():
    subs = [{"지역": BP + ["대구광역시"]}, {"지역": BP + ["대구광역시"]}]
    state = last_ok(BP + ["대구광역시"], subs)["analysis_state"]
    new, codes = refilter_state(state, {"지역": SlotChange(op="remove", values=["인천광역시"])})
    assert codes == []
    assert new["raw_slots"]["지역"] == ["부산광역시", "대구광역시"]
    assert [s["지역"] for s in new["sub_slots"]] == [["부산광역시", "대구광역시"]] * 2


@pytest.mark.parametrize("change,code", [
    (SlotChange(op="remove", values=["대구광역시"]), "REMOVE_ABSENT:지역=대구광역시"),
    (SlotChange(op="remove", values=BP), "REMOVE_ALL:지역"),
])
def test_remove_errors_are_returned_as_codes(change, code):
    state = last_ok()["analysis_state"]
    unchanged, codes = refilter_state(state, {"지역": change})
    assert codes == [code] and unchanged is state


def test_remove_without_base_or_with_unsupported_slot():
    state = last_ok()["analysis_state"]
    assert refilter_state(state, {"성별": SlotChange(op="remove", values=["남자"])})[1] == ["REMOVE_NO_BASE:성별"]
    assert refilter_state(state, {"연령": SlotChange(op="remove", values=["20대"])})[1] == ["REMOVE_UNSUPPORTED:연령"]


def test_remove_in_paired_sub_slots_is_ambiguous():
    subs = [{"지역": ["부산광역시"]}, {"지역": ["인천광역시"]}]
    state = last_ok(BP, subs)["analysis_state"]
    assert refilter_state(state, {"지역": SlotChange(op="remove", values=["부산광역시"])})[1] == ["AMBIGUOUS_UNIT"]


# ── 완성 질문 ────────────────────────────────────────────────────
@pytest.mark.parametrize("prev,gone,final,expected", [
    ("2023년 부산, 인천 출생아 수", "부산광역시", ["인천광역시"], "2023년 인천 출생아 수"),
    ("2023년 부산과 인천 출생아 수", "인천광역시", ["부산광역시"], "2023년 부산 출생아 수"),
    ("2023년 부산·인천·대구 출생아 수", "인천광역시", ["부산광역시", "대구광역시"], "2023년 부산·대구 출생아 수"),
    ("2023년 부산 인천 출생아수", "부산광역시", ["인천광역시"], "2023년 인천 출생아수"),
])
def test_compose_drops_the_surface_and_tidies_the_connector(prev, gone, final, expected):
    change = {"지역": SlotChange(op="remove", values=[gone])}
    text = compose_question(prev, change, final={"지역": final})
    assert text == expected
    assert verify(prev, text, change, {"지역": final}) == []


def test_compose_removes_a_year_and_keeps_the_measure_expression():
    prev = "2020년, 2021년 전국 일반가구 중 아파트 가구 비중"
    change = {"시점": SlotChange(op="remove", values=["2020년"])}
    text = compose_question(prev, change, final={"시점": ["2021년"]})
    assert text == "2021년 전국 일반가구 중 아파트 가구 비중"
    assert verify(prev, text, change, {"시점": ["2021년"]}) == []


def test_compose_returns_none_when_the_surface_is_not_in_the_question():
    change = {"지역": SlotChange(op="remove", values=["대구광역시"])}
    assert compose_question("2023년 부산, 인천 출생아 수", change, final={"지역": BP}) is None


# ── 검증 (§2.2) ──────────────────────────────────────────────────
def refilter(**changes):
    return TurnPlan(action="REFILTER", changed_slots=changes)


def test_hcx_remove_plan_passes_and_exclusion_words_are_not_residual():
    plan = refilter(지역=SlotChange(op="remove", values=["부산광역시"]))
    _, parsed = classify("부산 쪽은 좀 빼줘")
    assert validate(plan, parsed.residual, last_ok(), exclusions=parsed.exclusions) == []


def test_remove_validation_codes():
    lo = last_ok()
    assert validate(refilter(지역=SlotChange(op="remove", values=["대구광역시"])), [], lo) == ["REMOVE_ABSENT:지역=대구광역시"]
    assert validate(refilter(지역=SlotChange(op="remove", values=BP)), [], lo) == ["REMOVE_ALL:지역"]
    assert validate(refilter(연령=SlotChange(op="remove", values=["20대"])), [], lo) == ["REMOVE_UNSUPPORTED:연령"]
    assert validate(refilter(성별=SlotChange(op="remove", values=["남자"])), [], lo) == ["REMOVE_NO_BASE:성별"]
    assert all(is_deterministic([c]) for c in ("REMOVE_ABSENT:지역=x", "REMOVE_ALL:지역", "REMOVE_NO_BASE:성별",
                                               "REMOVE_UNSUPPORTED:연령"))
    assert not is_deterministic(["UNEXPLAINED_TOKEN"])
    assert explain_codes(["REMOVE_ALL:지역"]) == "남길 값이 없어요. 어떤 값으로 볼지 알려 주세요."
    assert explain_codes(["REMOVE_ABSENT:지역=x"]) == "현재 질문에 없는 값이라 뺄 수 없어요."


def test_plan_must_match_the_exclusion_the_parser_confirmed():
    _, parsed = classify("부산 빼고")
    wrong_slot = refilter(지역=SlotChange(op="replace", values=["부산광역시"]))
    assert validate(wrong_slot, parsed.residual, last_ok(), exclusions=parsed.exclusions) == [
        "EXCLUSION_MISMATCH:지역=부산광역시"]
    wrong_op = refilter(지역=SlotChange(op="add", values=["대구광역시"]))
    assert "EXCLUSION_MISMATCH:지역=부산광역시" in validate(wrong_op, parsed.residual, last_ok(),
                                                          exclusions=parsed.exclusions)


def test_unconfirmed_expression_and_other_tokens_still_fail():
    plan = refilter(지역=SlotChange(op="remove", values=["부산광역시"]))
    _, parsed = classify("부산 빼고 출생아수도")
    assert validate(plan, parsed.residual, last_ok(), exclusions=parsed.exclusions) == ["UNEXPLAINED_TOKEN"]
    assert validate(plan, ["배제해"], last_ok()) == ["UNEXPLAINED_TOKEN"]      # 파서가 확인하지 못한 제외 표현


def test_replace_in_paired_sub_slots_and_remove_share_the_ambiguity_check():
    subs = [{"지역": ["부산광역시"]}, {"지역": ["인천광역시"]}]
    plan = refilter(지역=SlotChange(op="remove", values=["부산광역시"]))
    assert "AMBIGUOUS_UNIT" in validate(plan, [], last_ok(BP, subs))


def test_normalize_value():
    assert normalize_value("지역", "부산") == normalize_value("지역", "부산광역시") == "부산광역시"
    assert normalize_value("시점", "2020 년") == normalize_value("시점", "2020") == "2020"
    assert normalize_value("성별", "남성") == "남자"
    assert normalize_value("연령", " 20대 ") == "20대"


# ── HCX 로 완성 질문을 만들 때도 확정값을 넘긴다 ─────────────────────
def test_compose_by_hcx_receives_the_confirmed_values(monkeypatch):
    from types import SimpleNamespace

    from backend.agent import conversation as _  # noqa: F401
    from backend.agent.conversation import actions
    seen = {}

    def spy(prev, changes, budget, chat_fn=None, final=None):
        seen.update(prev=prev, final=final)
        return "2023년 인천 출생아수"
    monkeypatch.setattr(actions, "compose_llm", spy)
    lo = last_ok()
    lo["completed_question"] = "2023년 지역별 출생아수"                # 규칙이 지울 표면이 없는 이전 질문
    plan = refilter(지역=SlotChange(op="remove", values=["부산광역시"]))
    state, _codes = refilter_state(lo["analysis_state"], plan.changed_slots)
    ctx = SimpleNamespace(last_ok=lo, budget=plan_llm.Budget(), chat_fn=None)
    text = actions._compose_or_none(ctx, plan, final=actions._final_of(state, plan))
    assert text == "2023년 인천 출생아수" and seen["final"] == {"지역": ["인천광역시"]}


# ── plan_llm ────────────────────────────────────────────────────
def test_to_plan_accepts_remove_and_rejects_unknown_ops():
    plan = plan_llm.to_plan({"action": "REFILTER", "changed_slots": {"지역": {"op": "remove", "values": ["부산광역시"]}}})
    assert plan.changed_slots["지역"].op == "remove"
    with pytest.raises(plan_llm.PlanFormatError, match="BAD_OP:delete"):
        plan_llm.to_plan({"action": "REFILTER", "changed_slots": {"지역": {"op": "delete", "values": ["부산광역시"]}}})


def test_bad_op_is_fed_back_as_a_validation_code_and_retried_once():
    answers = iter([
        {"action": "REFILTER", "changed_slots": {"지역": {"op": "delete", "values": ["부산광역시"]}}},
        {"action": "REFILTER", "changed_slots": {"지역": {"op": "remove", "values": ["부산광역시"]}}},
    ])
    seen = []

    def chat(messages, schema=None, max_tokens=800):
        seen.append(messages[-1]["content"])
        return next(answers)
    plan, errors = plan_llm.classify_llm("부산 쪽에서 좀 배제해줘", last_ok(), None,
                                         lambda p: validate(p, [], last_ok()), plan_llm.Budget(), chat)
    assert errors == [] and plan.changed_slots["지역"].op == "remove" and len(seen) == 2
    assert "BAD_OP:delete" in seen[1]


def test_deterministic_remove_error_is_not_retried():
    calls = []

    def chat(messages, schema=None, max_tokens=800):
        calls.append(1)
        return {"action": "REFILTER", "changed_slots": {"지역": {"op": "remove", "values": ["대구광역시"]}}}
    plan, errors = plan_llm.classify_llm("대구 쪽에서 좀 배제해줘", last_ok(), None,
                                         lambda p: validate(p, [], last_ok()), plan_llm.Budget(), chat)
    assert len(calls) == 1
    assert (plan.action, plan.by) == ("CLARIFY", "fallback")
    assert plan.clarify.question == "현재 질문에 없는 값이라 뺄 수 없어요." and not plan.clarify.options


def test_system_prompt_and_few_shot_cover_remove():
    assert "remove" in plan_llm.SYSTEM and "add|replace|remove" in plan_llm.SYSTEM
    assert any('"remove"' in json.dumps(out, ensure_ascii=False) for _, _, out in plan_llm.FEW_SHOT)
    assert any('"replace"' in json.dumps(out, ensure_ascii=False) and "말고" in q for _, q, out in plan_llm.FEW_SHOT)


# ── 대화 수준 (§5.3) ─────────────────────────────────────────────
ASK = "2023년 부산 인천 출생아수"


def test_remove_one_region_by_rule_without_search_or_hcx(dialog):
    dialog.send(ASK)
    searches = dialog.data.searches
    reply = dialog.send("부산은 빼고 인천만")
    info = reply["conversation"]
    assert (info["action"], info["by"], info["llm_calls"]) == ("REFILTER", "rule", 0)
    assert info["completed_question"] == "2023년 인천 출생아수"
    assert {"rewrite", "search"} <= set(info["skipped"]) and dialog.data.searches == searches
    assert dialog.saved_view_regions() == {"인천"}                      # 최종 View 에서 부산이 빠짐
    assert dialog.saved("last_ok")["analysis_state"]["raw_slots"]["지역"] == ["인천광역시"]


def test_remove_that_would_leave_nothing_explains_without_hcx(dialog):
    dialog.send(ASK)
    dialog.send("부산 빼고")
    qa_calls = len(dialog.data.qa_calls)
    reply = dialog.send("인천 빼고")
    info = reply["conversation"]
    assert reply["status"] == "needs_clarification" and info["action"] == "CLARIFY"
    assert info["llm_calls"] == 0 and len(dialog.data.qa_calls) == qa_calls
    pending = dialog.saved("pending")
    assert pending["kind"] == "choice"
    assert pending["confirm"]["question"] == "남길 값이 없어요. 어떤 값으로 볼지 알려 주세요."


def test_remove_value_that_is_not_in_the_question(dialog):
    dialog.send(ASK)
    reply = dialog.send("대구 빼고")
    assert reply["status"] == "needs_clarification"
    assert dialog.saved("pending")["confirm"]["question"] == "현재 질문에 없는 값이라 뺄 수 없어요."
    assert dialog.saved("last_ok")["analysis_state"]["raw_slots"]["지역"] == BP     # 기준은 바뀌지 않음


def test_connector_phrase_is_removed_by_rule(dialog):
    dialog.send(ASK)
    reply = dialog.send("부산 쪽은 좀 빼줘")
    assert reply["conversation"]["by"] == "rule" and dialog.saved_view_regions() == {"인천"}


def test_remove_and_add_in_one_slot_asks_without_lookup(dialog):
    dialog.send(ASK)
    analyses, qa_calls = len(dialog.data.calls), len(dialog.data.qa_calls)
    reply = dialog.send("부산 빼고 대구도")
    assert reply["status"] == "needs_clarification"
    assert len(dialog.data.calls) == analyses and len(dialog.data.qa_calls) == qa_calls     # 재조회 없음
    assert "빼면서 다른 값을 더하는" in dialog.saved("pending")["confirm"]["question"]


def test_hcx_path_rejects_a_removal_with_an_unconfirmed_expression_or_extra_measure(dialog, monkeypatch):
    plan = {"action": "REFILTER", "changed_slots": {"지역": {"op": "remove", "values": ["부산광역시"]}}}
    calls = []

    def chat(messages, schema=None, max_tokens=800):
        calls.append(1)
        return plan
    monkeypatch.setattr(plan_llm, "_default_chat", chat)
    dialog.send(ASK)
    unknown = dialog.send("부산 쪽에서는 좀 배제해줘")               # 규칙 사전에 없는 표현 → 확인되지 않은 토큰
    assert (unknown["conversation"]["action"], unknown["conversation"]["by"]) == ("CLARIFY", "fallback")
    assert len(calls) == 2
    qa_calls = len(dialog.data.qa_calls)
    extra = dialog.send("부산 쪽은 좀 빼줘 그리고 출생아수는 그대로")   # 제외 구간은 확인되지만 별도 측정어가 남음
    assert extra["conversation"]["action"] == "CLARIFY" and len(calls) == 4
    assert len(dialog.data.qa_calls) == qa_calls                      # 어느 쪽도 실행·조회하지 않았다


def test_hcx_plan_for_a_three_slot_sentence_passes_with_the_confirmed_exclusion():
    """슬롯 3개 문장은 규칙 R2(최대 2개) 밖이라 HCX 로 가고, 파서가 확인한 제외 구간만 설명된 것으로 인정한다"""
    lo = last_ok()
    lo["analysis_state"]["raw_slots"]["성별"] = ["남자", "여자"]
    plan, parsed = classify("2020년 서울 남자 빼고", lo)
    assert plan is None and parsed.exclusions and parsed.residual == []
    hcx = refilter(시점=SlotChange(op="replace", values=["2020년"]), 지역=SlotChange(op="replace", values=["서울특별시"]),
                   성별=SlotChange(op="remove", values=["남자"]))
    assert validate(hcx, parsed.residual, lo, exclusions=parsed.exclusions) == []
    swapped = refilter(시점=SlotChange(op="replace", values=["2020년"]), 지역=SlotChange(op="replace", values=["서울특별시"]),
                       성별=SlotChange(op="replace", values=["남자"]))
    assert validate(swapped, parsed.residual, lo, exclusions=parsed.exclusions) == ["EXCLUSION_MISMATCH:성별=남자"]


def test_pending_slot_removal_uses_only_the_pending_state(dialog):
    asked = dialog.send("부산 인천 출생아수")                       # 시점이 없어 되묻기 (지역은 확인된 상태)
    assert asked["status"] == "needs_clarification"
    first = dialog.saved("pending")
    assert first["kind"] == "slot" and first["resume"]["asked_slots"] == ["시점"]
    reply = dialog.send("부산 빼고")
    assert reply["conversation"]["by"] == "pending"
    assert reply["status"] == "needs_clarification"                  # 시점은 여전히 필요
    state = dialog.saved("pending")["resume"]["analysis"]["state"]
    assert state["raw_slots"]["지역"] == ["인천광역시"]              # 부산은 채워지지 않고 빠짐


def test_pending_slot_removal_without_base_keeps_the_same_pending(dialog):
    asked = dialog.send("2023년 출생아수")                          # 지역이 없어 되묻기 → 제거 기준 없음
    first = dialog.saved("pending")
    assert asked["status"] == "needs_clarification" and first["resume"]["asked_slots"] == ["지역"]
    reply = dialog.send("부산 빼고")
    assert reply["status"] == "needs_clarification"
    assert dialog.saved("pending")["pending_id"] == first["pending_id"]
    assert "뺄 기준이 되는 조건이 아직 없어요" in " ".join(reply["notes"])


def install_chat(monkeypatch, reply):
    """판별 HCX 대역: reply(질문 텍스트) → 계획 dict (None 이면 기본 NEW). 호출 목록을 돌려준다"""
    calls = []

    def chat(messages, schema=None, max_tokens=800):
        text = messages[-1]["content"]
        calls.append(text)
        plan = reply(text)
        return plan if plan is not None else {"action": "NEW", "changed_slots": {}}
    monkeypatch.setattr(plan_llm, "_default_chat", chat)
    return calls


def pending_slot_dialog(dialog):
    """성공 턴 1개 뒤, 지역 [부산, 인천]이 확인된 채 시점을 되묻는 확인 대기(slot)를 만든다 (install_chat 필요)"""
    dialog.send("2023년 서울 출생아수")
    asked = dialog.send("부산 인천 출생아수는?")
    assert asked["status"] == "needs_clarification"
    pending = dialog.saved("pending")
    assert pending["kind"] == "slot" and pending["resume"]["analysis"]["state"]["raw_slots"]["지역"] == BP
    return pending


def pending_regions(dialog):
    return dialog.saved("pending")["resume"]["analysis"]["state"]["raw_slots"]["지역"]


def test_hcx_remove_with_an_unconfirmed_expression_keeps_the_pending_state(dialog, monkeypatch):
    """HCX 가 answers_pending + remove 를 내도 사용자 입력에서 파서가 제외 표현을 확인하지 못하면 대기 상태를 바꾸지 않는다.
    (remove 의 값을 보충 답변으로 채우지도, 제외로 적용하지도 않는다 — 규칙·모델 경로에 같은 기준)"""
    remove = {"action": "NEW", "answers_pending": True,
              "changed_slots": {"지역": {"op": "remove", "values": ["부산광역시"]}}}
    install_chat(monkeypatch, lambda q: remove if "배제해줘" in q else None)
    first = pending_slot_dialog(dialog)
    reply = dialog.send("부산 쪽에서는 좀 배제해줘")                    # 규칙 사전에 없는 표현
    assert reply["status"] == "needs_clarification" and reply["conversation"]["by"] == "pending"
    assert dialog.saved("pending")["pending_id"] == first["pending_id"]
    assert pending_regions(dialog) == BP                                  # 상태 불변
    assert "반영하지 못한 표현" in " ".join(reply["notes"]) or "제외할 값을 확인하지 못했어요" in " ".join(reply["notes"])


def test_hcx_remove_with_a_new_measure_in_the_sentence_keeps_the_pending_state(dialog, monkeypatch):
    remove = {"action": "NEW", "answers_pending": True,
              "changed_slots": {"지역": {"op": "remove", "values": ["부산광역시"]}}}
    install_chat(monkeypatch, lambda q: remove if "사망자수는 어떄" in q else None)
    first = pending_slot_dialog(dialog)
    reply = dialog.send("부산 빼고 사망자수는 어떄")                    # 제외는 확인되지만 새 지표(사망자수)가 설명되지 않음
    assert reply["conversation"]["by"] == "pending"
    assert dialog.saved("pending")["pending_id"] == first["pending_id"] and pending_regions(dialog) == BP
    assert "나눠서 알려 주세요" in " ".join(reply["notes"])


# ── 리뷰 1: 확인 대기 중 새 지표를 무시하지 않는다 ───────────────────
def test_pending_exclusion_with_a_new_measure_is_not_taken_by_p1():
    pending = {"kind": "slot", "resume": {"asked_slots": ["시점"]}}
    plan, parsed = classify("2024년 부산 빼고 사망자수는?", pending=pending)
    assert plan is None and parsed.residual == ["사망자수"] and parsed.exclusions       # R0·보충 답변으로도 흘리지 않는다
    plain, _ = classify("2024년 부산 빼고", pending=pending)
    assert (plain.rule, ops(plain)) == ("P1", {"시점": ("replace", ["2024년"]), "지역": ("remove", ["부산광역시"])})


def test_pending_year_and_removal_without_new_measure_fills_the_year_and_removes(dialog, monkeypatch):
    install_chat(monkeypatch, lambda q: None)
    pending_slot_dialog(dialog)
    reply = dialog.send("2024년 부산 빼고")
    info = reply["conversation"]
    assert (info["by"], reply["status"]) == ("pending", "ok") and info["last_ok_advanced"]
    assert dialog.saved("last_ok")["analysis_state"]["raw_slots"]["지역"] == ["인천광역시"]
    assert dialog.saved("last_ok")["analysis_state"]["raw_slots"]["시점"] == ["2024년"]
    assert dialog.saved_view_regions() == {"인천"}


def test_pending_exclusion_with_a_new_measure_goes_to_the_classifier_and_applies_the_exclusion(dialog, monkeypatch):
    seen = install_chat(monkeypatch, lambda q: {"action": "NEW", "completed_question": "2024년 인천 사망자수는?",
                                                "changed_slots": {}} if "부산 빼고 사망자수는" in q else None)
    pending_slot_dialog(dialog)
    seen.clear()
    reply = dialog.send("2024년 부산 빼고 사망자수는?")
    info = reply["conversation"]
    assert seen and (info["action"], info["by"]) == ("NEW", "hcx")
    assert info["completed_question"] == "2024년 인천 사망자수는?"
    assert dialog.saved_view_regions() == {"인천"} and dialog.saved("last_ok")["analysis_state"]["raw_slots"]["지표"] == ["사망자수"]


def test_new_plan_that_ignores_the_confirmed_exclusion_is_rejected(dialog, monkeypatch):
    calls = install_chat(monkeypatch, lambda q: {"action": "NEW", "completed_question": "2024년 부산 인천 사망자수는?",
                                                 "changed_slots": {}} if "부산 빼고 사망자수는" in q else None)   # 부산이 남음
    pending_slot_dialog(dialog)
    calls.clear()
    qa_calls = len(dialog.data.qa_calls)
    reply = dialog.send("2024년 부산 빼고 사망자수는?")
    assert len(calls) == 2 and "EXCLUSION_NOT_APPLIED:지역=부산광역시" in calls[1]
    assert reply["conversation"]["action"] == "CLARIFY" and len(dialog.data.qa_calls) == qa_calls


# ── 리뷰 2: 제외어는 같은 슬롯 값 목록 전체에 걸린다 ──────────────────
LIST3 = ["부산광역시", "인천광역시", "대구광역시"]


def test_exclusion_applies_to_the_whole_connected_value_list():
    plan, parsed = classify("부산, 인천 빼고 대구만", last_ok(LIST3))
    assert ops(plan) == {"지역": ("replace", ["대구광역시"])}                      # [부산, 대구] 가 되던 결함
    assert [e.value for e in parsed.exclusions] == ["부산광역시", "인천광역시"] and parsed.residual == []
    plan, _ = classify("부산과 인천 빼고", last_ok(LIST3))
    assert ops(plan) == {"지역": ("remove", ["부산광역시", "인천광역시"])}
    plan, _ = classify("부산 그리고 인천 제외하고 대구만", last_ok(LIST3))
    assert ops(plan) == {"지역": ("replace", ["대구광역시"])}
    plan, _ = classify("부산·인천 말고 대구", last_ok(LIST3))
    assert ops(plan) == {"지역": ("replace", ["대구광역시"])}


def test_list_scope_stops_at_other_words_and_other_slots():
    _, parsed = classify("서울 유지하고 부산 빼고", last_ok(LIST3))
    assert [e.value for e in parsed.exclusions] == ["부산광역시"]                  # 별도 행동 표현에서 확장을 멈춘다
    _, parsed = classify("서울 2020년 부산 빼고", last_ok(LIST3))
    assert [e.value for e in parsed.exclusions] == ["부산광역시"]                  # 다른 슬롯에서 멈춘다


def test_ambiguous_list_scope_asks_before_any_lookup():
    plan, _ = classify("부산 인천 빼고", last_ok(LIST3))                          # 접속어 없이 나열 → 어디까지 제외인지 모호
    assert (plan.action, plan.by) == ("CLARIFY", "rule")


def test_removing_the_whole_connected_list_from_the_state():
    state = last_ok(LIST3)["analysis_state"]
    new, codes = refilter_state(state, {"지역": SlotChange(op="remove", values=["부산광역시", "인천광역시"])})
    assert codes == [] and new["raw_slots"]["지역"] == ["대구광역시"]
    only_two = last_ok(BP)["analysis_state"]
    assert refilter_state(only_two, {"지역": SlotChange(op="remove", values=BP)})[1] == ["REMOVE_ALL:지역"]


def test_dialog_list_exclusion_keeps_only_the_remaining_region(dialog):
    dialog.send("2023년 부산 인천 대구 출생아수")
    first = dialog.send("부산, 인천 빼고 대구만")
    assert first["conversation"]["by"] == "rule" and first["conversation"]["completed_question"] == "2023년 대구 출생아수"
    assert dialog.saved_view_regions() == {"대구"}


def test_dialog_remove_two_regions_from_a_list_of_three(dialog):
    dialog.send("2023년 부산 인천 대구 출생아수")
    reply = dialog.send("부산과 인천 빼고")
    assert reply["conversation"]["completed_question"] == "2023년 대구 출생아수"
    assert dialog.saved_view_regions() == {"대구"}


# ── 리뷰 3: 대기 상태를 바꾸기 직전의 공통 대조 ───────────────────────
def _pending_check(question, plan):
    from backend.agent.conversation.validate import check_pending_change
    _, parsed = classify(question)
    base = {"raw_slots": {"시점": [], "지역": list(BP), "지표": ["출생아수"]}}
    return check_pending_change(plan, parsed, base)


def test_pending_change_check_requires_grounding_in_the_users_input():
    remove = refilter(지역=SlotChange(op="remove", values=["부산광역시"]))
    assert _pending_check("부산 빼고", remove) == []
    assert _pending_check("부산 쪽에서는 좀 배제해줘", remove)[0].startswith("UNEXPLAINED_TOKEN")
    assert "EXCLUSION_UNCONFIRMED:지역" in _pending_check("인천 빼고", remove)       # 제외 표현은 있으나 대상이 다름
    assert "EXCLUSION_MISMATCH:지역=인천광역시" in _pending_check("인천 빼고", remove)
    assert _pending_check("부산 빼고 사망자수는?", remove) == ["UNEXPLAINED_TOKEN:사망자수"]
    absent = refilter(지역=SlotChange(op="remove", values=["대구광역시"]))
    assert "REMOVE_ABSENT:지역=대구광역시" in _pending_check("대구 빼고", absent)


def test_the_check_does_not_depend_on_which_model_produced_the_plan():
    """HCX 든 GPT 든 같은 사용자 입력·같은 계획이면 같은 판정 — 모델 이름이 입력에 없다"""
    import inspect

    from backend.agent.conversation.validate import check_pending_change
    assert list(inspect.signature(check_pending_change).parameters) == ["plan", "parsed", "base_state"]
    remove = TurnPlan(action="NEW", by="hcx", changed_slots={"지역": SlotChange(op="remove", values=["부산광역시"])})
    gpt_like = remove.model_copy(update={"reason": "gpt"})
    assert _pending_check("부산 쪽에서는 좀 배제해줘", remove) == _pending_check("부산 쪽에서는 좀 배제해줘", gpt_like)


def test_new_plan_for_a_pending_exclusion_without_completed_question_is_rejected():
    plan = TurnPlan(action="NEW", by="hcx")
    _, parsed = classify("2024년 부산 빼고 사망자수는?")
    assert validate(plan, [], None, exclusions=parsed.exclusions) == ["EXCLUSION_NOT_APPLIED:지역=부산광역시"]
    ok = TurnPlan(action="NEW", by="hcx", completed_question="2024년 인천 사망자수는?")
    assert validate(ok, [], None, exclusions=parsed.exclusions) == []


def test_pending_supplement_plan_with_a_new_measure_does_not_drop_the_confirmed_exclusion(dialog, monkeypatch):
    """answers_pending + 시점 replace 만 내고 제외·새 지표는 무시한 계획 — 제외를 잃은 채 NEW 로 실행하지 않고 대기를 유지한다"""
    plan = {"action": "NEW", "answers_pending": True, "changed_slots": {"시점": {"op": "replace", "values": ["2024년"]}}}
    install_chat(monkeypatch, lambda q: plan if "부산 빼고 사망자수는" in q else None)
    first = pending_slot_dialog(dialog)
    qa_calls = len(dialog.data.qa_calls)
    reply = dialog.send("2024년 부산 빼고 사망자수는?")
    assert reply["conversation"]["by"] == "pending" and len(dialog.data.qa_calls) == qa_calls
    assert dialog.saved("pending")["pending_id"] == first["pending_id"] and pending_regions(dialog) == BP


# ── [KOS-68] 값 나열 + 교체 표지 ────────────────────────────────
@pytest.mark.parametrize("question,slot,values", [
    ("대구랑 제주만", "지역", ["대구광역시", "제주특별자치도"]),
    ("서울이랑 부산만", "지역", ["서울특별시", "부산광역시"]),
    ("서울하고 부산만 보여줘", "지역", ["서울특별시", "부산광역시"]),
    ("서울과 부산만", "지역", ["서울특별시", "부산광역시"]),
    ("대구랑 제주로 바꿔줘", "지역", ["대구광역시", "제주특별자치도"]),
    ("대구랑 제주는?", "지역", ["대구광역시", "제주특별자치도"]),
    ("2020년과 2024년만", "시점", ["2020년", "2024년"]),
    ("남자하고 여자만", "성별", ["남자", "여자"]),
])
def test_enumeration_with_replace_mark_is_replace(question, slot, values):
    plan, _ = classify(question)
    assert (plan.action, plan.rule) == ("REFILTER", "R2")
    assert ops(plan) == {slot: ("replace", values)}


@pytest.mark.parametrize("question,op", [
    ("서울이랑 부산도", "add"), ("서울이랑", "add"), ("대구랑 제주", "add"),       # 끝 표지가 교체 표지가 아님
    ("서울도 부산만", "add"), ("대구까지 제주만", "add"),                          # 추가·교체 표지 충돌 — 기존 동작
    ("서울, 부산만", "replace"), ("서울은", "replace"),
])
def test_enumeration_controls_keep_existing_op(question, op):
    plan, _ = classify(question)
    assert plan.rule == "R2" and plan.changed_slots["지역"].op == op


def test_exclusion_with_enumerated_kept_values_is_replace():
    plan, _ = classify("부산 빼고 대구랑 제주만")
    assert plan.action == "REFILTER" and ops(plan) == {"지역": ("replace", ["대구광역시", "제주특별자치도"])}
    plan, _ = classify("부산 빼고 대구도")                                          # 제거 + 추가는 기존대로 확인
    assert plan.action == "CLARIFY"


def test_reported_four_turn_flow_ends_with_enumerated_regions_only():
    years = [str(y) for y in range(2015, 2025)]
    state = {"raw_slots": {"시점": years, "지역": ["전국"], "지표": ["인구"], "비교축": ["연도"]}, "sub_slots": [],
             "intents": ["추이"], "sub_intents": [], "bundle": {"intent": "추이", "rewritten": "최근 10년 전국 인구", "sub_questions": []}}
    for q, regions in [("서울도", ["전국", "서울특별시"]), ("부산은?", ["부산광역시"]),
                       ("대구랑 제주만", ["대구광역시", "제주특별자치도"])]:
        lo = {"selected": [{"x": 1}], "completed_question": "q", "turn_no": 1, "analysis_state": state}
        plan, _ = classify(q, lo)
        assert plan.rule == "R2", q
        state, codes = refilter_state(state, plan.changed_slots)
        assert codes == [] and state["raw_slots"]["지역"] == regions, (q, state["raw_slots"]["지역"])
