"""
[NEW 12-05] View 고르기 — 검색이 준 View(1 · 2 · 3순위)를 LLM 이 모두 보고, 질문에 가장 맞는 View 를 1순위로 올린다 (모듈 2 앞)

  왜 (골든 12-05 ONE '2017년 한국인 아내와 외국인 남편의 결혼은 몇 건이야?')
    · 1순위 '시도/시군구별 외국인과의 혼인' 의 View 는 항목 '남편-전체혼인건수 · 아내-전체혼인건수' 만 담아 264,455건(전체 혼인)으로 답했다
    · 2순위 '시도/시군구/외국인 남편의 국적별 혼인' · 3순위 '한국인 아내의 혼인종류/외국인 남편의 국적별 혼인' 은 5,966건 (물은 값)
    · 1순위에 '안 맞음' 표시(notes)가 하나도 없어 규칙으로는 알 수 없다 → 행 · 열 이름을 읽는 LLM 이 필요하다
  [CHANGED 12-06] 고르는 것도 LLM 이 한다. 이전(12-05): LLM 은 View 마다 빠진 것만 적고, '1순위에 빠진 것이 있고 빠진 것이 없는 View 가
    있을 때만' 규칙이 바꿨다 → 1순위가 그럭저럭 맞으면 더 맞는 View 가 있어도 그대로였다. 검색 순위가 정확하지 않아(사용자 판단) LLM 이 셋을 견준다
  어떻게
    ① 대상: View 가 2개 이상인 하위 질문. 역할 단위(분모 · 조건) · 충돌 선택이 끝난 단위 · 이어 붙인 단위는 손대지 않는다
    ② LLM 1회 (대상 하위 질문을 모두 묶어서). 보여 주는 것: 원래 질문 · 하위 질문 · View 마다 표 이름 · 조사 · 단위 ·
       열 이름 · 열마다 행 이름 (질문의 말과 겹치는 이름 먼저, MAX_VALUES 개까지) · 검색이 남긴 표시. 값(숫자)은 보이지 않는다
    ③ LLM 은 View 마다 '질문에 답하는 데 필요한데 없는 것' 을 적고, 질문에 가장 정확하게 답하는 View 하나(best)와 이유(reason)를 적는다.
       똑같이 맞으면 번호가 작은 것(검색 순위가 높은 것)
    ④ 고른 View 를 1순위로 올린다. 비율은 분자·분모를 함께 쓸 수 있는 View 를 우선하고 필요하면 같은 단위의 분모 View 를 보존한다.
       LLM 호출 · 해석이 실패하거나 번호를 읽지 못하면 검색 순서 그대로
    ⑤ 모듈 입력 사본의 rank 만 바꾼다 → 모듈 2 · 3 · 5 · 6 이 모두 같은 View 를 쓴다. 검색 결과(ViewSet)는 바꾸지 않는다
  켜는 곳
    QA 실행 run_modules_with_qa(pick_views=True) 일 때만. 첫 질문 경로(backend/agent/pipeline.run_chat)와
    멀티턴(backend/agent/conversation)이 켜서 넘긴다 (표를 직접 고른 턴 · RECHART 는 끔). 기능 전체는 switches.USE_VIEW_PICK 으로 끈다 (테스트 기본 끔)
    [CHANGED KOS-69] 이전: 첫 질문 경로만 켜서 넘기고, 멀티턴은 넘기지 않아 지금처럼 돈다

  pick_views(view_input, question, sub_questions=None, skip_units=(), chat=None) → (새 view_input, 메모)
"""
import json
import re
from typing import Any, Callable

from pydantic import ValidationError

from backend.agent import switches
from backend.agent.chart_calculate import rate
from backend.schemas.record import Record

TAG = "[View 선택]"
RATE_SUPPORT = "rate_support_ids"
MAX_TOKENS = 1200        # [CHANGED 12-06] 이전 800 — 하위 질문마다 고른 번호 · 이유가 더 붙는다
MAX_VALUES = 15          # 열마다 보여 줄 행 이름 수 (넘으면 '… 외 N개')
MAX_YEARS = 6            # 시점이 이보다 많으면 '처음~끝 (N개)'
ROLE_KEY = "역할"
VALUE_COLUMN = "값"
TIME_COLUMN = "시점"

