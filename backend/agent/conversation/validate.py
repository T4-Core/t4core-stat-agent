"""[NEW] 판별 결과 서버 검증 (KOS-63) — LLM 출력은 후보일 뿐, 실행 전에 여기서 확인한다

  validate(plan, parsed, last_ok) → 실패 코드 목록 (비면 통과)
"""
from __future__ import annotations

import re

from backend.agent.conversation.chart_norm import normalize, phrase_of
from backend.agent.conversation.values import normalize_value
from backend.schemas.conversation import MAX_DIGITS, TurnPlan

ACTIONS = ("NEW", "REFILTER", "RECHART", "CLARIFY", "REPHRASE", "COMPUTE")
SLOT_KEYS = ("시점", "지역", "성별", "연령", "국적", "조건", "대상", "지표")
MEASURE = ("대상", "지표")
# [NEW KOS-65] 제외(remove) 지원 슬롯. 연령은 범위 값(20~29세)이라 부분 제거의 의미를 따로 정해야 한다
REMOVE_SLOTS = ("지역", "성별", "시점")
# 같은 입력이면 같은 결과가 나오는 오류 — HCX 에 재요청하지 않고 바로 확인 질문으로 끝낸다
DETERMINISTIC = ("REMOVE_ABSENT", "REMOVE_ALL", "REMOVE_UNSUPPORTED", "REMOVE_NO_BASE", "NO_REQUERY_MERGE")

# ── 출력 형식·제어 지시 탐지 및 제거 ─────────────────────────────────
# 완성 질문에는 통계 요청만 남기고, 차트 끄기·재조회 금지·표/마크다운/CSV 형식 지시는 시스템 옵션·안내로 처리한다
NO_CHART_RE = re.compile(
    r"(?<![가-힣])(?:(?:막대|원|파이|선|꺾은선|라인|누적\s*막대|영역|산점도|히스토그램|지도|피라미드)\s*)?"
    r"(?:그래프|차트|시각화)(?:는|은|도|를|을)?\s*(?:좀\s*)?"
    r"(?:빼고|빼줘|빼주세요|빼줄래|빼|없이|제외하고|제외해\s*(?:줘|주세요|줄래)?|제외"
    r"|그리지\s*(?:말고|마세요|마|않고)|안\s*(?:그려도|보여줘도)\s*(?:돼|됩니다|되고)?|필요\s*(?:없어|없어요|없고|없음))"
)
NO_REQUERY_RE = re.compile(
    r"(?<![가-힣])(?:(?:새로|다시|추가(?:로)?|별도(?:로)?)\s*)?"
    r"(?:(?:재)?조회|(?:재)?검색)"
    r"(?:하지\s*(?:말고|마세요|마|않고)|(?:는|은)?\s*없이|말고)"
)
_REUSE_ONLY_RE = re.compile(
    r"(?:방금|아까|앞선|이전|위(?:의)?)\s*(?:두\s*)?(?:답|답변|결과|수치|값|내용)(?:들)?만"
    r"(?:으로|\s*가지고|\s*써서|\s*사용해서)"
)
_ACTION_VERB = r"(?:만들어|작성해|정리해|구성해|변환해|출력해|뽑아|보여|제공해|해)\s*(?:줘|주세요|줄래|봐|주실래요|주시겠어요)?"
_OPT_FILLER = r"(?:\s*(?:좀|다시|바로|한\s*번))?"
_FORMAT_SPEC_RE = re.compile(
    r"(?<![A-Za-z0-9가-힣])"
    r"(?:마크다운|markdown|csv|tsv|json|html|엑셀|excel)"
    r"(?![A-Za-z0-9])"
    r"(?:\s*(?:데이터\s*)?(?:표|테이블|형식|형태|포맷))?"
    r"(?:\s*(?:하나|한\s*개))?"  # '마크다운 데이터 표 하나로 만들어줘' — '하나로 만들어줘' 가 남지 않게
    rf"(?:으로|로|를|을)?만?(?:{_OPT_FILLER}\s*{_ACTION_VERB})?",
    re.IGNORECASE,
)
_TABLE_MAKE_RE = re.compile(
    r"(?<![가-힣A-Za-z0-9])"
    r"(?:(?:하나의|한\s*개의)\s*)?"
    r"(?:데이터\s*)?(?:표|테이블)"
    r"(?:"
    rf"\s*(?:하나|한\s*개)(?:를|을|로|만)?(?:{_OPT_FILLER}\s*{_ACTION_VERB})?"
    rf"|(?:으로|로|형식으로|형태로)만?(?:{_OPT_FILLER}\s*{_ACTION_VERB})?"
    rf"|\s+(?:형식|형태)(?:으로|로)?만?(?:{_OPT_FILLER}\s*{_ACTION_VERB})?"
    rf"|{_OPT_FILLER}\s*{_ACTION_VERB}"
    r")"
)
DIRECTIVE_RES = (NO_CHART_RE, NO_REQUERY_RE, _FORMAT_SPEC_RE, _TABLE_MAKE_RE)
_MULTI_REF_RE = re.compile(
    r"(?:앞선|이전|위(?:의)?|방금)\s*(?:두|여러)\s*(?:답|답변|결과|통계|지표|표)"
    r"|두\s*(?:답|답변|결과|통계|지표|표)"
)

