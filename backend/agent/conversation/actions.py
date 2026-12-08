"""[NEW] action 실행 (KOS-63) — NEW · REFILTER · RECHART · CLARIFY 와 같은 턴 이어가기

각 함수는 TurnResult 를 돌려준다. 상태 확정(last_ok · pending)은 agent.py 가 TurnResult 를 보고 한 번에 한다.
"""
from __future__ import annotations

import copy
import uuid
from dataclasses import dataclass, field

from backend.agent.conversation import chart_norm, restore
from backend.agent.conversation.capture import Capture, Module2Memo
from backend.agent.conversation.compose import compose_question, verify
from backend.agent.conversation.pipeline import run_turn_pipeline
from backend.agent.conversation.plan_llm import compose_llm
from backend.agent.conversation.state import refilter_state
from backend.agent.conversation.validate import (
    check_pending_change,
    explain_codes,
    strip_directives,
)
from backend.schemas.conversation import ClarifyInfo, TurnPlan


@dataclass
class TurnResult:
    out: dict
    plan: TurnPlan
    completed_question: str
    recorder_calls: list = field(default_factory=list)
    decision: dict | None = None
    chart_request: dict | None = None
    rerun: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    pending: dict | None = None          # 새 확인 대기 (없으면 None)
    notes: list[str] = field(default_factory=list)
    analysis_state: dict | None = None   # 상태 저장용 (응답 analysis 가 없을 때 — 표 선택 이어가기)
    query_id: str | None = None
    derived: dict | None = None          # COMPUTE·REPHRASE 성공 — {facts, results, answer, refs}. last_ok 는 바꾸지 않고 이력에만 남긴다
    merge: dict | None = None            # [NEW] R5 로 판별·실행한 턴의 요약 {turns, changes, reason} (진행 기록용)


@dataclass
class Ctx:
    body: object
    last_ok: dict | None
    pending: dict | None
    budget: object
    chat_fn: object = None
    latest_response: dict | None = None
    history: list = field(default_factory=list)       # 최근 성공 턴 요약 (KOS-66, TurnDigest dict)
    classify_llm_calls: int | None = None             # [NEW] 판별이 끝난 시점의 budget.used — 실행 단계 compose_llm 과 구분
    draw_override: bool | None = None                 # 이번 턴에 차트 그리기를 끄라는 지시('그래프 빼줘'·'차트 없이') 반영

    def opts(self):
        b = self.body
        draw = b.draw if self.draw_override is None else self.draw_override
        return {"today": b.today, "top_k": b.top_k, "n_views": b.n_views, "max_rows": b.max_rows,
                "auto_select": b.auto_select, "overrides": b.overrides or None, "answer_mode": b.answer_mode,
                "draw": draw}


def _mods(ctx, cap, extra=None):
    if ctx.body.answer_mode != "modules":
        return None
    return {"module3": cap, **(extra or {})}


def _slim_analysis(a):
    return {k: v for k, v in (a or {}).items() if k != "trace"}


def pending_from(out, plan, question, completed, base_turn_no, rec_calls) -> dict | None:
    st = out.get("status")
    if st == "needs_clarification":
        a = out.get("analysis") or {}
        return {"pending_id": uuid.uuid4().hex[:12], "kind": "slot", "question": question,
                "completed_question": completed, "plan": plan.model_dump(mode="json"), "base_turn_no": base_turn_no,
                "resume": {"analysis": _slim_analysis(a), "asked_slots": [c.get("slot") for c in a.get("clarifications") or []]}}
    if st == "needs_selection":
        return {"pending_id": uuid.uuid4().hex[:12], "kind": "selection", "question": question,
                "completed_question": completed, "plan": plan.model_dump(mode="json"), "base_turn_no": base_turn_no,
                "resume": {"recorder_calls": [(u, [{k: c.get(k) for k in ("rank", "tbl_id", "tbl_nm", "survey_nm", "unmet", "cover")}
                                                    for c in cands]) for u, cands in rec_calls],
                           "query_id": (out.get("views") or {}).get("query_id")}}
    return None


def clarify(ctx: Ctx, plan: TurnPlan, question: str, choices: dict | None = None) -> TurnResult:
    info = plan.clarify or ClarifyInfo(kind="choice", question="어떻게 이어갈까요?")
    out = {"question": question, "status": "needs_clarification", "analysis": None, "views": None, "records": [],
           "result": None, "notes": [f"[대화] {plan.reason}"] if plan.reason else [], "timings": {}, "saved": None}
    pend = {"pending_id": uuid.uuid4().hex[:12], "kind": "choice", "question": question,
            "completed_question": (ctx.last_ok or {}).get("completed_question") or question,
            "plan": plan.model_dump(mode="json"), "base_turn_no": (ctx.last_ok or {}).get("turn_no", 0),
            "confirm": info.model_dump(mode="json"), "resume": {"choices": choices or {}}}
    return TurnResult(out, plan, pend["completed_question"], pending=pend, skipped=["all"])


def new(ctx: Ctx, plan: TurnPlan, question: str, completed: str | None = None, *, note=None,
        analysis_state: dict | None = None) -> TurnResult:
    rec, cap = restore.Recorder(), Capture()
    raw_completed = completed or question
    completed = strip_directives(raw_completed) or raw_completed
    out = run_turn_pipeline(completed, **ctx.opts(), search_fn=rec, mods=_mods(ctx, cap), analysis_state=analysis_state,
                            query_id=uuid.uuid4().hex[:8])
    pend = pending_from(out, plan, question, completed, (ctx.last_ok or {}).get("turn_no", 0), rec.calls)
    return TurnResult(out, plan, completed, rec.calls, cap.adopted((out.get("modules") or {}).get("module3")),
                      rerun=["analyze", "search", "modules"], pending=pend, notes=[note] if note else [])


SLOT_ORDER = ("시점", "지역", "성별", "연령", "국적", "조건", "대상", "지표")


def _with_slots(question: str, changes: dict) -> str:
    """표면 치환이 안 될 때: 조각 질문 앞에 고른 조건을 붙인다 ('그럼 고용률은?' + 2024년·서울 → '2024년 서울 고용률은?')"""
    import re
    from backend.agent.conversation.compose import _short
    body = re.sub(r"^\s*(?:그럼|그러면|그리고|또)\s*", "", question)
    words = [_short(k, v, ch.surfaces[i] if i < len(ch.surfaces) else None)
             for k in sorted(changes, key=lambda s: SLOT_ORDER.index(s) if s in SLOT_ORDER else 99)
             for ch in [changes[k]] for i, v in enumerate(ch.values)]
    return " ".join([*words, body]).strip()


def population_age_share_question(last_ok: dict | None, parsed) -> str | None:
    """성별 전체 인구 구성비의 분류 축을 연령으로 바꾸는 짧은 후속 질문."""
    if parsed.chart or parsed.surfaces or parsed.residual not in (
        ["연령별", "비율"], ["연령별", "비중"], ["나이별", "비율"], ["나이별", "비중"],
    ):
        return None
    state = ((last_ok or {}).get("analysis_state") or {})
    raw = state.get("raw_slots") or {}
    measure = {str(v).replace(" ", "") for key in ("대상", "지표") for v in raw.get(key) or []}
    if not measure or measure - {"인구", "인구수", "총인구", "총인구수"}:
        return None
    if (state.get("sub_slots") or set(raw) - {"시점", "지역", "성별", "대상", "지표", "비교축"}
            or set(raw.get("성별") or []) != {"남자", "여자"}
            or set(raw.get("비교축") or []) - {"성별"}
            or not raw.get("시점") or not raw.get("지역")):
        return None
    from backend.schemas.conversation import SlotChange
    inherited = {slot: SlotChange(op="replace", values=[str(value) for value in raw[slot]])
                 for slot in ("시점", "지역")}
    return _with_slots("연령별 인구 비율", inherited)


