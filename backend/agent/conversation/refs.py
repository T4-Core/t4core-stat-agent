"""[NEW KOS-66] 직전 턴의 답변·수치를 참조하는 후속 질문 (COMPUTE · REPHRASE) — 사실 기록 · 참조 해석 · 연산 구성 · 답변 템플릿

  extract_facts(out, turn_no) → (facts, results)   사용자에게 보인 원값의 좌표·값 (답변 본문·표에 실제로 나온 값만)
  resolve(spec, history)      → Resolved           참조 표현이 가리키는 값을 서버가 확정 (모호하면 후보를 돌려줌)
  build_decision(...)         → Decision dict      HCX 없이 모듈 3 에 줄 계산 결정
  render_compute / render_rephrase                 서버 템플릿 답변 (모델 호출 없음)

원칙: 답변의 숫자는 원값을 좌표로 다시 조회한 값과 결정적 연산 결과뿐이다. 답변 문장에서 숫자를 파싱하지 않는다
(표시된 값인지 판단하는 데만 쓴다).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from backend.schemas.conversation import FactRef, RefSpec, ResultRef, SlotChange, TurnDigest

MAX_FACTS_PER_TURN = 12
MAX_ANSWER_CHARS = 1500
SUPPORTED_OPS = ("growth_rate", "diff", "extreme_max", "extreme_min")
KEEP_FILTER_NONE = ("원문표현",)

NUM_RE = re.compile(r"-?\d[\d,]*(?:\.\d+)?")


# ── 표시 형식 ────────────────────────────────────────────────────
def fmt_number(v: float, digits: int | None = None) -> str:
    if digits is not None:
        return f"{v:,.{digits}f}"
    if float(v).is_integer():
        return f"{v:,.0f}"
    return f"{v:,.2f}".rstrip("0").rstrip(".")


def display_of(value: float, unit: str | None, digits: int | None = None) -> str:
    return f"{fmt_number(value, digits)}{unit or ''}"


def signed_pct(v: float, digits: int) -> str:
    text = f"{abs(v):,.{digits}f}"
    return f"−{text}%" if v < 0 and float(text.replace(",", "")) != 0 else f"{text}%"


_REGION_SUFFIX = ("특별자치시", "특별자치도", "특별시", "광역시")


def short_name(value) -> str:
    v = str(value)
    for suf in _REGION_SUFFIX:
        if v.endswith(suf) and len(v) > len(suf):
            return v[: -len(suf)]
    return v


def item_name(item: str | None) -> str:
    return re.sub(r"\s*\([^)]*\)\s*$", "", item or "").strip()


def _jong(ch: str) -> int | None:
    code = ord(ch) - 0xAC00
    return code % 28 if 0 <= code < 11172 else None


def josa(word: str, pair: tuple[str, str]) -> str:
    """받침 여부로 조사 선택 — pair = (받침 있음, 받침 없음). ('으로', '로')는 ㄹ 받침도 '로'"""
    jong = _jong(word.rstrip()[-1]) if word.strip() else None
    if jong is None:
        return pair[1]
    if pair == ("으로", "로"):
        return "로" if jong in (0, 8) else "으로"
    return pair[1] if jong == 0 else pair[0]


def _time_text(v) -> str:
    s = str(v)
    return f"{s}년" if re.fullmatch(r"(?:19|20)\d{2}", s) else s


def key_text(col: str, value) -> str:
    if col == "시점":
        return _time_text(value)
    return short_name(value)


# ── 표시된 사실 기록 ─────────────────────────────────────────────
TEMPORAL_SUFFIX = re.compile(r"\s*(?:년|월|일|분기|세|위|번째|호|주차|회)")
SENTENCE_SPLIT = re.compile(r"(?<!\d)\.|\.(?!\d)|[!?\n]|(?<=다)\s")     # 숫자 사이의 점(소수)은 경계가 아니다


def numbers_in(text: str) -> set[float]:
    """숫자 토큰 집합 — 연도·월·순위처럼 시점·서수를 뜻하는 토큰(`2024년`, `3위`)은 값 후보에서 뺀다"""
    out = set()
    for m in NUM_RE.finditer(text or ""):
        if TEMPORAL_SUFFIX.match(text, m.end()):
            continue
        try:
            out.add(float(m.group().replace(",", "")))
        except ValueError:
            continue
    return out


def is_shown(value: float, shown: set[float]) -> bool:
    return any(abs(round(value, d) - n) < 1e-9 for d in (0, 1, 2) for n in shown)


class Shown:
    """사용자에게 보인 것 — 숫자가 같다는 이유만으로 값을 인정하지 않고, 값과 좌표(시점·지역 …)의 대응까지 확인한다.
    본문은 같은 문장 안에 좌표 표면이 함께 있어야 하고, 표는 같은 행에 값 셀과 좌표 셀이 함께 있어야 한다"""

    def __init__(self, out: dict):
        res = out.get("result") or {}
        ans = (out.get("modules") or {}).get("answer") or {}
        texts = [res.get("answer") or "", res.get("summary") or "", *(res.get("key_points") or []), ans.get("answer") or ""]
        self.blocks = [[x.strip() for x in SENTENCE_SPLIT.split(t) if x and x.strip()] for t in texts if t]
        self.sentences = [x for block in self.blocks for x in block]
        self.tables = [t for t in ans.get("tables") or [] if t.get("rows")]

    def numbers(self) -> set[float]:
        nums = set()
        for sent in self.sentences:
            nums |= numbers_in(sent)
        for t in self.tables:
            for row in t["rows"]:
                for c in row:
                    nums |= numbers_in(str(c)) if c is not None else set()
        return nums

    def has_value(self, value: float) -> bool:
        """계산 결과(증감률 등)처럼 좌표가 없는 값 — 본문·표에 같은 숫자가 있으면 보인 것으로 본다"""
        return is_shown(value, self.numbers())

    def has_input(self, value: float, key: dict, item: str | None, known: "Known | None" = None) -> bool:
        """값 하나가 (좌표·항목)과 함께 보였는지. 본문은 값 앞의 수식어 구간(직전 값 토큰 뒤 ~ 이 값 앞)에 좌표와 항목이
        있어야 하고, 같은 구간에 이 응답의 다른 지역·시점·항목이 있으면 거부한다. 확정할 수 없으면 등록하지 않는다"""
        known = known or Known()
        name = _squash(item_name(item))
        terms = {c: {key_text(c, v), str(v)} for c, v in key.items()}
        for block in self.blocks:
            for sent in block:
                if self._sentence_has(sent, block, value, terms, key, name, known):
                    return True
        return any(_table_has(t, value, terms, name, known) for t in self.tables)

    @staticmethod
    def _sentence_has(sent: str, block: list[str], value: float, terms: dict, key: dict, name: str, known: "Known") -> bool:
        prev_end = 0
        for m in NUM_RE.finditer(sent):
            if TEMPORAL_SUFFIX.match(sent, m.end()):
                continue
            prefix = sent[prev_end:m.start()]
            prev_end = m.end()
            try:
                num = float(m.group().replace(",", ""))
            except ValueError:
                continue
            if not is_shown(value, {num}):
                continue
            before = " ".join(block[:block.index(sent)])
            if _modifiers_ok(prefix, sent[:m.start()], before, terms, key, name, known):
                return True
        return False


VALUE_HEADER, ITEM_HEADER = "값", "항목"
REGISTERABLE_TABLES = ("view", "calc_list")           # 모듈 6 의 두 표만 열 구성(값 열 = `값`)이 확정돼 있다


def _header_index(columns: list, col: str) -> int | None:
    hits = [i for i, h in enumerate(columns) if h == col]
    if not hits:
        hits = [i for i, h in enumerate(columns) if str(h) not in (VALUE_HEADER, ITEM_HEADER, "순위") and (col in str(h) or str(h) in col)]
    return hits[0] if len(hits) == 1 else None


def _table_has(t: dict, value: float, terms: dict, name: str, known: "Known") -> bool:
    """답변 표의 값 열(`값`) 셀이 값과 같고, 같은 행의 좌표 열·항목이 사실과 일치하는지. 순위·좌표 열의 숫자는 값이 아니다"""
    cols = [str(c) for c in t.get("columns") or []]
    if t.get("kind") not in REGISTERABLE_TABLES or VALUE_HEADER not in cols:
        return False
    vi = cols.index(VALUE_HEADER)
    idx = {c: _header_index(cols, c) for c in terms}
    if any(i is None for i in idx.values()):
        return False
    title = _squash(str(t.get("title") or ""))
    rivals = [o for o in known.others(name) if o not in name and name not in o]
    if name and ITEM_HEADER not in cols and (name not in title or any(o in title for o in rivals)):
        return False                                   # 항목 열이 없으면 제목이 이 항목만 말해야 한다
    ii = cols.index(ITEM_HEADER) if ITEM_HEADER in cols else None
    for row in t.get("rows") or []:
        if len(row) != len(cols) or row[vi] is None or not is_shown(value, numbers_in(str(row[vi]))):
            continue
        if not all(row[idx[c]] is not None and _has(str(row[idx[c]]), alt) for c, alt in terms.items()):
            continue
        if name and ii is not None and (row[ii] is None or _squash(str(row[ii])) != name and name not in _squash(str(row[ii]))):
            continue
        return True
    return False


@dataclass
class Known:
    """한 응답의 계산 입력 전체에서 모은 값들 — 수식어 구간에 다른 항목·지역·시점이 섞였는지 판별하는 데 쓴다"""
    items: set[str] = field(default_factory=set)
    cols: dict[str, set[str]] = field(default_factory=dict)

    def others(self, name: str) -> set[str]:
        return {i for i in self.items if i and i != name}


def _squash(text: str) -> str:
    return re.sub(r"\s+", "", text or "")


def _has(text: str, alt: set[str]) -> bool:
    return any(x and x in text for x in alt)


TIME_TOKEN = re.compile(r"(?<![\d,])(?:19|20)\d{2}(?:\s*년|[.\-/]\d{1,2})")


def _latest_time(text: str, known_times: set[str]) -> str | None:
    """값 앞에서 가장 최근에 나온 시점 표면 (정규화: 공백·`년` 제거)"""
    found = [(m.start(), m.group()) for m in TIME_TOKEN.finditer(text)]
    for t in known_times:
        found += [(m.start(), t) for m in re.finditer(re.escape(t), text)] if len(t) >= 4 else []
    if not found:
        return None
    return re.sub(r"\s|년", "", max(found, key=lambda x: (x[0], len(x[1])))[1])


def _modifiers_ok(prefix: str, upto: str, before: str, terms: dict, key: dict, name: str, known: Known) -> bool:
    flat = _squash(prefix)
    for col, alt in terms.items():
        mine = {x for x in alt if x}
        if col == "시점":
            # 이어받는 시점은 값 앞에서 가장 최근에 나온 것 하나뿐 — 사이에 다른 시점이 있으면 보류한다
            latest = _latest_time(before + " " + upto, known.cols.get(col, set()) | {x for x in mine})
            if latest is None or latest not in {re.sub(r"\s|년", "", x) for x in mine}:
                return False
            continue
        rivals = {x for v in known.cols.get(col, ()) for x in (key_text(col, v), v) if x and x not in mine}
        if not _has(prefix, mine):
            return False
        if any(r in prefix and not any(r in m_ for m_ in mine) for r in rivals):
            return False                           # 같은 구간에 같은 열의 다른 값 (`서울과 부산 합계`)
    if name:
        rival_items = [o for o in known.others(name) if o not in name and name not in o]
        if name in flat:
            return not any(o in flat for o in rival_items)
        return name in _squash(upto + before) and not any(o in flat for o in rival_items)
    return True


def _records(out: dict) -> dict[str, dict]:
    recs = list(out.get("records") or []) + list((out.get("views") or {}).get("records") or [])
    return {r["id"]: r for r in recs if isinstance(r, dict) and r.get("id")}


def _unit_filters(out: dict) -> dict[str, dict]:
    """Record id → 그 View 를 만든 단위 필터"""
    by = {}
    for u in (out.get("views") or {}).get("units") or []:
        f = {k: v for k, v in (u.get("filters") or {}).items() if v is not None and k not in KEEP_FILTER_NONE}
        for v in u.get("views") or []:
            by[v["record"]["id"]] = f
        for r in (u.get("selected") or {}).get("records") or []:
            by.setdefault(r["id"], f)
    return by


def _measure_sig(filters: dict) -> str:
    from backend.agent.conversation.state import measure_sig
    return measure_sig(filters)


def extract_facts(out: dict, turn_no: int) -> tuple[list[FactRef], list[ResultRef]]:
    """응답에서 사용자에게 보인 원값(FactRef)과 표시된 연산 결과(ResultRef)를 뽑는다.
    계산 입력(CalcResult.inputs)이라고 모두 보인 것은 아니다 — 답변 본문이나 답변 표의 숫자와 일치하는 값만 등록한다"""
    m3 = (out.get("modules") or {}).get("module3") or {}
    calcs = m3.get("calc_results") or []
    if not calcs:
        return [], []
    shown, recs, units = Shown(out), _records(out), _unit_filters(out)
    known = Known(items={_squash(item_name(i.get("item"))) for cr in calcs for i in cr.get("inputs") or [] if i.get("item")})
    for cr in calcs:
        for i in cr.get("inputs") or []:
            for c, v in (i.get("key") or {}).items():
                known.cols.setdefault(str(c), set()).add(str(v))
    facts: list[FactRef] = []
    index: dict[tuple, str] = {}
    for cr in calcs:
        for inp in cr.get("inputs") or []:
            v = inp.get("value")
            rec = recs.get(inp.get("record_id"))
            if v is None or rec is None or not shown.has_input(float(v), inp.get("key") or {}, inp.get("item"), known):
                continue
            sig = (inp["record_id"], inp.get("item"), tuple(sorted((inp.get("key") or {}).items())))
            if sig in index or len(facts) >= MAX_FACTS_PER_TURN:
                continue
            src = rec.get("source") or {}
            if not src.get("tbl_id"):
                continue
            key = {str(k): v2 for k, v2 in (inp.get("key") or {}).items()}
            filters = units.get(inp["record_id"], {})
            label = " ".join([*(key_text(c, x) for c, x in key.items()), item_name(inp.get("item"))]).strip()
            fid = f"t{turn_no}.{len(facts) + 1}"
            index[sig] = fid
            facts.append(FactRef(
                fact_id=fid, turn_no=turn_no, label=label, item=inp.get("item"), key=key, value=float(v),
                display=display_of(float(v), inp.get("unit")), unit=inp.get("unit"), tbl_id=src["tbl_id"],
                org_id=src.get("org_id"), prd_se=src.get("prd_se"), kosis_url=src.get("kosis_url"),
                filters=filters, measure_sig=_measure_sig(filters)))
    results: list[ResultRef] = []
    for cr in calcs:
        v = cr.get("value")
        if cr.get("op") not in ("growth_rate", "diff", "ratio", "change") or not isinstance(v, (int, float)):
            continue
        ids = [index[(i["record_id"], i.get("item"), tuple(sorted((i.get("key") or {}).items())))]
               for i in cr.get("inputs") or []
               if (i["record_id"], i.get("item"), tuple(sorted((i.get("key") or {}).items()))) in index]
        if ids and shown.has_value(float(v)):
            results.append(ResultRef(op=cr["op"], value=float(v), display=display_of(float(v), cr.get("unit")),
                                     unit=cr.get("unit"), inputs=ids))
    return facts, results


def digest_of(out: dict, *, turn_no: int, kind: str, question: str, completed_question: str, action: str,
              analysis_state: dict | None, tbl_ids: list[str], measure_sig: str = "",
              facts: list[FactRef] | None = None, results: list[ResultRef] | None = None,
              answer: str | None = None, merge_key: str | None = None) -> dict:
    """성공한 턴 하나의 이력 요약. 데이터 턴은 응답에서 사실을 뽑고, derived 턴(COMPUTE·REPHRASE)은 넘겨받은 사실을 쓴다"""
    if facts is None:
        facts, results = extract_facts(out, turn_no)
    raw = (analysis_state or {}).get("raw_slots") or {}
    res = out.get("result") or {}
    d = TurnDigest(
        turn_no=turn_no, kind=kind, question=question[:300], completed_question=completed_question[:300],
        action=action, slots={k: [str(x) for x in v] for k, v in raw.items() if v and k in ("시점", "지역", "성별", "연령", "국적", "조건", "지표", "대상")},
        measure_sig=measure_sig, merge_key=merge_key, tbl_ids=tbl_ids[:4], answer=(answer if answer is not None else res.get("answer") or "")[:MAX_ANSWER_CHARS],
        facts=facts, results=results or [], caveats=[str(c)[:200] for c in (res.get("caveats") or [])][:3])
    return d.model_dump(mode="json")


def push_history(history: list[dict], digest: dict, limit: int) -> list[dict]:
    """성공 턴을 이력에 추가 — 같은 turn_no 는 교체(재전송 멱등), limit 초과분은 오래된 것부터 버린다. limit 0 이면 보관 안 함"""
    if limit <= 0:
        return []
    out = [h for h in history if h.get("turn_no") != digest["turn_no"]] + [digest]
    return out[-limit:]


def fit_history(history: list[dict], other_bytes: int, state_limit: int, own_limit: int) -> list[dict]:
    """last_ok·pending 과 합친 크기가 상한 안에 들도록 오래된 턴부터 버린다 (가장 최근 턴은 남긴다)"""
    import json
    size = lambda h: len(json.dumps(h, ensure_ascii=False, default=str).encode())  # noqa: E731
    out = list(history)
    while len(out) > 1 and (size(out) > own_limit or other_bytes + size(out) > state_limit):
        out.pop(0)
    return out


# ── [NEW] R5 병합: 같은 측정을 조건만 바꿔 물어본 연속 턴의 슬롯 값 합치기 ──────────────
MERGE_SLOTS = ("시점", "지역", "성별", "연령", "국적")
CELL_SLOTS = MERGE_SLOTS                 # 셀 축. 조건은 View 가 항목을 찾는 보조 단어라 셀 수를 늘리지 않는다 (build.py extra_stems)
LOOKUP_INTENTS = {"값 조회", "비교", "추이"}   # 조건 값 개수로만 서로 바뀌는 의도 (state._intent 와 같은 집합)
MERGE_MAX_VALUES = 8
MERGE_MAX_COMBOS = 40                    # 대화 파이프라인 답변 행 기본 상한(max_rows=40)과 같다
OMITTED = "(생략)"


def _as_list(v) -> list[str]:
    if v is None or v == "":
        return []
    return [str(x) for x in v] if isinstance(v, (list, tuple)) else [str(v)]


def _intent_key(intent) -> str:
    return "lookup" if intent in LOOKUP_INTENTS or intent is None else str(intent)


def merge_key_of(last_ok: dict | None) -> str | None:
    """R5 연쇄 기준 — 전 단위의 (역할, 지표, 대상, 조건) + 연산 의미(값 조회·비교·추이 → lookup) + 분류 축(연도 포함, 정규화 없음).
    어느 단위든 지표·대상이 모두 비면 측정을 확정할 수 없으므로 None"""
    if not last_ok:
        return None
    st = last_ok.get("analysis_state") or {}
    raw = st.get("raw_slots") or {}
    filters = [u.get("filters") or {} for u in last_ok.get("units") or []]
    if not filters:
        filters = [raw, *(st.get("sub_slots") or [])]
    units = []
    for f in filters:
        measure, target = sorted(_as_list(f.get("지표"))), sorted(_as_list(f.get("대상")))
        if not measure and not target:
            return None
        units.append(("/".join(_as_list(f.get("역할"))) or "주", measure, target, sorted(_as_list(f.get("조건")))))
    intents = list(st.get("intents") or [])
    first = intents[0] if intents else (st.get("bundle") or {}).get("intent")
    key = {"units": sorted(units), "intent": _intent_key(first),
           "sub_intents": [_intent_key(i) for i in st.get("sub_intents") or []],
           "axes": sorted(_as_list(raw.get("비교축")))}
    import hashlib
    import json
    return hashlib.sha1(json.dumps(key, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


@dataclass
class MergeResult:
    apply: dict[str, SlotChange] = field(default_factory=dict)   # last_ok 와 달라지는 병합 슬롯 → replace
    chain_varied: list[str] = field(default_factory=list)       # 연쇄 턴 사이에 상태(값 집합·생략)가 달라진 슬롯
    mixed: list[str] = field(default_factory=list)              # 명시 턴과 생략 턴이 섞인 슬롯
    fixed: list[str] = field(default_factory=list)              # 달라졌지만 병합하지 않고 last_ok 상태로 두는 슬롯
    empty: list[str] = field(default_factory=list)              # 명시했지만 모든 턴에서 생략된 슬롯
    merged: list[str] = field(default_factory=list)             # 병합 슬롯 S
    union: dict[str, list[str]] = field(default_factory=dict)
    unseen: list[dict[str, str]] = field(default_factory=list)  # 실행 조합 중 이전 요청에 없던 조합 (D = S ∪ fixed 위)
    combos: int = 0                                             # 병합 후 요청 셀 수 (CELL_SLOTS 값 개수의 곱)
    result_axes: dict[str, list[str]] = field(default_factory=dict)
    turns: list[int] = field(default_factory=list)
    error: str | None = None        # NO_CHAIN · STALE_HISTORY · TARGET_UNCHANGED · MIXED_SLOT · NOTHING_TO_MERGE · MERGE_TOO_WIDE


def _state(d: dict, slot: str) -> tuple[str, ...] | None:
    """턴 하나의 슬롯 상태 — 값 있음(정규화한 값 튜플) / 생략(None). 다이제스트는 빈 슬롯을 저장하지 않는다"""
    from backend.agent.conversation.values import normalize_value
    vals = (d.get("slots") or {}).get(slot)
    if not vals:
        return None
    return tuple(sorted({normalize_value(slot, v) for v in vals}))


def _ordered(slots) -> list[str]:
    have = set(slots)
    return [s for s in MERGE_SLOTS if s in have]


def merge_chain(history: list[dict], last_ok: dict | None, target: set[str] | None = None,
                *, _expand=None) -> MergeResult:
    """이력의 최신 데이터 턴(= last_ok)부터 같은 merge_key 연쇄를 거꾸로 모아 병합 계획을 만든다 (결정적, 모델 호출 없음).
    _expand 는 교차 조합 생성 함수 (테스트에서 호출 여부 확인용)"""
    import itertools
    from backend.agent.conversation.values import normalize_value
    expand = _expand or itertools.product
    data = [h for h in history or [] if h.get("kind", "data") == "data"]
    if not last_ok or not data or data[-1].get("turn_no") != last_ok.get("turn_no"):
        return MergeResult(error="STALE_HISTORY")
    base = data[-1].get("merge_key")
    if base is None:
        return MergeResult(error="NO_CHAIN")
    chain = []
    for h in reversed(history):
        if h.get("kind", "data") != "data":
            continue                                   # COMPUTE·REPHRASE 는 last_ok 를 바꾸지 않았다
        if h.get("merge_key") != base:
            break
        chain.append(h)
    chain.reverse()
    res = MergeResult(turns=[h["turn_no"] for h in chain])
    if len(chain) < 2:
        res.error = "NO_CHAIN"
        return res
    states = {s: [_state(h, s) for h in chain] for s in MERGE_SLOTS}
    res.mixed = [s for s in MERGE_SLOTS if None in states[s] and any(x is not None for x in states[s])]
    res.chain_varied = [s for s in MERGE_SLOTS if len(set(states[s])) > 1]
    res.empty = _ordered(s for s in (target or ()) if s in states and all(x is None for x in states[s]))
    S = _ordered(set(target) - set(res.empty)) if target else list(res.chain_varied)
    res.merged = S
    if target and (not S or not set(S) & set(res.chain_varied)):
        res.error = "TARGET_UNCHANGED"
        return res
    if not S:
        res.error = "NOTHING_TO_MERGE"
        return res
    for s in S:                                        # 오래된 턴부터 등장 순서대로 (MIXED_SLOT 안내에도 명시 값을 보인다)
        seen_norm, vals = set(), []
        for h in chain:
            for v in (h.get("slots") or {}).get(s) or []:
                n = normalize_value(s, v)
                if n not in seen_norm:
                    seen_norm.add(n)
                    vals.append(str(v))
        res.union[s] = vals
    if set(S) & set(res.mixed):
        res.error = "MIXED_SLOT"
        return res
    raw = (last_ok.get("analysis_state") or {}).get("raw_slots") or {}
    res.fixed = [s for s in res.chain_varied if s not in S]
    res.result_axes = {s: (res.union[s] if s in S else _as_list(raw.get(s)) or [OMITTED]) for s in CELL_SLOTS}
    res.combos = 1
    for vals in res.result_axes.values():
        res.combos *= len(vals)
    # 상한은 조합을 펼치기 전에 값 개수의 곱으로 검사한다
    if any(len(v) > MERGE_MAX_VALUES for v in res.union.values()) or res.combos > MERGE_MAX_COMBOS:
        res.error = "MERGE_TOO_WIDE"
        return res
    for s in S:
        cur = {normalize_value(s, v) for v in _as_list(raw.get(s))}
        if {normalize_value(s, v) for v in res.union[s]} != cur:
            res.apply[s] = SlotChange(op="replace", values=res.union[s])
    if not res.apply:
        res.error = "NOTHING_TO_MERGE"
        return res
    D = _ordered([*S, *res.fixed])
    last_state = {s: (_as_list(raw.get(s)) or [OMITTED]) for s in res.fixed}
    run_axes = [res.union[s] if s in S else last_state[s] for s in D]
    norm = lambda s, v: v if v == OMITTED else normalize_value(s, v)  # noqa: E731
    seen = set()
    for i, h in enumerate(chain):
        axes = [[OMITTED] if states[s][i] is None else list(states[s][i]) for s in D]
        seen.update(expand(*axes))
    res.unseen = [dict(zip(D, combo)) for combo in expand(*run_axes)
                  if tuple(norm(s, v) for s, v in zip(D, combo)) not in seen]
    return res


# ── 참조 해석 ────────────────────────────────────────────────────
@dataclass
class Resolved:
    facts: list[FactRef] = field(default_factory=list)
    turns: list[int] = field(default_factory=list)
    error: str | None = None                    # NO_FACTS · REF_COUNT · REF_AMBIGUOUS · REF_UNIT_MISMATCH · REF_MULTI_TABLE …
    candidates: list[FactRef] = field(default_factory=list)


def _digests(history: list[dict]) -> list[TurnDigest]:
    out = []
    for h in history or []:
        try:
            out.append(TurnDigest.model_validate(h))
        except Exception:  # noqa: BLE001 (이전 버전이 남긴 이력은 건너뜀)
            continue
    return out


def _series_error(facts: list[FactRef]) -> str | None:
    if len({f.tbl_id for f in facts}) > 1:
        return "REF_MULTI_TABLE"
    if len({(f.item, f.unit) for f in facts}) > 1:
        return "REF_UNIT_MISMATCH"
    return None


def time_col(facts: list[FactRef]) -> str | None:
    return "시점" if all("시점" in f.key for f in facts) else None


def varying_cols(facts: list[FactRef]) -> list[str]:
    cols = list(dict.fromkeys(c for f in facts for c in f.key))
    return [c for c in cols if len({str(f.key.get(c)) for f in facts}) > 1]


def default_count(ops: list[str]) -> int | None:
    if any(o in ("growth_rate", "diff") for o in ops):
        return 2
    return None


def resolve(spec: RefSpec, history: list[dict]) -> Resolved:
    """참조가 가리키는 값을 확정한다. 후보 풀 = 직전 성공 답변에 표시된 값. 요청 개수가 풀보다 크면 `두 값`(scope=pair)만
    최근 두 성공 답변이 각각 값 하나씩이고 같은 계열일 때 확정한다. 개수가 맞지 않거나 후보가 많으면 임의로 고르지 않는다"""
    digests = _digests(history)
    n = spec.count or default_count(spec.ops)
    if spec.turns:
        return _resolve_turns(spec, digests, n)
    if not digests or not digests[-1].facts:
        return Resolved(error="NO_FACTS")
    last = digests[-1]
    pool = list(last.facts)
    if spec.scope == "pair" and (n in (None, 2)) and len(pool) == 1:
        if len(digests) < 2 or len(digests[-2].facts) != 1:
            return Resolved(error="REF_COUNT", candidates=pool)
        pair = [digests[-2].facts[0], pool[0]]
        err = _series_error(pair) or ("REF_UNIT_MISMATCH" if pair[0].measure_sig != pair[1].measure_sig else None)
        return Resolved(pair, [digests[-2].turn_no, last.turn_no], err, pair if err else [])
    if n is not None:
        if len(pool) < n:
            return Resolved(error="REF_COUNT", candidates=pool)
        if len(pool) > n:
            return Resolved(error="REF_AMBIGUOUS", candidates=pool)
    elif len(pool) < 2 and any(o.startswith("extreme") or o == "diff" for o in spec.ops):
        return Resolved(error="REF_COUNT", candidates=pool)
    err = _series_error(pool)
    return Resolved(pool, [last.turn_no], err, pool if err else [])


def _resolve_turns(spec: RefSpec, digests: list[TurnDigest], n: int | None) -> Resolved:
    """사용자가 턴을 지정했으면 그 턴의 값만 후보로 쓴다 — 지정한 턴이 없거나 값이 없으면 직전 턴으로 대체하지 않는다"""
    wanted = list(dict.fromkeys(spec.turns))
    by = {d.turn_no: d for d in digests}
    if any(t not in by or not by[t].facts for t in wanted):
        return Resolved(error="NO_FACTS")
    chosen = [by[t] for t in wanted]
    pool = [f for d in chosen for f in d.facts]
    turns = [d.turn_no for d in chosen]
    if n is not None and len(pool) != n:
        return Resolved(error="REF_COUNT" if len(pool) < n else "REF_AMBIGUOUS", candidates=pool, turns=turns)
    if n is None and len(pool) < 2 and any(o.startswith("extreme") or o == "diff" for o in spec.ops):
        return Resolved(error="REF_COUNT", candidates=pool, turns=turns)
    err = _series_error(pool) or ("REF_UNIT_MISMATCH" if len({f.measure_sig for f in pool}) > 1 else None)
    return Resolved(pool, turns, err, pool if err else [])


def pick_candidates(spec_ids: list[str], candidates: list[FactRef]) -> list[FactRef] | None:
    by = {f.fact_id: f for f in candidates}
    if not spec_ids or any(i not in by for i in spec_ids) or len(set(spec_ids)) != len(spec_ids):
        return None
    return [by[i] for i in spec_ids]


# ── 연산 구성 (HCX 없음) ─────────────────────────────────────────
def check_series(ops: list[str], facts: list[FactRef]) -> str | None:
    """연산마다 값들이 맞는 계열인지 → 오류 코드"""
    if any(o not in SUPPORTED_OPS for o in ops):
        return "UNSUPPORTED_OP"
    err = _series_error(facts)
    if err:
        return err
    vary = varying_cols(facts)
    if "growth_rate" in ops:
        if len(facts) != 2 or vary != ["시점"]:
            return "REF_NOT_SAME_SERIES"
        a, b = (str(f.key["시점"]) for f in facts)
        if a == b:
            return "NO_PERIOD_ORDER"
    if "diff" in ops and len(facts) != 2:
        return "REF_COUNT"
    if any(o.startswith("extreme") for o in ops) and (len(facts) < 2 or len(vary) != 1):
        return "REF_NOT_SAME_SERIES"
    return None


def ordered_by_time(facts: list[FactRef]) -> list[FactRef]:
    return sorted(facts, key=lambda f: str(f.key.get("시점")))


def _pick(role: str, record_id: str, f: FactRef, select: dict) -> dict:
    return {"role": role, "record_id": record_id, "item": f.item, "select": select}


def build_decision(ops: list[str], facts: list[FactRef], record_id: str) -> dict:
    """모듈 3 Decision (answers 만, charts 없음). 값은 모두 확정된 좌표에서 고른다 — 교차 행은 select 에 넣지 않는다"""
    answers: list[dict] = []
    for op in ops:
        if op == "growth_rate":
            a, b = ordered_by_time(facts)
            common = {c: [v] for c, v in a.key.items() if c != "시점"}
            answers.append({"op": "growth_rate", "from": str(a.key["시점"]), "to": str(b.key["시점"]),
                            "operands": [_pick("value", record_id, a, common)]})
        elif op == "diff":
            hi, lo = sorted(facts, key=lambda f: -f.value)
            answers.append({"op": "diff", "operands": [_pick("a", record_id, hi, {c: [v] for c, v in hi.key.items()}),
                                                       _pick("b", record_id, lo, {c: [v] for c, v in lo.key.items()})]})
        elif op.startswith("extreme"):
            col = varying_cols(facts)[0]
            select = {c: [v] for c, v in facts[0].key.items() if c != col}
            select[col] = [f.key[col] for f in facts]
            answers.append({"op": "extreme", "kind": "max" if op == "extreme_max" else "min",
                            "operands": [_pick("value", record_id, facts[0], select)]})
    return {"charts": [], "answers": answers}


def _input_matches(inp: dict, f: FactRef) -> bool:
    """모듈 3 입력 하나가 확정한 값 하나와 같은 행인지 — 값·항목이 같고 양쪽에 있는 열의 값이 같아야 한다.
    CalcInput.key 는 select 로 고정한 열을 뺀 열만 담으므로(연산마다 다름) 한쪽에만 있는 열은 비교하지 않는다"""
    key = {str(k): str(v) for k, v in (inp.get("key") or {}).items()}
    if inp.get("value") is None or abs(float(inp["value"]) - f.value) > 1e-6 * max(1.0, abs(f.value)):
        return False
    if f.item is not None and inp.get("item") is not None and str(inp["item"]) != str(f.item):
        return False
    return all(key[c] == str(v) for c, v in f.key.items() if c in key)


def verify_inputs(calc_results: list[dict], facts: list[FactRef]) -> list[str]:
    """모듈 3 이 실제로 쓴 입력이 확정한 행과 같은지 — 조회를 넓게 읽어 생긴 교차 행이 연산에 들어갔는지 대조"""
    errs = []
    for cr in calc_results:
        for inp in cr.get("inputs") or []:
            if not any(_input_matches(inp, f) for f in facts):
                errs.append(f"INPUT_NOT_CONFIRMED:{inp.get('key')}")
    return errs


def recompute(ops: list[str], facts: list[FactRef]) -> dict[str, float]:
    """Agent 가 확정 값으로 직접 다시 계산한 결과 (모듈 3 결과와 대조용)"""
    out = {}
    if "growth_rate" in ops:
        a, b = ordered_by_time(facts)
        out["growth_rate"] = (b.value - a.value) / a.value * 100 if a.value else float("nan")
    if "diff" in ops:
        out["diff"] = max(f.value for f in facts) - min(f.value for f in facts)
    return out


def close(a: float, b: float) -> bool:
    return abs(a - b) <= 1e-9 * max(1.0, abs(a), abs(b))


# ── 답변 템플릿 ──────────────────────────────────────────────────
def _names(facts: list[FactRef]) -> tuple[str, dict[str, str]]:
    """공통 라벨 · 값마다 다른 부분의 이름 ({fact_id: 이름})"""
    vary = varying_cols(facts)
    cols = list(dict.fromkeys(c for f in facts for c in f.key))
    common = " ".join([*(key_text(c, facts[0].key[c]) for c in cols if c not in vary), item_name(facts[0].item)]).strip()
    names = {f.fact_id: " ".join(key_text(c, f.key.get(c)) for c in vary) or f.label for f in facts}
    return common, names


def _more_less(unit: str | None) -> tuple[str, str]:
    return ("높습니다", "낮습니다") if (unit or "") in ("%", "%p", "배") else ("많습니다", "적습니다")


def _ref(name: str, f: FactRef) -> str:
    return f"{name}({f.display})"


def render_compute(ops: list[str], facts: list[FactRef], values: dict[str, object], digits: int | None) -> str:
    """결정적 연산 결과 → 문장. 지역·시점·수치·단위·증감 방향은 모두 확정된 사실과 계산 결과에서 가져온다"""
    common, names = _names(facts)
    unit = facts[0].unit
    parts = []
    if "growth_rate" in ops:
        a, b = ordered_by_time(facts)
        rate = float(values["growth_rate"])
        d = 1 if digits is None else digits
        direction = "증가했습니다" if rate > 0 else "감소했습니다" if rate < 0 else "변동이 없습니다"
        na, nb = names[a.fact_id], names[b.fact_id]
        moved = f"{abs(rate):,.{d}f}% {direction}" if rate else direction
        subject = f"{common}{josa(common, ('은', '는'))}"
        parts.append(f"{subject} {_ref(na, a)}에서 {_ref(nb, b)}{josa(b.display, ('으로', '로'))} {moved} (증감률 {signed_pct(rate, d)}).")
    ext = next((o for o in ops if o.startswith("extreme")), None)
    if ext or "diff" in ops:
        more, less = _more_less(unit)
        hi = max(facts, key=lambda f: f.value)
        lo = min(facts, key=lambda f: f.value)
        pick = lo if ext == "extreme_min" else hi
        word = less if ext == "extreme_min" else more
        gap = float(values.get("diff", abs(hi.value - lo.value)))
        gap_text = display_of(gap, unit, digits)
        if len(facts) == 2 and abs(hi.value - lo.value) < 1e-9:
            parts.append(f"{names[hi.fact_id]}({hi.display})와 {names[lo.fact_id]}({lo.display})는 같습니다.")
        elif len(facts) == 2 and ("diff" in ops):
            a, b = (lo, hi) if ext == "extreme_min" else (hi, lo)
            na = names[a.fact_id]
            parts.append(f"{_ref(na, a)}{josa(na, ('이', '가'))} {_ref(names[b.fact_id], b)}보다 {gap_text} 더 {word}.")
        elif ext:
            np_ = names[pick.fact_id]
            lead = "둘 중 " if len(facts) == 2 else "가장 "
            parts.append(f"{lead}{_ref(np_, pick)}{josa(np_, ('이', '가'))} {'더 ' if len(facts) == 2 else ''}{word}.")
    return " ".join(parts)


def render_rephrase(digest: TurnDigest, digits: int | None = None) -> str | None:
    """이전 답변의 핵심 사실을 표·차트 없이 한 문장으로. 구조화된 사실이 없으면 None"""
    by = {f.fact_id: f for f in digest.facts}
    sentences = []
    for r in digest.results:
        facts = [by[i] for i in r.inputs if i in by]
        if len(facts) < 2 or r.value is None:
            continue
        ops = {"growth_rate": ["growth_rate"], "diff": ["diff"]}.get(r.op)
        if ops and check_series(ops, facts) is None:
            sentences.append(render_compute(ops, facts, {r.op: r.value}, digits))
    if sentences:
        return sentences[0] if len(sentences) == 1 else " ".join(sentences)
    if not digest.facts:
        return None
    facts = digest.facts
    common, names = _names(facts) if len(facts) > 1 else (facts[0].label, {facts[0].fact_id: facts[0].label})
    if len(facts) == 1:
        f = facts[0]
        return f"{f.label}{josa(f.label, ('은', '는'))} {f.display}입니다."
    body = ", ".join(f"{names[f.fact_id]} {f.display}" for f in facts)
    return f"{common}{josa(common, ('은', '는'))} {body}입니다."


def op_label(ops: list[str]) -> str:
    labels = {"growth_rate": "증감률", "diff": "차이", "extreme_max": "큰 값", "extreme_min": "작은 값"}
    return "·".join(labels.get(o, o) for o in ops)


def refs_info(facts: list[FactRef]) -> list[dict]:
    return [{"fact_id": f.fact_id, "turn_no": f.turn_no, "label": f.label, "display": f.display} for f in facts]


def completed_from_facts(ops: list[str], facts: list[FactRef]) -> str | None:
    """재조회에 실패했을 때 사용자가 동의하면 새로 실행할 완성 질문 (참조한 값의 라벨로 만든다)"""
    try:
        common, names = _names(facts)
    except Exception:  # noqa: BLE001
        return None
    vary = " ".join(dict.fromkeys(names.values())) if len(facts) > 1 else ""
    ask = op_label(ops)
    return f"{common} {vary} {ask}".replace("  ", " ").strip() if common else None


def pick_from_history(fact_ids: list[str], history: list[dict]) -> list[FactRef] | None:
    """후보 선택 재개용 — 최근 두 성공 턴의 사실 중 서버가 보관한 ID 와 일치하는 값만 돌려준다. 하나라도 없으면 None"""
    pool = [f for d in _digests(history)[-2:] for f in d.facts]
    return pick_candidates(fact_ids, pool)