_MESSAGES = {
    "UNSUPPORTED_DIGITS": f"소수점은 0~{MAX_DIGITS}자리까지 지원해요. 자릿수를 다시 알려 주세요.",
    "NO_FACTS": "방금 보여 드린 답변에 다시 쓸 수 있는 값이 없어요. 구하려는 통계를 직접 물어봐 주세요.",
    "NO_ANSWER": "다시 쓸 이전 답변이 없어요.",
    "REF_COUNT": "비교할 값이 부족해요. 이전 답변에 값이 하나뿐이라 임의로 다른 값을 채우지 않았어요. 어떤 값과 비교할지 알려 주세요.",
    "REF_AMBIGUOUS": "어느 값을 쓸지 정하지 못했어요. 아래에서 골라 주세요.",
    "REF_UNIT_MISMATCH": "서로 단위나 항목이 다른 값이라 계산하지 않았어요. 같은 항목의 값끼리 물어봐 주세요.",
    "REF_MULTI_TABLE": "서로 다른 통계표의 값이라 계산하지 않았어요. 같은 통계의 값끼리 물어봐 주세요.",
    "REF_NOT_SAME_SERIES": "같은 항목에서 시점만 다른 두 값이 아니라 이 연산을 하지 않았어요. 구하려는 값을 직접 물어봐 주세요.",
    "NO_PERIOD_ORDER": "두 값의 시점을 구분하지 못해 증감률의 기준을 정할 수 없어요.",
    "UNSUPPORTED_OP": "아직 지원하지 않는 계산이에요. 증감률·차이·큰 값/작은 값만 계산해요.",
    "STALE_FACT": "자료가 바뀌어 방금 보여 드린 값과 달라졌어요. 새 자료로 다시 계산할까요?",
    "REQUERY_FAILED": "값을 다시 조회하지 못했어요. 새 자료로 다시 계산할까요?",
    "AMBIGUOUS_UNIT": "바꿀 조건이 질문의 여러 부분에 다르게 들어 있어요. 어느 쪽을 바꿀까요?",
    "REMOVE_ALL": "남길 값이 없어요. 어떤 값으로 볼지 알려 주세요.",
    "REMOVE_ABSENT": "현재 질문에 없는 값이라 뺄 수 없어요.",
    "REMOVE_NO_BASE": "뺄 기준이 되는 조건이 아직 없어요. 어떤 조건으로 볼지 알려 주세요.",
    "REMOVE_UNSUPPORTED": "이 조건은 아직 빼기를 지원하지 않아요. 보려는 조건을 직접 알려 주세요.",
    "EXCLUSION_UNCONFIRMED": "제외할 값을 확인하지 못했어요. '부산 빼고'처럼 제외할 값과 함께 알려 주세요.",
    "EXCLUSION_MISMATCH": "제외 표현과 해석이 달라 적용하지 않았어요. 제외할 값을 다시 알려 주세요.",
    "UNEXPLAINED_TOKEN": "제외 조건과 함께 반영하지 못한 표현이 있어요. 제외할 값과 새로 묻는 내용을 나눠서 알려 주세요.",
    # [NEW] R5 병합 확인 버튼 실행 시 방어 검사
    "STALE_CONFIRM": "확인 이후 대화가 바뀌었어요. 다시 요청해 주세요.",
    "STALE_HISTORY": "대화 기록이 바뀌어 합칠 조건을 확인하지 못했어요. 다시 요청해 주세요.",
    "MERGE_SCOPE_CHANGED": "요청하지 않은 질문의 조회 조건이 바뀐 결과라 함께 보여 드릴 수 없어요.",   # [NEW 20차]
    "AMBIGUOUS_SCOPE": "어느 질문에 국적 조건을 적용할까요?",   # [NEW 19차]
    "MERGE_MISSING_VALUE": "요청한 값 중 일부를 찾을 수 있는 표가 없어 함께 비교할 수 없어요. 비교할 값을 줄여서 다시 물어봐 주세요.",
    "NO_REQUERY_MERGE": "새로 조회하지 않고 이전 답변의 서로 다른 통계를 하나의 표로 합치는 기능은 아직 지원하지 않아요. 두 통계를 한 질문으로 함께 물어봐 주시면 새로 조회해 정리해 드릴게요.",
    "EMPTY_COMPLETED_QUESTION": "출력 형식 지시를 빼고 나면 조회할 통계 내용이 남지 않았어요. 어떤 통계를 볼지 알려 주세요.",
}