AXIS_WORDS = {"성별": "성별", "남녀별": "성별", "연령별": "연령", "나이별": "연령", "연령대별": "연령"}
AXIS_LABEL = {"성별": "성별", "연령": "연령별"}
AXIS_VALUES = {"성별": ["남자", "여자"]}             # 축을 펼치려면 값도 있어야 View 가 나눈다
SPLIT_WORDS = {"나눠서", "나눠", "나눠줘", "나눠봐", "나누어", "나누어서", "나눠서도", "구분해서", "구분해", "구분해줘",
               "따로", "같이", "함께", "별로", "로도"}


def axis_addition(last_ok: dict | None, parsed) -> tuple[str, dict] | None:
    """'성별도 나눠서 보여줘' — 직전 비교축은 유지하고 분류 축을 하나 더한다 → (완성 질문, 새 분석 상태).
    차트 변경이 아니라 표를 나누는 기준이 바뀌므로 새로 검색한다 (RECHART 로 가면 직전 표로 차트만 다시 그림)"""
    if not last_ok or parsed.chart or parsed.surfaces:
        return None
    axes = [AXIS_WORDS[t] for t in parsed.residual if t in AXIS_WORDS]
    rest = [t for t in parsed.residual if t not in AXIS_WORDS and t not in SPLIT_WORDS]
    if len(axes) != 1 or rest or (not any(t in SPLIT_WORDS for t in parsed.residual) and "도" not in parsed.question):
        return None
    state = copy.deepcopy(last_ok.get("analysis_state") or {})
    raw = state.get("raw_slots") or {}
    have = [str(a) for a in (raw.get("비교축") or [])]
    new_axis = axes[0]
    if not have or new_axis in have:
        return None
    anchor = AXIS_LABEL.get(have[-1])
    prev = last_ok.get("completed_question") or ""
    if not anchor or anchor not in prev:
        return None
    completed = prev.replace(anchor, f"{anchor}·{AXIS_LABEL.get(new_axis, new_axis)}", 1)
    from backend.agent.conversation.state import refresh_bundle
    raw = {**raw, "비교축": [*have, new_axis]}
    if new_axis in AXIS_VALUES and not raw.get(new_axis):
        raw[new_axis] = list(AXIS_VALUES[new_axis])
    subs = [{**s, "비교축": [*(s.get("비교축") or have), new_axis],
             **({new_axis: list(AXIS_VALUES[new_axis])} if new_axis in AXIS_VALUES and not s.get(new_axis) else {})}
            for s in state.get("sub_slots") or []]
    return completed, refresh_bundle({**state, "raw_slots": raw, "sub_slots": subs})


def continue_slot(ctx: Ctx, selections: dict, surfaces: dict | None = None) -> TurnResult:
    p = ctx.pending
    plan = TurnPlan.model_validate(p["plan"]).model_copy(update={"by": "pending"})
    rec, cap = restore.Recorder(), Capture()
    prev = {"analysis": p["resume"]["analysis"]}
    from backend.schemas.conversation import SlotChange
    changes = {k: SlotChange(op="replace", values=[str(x) for x in v], surfaces=(surfaces or {}).get(k) or [])
               for k, v in selections.items()}
    raw = ((prev["analysis"] or {}).get("state") or {}).get("raw_slots") or {}
    completed = compose_question(p["completed_question"], changes, raw) or _with_slots(p["completed_question"], changes)
    out = run_turn_pipeline(p["question"], **ctx.opts(), previous=prev, selections=selections, search_fn=rec,
                            mods=_mods(ctx, cap), query_id=(prev["analysis"] or {}).get("query_id"))
    pend = pending_from(out, plan, p["question"], completed, p["base_turn_no"], rec.calls)
    return TurnResult(out, plan, completed, rec.calls, cap.adopted((out.get("modules") or {}).get("module3")),
                      rerun=["analyze(state)", "search", "modules"], skipped=["rewrite"], pending=pend)


def continue_selection(ctx: Ctx, sels: list[dict], previous: dict) -> TurnResult:
    p = ctx.pending
    plan = TurnPlan.model_validate(p["plan"])
    cap = Capture()
    out = run_turn_pipeline(p["question"], **ctx.opts(), previous=previous, view_selections=sels, mods=_mods(ctx, cap))
    calls = [(u, c) for u, c in p["resume"].get("recorder_calls") or []]
    a = (previous or {}).get("analysis") or {}
    return TurnResult(out, plan, p["completed_question"], calls, cap.adopted((out.get("modules") or {}).get("module3")),
                      rerun=["select", "modules"], skipped=["rewrite", "search"],
                      pending=pending_from(out, plan, p["question"], p["completed_question"], p["base_turn_no"], calls),
                      analysis_state=a.get("state"), query_id=p["resume"].get("query_id"))


# ── REFILTER ─────────────────────────────────────────────────────
def _unmet(record, slots) -> bool:
    keymap = {"시점": "시점", "지역": "지역", "성별": "성별", "연령": "연령"}
    for n in record.get("notes") or []:
        if isinstance(n, dict) and n.get("slot") in {keymap.get(s, s) for s in slots}:
            if n.get("requested") != n.get("applied"):
                return True
    return False


def adopted_records(vs: dict) -> dict[str, list[dict]]:
    """단위별로 최종 답변에 채택된 Record — views.records 중 match.selected=False(자동 선택에서 고르지 않은 무리)와
    이어붙인 조각을 뺀 것. unit.views 는 선택에서 빠진 후보까지 담으므로 조건 검사 대상이 아니다"""
    unit_of = {}
    for u in vs.get("units") or []:
        for v in u.get("views") or []:
            unit_of[v["record"]["id"]] = u["unit_id"]
        for r in (u.get("selected") or {}).get("records") or []:     # 선택으로 다시 만든 View
            unit_of.setdefault(r["id"], u["unit_id"])
    out: dict[str, list[dict]] = {u["unit_id"]: [] for u in vs.get("units") or []}
    for r in vs.get("records") or []:
        if (r.get("match") or {}).get("selected") is False or r.get("stitch"):
            continue
        out.setdefault(unit_of.get(r["id"], "?"), []).append(r)
    return out


NON_LABEL_COLS = ("시점", "항목", "값")


def _role(filters: dict | None) -> str:
    r = (filters or {}).get("역할")
    return "/".join(map(str, r)) if isinstance(r, (list, tuple)) else (str(r) if r else "주")


def _nation_names(value: str) -> set[str]:
    """요청 국적 하나의 허용 이름 — 대표명 + 별칭 (rule_dict.json 국적). '중국' 과 '한국계 중국' 은 다른 국가다"""
    from backend.rag.query_analyzer.extract import COUNTRY_ALIASES
    import re
    sq = lambda t: re.sub(r"\s+", "", str(t))  # noqa: E731
    v = sq(value)
    rep = next((c for c, names in COUNTRY_ALIASES.items() if v == sq(c) or v in {sq(n) for n in names}), None)
    return {v} | ({sq(rep), *(sq(n) for n in COUNTRY_ALIASES[rep])} if rep else set())


