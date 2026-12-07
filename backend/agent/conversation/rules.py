"""[NEW] 턴 판별 규칙 (KOS-63) — HCX 없이 정할 수 있는 경우만

원칙: 무엇인지 모르는 내용이 남아 있으면 규칙으로 판별하지 않는다.
  잔여 토큰 = 질문에서 슬롯 표면(시점·지역·성별·연령) · 차트 표현 · 이어짐 표지 · 행동어 · 조사를 뺀 뒤 남는 내용어

  R0  last_ok 없음                                         → NEW
  P0  pending 있음 + 보충 답변                              → pending 이어서 (supplement)
  R1  차트 표현 + 슬롯 값 없음 + 잔여 토큰 없음               → RECHART
  R2  슬롯 값 1~2개 + 잔여 토큰 없음 + 이어짐 표지            → REFILTER
  R3  슬롯·차트 없음 + 잔여 토큰이 모두 측정 사전에 접지        → NEW (조각 질문 그대로)
  P1  pending(slot) + 제외 표현                              → 대기 질문의 분석 상태에서 제외 (KOS-65)
  R6  참조 표현 + 연산어 + 슬롯·차트 없음                      → COMPUTE (직전 답변의 값으로 연산, KOS-66)
  R7  재서술어 + 슬롯·차트 없음                               → REPHRASE (직전 답변을 한 문장으로, KOS-66)
  그 외 → None (HCX)

제외 표현 (KOS-65): 값 표면 바로 뒤의 `빼고`·`제외하고`(pure) · `말고`·`대신`(swap) 을 그 값에 붙인다.
  부산 빼고                → remove [부산]
  부산은 빼고 인천만       → replace [인천]      (남길 값 K 에 `만`)
  부산 말고 / 대신 인천    → replace [인천]      (swap + K)
  부산 빼고 대구도 · 부산 말고 → 규칙이 정하지 않고 확인 질문 (한 슬롯에 제거와 추가를 함께 표현할 수 없다)
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from backend.agent.conversation.chart_norm import chart_spans_re, normalize
from backend.schemas.conversation import ClarifyInfo, RefSpec, SlotChange, TurnPlan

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
# [NEW KOS-65] 제외 표현: 값 표면 바로 뒤에서만 인식한다. 사이에 허용하는 것은 조사와 제한된 연결 표현(쪽은 좀 …)뿐이라
# 새 슬롯 표면을 가로질러 연결하지 않는다
_PURE = r"제외하고서?|제외해(?:줘|주세요)?|제외한|제외|빼고서?|빼(?:줘|주세요|봐)?"
_SWAP = r"말고|대신에?"
_FILLER = r"(?:\s*(?:쪽(?:은|이|을|도)?|부분(?:은|이|을)?|것(?:은|이|을)?|좀|그냥|전부|모두))*"
EXCL_RE = re.compile(rf"^(?:은|는|을|를|이|가|도)?{_FILLER}\s*(?P<word>{_PURE}|{_SWAP})(?![가-힣])")
SWAP_WORDS = ("말고", "대신", "대신에")
# 같은 슬롯의 값 목록(쉼표·와/과·랑·및·그리고로만 이어진 표면)에는 제외어가 목록 전체에 걸린다. 그 밖의 말이 끼면 끊는다
_JOIN_ONLY = re.compile(r"^\s*(?:,|·|와|과|랑|이랑|및|그리고)\s*$")
_OBJ = {"지역": "지역을", "시점": "연도를", "성별": "성별을", "연령": "연령을"}


@dataclass
class Surface:
    slot: str
    value: str
    text: str
    start: int
    end: int
    mark: str = ""
    excl: str = ""            # "" | "pure"(빼고·제외하고) | "swap"(말고·대신) — 이 표면이 제외 대상인지


@dataclass
class Exclusion:
    """확인된 제외 표현: 대상 슬롯·값·종류와 표현 구간(조사·연결 표현 포함). 서버 검증(validate)이 HCX 계획과 대조한다"""
    slot: str
    value: str
    kind: str                 # pure | swap
    word: str
    start: int
    end: int


@dataclass
class Parsed:
    question: str
    surfaces: list[Surface] = field(default_factory=list)
    residual: list[str] = field(default_factory=list)
    chart: object = None
    lead: bool = False
    exclusions: list[Exclusion] = field(default_factory=list)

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
    exclusions: list[Exclusion] = []
    for idx, sf in enumerate(surfaces):
        m = EXCL_RE.match(q[sf.end:])
        if not m or any(taken[sf.end:sf.end + m.end()]):
            continue
        word = m.group("word")
        kind = "swap" if word in SWAP_WORDS else "pure"
        group = [sf]                          # `부산, 인천 빼고` — 앞의 같은 슬롯 값도 접속어만으로 이어져 있으면 함께 제외
        for j in range(idx - 1, -1, -1):
            prev = surfaces[j]
            if prev.slot != sf.slot or prev.excl or not _JOIN_ONLY.match(q[prev.end:group[0].start]):
                break
            group.insert(0, prev)
        for g in group:
            g.excl = kind
            exclusions.append(Exclusion(g.slot, g.value, kind, word, g.start, sf.end + m.end()))
        for i in range(sf.end, sf.end + m.end()):
            taken[i] = True                   # 제외 표현은 잔여 토큰이 아니다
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
    return Parsed(q, surfaces, residual, chart, lead, exclusions)


def op_of(surfaces: list[Surface]) -> str:
    marks = {s.mark for s in surfaces}
    return "add" if marks & set(ADD_MARKS) else "replace"


def _values(ss: list[Surface]) -> list[str]:
    return list(dict.fromkeys(s.value for s in ss))


def slot_change(ss: list[Surface]) -> SlotChange | None:
    """한 슬롯의 표면들 → 연산. E = 제외 표현이 붙은 표면, K = 나머지(남길 값). 정할 수 없으면 None (확인 질문)

      E 없음                         기존 동작 (add · replace)
      pure,  K 없음                  remove E
      pure,  K 에 `만` (add 표지 없음) replace K          부산은 빼고 인천만
      swap,  K 있고 add 표지 없음      replace K          부산 말고 인천 · 부산 대신 인천
      그 밖                          None
    """
    e = [s for s in ss if s.excl]
    k = [s for s in ss if not s.excl]
    if not e:
        return SlotChange(op=op_of(ss), values=_values(ss), surfaces=[s.text for s in ss])
    kinds = {s.excl for s in e}
    has_add = any(s.mark in ADD_MARKS for s in k)
    if kinds == {"pure"}:
        if not k:
            return SlotChange(op="remove", values=_values(e), surfaces=[s.text for s in e])
        if not has_add and any(s.mark == "만" for s in k):
            return SlotChange(op="replace", values=_values(k), surfaces=[s.text for s in k])
        return None
    if kinds == {"swap"} and k and not has_add:
        return SlotChange(op="replace", values=_values(k), surfaces=[s.text for s in k])
    return None


def changes_of(p: Parsed) -> dict[str, SlotChange]:
    """결정할 수 있는 슬롯만 담는다. 제외 표현 때문에 정하지 못한 슬롯은 undecided_slots 가 알려 준다"""
    out = {}
    for slot in p.slots():
        ch = slot_change([s for s in p.surfaces if s.slot == slot])
        if ch is not None:
            out[slot] = ch
    return out


def undecided_slots(p: Parsed) -> list[str]:
    return [slot for slot in p.slots() if slot not in changes_of(p)]


def undecided_question(p: Parsed) -> str:
    """제거와 추가를 함께 말했거나(`부산 빼고 대구도`) 대체 값이 없는(`부산 말고`) 경우의 확인 문구"""
    slot = (undecided_slots(p) or [""])[0]
    obj = _OBJ.get(slot, "조건을")
    ss = [s for s in p.surfaces if s.slot == slot]
    if any(s.excl == "swap" for s in ss) and not [s for s in ss if not s.excl]:
        gone = ", ".join(s.text for s in ss if s.excl)
        return f"{gone} 대신 볼 {obj} 알려 주세요."
    return f"{obj} 빼면서 다른 값을 더하는 요청은 한 번에 처리하지 못해요. 남길 {obj} 알려 주세요."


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
    if not pending or pending.get("kind") != "slot" or p.residual or p.chart or p.exclusions:
        return None                          # 제외 표현은 값을 채우는 답이 아니다 (KOS-65: 부산을 채우던 P0 오동작 차단)
    asked = set((pending.get("resume") or {}).get("asked_slots") or [])
    got = p.slots()
    if not got or not asked or not set(got) <= asked | {"시점", "지역"}:
        return None
    return {k: [v.removesuffix("년") if k == "시점" else v for v in vals] for k, vals in got.items()}


def _exclusion_plan(p: Parsed, rule: str, by: str, reason: str) -> TurnPlan:
    """슬롯 변경 계획. 제외 표현 때문에 연산을 정할 수 없으면 추측하지 않고 확인 질문 (조회하지 않는다)"""
    changes = changes_of(p)
    if len(changes) == len(p.slots()):
        action = "NEW" if rule == "P1" else "REFILTER"
        return TurnPlan(action=action, by=by, rule=rule, changed_slots=changes, answers_pending=rule == "P1",
                        reason=reason)
    return TurnPlan(action="CLARIFY", by="rule", rule=rule, reason="제외 표현의 연산을 정할 수 없음",
                    clarify=ClarifyInfo(kind="choice", question=undecided_question(p)))


def classify(question: str, last_ok: dict | None, pending: dict | None = None,
             grounded=grounded_measure, *, today=None) -> tuple[TurnPlan | None, Parsed]:
    from datetime import date
    from backend.rag.query_analyzer.extract import RECENT_SPAN_RE, resolve_relative_time
    normalized = question
    if RECENT_SPAN_RE.search(question):
        reference = date.fromisoformat(today) if isinstance(today, str) else today
        normalized, _ = resolve_relative_time(question, reference)
    p = parse(normalized)
    if p.exclusions and pending and pending.get("kind") == "slot" and not p.chart:
        if p.residual:
            # 새 지표 등 설명되지 않은 표현이 함께 있다 — 대기 상태를 바꾸거나(P1) 새 질문(R0)으로 흘리지 않고 판별기에 맡긴다
            return None, p
        return _exclusion_plan(p, "P1", "pending", "확인 대기 중인 질문에서 제외"), p
    if pending and (sup := supplement(p, pending)) is not None:
        return TurnPlan(action="NEW", by="pending", rule="P0", answers_pending=True,
                        changed_slots={k: SlotChange(op="replace", values=v) for k, v in sup.items()},
                        reason="확인 대기 중인 질문의 보충 답변"), p
    if not last_ok:
        return TurnPlan(action="NEW", by="rule", rule="R0", reason="이전 성공 턴 없음"), p
    slots = p.slots()
    if p.chart and not slots and not p.residual:
        return TurnPlan(action="RECHART", by="rule", rule="R1", chart=p.chart, reason="차트 표현만 있음"), p
    has_mark = normalized != question or p.lead or any(s.mark for s in p.surfaces) or bool(p.exclusions)
    if not p.chart and 1 <= len(slots) <= 2 and not p.residual and has_mark:
        return _exclusion_plan(p, "R2", "rule", "조건만 바뀜"), p
    axis_only = bool(p.residual) and set(p.residual) <= GROUPING_WORDS | CALCULATION_WORDS
    if not slots and not p.chart and p.residual and not axis_only and grounded(p.residual):
        return TurnPlan(action="NEW", by="rule", rule="R3", reason=f"측정어 변경: {p.residual}"), p
    return None, p


# ── 직전 답변·수치 참조 (KOS-66) ──────────────────────────────────
REF_RE = re.compile(r"방금|아까|직전|바로\s*(?:앞|전)|위(?:의|에서|에)?\s*(?:값|수치|결과|답)|이\s*(?:값|수치|결과)|그\s*(?:값|수치|결과)"
                    r"|두\s*(?:값|수치)|세\s*(?:값|수치)|[둘셋]\s*중|그\s*중|앞(?:의|서)\s*(?:값|수치|결과)|지금\s*(?:본|보여준)")
PAIR_RE = re.compile(r"[두세]\s*(?:값|수치)")
PICK_RE = re.compile(r"([둘셋])\s*중")
# 연산어 → 연산 (질문에 나온 순서대로 ops 에 담는다)
OP_PATTERNS = (
    ("growth_rate", re.compile(r"증감률|증가율|변화율|성장률")),
    ("diff", re.compile(r"차이|격차|얼마나\s*(?:더|덜)")),
    ("extreme_max", re.compile(r"(?:더|가장)\s*(?:많|높|크|큰)|(?:많|높)아|큰\s*쪽|최대")),
    ("extreme_min", re.compile(r"(?:더|가장)\s*(?:적|낮|작)|(?:적|낮)아|작은\s*쪽|최소")),
)
DIGITS_RE = re.compile(r"소수점\s*(첫째|둘째|셋째|넷째|한|두|세|네|\d+)\s*(?:번째\s*)?자리")
DIGITS = {"한": 1, "두": 2, "세": 3, "네": 4, "첫째": 1, "둘째": 2, "셋째": 3, "넷째": 4}
REWRITE_RE = re.compile(r"요약|한\s*문장|짧게|간단(?:히|하게)|쉽게|다시\s*(?:써|말|설명|정리)|정리해|표\s*(?:없이|는\s*빼)|숫자만")
STYLE_PATTERNS = (("one_sentence", re.compile(r"한\s*문장")), ("no_table", re.compile(r"표\s*(?:없이|는\s*빼)")),
                  ("brief", re.compile(r"짧게|간단|요약|숫자만")), ("plain", re.compile(r"쉽게")))
# 참조·연산·재서술 문장에서 잔여 토큰으로 남아도 설명되는 말 (이 밖의 내용어가 남으면 규칙으로 정하지 않고 판별기에 맡긴다)
REF_VOCAB = {"방금", "아까", "직전", "수치", "결과", "증감률", "증가율", "변화율", "성장률", "차이", "격차", "얼마나", "많아", "높아",
             "적어", "낮아", "어디", "어디가", "소수점", "자리", "반올림", "요약", "문장", "한문장", "짧게", "간단히", "간단하게",
             "쉽게", "다시", "써줘", "정리해", "정리", "설명", "숫자만", "알려줘", "보여줘", "계산", "계산해", "구해", "구해줘",
             "비교", "크게", "작게", "최대", "최소", "무엇", "뭐야", "뭐가", "표", "없이", "핵심", "기준", "답변", "내용", "말한",
             "줄여줘", "줄여", "얼마야", "얼마인가", "그중", "가장", "첫째", "둘째", "셋째", "넷째", "큰", "건", "것"}


def _covered(token: str) -> bool:
    return token in REF_VOCAB or any(len(v) >= 2 and v in token for v in REF_VOCAB)


def _reference_spec(question: str) -> tuple[RefSpec | None, str]:
    """질문 → (참조 명세, 종류 'compute'|'rephrase'). 규칙으로 정할 수 없으면 (None, '')"""
    q = question or ""
    ops = [op for _, op in sorted((m.start(), name) for name, rx in OP_PATTERNS for m in [rx.search(q)] if m)]
    digits = DIGITS_RE.search(q)
    d = (DIGITS.get(digits.group(1)) if digits and digits.group(1) in DIGITS else int(digits.group(1))) if digits else None
    if ops and REF_RE.search(q):
        count = None
        if pick := PICK_RE.search(q):
            count = {"둘": 2, "셋": 3}[pick.group(1)]
        pair = PAIR_RE.search(q)
        if pair:
            count = 2 if "두" in pair.group() else 3
        return RefSpec(ops=ops, count=count, scope="pair" if pair else "last", digits=d), "compute"
    if REWRITE_RE.search(q) and not ops:
        return RefSpec(style=[name for name, rx in STYLE_PATTERNS if rx.search(q)] or ["one_sentence"], digits=d), "rephrase"
    return None, ""


def classify_reference(question: str, has_history: bool) -> tuple[TurnPlan | None, Parsed]:
    """R6·R7: 직전 답변·수치를 가리키는 요청. 참조 표현과 연산어(또는 재서술어)가 있고 슬롯 표면·차트 표현이 없으며
    남은 내용어가 모두 이 어휘로 설명될 때만 규칙으로 정한다. 새 조건이 필요한 요청(`서울이랑 대구 차이`)은 기존 판별기로 간다"""
    p = parse(question)
    if not has_history or p.surfaces or p.chart or p.exclusions or any(not _covered(t) for t in p.residual):
        return None, p
    spec, kind = _reference_spec(question)
    if spec is None:
        return None, p
    if kind == "compute":
        return TurnPlan(action="COMPUTE", by="rule", rule="R6", refs=spec, reason="직전 답변의 값으로 연산"), p
    return TurnPlan(action="REPHRASE", by="rule", rule="R7", refs=spec, reason="직전 답변을 한 문장으로"), p
