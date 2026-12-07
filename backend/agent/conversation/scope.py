"""[NEW 19차] 하위 질문이 여럿인 상태에서 국적 변경의 적용 범위를 정한다 (HCX 없이, 규칙만)

  예) 기준 "2025년 서울의 중국 국적 인구와 부산의 전체 가구 수" → sub_slots = [서울·인구·국적 중국, 부산·가구]
    "서울 인구를 베트남 국적과도 비교해줘"                  → scope [0]       (질문이 하위 질문을 지목)
    "서울 인구와 부산 가구 수를 둘 다 중국·베트남 국적별로"   → scope [0, 1]    (둘 다 지목)
    "베트남도 같이 비교해줘"                                → 확인            (지목 없음 + 국적이 일부 하위 질문에만)

  순서: 지목 → 전체 표지(둘 다·모두·전부·각각, R5 제외) → 기준 상태에서 국적이 모든 하위 질문에 있음(전체) → 확인
  범위는 SlotChange.scope 에 담아 실행(state.refilter_state)과 국적 누락 검증(actions.nationality_missing)이 함께 쓴다
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from backend.schemas.conversation import SlotChange

SCOPED_SLOTS = ("국적",)
DIMS = ("시점", "지역", "지표", "대상")
# R5 질문의 '모두·다 같이' 는 값(이력)을 합치라는 뜻이라 범위 표지로 쓰지 않는다 (resolve 의 merge 인자)
ALL_RE = re.compile(r"둘\s*다|모두|전부|각각|양쪽")
ALL_OPTION = "scope-all"


@dataclass
class ScopeResult:
    changes: dict[str, SlotChange]
    ambiguous: bool = False
    options: list[dict] = field(default_factory=list)      # [{id, label, scope}] — ambiguous 일 때만


def _norm(slot: str, v) -> str:
    from backend.agent.conversation.values import normalize_value
    return normalize_value(slot, v) if slot in ("시점", "지역") else re.sub(r"\s+", "", str(v))


def _values(sub: dict, dim: str) -> set[str]:
    return {_norm(dim, v) for v in (sub or {}).get(dim) or []}


def targeted(question: str, subs: list[dict]) -> list[int]:
    """질문이 지목한 하위 질문 번호. 하위 질문끼리 값이 다른 차원만 지목어로 본다.
    하위 질문 i 는 '질문이 언급한 차원마다 i 의 값이 언급 값에 들고, 언급한 차원이 하나 이상' 일 때 지목된다"""
    from backend.agent.conversation.rules import parse
    surf = parse(question).slots()
    squashed = re.sub(r"\s+", "", question or "")
    mentioned: dict[str, set[str]] = {}
    for dim in DIMS:
        per = [_values(s, dim) for s in subs]
        if len({frozenset(v) for v in per}) < 2:          # 모든 하위 질문이 같은 값 — 지목어가 아님
            continue
        if dim in ("시점", "지역"):
            got = {_norm(dim, v) for v in surf.get(dim) or []} & set().union(*per)
        else:
            got = {v for v in set().union(*per) if v and v in squashed}
        if got:
            mentioned[dim] = got
    if not mentioned:
        return []
    return [i for i, s in enumerate(subs) if all(_values(s, d) & vals for d, vals in mentioned.items())]


def label_of(sub: dict, subs: list[dict], i: int) -> str:
    from backend.agent.conversation.rules import _disp
    parts = []
    for dim in DIMS:
        if len({frozenset(_values(s, dim)) for s in subs}) < 2:
            continue
        vals = [str(v) for v in (sub or {}).get(dim) or []]
        parts.append("·".join(_disp(dim, v) if dim in ("시점", "지역") else v for v in vals))
    return " ".join(p for p in parts if p) or f"{i + 1}번째 질문"


def resolve(changes: dict[str, SlotChange], state: dict | None, question: str, *, merge: bool = False) -> ScopeResult:
    subs = [dict(s or {}) for s in (state or {}).get("sub_slots") or []]
    out = dict(changes)
    slots = [s for s in SCOPED_SLOTS if s in changes and changes[s].scope is None]
    if len(subs) < 2 or not slots:
        return ScopeResult(out)
    picked = targeted(question, subs)
    for slot in slots:
        if picked:
            scope = picked
        elif not merge and ALL_RE.search(question or ""):
            scope = list(range(len(subs)))
        elif all(s.get(slot) for s in subs):              # 이전 대화가 모든 하위 질문에 이 조건을 두었다
            scope = None
        else:
            opts = [{"id": f"scope-{i}", "label": label_of(s, subs, i), "scope": [i]} for i, s in enumerate(subs)]
            opts.append({"id": ALL_OPTION, "label": "모두", "scope": list(range(len(subs)))})
            return ScopeResult(out, ambiguous=True, options=opts)
        out[slot] = changes[slot].model_copy(update={"scope": scope})
    return ScopeResult(out)
