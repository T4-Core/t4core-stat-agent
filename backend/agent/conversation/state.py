"""[NEW] 분석 상태 갱신 · 응답 → TurnState (KOS-63)

  refilter_state(prev_state, changes) → (새 AnalysisState, 실패 코드)   순수 함수
  turn_state_from(out, …)             → TurnState dict (복원 좌표 · identity · fingerprint)
  promotable(out)                     → last_ok 로 승격할 수 있는 성공인지
"""
from __future__ import annotations

import copy
import hashlib
import json

from backend.schemas.conversation import SlotChange

COUNT_INTENT_SLOTS = ("지역", "성별", "국적")


def _merge(old, ch: SlotChange):
    old = [str(v) for v in (old or [])]
    new = [str(v) for v in ch.values]
    return list(dict.fromkeys(old + new)) if ch.op == "add" else list(dict.fromkeys(new))


def _apply(slot: str, old, ch: SlotChange, base: dict | None = None) -> tuple[list[str] | None, str | None]:
    """한 슬롯에 연산 하나 적용 → (새 값 목록, 오류 코드). remove 는 정규화한 값의 차집합이고 기존 순서를 유지한다"""
    if ch.op != "remove":
        return _merge(old, ch), None
    from backend.agent.conversation.validate import check_remove
    code = check_remove(slot, ch, {slot: old})
    if code:
        return None, code
    from backend.agent.conversation.values import normalize_value
    gone = {normalize_value(slot, v) for v in ch.values}
    return [str(v) for v in old if normalize_value(slot, v) not in gone], None


def _intent(intent, slots_before, slots_after):
    """의도 갱신표: 조건 값 개수가 바뀐 경우만. 순위·구성비·증감은 그대로"""
    if intent not in (None, "값 조회", "비교", "추이"):
        return intent
    n = {k: len(slots_after.get(k) or []) for k in (*COUNT_INTENT_SLOTS, "시점")}
    b = {k: len(slots_before.get(k) or []) for k in (*COUNT_INTENT_SLOTS, "시점")}
    if intent in (None, "값 조회"):
        if any(n[k] >= 2 > b[k] for k in COUNT_INTENT_SLOTS):
            return "비교"
        if n["시점"] >= 3 > b["시점"]:
            return "추이"
    if intent == "비교" and any(b[k] >= 2 and n[k] == 1 for k in COUNT_INTENT_SLOTS):
        return "값 조회"
    return intent


def refresh_bundle(state: dict) -> dict:
    """슬롯을 고친 분석 상태 → 재작성 문장 · filters · sub_filters 를 같은 슬롯으로 다시 (재작성 HCX 없음)"""
    from backend.rag.query_analyzer.analyze import refresh_rewritten
    from backend.rag.query_analyzer.rewrite import to_filters
    st = refresh_rewritten(copy.deepcopy(state), state.get("raw_slots") or {})
    b = dict(st["bundle"])
    b["filters"] = to_filters(st.get("raw_slots") or {})
    if st.get("sub_slots"):
        b["sub_filters"] = [to_filters(s) or {} for s in st["sub_slots"]]
    st["bundle"] = b
    return st


def refilter_state(prev_state: dict, changes: dict[str, SlotChange]) -> tuple[dict, list[str]]:
    from backend.rag.query_analyzer.analyze import refresh_rewritten
    from backend.rag.query_analyzer.rewrite import to_filters
    st = copy.deepcopy(prev_state or {})
    raw0 = st.get("raw_slots") or {}
    raw = {k: list(v) for k, v in raw0.items()}
    subs0 = st.get("sub_slots") or []
    subs = [dict(s or {}) for s in subs0]
    for slot, ch in changes.items():
        merged, code = _apply(slot, raw.get(slot), ch)
        if code:                           # 제거 기준 없음 · 제거 대상 없음 · 빈 결과 · 지원하지 않는 슬롯
            return prev_state, [code]
        raw[slot] = merged
        # [NEW 19차] 범위가 있으면 그 하위 슬롯에만 적용한다 (scope.resolve 가 정함, None = 전체)
        # [CHANGED 19차] 이전: 모든 하위 슬롯 대상 — have = [s.get(slot) for s in subs if s.get(slot)]
        idx = range(len(subs)) if ch.scope is None else [i for i in ch.scope if 0 <= i < len(subs)]
        targets = [subs[i] for i in idx]
        have = [s.get(slot) for s in targets if s.get(slot)]
        distinct = {tuple(map(str, v)) for v in have}
        if have and len(distinct) > 1 and ch.op in ("replace", "remove"):
            return prev_state, ["AMBIGUOUS_UNIT"]
        for s in targets:                  # 같은 값 · 짝지어 나뉜 add · 조건 추가 모두 범위 안 하위 슬롯에
            if ch.op == "remove" and not s.get(slot):
                continue                   # 그 슬롯이 없는 하위 단위는 뺄 것이 없다
            s[slot], code = _apply(slot, s.get(slot), ch)
            if code:
                return prev_state, [code]
    intents = list(st.get("intents") or [])
    first = intents[0] if intents else (st.get("bundle") or {}).get("intent")
    new_first = _intent(first, raw0, raw)
    if new_first == "추이" and "연도" not in (raw.get("비교축") or []):
        raw["비교축"] = list(raw.get("비교축") or []) + ["연도"]
    intents = [new_first, *intents[1:]] if intents else ([new_first] if new_first else [])
    sub_intents = [(_intent(it, s0, s) if it else it) for it, s0, s in
                   zip(st.get("sub_intents") or [None] * len(subs), subs0, subs)]
    st.update(raw_slots=raw, sub_slots=subs, intents=intents, sub_intents=sub_intents or st.get("sub_intents") or [])
    st = refresh_rewritten(st, raw)
    b = dict(st["bundle"])
    b["intent"] = new_first
    b["filters"] = to_filters(raw)
    if subs:
        b["sub_filters"] = [to_filters(s) or {} for s in subs]
    st["bundle"] = b
    return st, []


