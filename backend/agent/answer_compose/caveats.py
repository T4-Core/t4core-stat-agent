"""
[NEW] 주의사항(caveats) — 사용자가 알아야 할 '못 맞춘 조건'과 '계산하지 못한 이유'를 규칙으로 모은다

  출처 4가지
    plan_warning  모듈 3 의 보류 · 대체 사유 (ChartPlan.withheld · warnings)
    view_note     Record.notes · Record.match.unmet  (예: 2025년을 물었는데 표에 2024년까지만 있어 2024년으로 대체)
    calc_note     CalcResult.note                    (계산하지 못한 이유, truncated 등)
    view_missing  계산 결과가 가리키는 View 가 records 에 없음
  이 목록은 HCX 프롬프트에도 들어가고, 출력에는 그대로 남는다 (문장이 빠뜨려도 화면이 보여 줄 수 있게).

  [NEW 12-03] 보일 것 · 숨길 것 (split_caveats). 표 고르기 · 계산 메모를 그대로 보여 주면 서비스 신뢰가 떨어진다 (12-03 시험 답변 8개)
    숨김 → Module6Output.notes '[숨긴 주의사항] …' (관리자 화면 · QA 용. 프롬프트 · 답변 · 주의사항 칸에는 넣지 않는다)
      지표   '항목: 지표·대상과 맞는 항목 없음 → 항목 전체' · '가상분류 … → 기본값 데이터' — 지표 대응은 모듈 3 이 판단해 보류 · 대체 사유로 알린다
      행수   '행이 N개를 넘어 앞부분만 사용' · '빈 View' — 내부 처리
      연령   '연령으로 나눠 봄' (axis) · 고른 항목 이름에 그 연령이 이미 들어 있을 때('가구원 모두 65세이상') 의 '정확히 덮는 코드 없음'
      계산   합계 행을 골라 쓴 메모 · '같은 시점 값이 둘 이상(185, 219, …)' 의 값 목록 (사용자에게는 한 줄로 바꿔 보인다)
      자료   view_missing (계산에 쓴 자료 ID 를 찾지 못함)
    바꿔 보임
      연령   '65~ 을 정확히 덮는 코드 없음' → '요청하신 연령(65세 이상)과 딱 맞는 연령 구간이 표에 없어 …'
    그대로 보임: 보류 · 대체 사유, 시점 대체, 지역 · 성별 · 시나리오, 추계값 안내, 그 밖의 계산 사유
"""
import re

from backend.agent.answer_compose.facts import Facts, has_value, josa
from backend.agent.answer_compose.reasons import humanize
from backend.schemas.answer import Caveat
from backend.schemas.record import Note, Record

HIDDEN_TAG = "[숨긴 주의사항]"

# 표에서 찾는 지표가 아니라 모듈 3 이 **계산해서 만드는 값**을 뜻하는 말. '혼인건수 증감률' 이라는 지표는 표에 없는 것이 당연하다.
# ('비율' · '율' 은 넣지 않는다: '고령인구비율' 처럼 표에 실제로 있는 지표 이름이다)
# [CHANGED 11-16] 이전: 계산어가 이름 어디에 들어 있기만 하면 — 자연증가율 · 인구성장률 · 자연증가건수 같은 실제 지표의 '없음' 알림까지 지웠다 (검수 M6-03)
#   '혼인건수 증감률' 처럼 지표 이름 뒤에 띄어 쓴 계산어(또는 계산어만)일 때만 계산 지표로 본다
_DERIVED = re.compile(r"(?:^|\s)(?:증감률|증가율|감소율|변화율|변동률|성장률|증감|증가|감소|변화|변동|추이|순위)$")
_AGE = re.compile(r"연령\s*(\d+)\s*~\s*(\d*)")
_MULTI = re.compile(r"값이 둘 이상|값이 여러 개|키 중복")
_TOTAL_PICK = re.compile(r"합계 값으로 씀")          # 모듈 3 이 같은 시점의 부분 값과 합계 중 합계를 고른 메모 (calculate._pick_totals)
_HIDDEN_SLOTS = {"지표", "행수"}


def _is_derived_indicator_missing(n: Note) -> bool:
    """'View 조건 지표 [혼인건수 증감률] 없음' — 계산해서 만드는 값을 표에서 못 찾았다는 뜻이라 자료 부족이 아니다.
    답변에 넣으면 HCX 가 증감률을 이미 답하고도 '증감률 정보는 제공되지 않았다'고 덧붙인다 (실제 HCX 시험에서 확인)"""
    if n.slot != "지표" or n.type != "missing":
        return False
    wanted = n.requested if isinstance(n.requested, (list, tuple)) else [n.requested]
    return bool(wanted) and all(_DERIVED.search(str(v)) for v in wanted if v)