def _cell_name(cell) -> str:
    """괄호 주석은 한글이 없는 것만 지운다 ('(Chinese)'·'(CHN)'). '(한국계)' 같은 한글 괄호는 분류 조건이라 보존 →
    '중국(한국계)' ≠ '중국'. View 행에는 분류 코드가 없어(build.py 라벨 열만 조회) 이름으로만 비교한다"""
    import re
    s = re.sub(r"[(（]([^)）]*)[)）]", lambda m: m.group(0) if re.search(r"[가-힣]", m.group(1)) else "", str(cell))
    return re.sub(r"\s+", "", s)


def _period_match(label, requested) -> bool:
    """시점 라벨(2025 · 2025.01 · 2025 1분기)과 요청 시점(2025 · 2025년 1월) — 연도, 요청에 월이 있으면 월간 라벨의 월까지"""
    import re
    got, want = re.findall(r"\d+", str(label)), re.findall(r"\d+", str(requested))
    if not got or not want or got[0] != want[0]:
        return False
    if len(want) < 2:
        return True
    m = re.match(r"\s*\d{4}\.(\d{1,2})", str(label))
    return bool(m) and int(m.group(1)) == int(want[1])


def _has_value(v) -> bool:
    return v is not None and not (isinstance(v, float) and v != v)


def _expected_raw(changes: dict, base: dict | None) -> dict:
    """실행한 상태의 슬롯 — 기준 상태에 같은 변경을 다시 적용 (refilter 가 실행한 것과 같은 refilter_state)"""
    from backend.agent.conversation.state import refilter_state
    st = (base or {}).get("analysis_state")
    if st:
        new, codes = refilter_state(st, changes)
        if not codes:
            return new.get("raw_slots") or {}
    return {k: list(ch.values) for k, ch in changes.items() if ch.op != "remove"}


def _age_range(v) -> tuple[int, int | None] | None:
    """요청·표의 연령 표기 → (from, to). '20대' → (20, 29). 해석할 수 없으면 None (합계 '계' 포함)"""
    import re
    from backend.rag.ingestion.normalize import parse_age
    f, t = parse_age(str(v))
    if f is not None:
        return f, t
    m = re.fullmatch(r"\s*(\d+)\s*대\s*", str(v))
    return (int(m.group(1)), int(m.group(1)) + 9) if m else None


def _covers(ranges, lo: int, hi: int | None) -> bool:
    """요청 범위 안에 드는 구간들이 범위를 빈틈없이 덮는가 (build.age_codes 의 덮기 판정과 같은 규칙)"""
    # 상한 없는 구간(65세 이상 = (65, None))은 무한대로 정렬한다 — None 과 int 비교 TypeError 방지
    inside = sorted(((f, t) for f, t in ranges if f >= lo and (hi is None or (t is not None and t <= hi))),
                    key=lambda r: (r[0], float("inf") if r[1] is None else r[1]))
    cur = lo
    for f, t in inside:
        if f > cur:
            return False
        cur = max(cur, (t if t is not None else 10**6) + 1)
    return bool(inside) and (hi is None and cur >= 10**6 or hi is not None and cur > hi)


def _unit_key(filters: dict | None) -> tuple[str, str]:
    """[NEW 17차] 요청 단위 키 = (역할, 측정 서명). REFILTER 의 측정 변경 판정과 같은 state.measure_sig"""
    from backend.agent.conversation.state import measure_sig
    return _role(filters), measure_sig(filters)


def _measure_name(filters: dict | None) -> str:
    f = filters or {}
    return "·".join(map(str, (f.get("지표") or []) + (f.get("대상") or []))) or _role(f)


def _unit_slots(filters: dict | None, changes: dict, fallback: dict) -> dict:
    """[NEW 18차] 단위가 실행한 슬롯(filters)에 병합 변경 적용 — refilter_state 가 하위 슬롯마다 하는 것과 같은 _apply.
    remove 이면서 단위에 그 슬롯이 없으면 건너뛴다. _apply 가 오류 코드를 내면 전체 상태 기준 값(fallback)"""
    from backend.agent.conversation.state import _apply
    # 역할은 문자열일 수 있다 (분모) — 버리면 키가 주 역할로 바뀐다
    slots = {k: (list(v) if isinstance(v, (list, tuple)) else v) for k, v in (filters or {}).items()}
    for slot, ch in changes.items():
        if ch.op == "remove" and not slots.get(slot):
            continue
        vals, code = _apply(slot, slots.get(slot), ch)
        if code:
            return fallback
        slots[slot] = vals
    return slots


def _cells_of(slots: dict, need_nat: bool = True) -> list[tuple]:
    """[NEW 18차] 기대 셀 = 시점 × 지역 × 성별 × 연령 × 국적 (값이 있는 슬롯만 축, 국적은 항상).
    [NEW 21차] need_nat=False 면 국적 값이 없을 때 국적 축을 [None] 으로 (범위 밖 하위 질문 — 국적 조건 없는 셀)"""
    import itertools
    from backend.agent.conversation.values import normalize_value
    axis = lambda k, f=str: [f(v) for v in slots.get(k) or []] or [None]  # noqa: E731
    nat = [str(v) for v in slots.get("국적") or []] or ([] if need_nat else [None])
    return list(itertools.product(axis("시점"), axis("지역"), axis("성별", lambda v: normalize_value("성별", v)),
                                  axis("연령"), nat))


def _expected_subs(changes: dict, base: dict | None) -> list[dict] | None:
    """[NEW 20차] 갱신된 요청의 하위 질문별 슬롯 — refilter_state(기준 상태, 변경) 의 sub_slots (없으면 [raw_slots]).
    실행과 같은 범위(SlotChange.scope)가 반영된다. 기준 분석 상태가 없거나 적용 오류면 None"""
    from backend.agent.conversation.state import refilter_state
    st = (base or {}).get("analysis_state")
    if not st:
        return None
    expected, codes = refilter_state(st, changes)
    if codes:
        return None
    return expected.get("sub_slots") or [expected.get("raw_slots") or {}]


def _label_rows(records: list[dict], need_nat: bool = True) -> list[dict]:
    """[MOVED 21차] nationality_missing 내부 rows_of → 모듈 함수 (scope_drift 와 공유).
    채택 Record 의 행을 분류 축별 값으로 푼다. 분류 열은 수집 단계와 같은 normalize.level_kind 로 특정.
    need_nat=True 면 국적 열이 없는 표는 건너뛴다 (국적 셀 검사)"""
    from backend.agent.conversation.values import normalize_value
    from backend.rag.ingestion.normalize import level_kind
    from backend.rag.view.build import sex_name
    rows = []
    for r in records:
        t = r.get("table") or {}
        cols = list(t.get("columns") or [])
        kind = {i: level_kind(c, []) for i, c in enumerate(cols) if c not in NON_LABEL_COLS}
        nat_i = [i for i, k in kind.items() if k == "nationality"]
        if need_nat and not nat_i:
            continue
        reg_i = [i for i, k in kind.items() if k == "regions"]
        sex_i = [i for i, k in kind.items() if k == "sex"]
        age_i = [i for i, k in kind.items() if k == "ages"]
        idx = {c: (cols.index(c) if c in cols else None) for c in ("시점", "항목", "값")}
        for row in t.get("rows") or []:
            get = lambda i: row[i] if i is not None and i < len(row) else None  # noqa: E731
            age = next((rg for i in age_i if (rg := _age_range(get(i))) is not None), None)
            rows.append({
                "nat": {_cell_name(get(i)) for i in nat_i if get(i) is not None},
                "reg": {normalize_value("지역", get(i)) for i in reg_i if get(i) is not None} if reg_i else None,
                "sex": {normalize_value("성별", sex_name(get(i))) for i in sex_i if get(i) is not None} if sex_i else None,
                "item": get(idx["항목"]), "age": age, "has_age_col": bool(age_i),
                "per": get(idx["시점"]), "val": get(idx["값"])})
    return rows