# [CHANGED 12-06] reason · best 를 더했다 (views 뒤 — View 마다 빠진 것을 먼저 적고 고르게)
PICK_SCHEMA = {"type": "object", "properties": {"units": {"type": "array", "items": {
    "type": "object", "properties": {
        "unit": {"type": "string"},
        "views": {"type": "array", "items": {"type": "object", "properties": {
            "view": {"type": "integer"}, "missing": {"type": "array", "items": {"type": "string"}}},
            "required": ["view", "missing"]}},
        "reason": {"type": "string"},
        "best": {"type": "integer"}},
    "required": ["unit", "views", "reason", "best"]}}}, "required": ["units"]}

PICK_SYS = """너는 통계 질문에 답할 표 조각(View)을 고르는 검토자다. 값(숫자)은 보지 않는다.
하위 질문마다 검색이 질문 조건으로 잘라 온 View 가 몇 개 주어진다 (View 번호 = 검색 순위). View 마다 표 이름 · 조사 · 단위 · 열 이름 · 열마다 행 이름이 있다.
먼저 질문 원문이 무엇을 세는지(누구 · 어떤 관계 · 국적 · 성별 · 연령 · 지역 · 분류 · 지표 · 시점)를 정한다.
그다음 View 마다 '그것을 세는 데 필요한데 이 View 에 없는 것' 을 적는다. 다 있으면 빈 목록이다.
- 행 이름이 '계' · '총계' · '전체' 처럼 합계뿐인데 질문이 그 안의 특정 구분(예: 남자, 65세 이상)을 물으면 그 구분은 없는 것이다.
- 항목 이름이 질문보다 넓은 것(예: 질문은 특정 대상의 건수인데 항목은 전체 건수)이면 그 대상 구분은 없는 것이다.
- 표 이름이나 열 이름이 질문의 조건 자체를 담고 있으면 있는 것이다 (예: 표 '65세 이상 고령자 …' 의 '계' 는 65세 이상 전체).
- 비슷한 말은 같은 것으로 본다 (예: 주거형태 ≈ 거처의 종류 · 점유형태, 결혼 ≈ 혼인).
- 질문이 연도를 정했는데 그 시점이 없으면 없는 것이다. '최근' · '최신' 처럼 연도를 정하지 않았으면 시점은 따지지 않는다.
- 질문에 없는 조건은 요구하지 않는다. 확실하지 않으면 없는 것으로 적지 않는다.
그리고 질문에 가장 정확하게 답하는 View 하나를 best 에 번호로 적는다.
- 빠진 것이 없는 View 가 있으면 그중에서 고른다. 질문이 묻는 대상 · 조건이 표 이름이나 항목 이름에 그대로 있어 바로 답이 되는 View 가 낫다.
- 똑같이 맞으면 번호가 작은 View 를 고른다.
- 모든 View 에 무언가 빠졌으면 질문의 대상 · 지표가 맞는 View 를 고른다 (시점 · 지역보다 대상 · 지표가 먼저다).
reason 에는 고른 이유를 한 문장으로 쓴다. 빠진 것은 짧은 말로 쓴다 (예: "성별 구분", "2024년"). 모든 하위 질문의 모든 View 에 하나씩 적는다.
JSON {"units": [{"unit": "U1", "views": [{"view": 1, "missing": ["…"]}, {"view": 2, "missing": []}], "reason": "…", "best": 2}]} 만 출력한다."""

# 질문 낱말 끝의 조사 (행 이름과 겹치는지 볼 때만 뗀다 — 보여 주는 순서만 바꾸므로 대강이어도 된다)
_PARTICLES = ("에서는", "으로는", "에서", "으로", "이야", "은", "는", "이", "가", "을", "를", "의", "와", "과", "에", "로", "도", "만", "야")


# ── LLM 에 보여 줄 글 ────────────────────────────────────────────
def question_words(text: str) -> set[str]:
    out = set()
    for w in re.findall(r"[0-9A-Za-z가-힣]+", text or ""):
        for p in _PARTICLES:
            if len(w) > len(p) + 1 and w.endswith(p):
                w = w[: -len(p)]
                break
        if len(w) >= 2:
            out.add(w)
    return out