# ── 응답 → TurnState ─────────────────────────────────────────────
def _sha1(obj) -> str:
    return hashlib.sha1(json.dumps(obj, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()


def fingerprint(record: dict) -> str:
    t = record.get("table") or {}
    return _sha1([t.get("columns"), t.get("rows")])


def kind_of(record: dict) -> str:
    return str(record.get("id") or "").split("::")[-1]


def identity(record: dict, unit: dict) -> str:
    """순위와 무관하게 같은 View 인지 — (단위, 역할, 종류, 표, 생성 필터)"""
    f = {k: v for k, v in (unit.get("filters") or {}).items() if k != "원문표현"}
    tbl = (record.get("source") or {}).get("tbl_id")
    return _sha1([unit.get("unit_id"), f.get("역할"), kind_of(record), tbl, f])


def measure_sig(filters: dict | None) -> str:
    f = filters or {}
    return _sha1(sorted(map(str, (f.get("지표") or []) + (f.get("대상") or []))))


def promotable(out: dict) -> tuple[bool, str]:
    if out.get("status") != "ok":
        return False, f"status={out.get('status')}"
    if not out.get("records"):
        return False, "records 없음"
    mods = out.get("modules")
    if mods is not None:
        if not mods.get("answer"):
            return False, "모듈 6 답변 없음"
        if (mods.get("qa") or {}).get("stopped_at"):
            return False, f"QA 중단 ({mods['qa']['stopped_at']})"
    elif not (out.get("result") or {}).get("answer"):
        return False, "답변 없음"
    return True, ""


def turn_state_from(out: dict, *, conversation_id, turn_no, question, completed_question, plan, recorder_calls,
                    decision, chart_request=None) -> dict:
    vs = out.get("views") or {}
    analysis = out.get("analysis") or {}
    units, selected, choices = [], [], []
    by_rec = {v["record"]["id"]: u for u in vs.get("units") or [] for v in u.get("views") or []}
    cand_of = {}
    for i, u in enumerate(vs.get("units") or []):
        key = recorder_calls[i][0] if i < len(recorder_calls) else ("main" if u["unit_id"] == "main" else u["unit_id"])
        units.append({"unit_id": u["unit_id"], "search_unit_key": key, "role": (u.get("filters") or {}).get("역할"),
                      "index": i, "measure_sig": measure_sig(u.get("filters")), "filters": u.get("filters")})
        for c in u.get("candidates") or []:
            cand_of[(u["unit_id"], c["tbl_id"])] = {k: c.get(k) for k in ("rank", "tbl_id", "tbl_nm", "survey_nm",
                                                                        "unmet", "cover", "score")}
        sel = u.get("selected") or {}
        if sel.get("option_id"):
            opt = next((o for o in (u.get("conflict") or {}).get("options") or [] if o["option_id"] == sel["option_id"]), {})
            choices.append({"unit_id": u["unit_id"], "option_tbl_ids": opt.get("tbl_ids") or [],
                            "auto": bool(sel.get("auto"))})
    stitched = False
    for r in vs.get("records") or []:
        u = by_rec.get(r["id"])
        if u is None:                       # 이어붙인 View · 선택으로 다시 만든 View
            stitched = stitched or bool(r.get("stitch"))
            continue
        tbl = (r.get("source") or {}).get("tbl_id")
        selected.append({"record_id": r["id"], "unit_id": u["unit_id"], "rank": (r.get("match") or {}).get("rank"),
                         "kind": kind_of(r), "role": (u.get("filters") or {}).get("역할"), "tbl_ids": [tbl],
                         "source": {**(r.get("source") or {}), "tbl_nm": (cand_of.get((u["unit_id"], tbl)) or {}).get("tbl_nm")},
                         "identity": identity(r, u), "fingerprint": fingerprint(r),
                         "candidate": cand_of.get((u["unit_id"], tbl)) or {"rank": 1, "tbl_id": tbl},
                         "selected": (r.get("match") or {}).get("selected", True) is not False})
    if any(u.get("stitched") for u in vs.get("units") or []):
        stitched = True
    vb = analysis.get("view_bundle") or vs.get("view_bundle") or {}
    return {"conversation_id": conversation_id, "turn_no": turn_no, "question": question,
            "completed_question": completed_question, "plan": plan,
            "query_id": vs.get("query_id") or vb.get("query_id") or analysis.get("query_id"),
            "analysis_state": analysis.get("state") or {}, "units": units, "selected": selected, "choices": choices,
            "decision": decision, "chart_plan": (out.get("modules") or {}).get("chart_plan"),
            "chart_request": chart_request, "stitched": stitched}