# [NEW 11-18] 조사명이 추계 · 전망 · 예측이면 표의 값은 실제 통계가 아니다. '2025년 서울 인구' 에 장래인구추계 표가 골라져도 실제 인구처럼 답했다 (Q01·Q23)
_PROJECTION = re.compile(r"추계|전망|예측")


def _projection_text(rec: Record) -> str | None:
    survey = str(rec.metadata.get("survey_nm") or "")
    return f"이 값은 '{survey}' 표의 추계(전망·예측)값이며 실제로 조사된 값이 아닙니다." if _PROJECTION.search(survey) else None


def _note_text(n: Note) -> str:
    return n.text.strip()


def used_record_ids(f: Facts) -> list[str]:
    """계산이 쓴 View 의 Record.id (처음 나온 순서)"""
    ids: list[str] = []
    for r in f.req.calc_results:
        for rid in [*r.record_ids, *(i.record_id for i in r.inputs)]:
            if rid not in ids:
                ids.append(rid)
    return ids


# ── [NEW 12-03] 보일 것 · 숨길 것 ───────────────────────────────
def _squash(s) -> str:
    return re.sub(r"\s+", "", str(s or ""))


def _value_names(f: Facts) -> list[str]:
    """계산에 쓴 값의 이름들 (항목 · key · 고정 좌표). 연령이 이미 이름에 들어 있는지 볼 때 쓴다"""
    out: list[str] = []
    for r in f.req.calc_results:
        for i in r.inputs:
            out += [str(i.item or ""), *map(str, (i.key or {}).values()), *map(str, f.coords(i).values())]
    return [_squash(x) for x in out if x]


def _age_range(n: Note) -> tuple[str, str] | None:
    m = _AGE.search(n.text or "")
    if m:
        return m.group(1), m.group(2)
    req = n.requested
    if isinstance(req, dict) and req.get("from") is not None:
        return str(req["from"]), "" if req.get("to") is None else str(req["to"])
    return None


def _age_words(lo: str, hi: str) -> tuple[str, list[str]]:
    """(사용자용 말, 이름에서 찾을 말들)"""
    if hi:
        return f"{lo}~{hi}세", [f"{lo}~{hi}세", f"{lo}-{hi}세", f"{lo}～{hi}세"]
    return f"{lo}세 이상", [f"{lo}세이상", f"{lo}세+"]


def _age_text(n: Note, names: list[str], has_default: bool) -> str | None:
    """연령 메모 → 사용자용 문장 (None = 숨김)"""
    if n.type == "axis":
        return None
    rng = _age_range(n)
    if rng is None:
        return _note_text(n) if n.type != "default" else None
    age, words = _age_words(*rng)
    if any(w in x for w in words for x in names):
        return None                                  # 고른 항목이 이미 그 연령이다 ('가구원 모두 65세이상')
    applied = n.applied[0] if isinstance(n.applied, list) and len(n.applied) == 1 else None
    if n.type == "partial":
        return f"요청하신 연령({age})과 딱 맞는 연령 구간이 표에 없어, 그 범위 안의 구간 값만 사용했습니다."
    if n.type == "missing":
        return None if has_default else f"요청하신 연령({age})에 맞는 연령 구간이 표에 없습니다."
    if n.type == "default" and applied:
        return f"요청하신 연령({age})에 맞는 연령 구간이 표에 없어 '{applied}' 기준 값입니다."
    return _note_text(n)


def view_note_text(n: Note, names: list[str], has_age_default: bool = False) -> str | None:
    """표 고르기 메모 하나 → 사용자에게 보일 문장. None 이면 숨긴다"""
    if n.slot in _HIDDEN_SLOTS:
        return None
    if n.slot == "연령":
        return _age_text(n, names, has_age_default)
    return _note_text(n)


def _calc_parts(note: str | None) -> tuple[list[str], list[str]]:
    """CalcResult.note 의 사유들 → (보일 것, 숨길 것). 합계 행을 골라 쓴 메모는 숨긴다"""
    parts = [p for p in (note or "").split("; ") if p.strip()]
    return [p for p in parts if not _TOTAL_PICK.search(p)], [p for p in parts if _TOTAL_PICK.search(p)]


MULTI_REASON = "같은 조건의 값이 여러 개라 하나로 정할 수 없습니다"


