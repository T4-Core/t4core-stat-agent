"""[NEW] 완성 질문 (KOS-63) — 이전 완성 질문의 문장을 그대로 두고 바뀐 조건의 표면만 바꾼다

  compose_question("2015년 전국 일반가구 중 아파트 가구 비중", {"시점": replace ["2020년"]})
      → "2020년 전국 일반가구 중 아파트 가구 비중"

재작성 문장(rewritten)으로 원 질문을 대신하지 않는다. original 은 모듈 2·3·6 · QA 가 읽고, 분모 관계(…중 … 비율) ·
'원값 그대로' · 지수 환산 같은 표현은 원문에만 있다.
검증: (a) 완성 질문에서 다시 찾은 조건 = 병합 조건 (b) 바뀐 표면을 뺀 나머지 = 이전 완성 질문의 나머지
"""
from __future__ import annotations

import re

from backend.agent.conversation.rules import parse
from backend.agent.conversation.values import normalize_value
from backend.schemas.conversation import SlotChange

JOIN_RE = r"(?:\s*(?:,|·|와|과|랑|이랑|및|그리고)\s*)"
_JOIN_BEFORE = re.compile(r"(?:\s*(?:,|·|와|과|랑|이랑|및|그리고)\s*)$")


def _norm_val(slot, v):
    return normalize_value(slot, v)


def _drop(text: str, start: int, end: int) -> str:
    """표면 하나를 지우고 인접 접속어를 정리한다 (부산, 인천 − 부산 → 인천 / 부산과 인천 − 인천 → 부산)"""
    m = re.match(JOIN_RE, text[end:])
    if m:
        end += m.end()
    elif (b := _JOIN_BEFORE.search(text[:start])):
        start = b.start()
    return text[:start] + text[end:]


def _short(slot, value, surface=None):
    if surface:
        return surface
    if slot == "지역":
        from backend.rag.query_analyzer.extract import SIDO
        names = SIDO.get(value) or []
        return names[-1] if names else value
    if slot == "시점":
        v = str(value)
        return v if v.endswith(("년", "월")) else f"{v}년"
    return str(value)


def _measure_pos(text, raw_slots) -> int | None:
    for k in ("대상", "지표"):
        for v in raw_slots.get(k) or []:
            i = text.find(str(v))
            if i >= 0:
                return i
    return None


def compose_question(prev: str, changes: dict[str, SlotChange], raw_slots: dict | None = None,
                     final: dict[str, list[str]] | None = None) -> str | None:
    """표면을 찾지 못하면 None (HCX 경로).
    final = 상태 갱신(refilter_state) 뒤 확정한 슬롯별 남은 값. remove 는 이 값에 없는 표면을 지운다 (KOS-65)"""
    text = prev
    for slot, ch in changes.items():
        if ch.op == "remove":
            keep = {_norm_val(slot, v) for v in final[slot]} if final and slot in final else None
            gone = {_norm_val(slot, v) for v in ch.values}
            victims = [s for s in parse(text).surfaces if s.slot == slot
                       and ((_norm_val(slot, s.value) not in keep) if keep is not None else (_norm_val(slot, s.value) in gone))]
            if not victims:
                return None
            for s in sorted(victims, key=lambda s: -s.start):
                text = _drop(text, s.start, s.end)
            continue
        news = [_short(slot, v, ch.surfaces[i] if i < len(ch.surfaces) else None) for i, v in enumerate(ch.values)]
        ss = [s for s in parse(text).surfaces if s.slot == slot]
        if ss:
            if ch.op == "add":
                last = ss[-1]
                text = text[:last.end] + ", " + ", ".join(news) + text[last.end:]
            else:
                first, last = ss[0], ss[-1]
                text = text[:first.start] + ", ".join(news) + text[last.end:]
            continue
        pos = _measure_pos(text, raw_slots or {})
        if pos is None:
            anchors = [s for s in parse(text).surfaces if s.slot in ("시점", "지역")]
            if not anchors:
                return None
            pos = anchors[-1].end
            text = text[:pos] + " " + " ".join(news) + text[pos:]
        else:
            text = text[:pos] + " ".join(news) + " " + text[pos:]
    return re.sub(r"\s+", " ", text).strip()


def _rest(text, slots):
    q = text
    for s in sorted([s for s in parse(text).surfaces if s.slot in slots], key=lambda s: -s.start):
        q = q[:s.start] + " " + q[s.end:]
    q = re.sub(JOIN_RE, " ", q)
    return re.sub(r"\s+", " ", q).strip()


def verify(prev: str, new: str, changes: dict[str, SlotChange], merged: dict[str, list[str]]) -> list[str]:
    errs = []
    got = parse(new).slots()
    for slot in changes:
        want = {_norm_val(slot, v) for v in merged.get(slot) or []}
        have = {_norm_val(slot, v) for v in got.get(slot) or []}
        if want and have != want:
            errs.append(f"COMPOSE_SLOT:{slot}")
    if _rest(prev, set(changes)) != _rest(new, set(changes)):
        errs.append("COMPOSE_REST")
    return errs