def wants_no_chart(text: str | None) -> bool:
    """이번 턴에 차트/그래프 그리기를 끄라는 요청인지"""
    return bool(NO_CHART_RE.search(text or ""))


def strip_directives(text: str | None) -> str:
    """완성 질문에서 출력 형식·제어 지시를 결정적으로 제거해 통계 요청만 남긴다"""
    s = (text or "").strip()
    if not s:
        return ""
    changed = False
    for rx in DIRECTIVE_RES:
        def _cut(_m):
            nonlocal changed
            changed = True
            return " "
        s = rx.sub(_cut, s)
    if not changed:
        return s
    s = re.sub(r"\(\s*\)|\[\s*\]", " ", s)
    s = re.sub(r"\s+", " ", s).strip(" ,./·;:-")
    # 형식·동사 지시가 빠지면서 끝에 매달린 목적격 조사 제거 ('가을'·'마을'은 보존)
    if not re.search(r"(?:^|\s)[가마]을$", s):
        s = re.sub(r"(?<=[가-힣])(?:을|를)$", "", s).strip(" ,./·;:-")
    return s


def has_different_measures(history: list[dict] | None) -> bool:
    """이력에 서로 다른 통계(측정)를 조회한 데이터 턴이 둘 이상 있는지"""
    data = [h for h in history or [] if isinstance(h, dict) and h.get("kind", "data") == "data"]
    if len(data) < 2:
        return False
    keys = [h.get("merge_key") for h in data if h.get("merge_key")]
    if len(keys) >= 2:
        return len(set(keys)) >= 2
    sigs = [h.get("measure_sig") for h in data if h.get("measure_sig")]
    if len(sigs) >= 2:
        return len(set(sigs)) >= 2
    tbls = [tuple(sorted(h.get("tbl_ids") or [])) for h in data if h.get("tbl_ids")]
    return len(tbls) >= 2 and len(set(tbls)) >= 2


def is_no_requery_recombine(question: str | None, history: list[dict] | None) -> bool:
    """새로 조회하지 않고 이전 답변의 서로 다른 통계를 하나의 표로 재조합해 달라는 요청인지 (COMPUTE·REPHRASE 미지원)"""
    from backend.agent.conversation.rules import MERGE_RE, SUM_RE
    q = question or ""
    if not (NO_REQUERY_RE.search(q) or _REUSE_ONLY_RE.search(q)):
        return False
    if SUM_RE.search(q) or not has_different_measures(history):
        return False
    return bool(MERGE_RE.search(q) or _TABLE_MAKE_RE.search(q) or _FORMAT_SPEC_RE.search(q) or _MULTI_REF_RE.search(q))


def is_deterministic(errs: list[str]) -> bool:
    return bool(errs) and all(e.split(":", 1)[0] in DETERMINISTIC for e in errs)


def explain_codes(codes: list[str]) -> str:
    """검증·상태 갱신 오류 코드 → 사용자에게 보일 문구 (첫 코드 기준)"""
    return _MESSAGES.get((codes or [""])[0].split(":", 1)[0], "바꾼 조건을 질문에 반영하지 못했어요. 새 질문으로 다시 물어봐 주세요.")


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


def _sub_values_differ(state: dict, slot: str, idx: list[int] | None = None) -> bool:
    """idx 가 있으면 그 하위 질문끼리만 비교한다 ([NEW 20차] 국적 변경의 적용 범위)"""
    subs = (state or {}).get("sub_slots") or []
    if idx is not None:
        subs = [subs[i] for i in idx if 0 <= i < len(subs)]
    vals = {tuple(sorted(map(str, (s or {}).get(slot) or []))) for s in subs if (s or {}).get(slot)}
    return len(vals) > 1