def _related(value: str, words: set[str]) -> bool:
    return any(w in value for w in words)


def _values_text(column: str, values: list[str], words: set[str]) -> str:
    if column == TIME_COLUMN and len(values) > MAX_YEARS:
        vs = sorted(values)
        return f"{vs[0]}~{vs[-1]} ({len(vs)}개)"
    ordered = [v for v in values if _related(v, words)] + [v for v in values if not _related(v, words)]
    head = ordered[:MAX_VALUES]
    return ", ".join(head) + (f" … 외 {len(ordered) - len(head)}개" if len(ordered) > len(head) else "")


def _column_lines(table: dict, words: set[str]) -> list[str]:
    cols, rows = table.get("columns") or [], table.get("rows") or []
    out = []
    for i, c in enumerate(cols):
        if c == VALUE_COLUMN:
            continue
        values = list(dict.fromkeys(str(r[i]) for r in rows
                                    if isinstance(r, (list, tuple)) and i < len(r) and r[i] is not None))
        if values:
            out.append(f"{c}: {_values_text(c, values, words)}")
    return out


def _signals(view: dict) -> list[str]:
    """검색이 남긴 '안 맞음' 표시 (View · 카드 notes · match.unmet) → 문장"""
    rec = view.get("record") or {}
    items = [*(view.get("notes") or []), *(rec.get("notes") or []), *((rec.get("match") or {}).get("unmet") or [])]
    texts = [(x.get("text") if isinstance(x, dict) else str(x)) for x in items]
    return list(dict.fromkeys(t for t in texts if t))


def table_name(view: dict, names: dict[str, str]) -> str:
    rec = view.get("record") or {}
    tbl = view.get("tbl_id") or (rec.get("source") or {}).get("tbl_id") or ""
    if names.get(tbl):
        return names[tbl]
    text = rec.get("lexical_text") or tbl
    return text.split(f" {TIME_COLUMN} ")[0]


def view_lines(no: int, view: dict, names: dict[str, str], words: set[str]) -> list[str]:
    rec = view.get("record") or {}
    meta = rec.get("metadata") or {}
    extra = " · ".join(x for x in (f"조사 {meta['survey_nm']}" if meta.get("survey_nm") else "",
                                   f"단위 {meta['unit']}" if meta.get("unit") else "") if x)
    lines = [f"  View {no} · 표 '{table_name(view, names)}'" + (f" ({extra})" if extra else "")]
    lines += [f"    {x}" for x in _column_lines(rec.get("table") or {}, words)]
    if sig := _signals(view):
        lines.append(f"    검색 표시: {' / '.join(sig)}")
    return lines


def pick_prompt(question: str, targets: list[tuple[str, str, list[dict], dict[str, str]]]) -> str:
    """targets: [(LLM 용 단위 이름 U1…, 하위 질문, rank 순 View 들, {tbl_id: 표 이름})]"""
    lines = [f"[질문] {question}"]
    for label, sub, views, names in targets:
        words = question_words(f"{question} {sub}")
        lines += ["", f"[하위 질문 {label}] {'질문 전체' if sub == question else sub}"]
        for no, v in enumerate(views, 1):
            lines += view_lines(no, v, names, words)
    return "\n".join(lines)


# ── LLM ─────────────────────────────────────────────────────────
def _ask(messages: list[dict], chat: Callable[..., Any] | None) -> tuple[Any, str | None]:
    if chat is None:
        from functools import partial

        from backend.core.llm import chat as core_chat      # 실제로 부를 때만 import (테스트는 LLM 설정 없이 돈다)
        chat = partial(core_chat, model=switches.chat_model())
    try:
        return chat(messages, schema=PICK_SCHEMA, max_tokens=MAX_TOKENS), None
    except Exception as e:  # noqa: BLE001  (판정이 실패해도 답변은 낸다 — 검색 순서 그대로)
        return None, f"{e.__class__.__name__}: {str(e)[:120]}"