def _row_ok(row: dict, cell: tuple, names: dict) -> bool:
    """[MOVED 21차] nationality_missing 내부 base_ok → 모듈 함수. 셀의 국적이 None 이면 국적 조건을 보지 않는다.
    지역 열이 없는 표는 지역 분류가 없는 표라 요청이 전국일 때만 인정"""
    from backend.agent.conversation.values import normalize_value
    from backend.rag.view.build import asked_sex
    p, rg, sx, _, n = cell
    nationwide = normalize_value("지역", "전국")
    return ((n is None or bool(row["nat"] & names[n]))
            and (rg is None or (normalize_value("지역", rg) in row["reg"] if row["reg"] is not None
                                else normalize_value("지역", rg) == nationwide))
            and (sx is None or (sx in row["sex"] if row["sex"] is not None
                                else row["item"] is not None and asked_sex(str(row["item"]), sx)))
            and (p is None or _period_match(row["per"], p))
            and _has_value(row["val"]))


def _cell_covered(rows: list[dict], cell: tuple, names: dict) -> bool:
    """[NEW 21차] 셀 하나에 유효한 값이 있는가 — 연령 요청이면 다른 축이 맞는 행들의 연령 구간이 요청 범위를 빈틈없이 덮어야 한다"""
    cand = [row for row in rows if _row_ok(row, cell, names)]
    if cell[3] is None:
        return bool(cand)
    want = _age_range(cell[3])
    return want is not None and _covers([row["age"] for row in cand if row["age"] is not None], *want)


TOTAL_LABELS = {"계", "합계", "전체", "소계", "총계"}
DRIFT_SLOTS = ("시점", "지역", "성별", "연령", "국적")


def scope_drift(out: dict, changes: dict, base: dict | None = None) -> list[str]:
    """[NEW 20차] 국적 변경의 적용 범위 밖 하위 질문이 원래 조회 그대로인지 — 어긋난 하위 질문 라벨 목록.
    범위 밖 하위 질문마다
      (a) 대응 단위: 같은 키(역할 + 측정)의 결과 단위 중 filters 의 셀 슬롯이 기대 슬롯과 같은 단위. 없으면 어긋남
          [CHANGED 21차] 이전: 키만으로 대응 — 같은 지표를 하위 질문마다 다른 지역으로 조회하면 다른 지역 단위까지 비교했다
      (b) [NEW 21차] 대응 단위의 채택 행이 기대 셀(시점 × 지역 × 성별 × 연령 [× 국적])마다 유효한 값을 가져야 한다.
          filters 는 재검색 요청 조건일 뿐 채택 표가 그 조건을 담는다는 보장이 없다. 채택 Record 가 없어도 어긋남
      (c) 기대 국적이 없으면 채택 행의 국적 열이 모두 합계 라벨(집계 수준 유지)이어야 한다
    범위가 전체(None)면 검사 대상 없음"""
    import re
    from backend.agent.conversation.scope import label_of
    from backend.agent.conversation.values import normalize_value
    from backend.rag.ingestion.normalize import level_kind
    ch = changes.get("국적")
    subs = _expected_subs(changes, base)
    n_subs = len(((base or {}).get("analysis_state") or {}).get("sub_slots") or [])
    if ch is None or ch.scope is None or subs is None or n_subs < 2:
        return []
    vs = out.get("views") or {}
    adopted = adopted_records(vs)
    norm = lambda slot, vals: {normalize_value(slot, v) if slot in ("시점", "지역", "성별") else re.sub(r"\s+", "", str(v))  # noqa: E731
                               for v in vals or []}
    drift = []
    for i, e in enumerate(subs):
        if i in ch.scope:
            continue
        # [CHANGED 21차] 이전: units = 키가 같은 결과 단위 전부 + 단위마다 filters 불일치면 어긋남
        units = [u for u in vs.get("units") or [] if _unit_key(u.get("filters")) == _unit_key(e)
                 and all(norm(sl, (u.get("filters") or {}).get(sl)) == norm(sl, e.get(sl)) for sl in DRIFT_SLOTS)]
        bad = not units
        cells = _cells_of(e, need_nat=False)
        names = {c[4]: _nation_names(c[4]) for c in cells if c[4] is not None}
        for u in units:
            recs = adopted.get(u["unit_id"]) or []
            rows = _label_rows(recs, need_nat=False)
            if not recs or not all(_cell_covered(rows, c, names) for c in cells):
                bad = True                     # [NEW 21차] 채택 표의 시점·지역·값이 기대 조회와 다르다
            if e.get("국적"):
                continue
            for r in recs:
                t = r.get("table") or {}
                cols = list(t.get("columns") or [])
                nat_i = [i2 for i2, c in enumerate(cols) if c not in NON_LABEL_COLS and level_kind(c, []) == "nationality"]
                if any(_cell_name(row[j]) not in TOTAL_LABELS for row in t.get("rows") or [] for j in nat_i if j < len(row)):
                    bad = True                     # 국적별로 나뉜 행 — 집계 수준이 바뀌었다
        if bad:
            drift.append(label_of(e, subs, i))
    return drift