def check_remove(slot: str, ch, base: dict) -> str | None:
    """remove 연산이 기준 집합에서 성립하는지 → 오류 코드 (성립하면 None). state.refilter_state 도 같은 판정을 쓴다"""
    if slot not in REMOVE_SLOTS:
        return f"REMOVE_UNSUPPORTED:{slot}"
    cur = list((base or {}).get(slot) or [])
    if not cur:
        return f"REMOVE_NO_BASE:{slot}"
    have = {normalize_value(slot, v) for v in cur}
    gone = {normalize_value(slot, v) for v in ch.values}
    absent = [v for v in ch.values if normalize_value(slot, v) not in have]
    if absent:
        return f"REMOVE_ABSENT:{slot}={absent[0]}"
    if not have - gone:
        return f"REMOVE_ALL:{slot}"
    return None


def unexplained(plan: TurnPlan, residual: list[str]) -> list[str]:
    """계획의 값·표면으로 설명되지 않는 잔여 토큰 (새 지표 등)"""
    explained = " ".join(v for ch in plan.changed_slots.values() for v in [*ch.values, *ch.surfaces])
    return [t for t in residual if t not in explained]


def exclusion_mismatches(plan: TurnPlan, exclusions) -> list[str]:
    """파서가 확인한 제외 표현마다 계획의 연산·대상이 일치하는지 (remove 는 값 포함, replace 는 값 미포함)"""
    errs = []
    for ex in exclusions or []:
        ch = plan.changed_slots.get(ex.slot)
        gone = normalize_value(ex.slot, ex.value)
        kept = {normalize_value(ex.slot, v) for v in (ch.values if ch else [])}
        ok = ch is not None and ((ch.op == "remove" and gone in kept) or (ch.op == "replace" and gone not in kept))
        if not ok:
            errs.append(f"EXCLUSION_MISMATCH:{ex.slot}={ex.value}")
    return errs


def check_pending_change(plan: TurnPlan, parsed, base_state: dict | None) -> list[str]:
    """확인 대기 상태를 바꾸기 직전의 서버 대조 — 규칙(P1)과 모델(answers_pending) 경로가 같은 기준을 쓴다.
    ① 설명되지 않은 표현(새 지표 등)이 남지 않았는가 ② 계획의 제거 대상을 사용자 입력에서 파서가 확인했는가
    ③ 확인된 제외 표현과 계획의 연산·대상이 일치하는가 ④ 대기 질문의 기준값에서 제거가 성립하는가"""
    errs = [f"UNEXPLAINED_TOKEN:{t}" for t in unexplained(plan, parsed.residual)]
    removes = {s: ch for s, ch in plan.changed_slots.items() if ch.op == "remove"}
    for slot, ch in removes.items():
        confirmed = {normalize_value(slot, e.value) for e in parsed.exclusions if e.slot == slot}
        if not {normalize_value(slot, v) for v in ch.values} <= confirmed:
            errs.append(f"EXCLUSION_UNCONFIRMED:{slot}")
    errs += exclusion_mismatches(plan, parsed.exclusions)
    base = (base_state or {}).get("raw_slots") or {}
    errs += [e for slot, ch in removes.items() if (e := check_remove(slot, ch, base))]
    return errs


def exclusion_not_applied(completed: str | None, exclusions) -> list[str]:
    """NEW(완성 질문)가 파서가 확인한 제외 표현을 반영했는가 — 제외한 값이 완성 질문에 남아 있으면 모델이 제외를 무시한 것"""
    if not completed:
        return [f"EXCLUSION_NOT_APPLIED:{exclusions[0].slot}={exclusions[0].value}"]
    from backend.agent.conversation.rules import parse
    surfaces = parse(completed).surfaces
    return [f"EXCLUSION_NOT_APPLIED:{ex.slot}={ex.value}" for ex in exclusions
            if any(s.slot == ex.slot and normalize_value(s.slot, s.value) == normalize_value(ex.slot, ex.value)
                   for s in surfaces)]