def _number(x: Any, n: int) -> int | None:
    """LLM 이 적은 View 번호 → 1~n 이면 그 번호, 아니면 None"""
    if isinstance(x, bool):
        return None
    try:
        k = int(x)
    except (TypeError, ValueError):
        return None
    return k if 1 <= k <= n else None


def parse_reply(raw: Any, sizes: dict[str, int]) -> dict[str, dict]:
    """LLM 응답 → {단위 이름: {"missing": {View 번호: [빠진 것]}, "best": 고른 번호 | None, "reason": 이유}}.
    모르는 단위 · 범위 밖 번호는 버린다 (best 가 범위 밖이면 None). sizes = {단위 이름: View 수}
    [CHANGED 12-06] 이전 parse_missing: 빠진 것만 읽었다"""
    if isinstance(raw, dict) and "_raw" in raw and "units" not in raw:
        raw = raw["_raw"]
    if isinstance(raw, str):
        m = re.search(r"\{.*\}", raw, re.S)
        try:
            raw = json.loads(m.group(0)) if m else {}
        except ValueError:
            raw = {}
    out: dict[str, dict] = {}
    for u in (raw or {}).get("units") or [] if isinstance(raw, dict) else []:
        if not isinstance(u, dict) or str(u.get("unit") or "").strip() not in sizes:
            continue
        label = str(u["unit"]).strip()
        missing: dict[int, list[str]] = {}
        for v in u.get("views") or []:
            if not isinstance(v, dict):
                continue
            no = _number(v.get("view"), sizes[label])
            lack = v.get("missing")
            if isinstance(lack, str):
                lack = [lack]
            if no is None or not isinstance(lack, list):
                continue
            missing[no] = [str(x).strip() for x in lack if str(x).strip()]
        out[label] = {"missing": missing, "best": _number(u.get("best"), sizes[label]),
                      "reason": str(u.get("reason") or "").strip()}
    return out


# ── 고른 View 를 1순위로 ───────────────────────────────────────────
def _reorder(views: list[dict], chosen: int) -> list[dict]:
    """rank 순 View 들 → 고른 것을 1순위로 (나머지는 원래 순서). 사본의 rank 만 바꾼다"""
    order = [views[chosen - 1]] + [v for i, v in enumerate(views, 1) if i != chosen]
    return [{**v, "rank": i} for i, v in enumerate(order, 1)]


def _sub_text(unit_id: str, question: str, sub_questions: list[str] | None, query_id: str | None) -> str:
    subs = list(sub_questions or [])
    if query_id and unit_id.startswith(f"{query_id}-"):
        tail = unit_id[len(query_id) + 1:]
        if tail.isdigit() and 1 <= int(tail) <= len(subs):
            return str(subs[int(tail) - 1])
    return question


def _usable(view: dict) -> bool:
    return ((view.get("record") or {}).get("match") or {}).get("selected", True) is not False


def _record(view: dict) -> Record | None:
    try:
        return Record.model_validate(view.get("record"))
    except ValidationError:
        return None  # 모듈 입력 검사에서 처리할 View 는 비율 후보로 쓰지 않는다.


def _rate_pick(views: list[dict], chosen: int, filters: dict, request: rate.RateRequest,
               years: list[str], regions: list[str], role_records: list[Record]) -> tuple[int, str | None]:
    """이미 넘길 View 로 계산이 되면 그대로 두고, 부족할 때만 순위 또는 분모를 보정한다."""
    records = {i: rec for i, v in enumerate(views, 1) if (rec := _record(v)) is not None}
    axis = filters.get("비교축")
    area_axis = axis if axis in ("시군구", "읍면동") else None
    ordered = [(i, records[i]) for i in (chosen, *(i for i in records if i != chosen)) if i in records]
    for i, rec in ordered:
        if rate.bind_rate(request, [rec, *role_records], years, regions, area_axis):
            return i, None
    pair = rate.bind_rate(request, [*(rec for _, rec in ordered), *role_records], years, regions, area_axis)
    if not pair:
        return chosen, None
    part, total = (candidate.operand.record_id for candidate in pair)
    for i, rec in records.items():
        if rec.id == part:
            return i, total
    return chosen, None


