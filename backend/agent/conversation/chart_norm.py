"""[NEW] 차트 표현 정규화·교체 (KOS-63)

  normalize("막대그래프 말고 원으로") → ChartRequestNorm(target="pie", removed=["bar"], phrase="원그래프")
  replace_chart(text, norm)           → 이전 차트 표현을 지우고 phrase 를 붙인 문장
  chart_applied(view_bundle, target)  → 모든 단위에서 parse_chart_request 가 target 을 1순위로 적용하는지

requested_chart(["막대그래프 말고 원으로"]) 는 ('bar', '막대') — 부정 표현을 반대로 읽으므로 'X 말고 Y' 를 먼저 나눈다.
target · removed 는 내부 코드(parse_chart_request 의 code)로 통일하고 표시용 이름은 phrase 에만 둔다.
"""
from __future__ import annotations

import re

from backend.agent.chart_decision.chart_decision_module.chart_type_preference import (
    CHART_WORDS,
    parse_chart_request,
    requested_chart,
)
from backend.schemas.conversation import ChartRequestNorm

ALIASES = {"원": "pie", "파이": "pie", "선": "line", "꺾은선": "line", "라인": "line", "막대": "bar", "바": "bar"}
PHRASE = {"pie": "원그래프", "line": "꺾은선그래프", "bar": "막대그래프"}
SUFFIX = r"(?:\s*(?:그래프|차트))?(?:으로|로|를|을|는|은)?"
# 'X 말고 Y' 는 구절 단위로 나눈다 — 한 낱말씩 보면 '누적 막대 말고' 의 X 를 '막대'(bar)로 읽는다
NEG_SPLIT = re.compile(r"\s*(?:말고|대신에?|아니고|아닌)\s+")
FROM_TO = re.compile(r"(.+?)에서\s+(.+?)(?:으로|로)(?![가-힣])")
VERBS = r"(?:\s*(?:그려|보여|바꿔|변경해|표시해|나타내)\s*(?:줘|주세요|줄래|봐)?)?"


def _strip(tok: str) -> str:
    return re.sub(r"(?:그래프|차트)?(?:으로|로|를|을|는|은|가|이)?$", "", tok.strip(" ,.?!")).strip()


def code_of(text: str) -> str | None:
    """낱말 하나 → 내부 차트 코드 (CHART_WORDS → 약칭)"""
    hit = requested_chart([text])
    if hit and hit[0]:
        return hit[0]
    return ALIASES.get(_strip(text))


def phrase_of(code: str) -> str | None:
    if code in PHRASE:
        return PHRASE[code]
    return next((w for w, c in CHART_WORDS.items() if c == code), None)


def code_in(text: str) -> str | None:
    """구절 → 내부 차트 코드. 먼저 구절 전체를 requested_chart 로 읽어 '누적 막대' · '선 그래프' 처럼 띄어 쓴 이름을 잡고,
    못 찾을 때만 한 낱말씩 약칭('원으로' · '꺾은선으로')을 본다. 부정 표현('말고')은 호출 전에 나눠 둔다
    (requested_chart 는 '막대그래프 말고 원으로' 를 막대로 읽기 때문)"""
    hit = requested_chart([text])
    if hit and hit[0]:
        return hit[0]
    for tok in re.split(r"\s+", text.strip()):
        if _strip(tok) in ALIASES:
            return ALIASES[_strip(tok)]
    return None


def normalize(question: str) -> ChartRequestNorm | None:
    """차트 요청이 없으면 None. phrase 를 다시 읽은 코드가 target 과 다르면 None (UNKNOWN_CHART)"""
    q = question.strip()
    target, removed = None, []
    parts = NEG_SPLIT.split(q, maxsplit=1)
    m = FROM_TO.search(q) if len(parts) == 1 else None
    if len(parts) == 2 or m:
        x, y = parts if len(parts) == 2 else m.groups()
        target, xc = code_in(y), code_in(x)
        removed = [xc] if xc and xc != target else []
    else:
        target = code_in(q)
    if target is None:
        return None
    phrase = phrase_of(target)
    if not phrase or (requested_chart([phrase]) or (None,))[0] != target:
        return None
    return ChartRequestNorm(target=target, removed=removed, phrase=phrase)


def chart_spans_re() -> re.Pattern:
    words = sorted({*CHART_WORDS, *[w for w in PHRASE.values()]}, key=len, reverse=True)
    alias = "|".join(map(re.escape, sorted(ALIASES, key=len, reverse=True)))
    body = "|".join(map(re.escape, words))
    return re.compile(rf"(?:{body}|(?<![가-힣])(?:{alias})(?=\s*(?:그래프|차트|으로|로)))" + SUFFIX + VERBS)


def remove_chart_words(text: str) -> str:
    out = chart_spans_re().sub(" ", text or "")
    out = re.sub(r"\s*(?:말고|대신에?|아니고)\s*", " ", out) if out != text else out
    return re.sub(r"\s+", " ", out).strip(" ,")


def replace_chart(text: str, norm: ChartRequestNorm) -> str:
    base = remove_chart_words(text)
    return f"{base} {norm.phrase}로".strip()


def replace_in_bundle(vb: dict, norm: ChartRequestNorm) -> dict:
    """original · rewritten · sub_questions 세 곳 모두 교체 (parse_chart_request 가 하위 → 원 → 재작성 순서로 읽음)"""
    out = dict(vb)
    for k in ("original", "rewritten", "search_text"):
        if out.get(k):
            out[k] = replace_chart(out[k], norm) if k != "search_text" else remove_chart_words(out[k])
    if out.get("sub_questions"):
        out["sub_questions"] = [replace_chart(s, norm) for s in out["sub_questions"]]
    return out


def chart_applied(vb: dict, target: str) -> tuple[bool, str | None]:
    """사후 조건 — 모든 단위에서 preferred[0]["code"] == target, target ∉ excluded, stage.applied.
    preferred 항목은 {"text", "code", "supported"} dict 다 (문자열과 비교하지 않는다)"""
    subs = list(vb.get("sub_questions") or []) or [vb.get("rewritten") or vb.get("original") or ""]
    for sq in subs:
        r = parse_chart_request(sq, vb.get("original") or "", vb.get("rewritten") or "")
        pref, exc, stage = r.get("preferred") or [], r.get("excluded") or [], r.get("stage") or {}
        if stage.get("reason") == "unsupported_type":
            return False, "unsupported_type"
        if not (pref and pref[0].get("code") == target):
            return False, "not_preferred"
        if target in {i.get("code") for i in exc}:
            return False, "excluded"
        if not stage.get("applied"):
            return False, stage.get("reason") or "not_applied"
    return True, None


def supported_options() -> list[dict]:
    return [{"id": c, "label": p} for c, p in PHRASE.items()]