# [CHANGED KOS-69] 이전: def _ref_validate(plan, history) — 질문을 받아 병합 요청(MERGE_AS_REF)도 본다
def _ref_validate(plan: TurnPlan, history: list[dict] | None, question: str | None = None) -> list[str]:
    """COMPUTE·REPHRASE 계획의 서버 검증 (KOS-66) — 모델이 낸 refs 도 규칙과 같은 기준으로 본다"""
    from backend.agent.conversation.refs import SUPPORTED_OPS
    errs = []
    if plan.refs is None:
        return ["BAD_REFS"]
    if plan.refs.digits is not None and not 0 <= plan.refs.digits <= MAX_DIGITS:
        return ["UNSUPPORTED_DIGITS"]
    if plan.changed_slots or plan.chart:
        errs.append("REF_WITH_SLOTS")                       # 새 조건이 필요한 요청은 이 action 이 아니다
    digests = [h for h in history or [] if isinstance(h, dict)]
    if plan.action == "COMPUTE":
        if not plan.refs.ops or len(plan.refs.ops) > 3 or any(o not in SUPPORTED_OPS for o in plan.refs.ops):
            errs.append("UNSUPPORTED_OP")
        wanted = list(dict.fromkeys(plan.refs.turns))
        pool = [h for h in digests if h.get("turn_no") in wanted] if wanted else digests[-1:]
        if (wanted and len(pool) != len(wanted)) or not pool or not all(h.get("facts") for h in pool):
            errs.append("NO_FACTS")
    elif not digests or not (digests[-1].get("answer") or digests[-1].get("facts")):
        errs.append("NO_ANSWER")
    if plan.by == "hcx" and merges_earlier_turns(question, digests):
        errs.append("MERGE_AS_REF")
    return errs


def merges_earlier_turns(question: str | None, digests: list[dict]) -> bool:
    """[NEW KOS-69] 이전 데이터 턴 여럿을 합쳐 보자는 요청 — 직전 답변만 다루는 COMPUTE·REPHRASE 로는 처리할 수 없다.
    규칙(R7) 출력은 대상이 아니다: 판별 LLM 이 '표를 합쳐'를 형식 변경으로 읽은 경우만 재요청으로 고친다"""
    from backend.agent.conversation.rules import MERGE_RE, SUM_RE
    q = question or ""
    data = [h for h in digests if h.get("kind", "data") == "data"]
    return bool(MERGE_RE.search(q)) and not SUM_RE.search(q) and len(data) >= 2


def validate(plan: TurnPlan, residual: list[str], last_ok: dict | None, question: str | None = None,
             exclusions=None, history: list[dict] | None = None) -> list[str]:
    """question 을 주면 RECHART 가 질문의 실제 차트 표현에 근거하는지도 본다
    ('성별도 나눠서 보여줘' 를 HCX 가 누적 막대 RECHART 로 읽은 사례 — 분류 축 추가는 차트 변경이 아님)
    exclusions(rules.Exclusion 목록)를 주면 파서가 확인한 제외 표현과 계획의 연산·대상이 일치하는지 본다 (KOS-65).
    확인된 제외 표현의 구간은 residual 에서 이미 빠져 있고, 확인되지 않은 표현은 residual 에 남아 UNEXPLAINED_TOKEN 이 된다"""
    errs = []
    if plan.action not in ACTIONS:
        return ["BAD_ACTION"]
    if plan.action in ("COMPUTE", "REPHRASE", "NEW") and is_no_requery_recombine(question, history):
        return ["NO_REQUERY_MERGE"]
    if plan.action in ("COMPUTE", "REPHRASE"):
        return _ref_validate(plan, history, question)          # [CHANGED KOS-69] 이전: return _ref_validate(plan, history)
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
        # [CHANGED 20차] 이전: 모든 하위 질문의 값을 비교 — 적용 범위를 먼저 정하고 범위 안에서만 비교한다.
        #   범위가 모호한 국적 변경은 여기서 막지 않는다 (실행 단계 agent._refilter 의 AMBIGUOUS_SCOPE 확인이 정함)
        from backend.agent.conversation import scope as scope_mod
        sr = scope_mod.resolve(plan.changed_slots, state, question or "", merge=plan.rule == "R5")
        errs += ["AMBIGUOUS_UNIT" for s, ch in plan.changed_slots.items()
                 if ch.op in ("replace", "remove") and not (sr.ambiguous and s in scope_mod.SCOPED_SLOTS)
                 and _sub_values_differ(state, s, sr.changes[s].scope)][:1]
        base = state.get("raw_slots") or {}
        errs += [e for s, ch in plan.changed_slots.items()
                 if ch.op == "remove" and (e := check_remove(s, ch, base))]
        errs += exclusion_mismatches(plan, exclusions)
        if unexplained(plan, residual):
            errs.append("UNEXPLAINED_TOKEN")
        if not plan.changed_slots:
            errs.append("NO_CHANGE")
    if plan.action == "NEW" and plan.completed_question:
        cleaned = strip_directives(plan.completed_question)
        if cleaned != plan.completed_question:
            plan.completed_question = cleaned or None
            if not cleaned:
                errs.append("EMPTY_COMPLETED_QUESTION")
    if plan.action == "NEW" and exclusions and plan.by == "hcx" and not plan.answers_pending:
        errs += exclusion_not_applied(plan.completed_question, exclusions)   # 모델이 만든 완성 질문은 제외를 반영해야 한다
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