def nationality_missing(out: dict, changes: dict, base: dict | None = None) -> list[str]:
    """[NEW] 실행한 요청의 셀 중 최종 채택 View 에서 유효한 값으로 확인되지 않는 셀 (라벨 목록).
    국적은 View 가 분류·항목을 찾는 보조 단어라(build.extra_stems) 빠져도 notes 에 남지 않는다 → 행을 직접 본다.
      셀 축: 시점 × 지역 × 성별 × 연령 × 국적 중 값이 있는 슬롯 (result_axes 와 같은 축 집합).
             기대 셀은 요청 단위마다 — 그 단위가 실행한 슬롯(기준 units[].filters) + 병합 변경 (18차, 하위 질문별 지역·시점)
      검사 단위: 실행 전 기준 상태(base=last_ok)에서 국적 필터가 있던 단위의 (역할, 측정 서명) — 재검색이 국적 필터를 잃어도 검사.
                 결과 단위는 같은 키로만 대응하고 요청 단위마다 독립 판정 (지표가 다른 행이 한 셀을 나눠 채우지 않게).
                 키가 맞는 결과 단위·채택 Record 가 없으면(재검색이 지표·역할을 바꿈) 그 요청 단위의 셀 전부 누락.
                 기준에 국적 단위가 없으면 국적 필터가 있는 결과 단위(없으면 주 역할) 각각을 따로 검사. 요청 단위가 2개 이상이면 라벨 앞에 측정 이름
      행 대조 (분류 열은 수집 단계와 같은 normalize.level_kind 로 특정):
        국적 — 국적 열 이름이 대표명·별칭과 정확히 같음 (한글 괄호 보존)
        지역 — 지역 열과 일치. 지역 열이 없는 표는 지역 분류가 없는 표(View 는 모든 분류를 열로 낸다)라 요청이 전국일 때만
        성별 — 성별 열과 일치, 없으면 항목 이름의 성별(build.asked_sex), 둘 다 없으면 불일치
        연령 — 다른 축이 맞고 값이 있는 행들의 연령 구간이 요청 범위를 빈틈없이 덮음. 연령 열이 없거나 요청을 해석 못 하면 불일치
        시점 — 라벨의 연도(월 요청이면 월간 라벨의 월) · 값 — None·NaN 아님"""
    from backend.agent.conversation.rules import _disp
    # [CHANGED 18차] 이전: raw = _expected_raw(changes, base) 로 전체 질문 셀을 한 번 만들어 모든 단위에 적용
    #   → 하위 질문의 지역이 다르면(서울 인구 · 부산 가구) 요청에 없던 교차 셀(부산 인구)까지 요구했다
    raw = _expected_raw(changes, base)

    def label(c):
        p, r, sx, a, n = c
        return " ".join(x for x in (_disp("시점", p) if p else "", _disp("지역", r) if r else "", sx or "", a or "", n) if x)

    vs = out.get("views") or {}
    adopted = adopted_records(vs)
    # [CHANGED 17차] 이전: by_role.setdefault(_role(u.get("filters")), []).extend(...) — 역할로만 묶어 지표가 다른 행을 함께 대조
    by_key: dict[tuple[str, str], list[dict]] = {}
    for u in vs.get("units") or []:
        by_key.setdefault(_unit_key(u.get("filters")), []).extend(adopted.get(u["unit_id"]) or [])
    targets: dict[tuple[str, str], tuple[str, list[tuple]]] = {}

    def add_target(slots):
        _, cells = targets.setdefault(_unit_key(slots), (_measure_name(slots), []))
        cells.extend(c for c in _cells_of(slots) if c not in cells)     # 같은 키 하위 질문의 셀은 합집합 (교차 조합 없음)

    # [CHANGED 19차] 기대값의 출처 = 갱신된 요청 상태 (refilter_state, SlotChange.scope 반영) — 실행과 같은 범위.
    #   하위 질문이 있으면 sub_slots, 없으면 raw_slots 중 국적 값이 있는 것. 기준에 국적이 없던 하위 질문도 범위에 들면 검사한다.
    #   이전: 기준에서 국적 필터가 있던 단위 + 단위별 _apply(18차), 없으면 결과 단위 filters(17차 보정) — 결과 필터 경로는 삭제
    expected = _expected_subs(changes, base)
    if expected is not None:
        for slots in expected:
            if (slots or {}).get("국적"):
                add_target(slots)
    elif base is not None:                  # 분석 상태가 없는 기준 — 기준 단위 filters + 변경 (18차 방식)
        for u in base.get("units") or []:
            if (u.get("filters") or {}).get("국적"):
                add_target(_unit_slots(u.get("filters"), changes, raw))
    else:                                   # 기준 없음(테스트 전용 호출) — 국적 필터가 있는 결과 단위(없으면 주 역할)
        res_units = vs.get("units") or []
        pick = [u for u in res_units if (u.get("filters") or {}).get("국적")] or [
            u for u in res_units if _role(u.get("filters")) == "주"]
        for u in pick:
            add_target(_unit_slots(u.get("filters"), changes, raw))
    if not targets:
        targets = {("주", ""): ("주", _cells_of(raw))}
    names = {v: _nation_names(v) for c in (c for _, cs in targets.values() for c in cs) for v in [c[4]]}
    # [MOVED 21차] 행 파싱(rows_of)·셀 대조(base_ok)·연령 덮기 → _label_rows · _row_ok · _cell_covered (scope_drift 와 공유)
    prefix = len(targets) > 1
    missing: list[str] = []
    for key, (measure, cells) in targets.items():
        rows = _label_rows(by_key.get(key) or [])
        for c in cells:
            ok = _cell_covered(rows, c, names)
            lab = f"{measure} {label(c)}" if prefix else label(c)
            if not ok and lab not in missing:
                missing.append(lab)
    return missing


def check_refilter(out: dict, changes: dict, base: dict | None = None) -> tuple[str, str]:
    """ok | selection | fallback (NEW 로 전환할 사유). 판정은 최종 채택 Record 만 본다 —
    채택된 자료 중 하나라도 바꾼 조건을 못 맞추면(대체 연도·값 없음) 그 자료로 답하지 않고 NEW 로 전환"""
    if out.get("status") == "needs_selection":
        return "selection", ""
    vs = out.get("views") or {}
    if out.get("status") != "ok" or not vs.get("records"):
        return "fallback", f"status={out.get('status')}, records={len(vs.get('records') or [])}"
    # [CHANGED] 이전: unit.views 전체(선택에서 빠진 후보 포함)를 보고 all(_unmet) — 제외된 후보 하나만 맞아도 통과했다
    for uid, recs in adopted_records(vs).items():
        if not recs:
            return "fallback", f"단위 {uid} 에 채택된 고정 표 View 없음"
        miss = [r["id"] for r in recs if _unmet(r, changes)]
        if miss:
            return "fallback", f"단위 {uid} 의 채택 자료 {miss[:2]} 에 바꾼 조건이 반영되지 않음 (대체 연도·값 없음)"
    # [NEW] 국적은 notes 로 누락이 드러나지 않는다 — 행 기준 확인
    if "국적" in changes and changes["국적"].op != "remove":
        drift = scope_drift(out, changes, base)          # [NEW 20차] 적용 범위 밖 조회 보존
        if drift:
            return "fallback", f"적용 범위 밖 {drift[:3]} 조회 조건 변경"
        lost = nationality_missing(out, changes, base)
        if lost:
            return "fallback", f"채택 자료에 국적 조합 {lost[:3]} 값 없음"
    return "ok", ""


def refilter(ctx: Ctx, plan: TurnPlan, question: str) -> TurnResult:
    lo = ctx.last_ok
    if lo.get("stitched"):
        return new(ctx, plan, question, _compose_or_none(ctx, plan) or question, note="이어붙인 표 → NEW 전환")
    new_state, codes = refilter_state(lo["analysis_state"], plan.changed_slots)
    if codes:
        return clarify(ctx, plan.model_copy(update={"action": "CLARIFY", "clarify": ClarifyInfo(
            kind="choice", question=explain_codes(codes), reason=",".join(codes))}), question)
    completed = _compose_or_none(ctx, plan, final=_final_of(new_state, plan))
    if completed is None:
        return clarify(ctx, plan.model_copy(update={"action": "CLARIFY", "clarify": ClarifyInfo(
            kind="choice", question="바꾼 조건을 질문에 반영하지 못했어요. 새 질문으로 다시 물어봐 주세요.")}), question)
    merged = new_state.get("raw_slots") or {}
    errs = verify(lo["completed_question"], completed, plan.changed_slots, merged)
    if errs:
        return clarify(ctx, plan.model_copy(update={"action": "CLARIFY", "clarify": ClarifyInfo(
            kind="choice", question=f"이렇게 이해했어요: {completed} — 맞나요?",
            options=[{"id": "yes", "label": "맞아요"}, {"id": "no", "label": "아니요"}], reason=",".join(errs))}),
            question, choices={"yes": {"action": "NEW", "question": completed}})
    rec, cap = restore.Recorder(), Capture()
    pinned = restore.make_pinned(lo, rec)
    out = run_turn_pipeline(completed, **ctx.opts(), analysis_state=new_state, query_id=lo["query_id"],
                            search_fn=pinned, on_ambiguous=restore.keep_choice(lo), mods=_mods(ctx, cap))
    # 측정 단위가 그대로인지 (state 경로라 바뀌지 않아야 정상)
    prev_sigs = {u["unit_id"]: u["measure_sig"] for u in lo.get("units") or []}
    from backend.agent.conversation.state import measure_sig
    for u in (out.get("views") or {}).get("units") or []:
        if u["unit_id"] in prev_sigs and measure_sig(u.get("filters")) != prev_sigs[u["unit_id"]]:
            return new(ctx, plan, question, completed, note="측정 단위가 달라져 NEW 전환")
    verdict, why = check_refilter(out, plan.changed_slots, lo)
    if verdict == "fallback":
        return new(ctx, plan, question, completed, note=f"REFILTER 미반영 → NEW 전환: {why}")
    pend = pending_from(out, plan, question, completed, lo.get("turn_no", 0), rec.calls)
    return TurnResult(out, plan, completed, rec.calls, cap.adopted((out.get("modules") or {}).get("module3")),
                      rerun=["analyze(state)", "views(pinned)", "modules"], skipped=["rewrite", "search"],
                      pending=pend, chart_request=lo.get("chart_request"))