def pick_views(view_input: dict[str, Any], question: str, sub_questions: list[str] | None = None,
               skip_units=(), chat: Callable[..., Any] | None = None, *, role_views=()) -> tuple[dict[str, Any], list[str]]:
    """View 순서를 바꾼 사본과 메모를 돌려준다. 별도 분모는 RATE_SUPPORT 에 대표 ID 와 짝지어 넘긴다."""
    skip = set(skip_units or ())
    targets, where = [], {}
    for idx, u in enumerate(view_input.get("units") or []):
        uid = str(u.get("unit_id") or "")
        views = sorted((v for v in u.get("views") or [] if _usable(v)), key=lambda v: v.get("rank") or 99)
        if uid in skip or ((u.get("filters") or {}).get(ROLE_KEY)) or len(views) < 2:
            continue
        if len(views) != len(u.get("views") or []):     # 선택에서 빠진 View 가 섞인 단위는 손대지 않는다
            continue
        label = f"U{len(targets) + 1}"
        names = {c.get("tbl_id"): c.get("tbl_nm") for c in u.get("candidates") or [] if c.get("tbl_id") and c.get("tbl_nm")}
        targets.append((label, _sub_text(uid, question, sub_questions, view_input.get("query_id")), views, names))
        where[label] = (idx, uid)
    if not targets:
        return view_input, []

    messages = [{"role": "system", "content": PICK_SYS}, {"role": "user", "content": pick_prompt(question, targets)}]
    raw, error = _ask(messages, chat)
    if error:
        return view_input, [f"{TAG} LLM 호출 실패 → 검색 순서 그대로 ({error})"]
    got = parse_reply(raw, {label: len(views) for label, _, views, _ in targets})
    if not got:
        return view_input, [f"{TAG} LLM 응답을 읽지 못함 → 검색 순서 그대로"]

    units, notes, changed = list(view_input.get("units") or []), [], 0
    support_ids = {}
    role_records = [rec for v in role_views if _usable(v) and (rec := _record(v)) is not None]
    single = sum(not (u.get("filters") or {}).get(ROLE_KEY) for u in units) <= 1
    for label, sub, views, names in targets:
        idx, uid = where[label]
        verdict = got.get(label)
        if verdict is None:
            notes.append(f"{TAG} {uid}: 판정 없음 → 검색 순서 그대로")
            continue
        k, why = verdict["best"], verdict["reason"]
        if k is None:
            notes.append(f"{TAG} {uid}: LLM 이 고른 View 번호를 읽지 못함 → 검색 순서 그대로")
            continue
        filters = units[idx].get("filters") or {}
        regions = list(filters.get("지역") or [])
        request = rate.request_for_unit(question, sub, regions, single=single)
        if request:
            years = [str(y) for y in filters.get(TIME_COLUMN) or []] or rate.named_years(sub)
            guarded, total_id = _rate_pick(views, k, filters, request, years, regions, role_records)
            if total_id:
                support_ids[views[guarded - 1]["record"]["id"]] = total_id
                notes.append(f"{TAG} {uid}: 비율 계산에 쓸 분모 View 를 함께 넘김 ({total_id})")
            if guarded != k:
                k = guarded
                notes.append(f"{TAG} {uid}: 분자·분모를 함께 쓸 수 있는 {k}순위 '{table_name(views[k - 1], names)}' 사용")
                if k != 1:
                    units[idx] = {**units[idx], "views": _reorder(views, k)}
                    changed += 1
                continue
        first = f"1순위 '{table_name(views[0], names)}'"
        reason = f" · 이유: {why}" if why else ""
        if k == 1:
            notes.append(f"{TAG} {uid}: LLM 이 {first} 를 고름 (검색 순서 그대로{reason})")
            continue
        units[idx] = {**units[idx], "views": _reorder(views, k)}
        changed += 1
        lack = verdict["missing"].get(1) or []
        lack_text = f" · 1순위에 없음: {', '.join(lack)}" if lack else ""
        notes.append(f"{TAG} {uid}: LLM 이 {k}순위 '{table_name(views[k - 1], names)}' 를 고름 ({first} 대신{lack_text}{reason})")
    if changed or support_ids:
        view_input = {**view_input, "units": units}
        if support_ids:
            view_input[RATE_SUPPORT] = support_ids
    return view_input, notes
