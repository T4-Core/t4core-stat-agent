"""[NEW] 판별 결과 서버 검증 (KOS-63) — LLM 출력은 후보일 뿐, 실행 전에 여기서 확인한다

  validate(plan, parsed, last_ok) → 실패 코드 목록 (비면 통과)
"""
from __future__ import annotations

import re

from backend.agent.conversation.chart_norm import normalize, phrase_of
from backend.schemas.conversation import TurnPlan

ACTIONS = ("NEW", "REFILTER", "RECHART", "CLARIFY")
SLOT_KEYS = ("시점", "지역", "성별", "연령", "국적", "조건", "대상", "지표")
MEASURE = ("대상", "지표")


def _value_ok(slot, v) -> bool:
    from backend.rag.query_analyzer.extract import SEX, SIDO
    v = str(v).strip()
    if not v:
        return False
    if slot == "시점":
        return bool(re.fullmatch(r"(?:19|20)\d{2}(?:년)?(?:\s*\d{1,2}월)?", v))
    if slot == "지역":
        return v in SIDO or any(v in names for names in SIDO.values())
    if slot == "성별":
        return v in SEX or any(v in names for names in SEX.values())
    return True


def _sub_values_differ(state: dict, slot: str) -> bool:
    subs = (state or {}).get("sub_slots") or []
    vals = {tuple(sorted(map(str, (s or {}).get(slot) or []))) for s in subs if (s or {}).get(slot)}
    return len(vals) > 1


def validate(plan: TurnPlan, residual: list[str], last_ok: dict | None, question: str | None = None) -> list[str]:
    """question 을 주면 RECHART 가 질문의 실제 차트 표현에 근거하는지도 본다
    ('성별도 나눠서 보여줘' 를 HCX 가 누적 막대 RECHART 로 읽은 사례 — 분류 축 추가는 차트 변경이 아님)"""
    errs = []
    if plan.action not in ACTIONS:
        return ["BAD_ACTION"]
    for slot, ch in plan.changed_slots.items():
        if slot not in SLOT_KEYS:
            errs.append(f"UNKNOWN_SLOT:{slot}")
            continue
        errs += [f"UNKNOWN_VALUE:{slot}={v}" for v in ch.values if not _value_ok(slot, v)]
    if plan.action == "REFILTER":
        if any(s in plan.changed_slots for s in MEASURE):
            errs.append("MEASURE_CHANGED")
        if not (last_ok or {}).get("selected"):
            errs.append("NO_TABLE")
        state = (last_ok or {}).get("analysis_state") or {}
        errs += ["AMBIGUOUS_UNIT" for s, ch in plan.changed_slots.items()
                 if ch.op == "replace" and _sub_values_differ(state, s)][:1]
        explained = " ".join(v for ch in plan.changed_slots.values() for v in [*ch.values, *ch.surfaces])
        if any(t not in explained for t in residual):
            errs.append("UNEXPLAINED_TOKEN")
        if not plan.changed_slots:
            errs.append("NO_CHANGE")
    if plan.action == "RECHART":
        if plan.chart is None or not phrase_of(plan.chart.target):
            errs.append("UNKNOWN_CHART")
        if not (last_ok or {}).get("selected"):
            errs.append("NO_RESTORE")
        if plan.changed_slots:
            errs.append("RECHART_WITH_SLOTS")
        if question is not None:
            said = normalize(question)
            if said is None:
                errs.append("NO_CHART_IN_QUESTION")
            elif plan.chart is not None and said.target != plan.chart.target:
                errs.append(f"CHART_MISMATCH:{said.target}")
    if plan.action == "CLARIFY" and not plan.clarify:
        errs.append("NO_CLARIFY_QUESTION")
    return errs