def _final_of(new_state: dict, plan: TurnPlan) -> dict[str, list[str]]:
    """상태 갱신 뒤 확정한 슬롯별 남은 값 — 완성 질문은 이 값으로 구성한다 (KOS-65)"""
    raw = new_state.get("raw_slots") or {}
    return {slot: [str(v) for v in raw.get(slot) or []] for slot in plan.changed_slots}


def _compose_or_none(ctx, plan, final: dict | None = None):
    lo = ctx.last_ok
    raw = (lo.get("analysis_state") or {}).get("raw_slots") or {}
    q = compose_question(lo["completed_question"], plan.changed_slots, raw, final)
    return q or compose_llm(lo["completed_question"], plan.changed_slots, ctx.budget, ctx.chat_fn, final)


def hold_pending(ctx: Ctx, plan: TurnPlan, message: str) -> TurnResult:
    """같은 확인 대기(같은 pending_id)를 유지한 채 이유를 알린다 — 분석 상태·대기 질문은 바꾸지 않는다"""
    p = ctx.pending
    out = {"question": p["question"], "status": "needs_clarification", "analysis": copy.deepcopy(p["resume"]["analysis"]),
           "views": None, "records": [], "result": None, "notes": [f"[대화] {message}"], "timings": {}, "saved": None}
    return TurnResult(out, plan.model_copy(update={"by": "pending"}), p["completed_question"], pending=p,
                      skipped=["all"], notes=[message])


def continue_pending_removal(ctx: Ctx, plan: TurnPlan, parsed) -> TurnResult:
    """확인 대기(slot) 중 제외 표현 — 대기 질문의 분석 상태에서만 값을 뺀다 (P1, KOS-65).
    규칙과 모델 경로가 모두 이 함수를 지난다: 대기 상태를 바꾸기 직전에 사용자 입력의 제외 표현·계획의 제거 대상·
    대기 질문의 기준값을 서버에서 대조하고, 근거가 부족하면 대기 상태를 유지한 채 확인한다"""
    p = ctx.pending
    analysis = copy.deepcopy(p["resume"]["analysis"])
    state = analysis.get("state") or {}
    plan = plan.model_copy(update={"by": "pending"})
    if errs := check_pending_change(plan, parsed, state):
        return hold_pending(ctx, plan, explain_codes(errs))
    if state.get("raw_slots") is None or not state.get("bundle"):
        return hold_pending(ctx, plan, explain_codes([f"REMOVE_NO_BASE:{next(iter(plan.changed_slots), '')}"]))
    new_state, codes = refilter_state(state, plan.changed_slots)
    if codes:
        return hold_pending(ctx, plan, explain_codes(codes))
    completed = compose_question(p["completed_question"], plan.changed_slots, state.get("raw_slots") or {},
                                 _final_of(new_state, plan))
    if completed is None:
        return hold_pending(ctx, plan, explain_codes(["COMPOSE_FAILED"]))
    rec, cap = restore.Recorder(), Capture()
    out = run_turn_pipeline(completed, **ctx.opts(), analysis_state=new_state, search_fn=rec, mods=_mods(ctx, cap),
                            query_id=analysis.get("query_id"))
    pend = pending_from(out, plan, p["question"], completed, p["base_turn_no"], rec.calls)
    return TurnResult(out, plan, completed, rec.calls, cap.adopted((out.get("modules") or {}).get("module3")),
                      rerun=["analyze(state)", "search", "modules"], skipped=["rewrite"], pending=pend)


# ── RECHART ──────────────────────────────────────────────────────
def _module2_pre(vs, use_llm=True):
    """QA 의 prepare_m2 와 같은 공개 변환으로 모듈 2 입력을 만들고 미리 실행 → (bundle, view_input, 출력)"""
    from backend.agent.chart_decision import run_chart_decision
    from backend.agent.modules import split_roles_linked, view_input_of
    from backend.schemas.query import QueryBundle
    vb = dict(vs.get("view_bundle") or {})
    vb.setdefault("query_id", vs.get("query_id"))
    vb.setdefault("original", vs.get("original") or "")
    vb, view_input, _, _ = split_roles_linked(vb, view_input_of(vs))
    bundle = QueryBundle.model_validate(vb).model_dump(mode="json", by_alias=True)
    return bundle, view_input, run_chart_decision(bundle, view_input, use_llm=use_llm)


def _chart_ok(out, target) -> bool:
    mods = out.get("modules") or {}
    qa = mods.get("qa") or {}
    if mods.get("chart_errors") or any(i.get("severity") == "error" and str(i.get("point", "")).startswith(("M3", "M5"))
                                       for i in qa.get("issues") or []):
        return False
    if any(r.get("result") == "failed" for r in qa.get("retries") or []):
        return False
    types = [d.get("chart_type") or d.get("type") for d in mods.get("drawn") or []] or \
            [c.get("chart_type") for c in (mods.get("module3") or {}).get("charts") or []]
    return bool(types) and all(t == target for t in types if t)


