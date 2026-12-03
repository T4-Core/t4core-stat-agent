"""[NEW] 턴 판별 규칙 (KOS-63) — HCX 없이 정할 수 있는 경우만

원칙: 무엇인지 모르는 내용이 남아 있으면 규칙으로 판별하지 않는다.
  잔여 토큰 = 질문에서 슬롯 표면(시점·지역·성별·연령) · 차트 표현 · 이어짐 표지 · 행동어 · 조사를 뺀 뒤 남는 내용어

  R0  last_ok 없음                                         → NEW
  P0  pending 있음 + 보충 답변                              → pending 이어서 (supplement)
  R1  차트 표현 + 슬롯 값 없음 + 잔여 토큰 없음               → RECHART
  R2  슬롯 값 1~2개 + 잔여 토큰 없음 + 이어짐 표지            → REFILTER
  R3  슬롯·차트 없음 + 잔여 토큰이 모두 측정 사전에 접지        → NEW (조각 질문 그대로)
  그 외 → None (HCX)
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from backend.agent.conversation.chart_norm import chart_spans_re, normalize
from backend.schemas.conversation import SlotChange, TurnPlan

SLOTS = ("시점", "지역", "성별", "연령")
ADD_MARKS = ("도", "랑", "이랑", "과", "와", "까지", "하고")
REPLACE_MARKS = ("만", "대신", "은", "는", "으로", "로")
LEADS = ("그럼", "그러면", "그리고", "또", "이번엔", "이번에는")
# A grouping and a calculation describe how to view a measure, rather than naming one.
GROUPING_WORDS = {"연령별", "나이별", "성별", "지역별", "시도별", "연도별", "월별"}
CALCULATION_WORDS = {"비율", "비중", "구성비", "평균", "합계", "추이", "분포", "비교"}
STOP = {"보여줘", "알려줘", "보여", "알려", "줘", "주세요", "해줘", "바꿔", "바꿔줘", "말고", "그려줘", "그려", "어때",
        "어떄", "궁금해", "다시", "한번", "좀", "것", "거", "건", "경우", "기준", "때", "말이야", "해", "해봐", "보면", "볼래",
        "줄래", "대신", "아니고", *LEADS}
PARTICLES = r"(?:이랑|에서|까지|으로|하고|이고|는요|은요|도요|만요|이요|은|는|이|가|을|를|도|만|로|랑|과|와|의|에|요)$"


@dataclass
class Surface:
    slot: str
    value: str
    text: str
    start: int
    end: int
    mark: str = ""


@dataclass
class Parsed:
    question: str
    surfaces: list[Surface] = field(default_factory=list)
    residual: list[str] = field(default_factory=list)
    chart: object = None
    lead: bool = False

    def slots(self) -> dict[str, list[str]]:
        out: dict[str, list[str]] = {}
        for s in self.surfaces:
            out.setdefault(s.slot, [])
            if s.value not in out[s.slot]:
                out[s.slot].append(s.value)
        return out


def _patterns():
    from backend.rag.query_analyzer.extract import SEX, SIDO
    pats = []
    for full, names in SIDO.items():
        for n in sorted({full, *names}, key=len, reverse=True):
            pats.append(("지역", full, n))
    for val, names in SEX.items():
        for n in names:
            pats.append(("성별", val, n))
    return sorted(pats, key=lambda p: len(p[2]), reverse=True)


YEAR_RE = re.compile(r"((?:19|20)\d{2})\s*년(?:도)?(?:\s*(\d{1,2})\s*월)?|(?<!\d)((?:19|20)\d{2})(?!\d)")
AGE_RE = re.compile(r"(\d{1,2})\s*(?:대|세(?:\s*이상|\s*이하)?)")


def _mark_after(q, end):
    rest = q[end:]
    for m in sorted(ADD_MARKS + REPLACE_MARKS, key=len, reverse=True):
        if rest.startswith(m):
            return m
    return ""


def parse(question: str) -> Parsed:
    q = question or ""
    taken = [False] * len(q)
    surfaces: list[Surface] = []

    def take(slot, value, s, e):
        if any(taken[s:e]):
            return
        for i in range(s, e):
            taken[i] = True
        surfaces.append(Surface(slot, value, q[s:e], s, e, _mark_after(q, e)))

    chart = normalize(q)
    if chart:
        for m in chart_spans_re().finditer(q):
            for i in range(m.start(), m.end()):
                taken[i] = True
    for m in YEAR_RE.finditer(q):
        y = m.group(1) or m.group(3)
        take("시점", f"{y}년" + (f" {int(m.group(2))}월" if m.group(2) else ""), m.start(), m.end())
    for m in AGE_RE.finditer(q):
        take("연령", m.group(0).replace(" ", ""), m.start(), m.end())
    for slot, value, name in _patterns():
        for m in re.finditer(re.escape(name), q):
            if slot == "성별" and m.start() > 0 and re.match(r"[가-힣]", q[m.start() - 1]):
                continue                     # '여자인구'의 일부가 아닌 독립 표현만 — 앞 글자가 붙어 있으면 건너뜀
            take(slot, value, m.start(), m.end())
    surfaces.sort(key=lambda s: s.start)
    rest = "".join(" " if taken[i] else ch for i, ch in enumerate(q))
    residual = []
    for tok in re.split(r"[\s,.?!·~]+", rest):
        t = tok
        for _ in range(3):
            t2 = re.sub(PARTICLES, "", t)
            if t2 == t:
                break
            t = t2
        if not t or t in STOP or tok in STOP:
            continue
        if re.fullmatch(r"[가-힣]{2,}|[A-Za-z]{2,}", t):
            residual.append(t)
    lead = any(re.search(rf"(?<![가-힣]){w}(?![가-힣])", q) for w in LEADS)
    return Parsed(q, surfaces, residual, chart, lead)


def op_of(surfaces: list[Surface]) -> str:
    marks = {s.mark for s in surfaces}
    return "add" if marks & set(ADD_MARKS) else "replace"


def changes_of(p: Parsed) -> dict[str, SlotChange]:
    out = {}
    for slot, vals in p.slots().items():
        ss = [s for s in p.surfaces if s.slot == slot]
        out[slot] = SlotChange(op=op_of(ss), values=vals, surfaces=[s.text for s in ss])
    return out


def grounded_measure(tokens: list[str]) -> bool:
    """잔여 토큰이 모두 지표·대상으로 접지되는가 (CSV 값 사전)"""
    if not tokens:
        return False
    try:
        from backend.core.settings import with_overrides
        from backend.rag.csv_index.store import load_index
        from backend.rag.query_analyzer.grounding import ground_slots
        from backend.rag.query_analyzer.lexicon import get_lexicon
        lex = get_lexicon(load_index(), with_overrides(None))
        g, _ = ground_slots({"지표": tokens}, lex)
        return all(x.get("grounded") and x.get("n_tables") for x in g.get("지표") or [])
    except Exception:  # noqa: BLE001 (색인이 없으면 규칙으로 정하지 않음 → HCX)
        return False


def supplement(p: Parsed, pending: dict | None) -> dict[str, list[str]] | None:
    """pending(kind=slot) 의 보충 답변이면 {슬롯: [값]} (묻던 슬롯과 맞는 값만, 잔여 토큰 없음)"""
    if not pending or pending.get("kind") != "slot" or p.residual or p.chart:
        return None
    asked = set((pending.get("resume") or {}).get("asked_slots") or [])
    got = p.slots()
    if not got or not asked or not set(got) <= asked | {"시점", "지역"}:
        return None
    return {k: [v.removesuffix("년") if k == "시점" else v for v in vals] for k, vals in got.items()}


def classify(question: str, last_ok: dict | None, pending: dict | None = None,
             grounded=grounded_measure, *, today=None) -> tuple[TurnPlan | None, Parsed]:
    from datetime import date
    from backend.rag.query_analyzer.extract import RECENT_SPAN_RE, resolve_relative_time
    normalized = question
    if RECENT_SPAN_RE.search(question):
        reference = date.fromisoformat(today) if isinstance(today, str) else today
        normalized, _ = resolve_relative_time(question, reference)
    p = parse(normalized)
    if pending and (sup := supplement(p, pending)) is not None:
        return TurnPlan(action="NEW", by="pending", rule="P0", answers_pending=True,
                        changed_slots={k: SlotChange(op="replace", values=v) for k, v in sup.items()},
                        reason="확인 대기 중인 질문의 보충 답변"), p
    if not last_ok:
        return TurnPlan(action="NEW", by="rule", rule="R0", reason="이전 성공 턴 없음"), p
    slots = p.slots()
    if p.chart and not slots and not p.residual:
        return TurnPlan(action="RECHART", by="rule", rule="R1", chart=p.chart, reason="차트 표현만 있음"), p
    has_mark = normalized != question or p.lead or any(s.mark for s in p.surfaces)
    if not p.chart and 1 <= len(slots) <= 2 and not p.residual and has_mark:
        return TurnPlan(action="REFILTER", by="rule", rule="R2", changed_slots=changes_of(p),
                        reason="조건만 바뀜"), p
    axis_only = bool(p.residual) and set(p.residual) <= GROUPING_WORDS | CALCULATION_WORDS
    if not slots and not p.chart and p.residual and not axis_only and grounded(p.residual):
        return TurnPlan(action="NEW", by="rule", rule="R3", reason=f"측정어 변경: {p.residual}"), p
    return None, p