def user_reason(note: str | None, inputs=None) -> str | None:
    """계산하지 못한 사유 → 사용자용 문장. 같은 시점 값이 여럿인 사유는 값 목록 없이 한 줄로 (값 목록은 숨긴 주의사항에 남는다).
    다른 사유(시점 간격 등)는 그대로 둔다 — 사유마다 바꾼다"""
    shown, _ = _calc_parts(note)
    out: list[str] = []
    for part in shown:
        text = humanize(part, inputs)
        if _MULTI.search(part) or (text and _MULTI.search(text)):
            text = MULTI_REASON
        if text:
            out.append(text)
    return "; ".join(dict.fromkeys(out)) or None


def split_caveats(f: Facts) -> tuple[list[Caveat], list[Caveat]]:
    """(보일 주의사항, 숨길 주의사항). 보일 것은 프롬프트 · 답변 · 주의사항 칸으로, 숨길 것은 Module6Output.notes 로"""
    by_id: dict[str, Record] = {rec.id: rec for rec in f.req.records}
    shown: list[Caveat] = []
    hidden: list[Caveat] = []
    seen: set = set()
    names = _value_names(f)

    def add(source: str, ref: str, text: str | None, into: list[Caveat] | None = None) -> None:
        # 같은 문장이 View 마다 반복되면 한 번만. 보류 사유는 범위(ref)가 다르면 같은 문장이어도 모두 남긴다 —
        # q-1 과 q-2 가 같은 이유로 보류됐을 때 q-1 만 남으면 q-2 의 보류가 사라진다
        into = shown if into is None else into
        key = (source, ref, text) if source == "plan_warning" else (id(into), text)
        if text and key not in seen:
            seen.add(key)
            into.append(Caveat(source=source, ref=ref, text=text))

    # [CHANGED 11-20] 이전: 보류 사유를 모두 ref="plan" 으로 붙였다 → 어느 하위 질문의 보류인지 알 수 없어 질문 전체에 붙은 것처럼 보였다 (M6-2).
    #   withheld 가 있으면 그 범위(하위 질문 ID · 차트 ID)를 ref 로 쓰고, 범위를 모르는 사유(예전 입력)만 "plan" 으로 둔다
    for w in f.req.withheld:
        add("plan_warning", w.sub_question_id or w.chart_id or "plan", w.text)
    scoped = {w.text for w in f.req.withheld}
    for text in f.req.plan_warnings:          # 모듈 3 이 계산을 보류한 사유가 가장 먼저 (왜 답이 없는지)
        if text not in scoped:                # 범위를 아는 사유는 위에서 이미 넣었다
            add("plan_warning", "plan", text)
    for rid in used_record_ids(f) or list(by_id):
        rec = by_id.get(rid)
        if rec is None:
            add("view_missing", rid, f"계산에 쓴 자료({rid})를 찾을 수 없습니다.", hidden)
            continue
        notes = [*rec.notes, *(rec.match.unmet if rec.match else [])]
        age_default = any(n.slot == "연령" and n.type == "default" for n in notes)
        for n in notes:
            if _is_derived_indicator_missing(n):
                continue
            text = view_note_text(n, names, age_default)
            if text is None:
                add("view_note", rid, _note_text(n), hidden)
            else:
                add("view_note", rid, text)
        add("view_note", rid, _projection_text(rec) or "")      # 같은 조사의 표가 여럿이어도 한 번만 (add 가 같은 문장을 걸러 낸다)

    for r in f.req.calc_results:
        if f.is_duplicate(r):
            continue
        visible, picked = _calc_parts(r.note)
        if picked:
            add("calc_note", r.step_id, f"{f.label(r)}: {'; '.join(picked)}", hidden)
        if not has_value(r):
            why = user_reason(r.note, r.inputs)
            add("calc_note", r.step_id, f"{josa(f.label(r), '을')} 계산하지 못했습니다" + (f": {why}" if why else "."))
            if visible and why != humanize("; ".join(visible), r.inputs):
                add("calc_note", r.step_id, f"{f.label(r)}: {humanize('; '.join(visible), r.inputs)}", hidden)
        elif visible:
            add("calc_note", r.step_id, f"{f.label(r)}: {humanize('; '.join(visible), r.inputs)}")
    return shown, hidden


def build_caveats(f: Facts) -> list[Caveat]:
    """사용자에게 보일 주의사항 (split_caveats 의 앞쪽)"""
    return split_caveats(f)[0]


def hidden_notes(hidden: list[Caveat]) -> list[str]:
    """숨긴 주의사항 → Module6Output.notes 문장"""
    return [f"{HIDDEN_TAG} {c.source} {c.ref} | {c.text}" for c in hidden]