def rechart(ctx: Ctx, plan: TurnPlan, question: str) -> TurnResult:
    lo, chart = ctx.last_ok, plan.chart
    completed_chart = chart_norm.replace_chart(lo["completed_question"], chart)
    if lo.get("stitched"):
        return new(ctx, plan, question, completed_chart, note="이어붙인 표 → NEW 전환")
    # 1) 복원: 분석 상태 + 고정 표 (HCX 0회)
    rec = restore.Recorder()
    base = run_turn_pipeline(lo["completed_question"], **{**ctx.opts(), "answer_mode": "none"},
                             analysis_state=lo["analysis_state"], query_id=lo["query_id"],
                             search_fn=restore.make_pinned(lo, rec), on_ambiguous=restore.keep_choice(lo))
    verdict, info = restore.restore_match(lo, base)
    if verdict == "failed":
        return new(ctx, plan, question, completed_chart, note=f"복원 실패 → NEW 전환: {info}")
    if verdict == "changed":
        return clarify(ctx, plan.model_copy(update={"action": "CLARIFY", "clarify": ClarifyInfo(
            kind="choice", question="자료가 갱신되었습니다. 새 자료로 다시 그릴까요?",
            options=[{"id": "refresh", "label": "새 자료로 다시 그리기"}, {"id": "cancel", "label": "그만두기"}])}),
            question, choices={"refresh": {"action": "NEW", "question": completed_chart}})
    # 2) 차트 표현 교체 (original · rewritten · sub_questions) + 사후 조건
    vs = copy.deepcopy(base["views"])
    vs["view_bundle"] = chart_norm.replace_in_bundle(vs.get("view_bundle") or {}, chart)
    vs["original"] = vs["view_bundle"].get("original")
    ok, why = chart_norm.chart_applied(vs["view_bundle"], chart.target)
    if not ok:
        return clarify(ctx, plan.model_copy(update={"action": "CLARIFY", "clarify": ClarifyInfo(
            kind="choice", question=f"요청한 차트({chart.phrase})를 적용하지 못했어요. 지원하는 차트 중에서 골라 주세요.",
            options=chart_norm.supported_options(), reason=why or "")}),
            question, choices={o["id"]: {"action": "RECHART", "target": o["id"]} for o in chart_norm.supported_options()})
    analysis = copy.deepcopy(base["analysis"])
    analysis["view_bundle"] = vs["view_bundle"]
    out = {**base, "analysis": analysis, "views": vs, "notes": list(base.get("notes") or [])}
    skipped = ["rewrite", "search"]
    cap = Capture()
    if ctx.body.answer_mode != "modules":
        from backend.agent.conversation.pipeline import _answer_default
        out["result"] = _answer_default(completed_chart, analysis, vs, ctx.body.max_rows)
        return TurnResult(out, plan, completed_chart, rec.calls, None, chart.model_dump(mode="json"),
                          rerun=["views(pinned)", "answer"], skipped=skipped)
    # 3) Decision 재사용 (호환될 때만) — 모듈 2 를 같은 입력으로 미리 실행
    mapped, extra = None, {}
    try:
        bundle, view_input, pre = _module2_pre(vs)
        new_ids = {r["id"] for r in vs.get("records") or []}
        cand = restore.remap_decision(lo.get("decision"), info) if lo.get("decision") else None
        compat, why = restore.decision_compatible(cand, pre.get("chart_plan"), new_ids, chart.target)
        if compat:
            mapped = cand
            extra = {"chart_decision": Module2Memo(bundle, view_input, True, pre)}
        else:
            out["notes"].append(f"[대화] Decision 재사용 안 함: {why}")
    except Exception as e:  # noqa: BLE001 (입력 동등성을 보장할 수 없으면 decision=None)
        out["notes"].append(f"[대화] 모듈 2 사전 결정 실패 → Decision 재사용 안 함: {e.__class__.__name__}")
    from backend.agent.conversation.pipeline import run_modules_step
    # [CHANGED KOS-69] 이전: run_modules_step(…, mapped, _mods(ctx, cap, extra)) — 항목 신뢰(switches.TRUST_LLM_ITEM)만 켠다.
    #   View 고르기는 끈다: 차트 표현을 바꾼 질문('막대그래프로')을 View 고르기 LLM 이 자료 요구로 읽어 다른 표를 고른 재현이 있었다
    #   (로컬 HCX 2026-12-07, '2021년 부산 출생아수' → 2순위 표). RECHART 는 같은 자료로 차트만 바꾼다
    run_modules_step(out, vs, analysis, ctx.body.draw, ctx.body.max_rows, mapped, _mods(ctx, cap, extra),
                     pick_views=False, trust_item=True)
    if mapped is not None and not _chart_ok(out, chart.target):
        out["notes"].append("[대화] Decision 재사용 결과가 검증을 통과하지 못해 decision 없이 1회 다시 실행")
        out = {**out, "notes": list(out["notes"])}
        cap = Capture()
        run_modules_step(out, vs, analysis, ctx.body.draw, ctx.body.max_rows, None, _mods(ctx, cap),
                         pick_views=False, trust_item=True)             # [CHANGED KOS-69] 이전: (…, None, _mods(ctx, cap))
        mapped = None
    if mapped is not None:
        skipped.append("module3_llm")
    out["status"] = "ok"
    return TurnResult(out, plan, completed_chart, rec.calls, cap.adopted((out.get("modules") or {}).get("module3")),
                      chart.model_dump(mode="json"), rerun=["views(pinned)", "chart_decision", "module3(calc)",
                                                            "module5", "module6"], skipped=skipped)


# ── 직전 답변·수치 참조: COMPUTE · REPHRASE (KOS-66) ───────────────────
class RefError(Exception):
    """참조 연산을 진행할 수 없는 사유 — code 가 validate.explain_codes 의 문구 키"""

    def __init__(self, code: str, candidates=None):
        super().__init__(code)
        self.code, self.candidates = code, candidates or []


def _col(columns: list, name: str) -> int | None:
    """CalcInput.key 의 열 이름 → View 열 번호. 정확히 같거나 앞부분이 같은 열이 하나뿐일 때만"""
    if name in columns:
        return columns.index(name)
    hits = [i for i, c in enumerate(columns) if str(c).startswith(name) or name.startswith(str(c))]
    return hits[0] if len(hits) == 1 else None


def _union_filters(facts) -> dict:
    """값마다 다른 슬롯(시점·지역·성별 …)은 합집합으로, 같은 슬롯은 그대로 — 한 View 로 다시 읽는다"""
    out: dict = {}
    for f in facts:
        for k, v in (f.filters or {}).items():
            if isinstance(v, list):
                out[k] = list(dict.fromkeys([*out.get(k, []), *v]))
            elif k not in out:
                out[k] = v
            elif out[k] != v:
                raise RefError("REQUERY_FAILED")           # 합칠 수 없는 필터 (연령 구간 등)
    return out


def _requery(facts) -> dict:
    """확정한 값의 좌표(표·필터)로 View 를 다시 만들고, 각 값이 저장된 값과 같은 행에 있는지 확인한다"""
    from backend.rag.view.build import build_view
    try:
        rec, _notes = build_view(facts[0].tbl_id, _union_filters(facts), "ref-1")
    except RefError:
        raise
    except Exception as e:  # noqa: BLE001 (원본 없음·생성 실패 → 확인 질문)
        raise RefError("REQUERY_FAILED") from e
    cols = rec["table"]["columns"]
    for f in facts:
        idx = {c: _col(cols, c) for c in f.key}
        item_col = _col(cols, "항목")
        hit = [row for row in rec["table"]["rows"]
               if all(i is not None and str(row[i]) == str(f.key[c]) for c, i in idx.items())
               and (item_col is None or f.item is None or str(row[item_col]) == str(f.item))]
        if len(hit) != 1 or hit[0][-1] is None or abs(float(hit[0][-1]) - f.value) > 1e-6 * max(1.0, abs(f.value)):
            raise RefError("STALE_FACT")
    return rec


def _ref_clarify(ctx: Ctx, plan: TurnPlan, question: str, err: RefError) -> TurnResult:
    """참조를 확정하지 못했을 때 — 추측하지 않고 이유와 (있다면) 실행 가능한 선택지만 보여 준다"""
    from backend.agent.conversation import refs as R
    msg = explain_codes([err.code])
    options, choices = [], {}
    spec = plan.refs
    if err.code == "REF_AMBIGUOUS" and spec and (spec.count or 2) == 2 and 2 <= len(err.candidates) <= 5:
        import itertools
        for i, pair in enumerate(itertools.combinations(err.candidates, 2), 1):
            cid = f"pair{i}"
            options.append({"id": cid, "label": " 와 ".join(f"{f.label} {f.display}" for f in pair)})
            choices[cid] = {"action": "COMPUTE", "refs": spec.model_dump(mode="json"), "fact_ids": [f.fact_id for f in pair]}
    if err.code in ("STALE_FACT", "REQUERY_FAILED") and spec:
        facts = err.candidates
        completed = R.completed_from_facts(spec.ops, facts) if facts else None
        if completed:
            options = [{"id": "refresh", "label": "새 자료로 다시 계산"}, {"id": "cancel", "label": "그만두기"}]
            choices = {"refresh": {"action": "NEW", "question": completed}}
    info = ClarifyInfo(kind="choice", question=msg, options=options, reason=err.code)
    return clarify(ctx, plan.model_copy(update={"action": "CLARIFY", "clarify": info}), question, choices)


def _answer_result(text: str, facts, calcs: list[dict], record_ids: list[str], caveats: list[str]) -> dict:
    sources = list(dict.fromkeys(f.kosis_url for f in facts if f.kosis_url))
    return {"answer": text, "summary": text, "key_points": [], "insufficient": False, "unverified_numbers": [],
            "used_ids": record_ids, "chart_id": None, "chart": None, "sources": sources, "caveats": caveats,
            "calculations": calcs}


def _derived_out(question: str, result: dict, m3: dict | None, step_ids: list[str], notes: list[str]) -> dict:
    return {"question": question, "status": "ok", "analysis": None, "views": None, "records": [], "result": result,
            "notes": notes, "timings": {}, "saved": None,
            "modules": {"charts": [], "chart_errors": [], "chart_plan": None, "records": [], "module3": m3,
                        "drawn": [], "notes": [],
                        "answer": {"answer": result["answer"], "insufficient": False, "method": "template", "tables": [],
                                   "caveats": [], "used_step_ids": step_ids, "notes": []},
                        "qa": {"message": "", "issues": [], "retries": [], "stopped_at": None}}}


def compute(ctx: Ctx, plan: TurnPlan, question: str, picked=None) -> TurnResult:
    """직전 답변에 보인 값으로 연산 — 값은 좌표로 다시 조회하고, 계산은 모듈 3(HCX 결정 없음), 답변은 서버 템플릿"""
    from backend.agent.chart_calculate.pipeline import run_module3
    from backend.agent.chart_calculate.planner import Decision
    from backend.agent.conversation import refs as R
    from backend.schemas.chart import Module3Request
    from backend.schemas.query import QueryBundle
    from backend.schemas.record import Record
    spec = plan.refs
    try:
        if picked is None:
            res = R.resolve(spec, ctx.history)
            if res.error:
                raise RefError(res.error, res.candidates)
            facts = res.facts
        else:
            facts = picked
        if err := R.check_series(spec.ops, facts):
            raise RefError(err, facts)
        try:
            rec = _requery(facts)
        except RefError as e:
            e.candidates = facts
            raise
        record = Record.model_validate(rec)
        decision = R.build_decision(spec.ops, facts, rec["id"])
        bundle = QueryBundle(query_id=uuid.uuid4().hex[:8], original=question, sub_questions=[question])
        out3 = run_module3(Module3Request(records=[record], query_bundle=bundle, charts=[]), Decision.model_validate(decision))
    except RefError as e:
        return _ref_clarify(ctx, plan, question, e)
    m3 = out3.model_dump(mode="json")
    calcs = m3.get("calc_results") or []
    expected = R.recompute(spec.ops, facts)
    values: dict = {}
    problems = R.verify_inputs(calcs, facts)
    for c in calcs:
        v = c.get("value")
        if c["op"] in expected and isinstance(v, (int, float)):
            values[c["op"]] = float(v)
            if not R.close(float(v), expected[c["op"]]):
                problems.append(f"RECOMPUTE_MISMATCH:{c['op']}")
        elif c["op"] == "extreme" and isinstance(v, list) and v:
            want = max(facts, key=lambda f: f.value) if "extreme_max" in spec.ops else min(facts, key=lambda f: f.value)
            if {str(k): str(x) for k, x in (v[0].get("key") or {}).items()} != {str(k): str(x) for k, x in want.key.items()}:
                problems.append("RECOMPUTE_MISMATCH:extreme")
    if any(op in ("growth_rate", "diff") and op not in values for op in spec.ops) or problems:
        return _ref_clarify(ctx, plan, question, RefError("REQUERY_FAILED", facts))
    text = R.render_compute(spec.ops, facts, values, spec.digits)
    result = _answer_result(text, facts, calcs, [rec["id"]], [])
    out = _derived_out(question, result, m3, [c["step_id"] for c in calcs],
                       [f"[대화] 직전 답변의 값 {len(facts)}개를 좌표로 다시 조회해 계산: " + ", ".join(f"{f.label} {f.display}" for f in facts)])
    results = [R.ResultRef(op=o, value=values[o], display=R.display_of(values[o], "%" if o == "growth_rate" else facts[0].unit, spec.digits if o == "growth_rate" else None),
                           unit="%" if o == "growth_rate" else facts[0].unit, inputs=[f.fact_id for f in facts]) for o in ("growth_rate", "diff") if o in values]
    derived = {"facts": [f.model_dump(mode="json") for f in facts], "results": [r.model_dump(mode="json") for r in results],
               "answer": text, "refs": R.refs_info(facts), "caveats": []}
    return TurnResult(out, plan, text, rerun=["view(좌표)", "module3(calc)", "template"], skipped=["rewrite", "search", "module3_llm", "chart"],
                      derived=derived)


def rephrase(ctx: Ctx, plan: TurnPlan, question: str) -> TurnResult:
    """직전 성공 답변의 검증된 사실로 한 문장을 만든다 (표·차트 없음, 모델 호출 없음). 구조화된 사실이 없으면 이전 답변을 그대로 안내"""
    from backend.agent.conversation import refs as R
    digests = R._digests(ctx.history)
    spec = plan.refs
    target = next((d for d in reversed(digests) if not spec.turns or d.turn_no in spec.turns), None)
    if target is None or not (target.answer or target.facts):
        return _ref_clarify(ctx, plan, question, RefError("NO_ANSWER"))
    text = R.render_rephrase(target, spec.digits)
    if text is None:
        result = _answer_result(target.answer, [], [], [], [*target.caveats, "한 문장으로 줄일 수 있는 구조화된 사실이 없어 이전 답변을 그대로 보여드려요."])
        out = _derived_out(question, result, None, [], ["[대화] 재서술할 사실이 없어 이전 답변을 그대로 안내"])
        return TurnResult(out, plan, target.completed_question, skipped=["all"])          # 성공 이력에 추가하지 않는다
    facts = list(target.facts)
    result = _answer_result(text, facts, [], [], list(target.caveats))
    out = _derived_out(question, result, None, [], [f"[대화] {target.turn_no}번째 답변의 사실로 한 문장 재서술 (표·차트 없음)"])
    derived = {"facts": [f.model_dump(mode="json") for f in facts], "results": [r.model_dump(mode="json") for r in target.results],
               "answer": text, "refs": R.refs_info(facts), "caveats": list(target.caveats)}
    return TurnResult(out, plan, target.completed_question, rerun=["template"], skipped=["analyze", "search", "modules"], derived=derived)
