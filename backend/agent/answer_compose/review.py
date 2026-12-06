"""
[NEW 12-03] 결과 판정 — 모듈 3 의 계산 결과가 질문과 어떤 관계인지 보고, 차트(모듈 5) · 답변(모듈 6)에 넘기기 전에 바로잡는다

  왜 (12-03 시험 답변 8개)
    · 같은 자료인데 이름만 달라 '요청한 ○○ 자료를 찾지 못했어요. 대신 …' 이 붙었다
        이혼건수 ↔ 이혼건수-계 · 가구수 ↔ 다문화가구_외국인(기타) · 시도 전출 ↔ 시도간전출
    · 질문 분석이 묶음을 하나 더 만들어 질문과 상관없는 값(총인구수 · 전국 이동자수)이 답변에 섞였다
  결과마다 관계 하나
    답         질문이 물은 값 (항목 이름이 질문의 말과 달라도 같은 것을 센 값)
    참고       질문과 관련 있지만 물은 값은 아님 (월별을 물었는데 연도별 …)        → 지금처럼 '찾지 못했어요 → 대신 …'
    보조       질문이 요구한 분모 · 비교 기준
    무관       질문과 상관없는 값                                              → 모듈 6(답변 문장 · 근거 표)에서 뺀다. 차트는 그대로
    모름       판단하지 못함                                                   → 지금처럼
  '참고' 로 표시된 결과(모듈 3 이 보류 · 대체한 하위 질문)가 '답' 이면 참고 표시를 푼다:
    보류 기록(chart_plan.withheld) · 사유 문장(chart_plan.warnings) · 차트 제목 끝 '(참고)' 를 지운다 → 모듈 5 · 6 · QA 가 정식 답으로 본다
  어떻게
    ① 규칙 — 요청 지표와 표 항목이 '-계' · '(계)' · '합계' · 단위 괄호를 떼면 같다 → 같은 자료 (LLM 을 부르지 않는다)
    ② LLM 1회 — ① 로 풀리지 않은 참고 결과가 있거나, 결과가 둘 이상의 하위 질문에 걸쳐 있을 때만 (switches.USE_RESULT_JUDGE)
  안전장치
    · LLM 호출 · 해석이 실패하면 모두 '모름' (지금 동작 그대로)
    · 계산 종류가 다르면(증감률을 물었는데 원래 값) 'LLM 이 답이라 해도' 참고 표시를 풀지 않는다
    · 답이 하나도 남지 않으면 무관을 빼지 않는다. 참고 결과는 무관이어도 빼지 않는다 (사유 문장과 어긋나지 않게)
  [NEW 12-05] 골든 12-05 '고용허가제로 사증발급인정서를 받은 여성은 2017년보다 2020년에 몇 명 늘거나 줄었어?' 에서 LLM 이 '모름'
    · LLM 에 보이는 결과 줄에 계산에 쓴 조건(성별: 여성 · 국적별: 총계 …)과 단위를 더했다 (이전: 시점만 보여 '여성 값인지' 를 알 수 없었다)
    · 판정 지시: 사유 문장의 지표 이름보다 질문 원문이 센 것을 따른다 ('몇 명' 을 질의 분석이 '인구수' 로 바꿔 적을 수 있다)
    · 계산 종류: 모듈 2 가 결과 하나뿐인 증감을 차트에서는 비교한 값(raw)으로 그릴 때, 질문 의도의 계산(증감 → change)도 요청한 계산으로 본다
      (이전: 차트의 raw 만 보아 LLM 이 '답' 이라 해도 증감 결과의 참고 표시를 풀 수 없었다)
    · 판정 메모에 LLM 의 이유를 함께 남긴다

  review_results(bundle, m3, charts=None, chat=None) → Review
  apply_review(m3, review)                           → 바로잡은 Module3Output (사본)
  answer_results(calc_results, review)               → 모듈 6 에 넘길 계산 결과 (무관을 뺀 것)
"""
import json
import re
from dataclasses import dataclass, field
from typing import Any, Callable

from backend.agent import switches
from backend.agent.chart_calculate.indicator import _DERIVED_TAIL, matches
from backend.agent.chart_decision.chart_decision_module.chart_type_rules import INTENT_TO_MEASURE
from backend.core.korean import strip_unit
from backend.schemas.chart import CalcResult, Module3Output

LABELS = ("답", "참고", "보조", "무관", "모름")
ANSWER = "답"
TAG = "[결과 판정]"
MAX_TOKENS = 800

# 표의 총계 표시 꼬리: '이혼건수-계' · '인구(계)' · '가구수 합계'. 띄어 쓰거나 기호로 이은 것만 ('생계' 의 '계' 는 건드리지 않는다)
_TOTAL_TAIL = re.compile(r"(?:[\s\-_·]+(?:계|합계|소계|총계|전체)|\((?:계|합계|소계|총계|전체)\))$")
# 모듈 3 (planner) 이 만드는 대체 문장 — 다른 LLM / HCX
_OTHER_SUB = re.compile(r"^요청한 (?P<asked>.+?) 자료를 찾지 못했어요\. 대신, 요청하신 질문과 관련된 '(?P<shown>.+?)' 자료가 있어 보여드릴게요\.$")
_HCX_SUB = re.compile(r"^요청한 지표\((?P<asked>.+?)\)와 같은 항목이 표 '.+?'에 없어 '(?P<shown>.+?)' 값으로 계산했습니다\. 질문과 다른 값일 수 있습니다\.$")
_REF_TITLE = " (참고)"

JUDGE_SCHEMA = {"type": "object", "properties": {"results": {"type": "array", "items": {
    "type": "object", "properties": {"step_id": {"type": "string"}, "relation": {"type": "string", "enum": list(LABELS)},
                                     "reason": {"type": "string"}},
    "required": ["step_id", "relation"]}}}, "required": ["results"]}

JUDGE_SYS = """너는 통계 질문과 계산 결과를 보고, 결과마다 질문과 어떤 관계인지 판정하는 검토자다. 값(숫자)은 보지 않는다.
먼저 질문 원문이 무엇을 세는지(누구 · 어떤 조건 · 성별 · 지역 · 시점 · 단위)를 정하고, 결과의 표 · 항목 · 조건 · 단위가 그것을 센 값인지 본다.
관계는 아래 다섯 가지 중 하나다.
- 답: 질문이 물은 값이다. 표의 항목 이름이 질문의 말과 달라도 같은 것을 센 값이면 답이다.
  예: 질문 '이혼 건수' ↔ 항목 '이혼건수-계' / 질문 '가구수' ↔ 항목 '다문화가구_외국인(기타)' 의 가구 수 / 질문 '시도 전출' ↔ 항목 '시도간전출'
  질문이 지표 이름 없이 '몇 명' · '몇 건' 으로 물으면, 질문이 말한 대상을 센 표의 값(단위가 맞는 것)이 답이다.
  예: 질문 '귀화 허가를 받은 사람은 몇 명' ↔ 항목 '귀화허가자 현황'(단위 명)
- 참고: 질문과 관련은 있지만 질문이 물은 값은 아니다.
  예: 월별을 물었는데 연도별 / 증감률을 물었는데 원래 값 / 65세 이상을 물었는데 다른 연령 구간 / 남자를 물었는데 전체
- 보조: 질문이 직접 요구한 비교 기준이나 분모다. 예: '인구 대비 비율' 을 물었을 때의 인구
- 무관: 질문과 상관없는 값이다. 예: 선원 수를 물었는데 전국 이동자수 / 전출 증감률을 물었는데 총인구수
- 모름: 판단하기 어렵다.
'참고 표시 사유' 는 시스템이 지표 이름만 비교해 다른 자료라고 의심한 것이다. 사유 문장의 지표 이름(예: 인구수)은 질의 분석이 질문의 말('몇 명')을
바꿔 적은 것일 수 있으니, 사유 문장보다 질문 원문을 따른다. 이름만 다르고 같은 것을 센 값이면 '답', 정말 다른 자료면 '참고' 다.
질문과 결과를 보고도 정말 판단할 수 없을 때만 '모름' 을 쓴다. 모든 결과에 하나씩, 이유(reason)는 한 문장으로 짧게 쓴다.
JSON {"results": [{"step_id": "a1", "relation": "답", "reason": "…"}]} 만 출력한다."""

_OP_NAME = {"raw": "원래 값", "change": "증감", "growth_rate": "증감률", "cagr": "연평균 증감률", "index": "지수", "share": "비중",
            "diff": "차이", "ratio": "비율", "rank": "순위", "extreme": "최댓값·최솟값", "aggregate": "합계·평균", "combine": "합산"}


@dataclass
class Verdict:
    step_id: str
    sub_question_id: str | None
    relation: str
    how: str                      # 규칙 · LLM
    reason: str = ""


@dataclass
class Review:
    verdicts: list[Verdict] = field(default_factory=list)
    released_texts: list[str] = field(default_factory=list)    # 참고 표시를 푼 사유 문장 (warnings · withheld 의 text)
    released_subs: list[str] = field(default_factory=list)     # 참고 표시를 푼 하위 질문
    released_charts: list[str] = field(default_factory=list)   # 제목 끝 '(참고)' 를 지운 차트
    dropped: list[str] = field(default_factory=list)           # 답변에서 뺀 step_id (무관)
    notes: list[str] = field(default_factory=list)

    @property
    def changed(self) -> bool:
        return bool(self.released_texts or self.released_subs or self.released_charts or self.dropped)

    def relation_of(self, step_id: str) -> str | None:
        return next((v.relation for v in self.verdicts if v.step_id == step_id), None)


# ── 규칙 ────────────────────────────────────────────────────────
def norm_name(name: Any) -> str:
    """단위 괄호와 총계 꼬리를 뗀 이름: '이혼건수-계(건)' → '이혼건수'"""
    t = strip_unit(str(name or "")).strip()
    while (s := _TOTAL_TAIL.sub("", t).strip()) != t and s:
        t = s
    return t


def same_by_rule(asked: list[str], shown: list[str]) -> bool:
    """요청 지표와 보여 준 항목이 총계 꼬리 · 단위 괄호만 다른가. 보여 준 항목이 모두 요청 지표 하나와 같아야 한다.
    계산어가 붙은 이름('이혼건수 증감률' · '혼인건수 추이')은 규칙으로 보지 않는다 — matches 가 계산어를 떼고 비교해
    '이혼건수 증감률' ↔ '이혼건수' 를 같다고 하지만, 그건 계산이 다른 것이다 (LLM 판정 · 계산 종류 검사로 넘긴다)"""
    if any(_DERIVED_TAIL.search(strip_unit(str(x or "")).strip()) for x in [*asked, *shown]):
        return False
    asked = [a for a in (norm_name(x) for x in asked) if a]
    shown = [s for s in (norm_name(x) for x in shown) if s]
    return bool(asked and shown) and all(any(matches(s, a, strict=True) for a in asked) for s in shown)


def parse_substitution(text: str) -> tuple[list[str], list[str]] | None:
    """모듈 3 의 대체 문장 → (요청 지표, 보여 준 항목). '첫 항목 외 N개' 처럼 줄인 목록은 비교할 수 없어 None"""
    m = _OTHER_SUB.match(text.strip()) or _HCX_SUB.match(text.strip())
    if not m or re.search(r"외 \d+개$", m["shown"]):
        return None
    split = lambda s: [x.strip() for x in s.split(", ") if x.strip()]      # noqa: E731
    return split(m["asked"]), split(m["shown"])


# ── 입력 정리 ───────────────────────────────────────────────────
def _has_value(r: CalcResult) -> bool:
    v = r.value
    if isinstance(v, list):
        return any(isinstance(p, dict) and isinstance(p.get("value"), (int, float)) and not isinstance(p.get("value"), bool) for p in v)
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _held_subs(m3: Module3Output) -> set[str]:
    """답변 계산을 보류(참고 표시)한 하위 질문. 모듈 6 facts.withheld_subs 와 같은 기준"""
    return {w.sub_question_id for w in m3.chart_plan.withheld if w.sub_question_id and not w.chart_id}


def _measures(m3: Module3Output, charts, sid: str | None, bundle=None) -> set[str]:
    """하위 질문이 요청한 계산 종류 (모듈 2 의 차트 measure)
    [NEW 12-05] 차트가 값 그대로(raw)이면 질문 의도의 계산(증감 → change · 증감률 → growth_rate …)도 넣는다.
      모듈 2 는 결과가 하나뿐인 증감 · 차이 · 합계를 차트에서는 비교한 값으로 그리고 답변만 그 계산으로 한다
      ('change 결과가 1개라 비교한 값을 그림 (답변은 change 계산)'). 이전: raw 만 보아 증감 결과를 '계산 종류가 다름' 으로 막았다.
      차트가 증감률 같은 계산이면 그대로 (증감률을 물었는데 원래 값 → 지금처럼 막는다)"""
    got = {c.measure for c in charts or [] if sid in (c.sub_question_ids or []) and getattr(c, "measure", None)}
    got = got or {p.measure for p in m3.chart_plan.plans if sid in p.sub_question_ids and p.measure}
    intent = INTENT_TO_MEASURE.get(getattr(bundle, "intent", None) or "")
    if got and got <= {"raw"} and intent:
        got = got | {intent}
    return got


def _op_fits(r: CalcResult, measures: set[str]) -> bool:
    """참고 표시를 풀어도 되는 계산인가: 요청한 계산과 같거나, 값 조회를 물었는데 원래 값"""
    return not measures or r.op in measures or (r.op == "raw" and measures <= {"raw"})


def _records(m3_records) -> dict:
    return {r.id: r for r in m3_records or []}


def _step_select(m3: Module3Output, step_id: str) -> dict[str, list[str]]:
    """[NEW 12-05] 결과를 만든 질문용 계산이 고른 행의 조건 (피연산자 select 를 합친 것. '항목' 열은 뺀다 — 결과 줄에 따로 적는다)"""
    out: dict[str, list[str]] = {}
    for s in m3.chart_plan.answer_steps:
        if s.step_id != step_id:
            continue
        for o in s.operands or []:
            for c, vals in (o.select or {}).items():
                for v in vals or []:
                    if c != "항목" and str(v) not in out.setdefault(c, []):
                        out[c].append(str(v))
    return {c: v for c, v in out.items() if v}


def _result_line(r: CalcResult, recs: dict, held_text: str | None, select: dict | None = None) -> list[str]:
    """[CHANGED 12-05] select: 계산에 쓴 행의 조건 (성별: 여성 · 국적별: 총계 …) 을 시점 뒤에 더하고, 원 단위를 붙인다.
    이전: 값을 특정하는 열(시점)만 보여 LLM 이 '여성 값인지' 를 알 수 없었다 (골든 12-05 '모름')"""
    from backend.agent.chart_calculate.planner import _table_name
    tables = list(dict.fromkeys(_table_name(recs[i.record_id]) for i in r.inputs if i.record_id in recs))
    items = list(dict.fromkeys(strip_unit(i.item) for i in r.inputs if i.item))
    cols: dict[str, list[str]] = {}
    for i in r.inputs:
        for c, v in (i.key or {}).items():
            if str(v) not in cols.setdefault(c, []):
                cols[c].append(str(v))
    for c, vals in (select or {}).items():
        for v in vals:
            if v not in cols.setdefault(c, []):
                cols[c].append(v)
    keys = " · ".join(f"{c}: {', '.join(v[:4])}{' …' if len(v) > 4 else ''}" for c, v in cols.items() if v)
    unit = next((i.unit for i in r.inputs if i.unit), None) or r.unit
    parts = [r.step_id, f"하위 질문 {r.sub_question_id or '-'}", f"계산: {_OP_NAME.get(r.op, r.op)}"]
    if tables:
        parts.append(f"표: {', '.join(tables[:2])}")
    if items:
        parts.append(f"항목: {', '.join(items[:4])}{' …' if len(items) > 4 else ''}")
    if keys:
        parts.append(keys)
    if unit:
        parts.append(f"단위: {unit}")
    lines = ["- " + " | ".join(parts)]
    if held_text:
        lines.append(f"  참고 표시 사유: {held_text}")
    return lines


def judge_prompt(bundle, results: list[CalcResult], m3: Module3Output, recs: dict) -> str:
    from backend.agent.chart_calculate.planner import sub_question_ids
    held = {w.sub_question_id: w.text for w in m3.chart_plan.withheld if w.sub_question_id and not w.chart_id}
    lines = ["[질문]", bundle.original]
    subs = sub_question_ids(bundle)
    if len(subs) > 1:
        lines += ["[하위 질문]", *(f"- {sid}: {text}" for sid, text in subs)]
    lines += ["", "[계산 결과]"]
    for r in results:
        lines += _result_line(r, recs, held.get(r.sub_question_id), _step_select(m3, r.step_id))
    return "\n".join(lines)


def _ask(messages: list[dict], chat: Callable[..., Any] | None) -> tuple[Any, str | None]:
    if chat is None:
        from functools import partial

        from backend.core.llm import chat as core_chat      # 실제로 부를 때만 import (테스트는 LLM 설정 없이 돈다)
        chat = partial(core_chat, model=switches.chat_model())
    try:
        return chat(messages, schema=JUDGE_SCHEMA, max_tokens=MAX_TOKENS), None
    except Exception as e:  # noqa: BLE001  (판정이 실패해도 답변은 낸다 — 지금 동작 그대로)
        return None, f"{e.__class__.__name__}: {str(e)[:120]}"


def parse_verdicts(raw: Any, ids: set[str]) -> dict[str, tuple[str, str]]:
    """LLM 응답 → {step_id: (관계, 이유)}. 모르는 관계 · 없는 step_id 는 버린다"""
    if isinstance(raw, dict) and "_raw" in raw and "results" not in raw:
        raw = raw["_raw"]
    if isinstance(raw, str):
        m = re.search(r"\{.*\}", raw, re.S)
        try:
            raw = json.loads(m.group(0)) if m else {}
        except ValueError:
            raw = {}
    out: dict[str, tuple[str, str]] = {}
    for x in (raw or {}).get("results") or [] if isinstance(raw, dict) else []:
        if not isinstance(x, dict):
            continue
        sid, rel = str(x.get("step_id") or "").strip(), str(x.get("relation") or "").strip()
        if sid in ids and rel in LABELS:
            out[sid] = (rel, str(x.get("reason") or "").strip()[:200])
    return out


# ── 판정 ────────────────────────────────────────────────────────
def review_results(bundle, m3: Module3Output, charts=None, chat: Callable[..., Any] | None = None,
                   records=None) -> Review:
    rv = Review()
    ok = [r for r in m3.calc_results if _has_value(r)]

    # ① 규칙: 대체 문장(보류 사유 · 사용자 경고)의 요청 지표와 보여 준 항목이 같은 이름이면 참고 표시를 푼다
    texts = list(dict.fromkeys([*(w.text for w in m3.chart_plan.withheld), *m3.chart_plan.warnings]))
    for text in texts:
        got = parse_substitution(text)
        if not (got and same_by_rule(*got)):
            continue
        # 이름은 같아도 계산 종류가 다르면(증감률을 물었는데 원래 값) 풀지 않는다 — LLM 판정과 같은 기준
        sids = {w.sub_question_id for w in m3.chart_plan.withheld if w.text == text and w.sub_question_id and not w.chart_id}
        misfit = sorted(sid for sid in sids
                        if not all(_op_fits(r, _measures(m3, charts, sid, bundle)) for r in ok if r.sub_question_id == sid))
        if misfit:
            rv.notes.append(f"{TAG} {', '.join(misfit)}: 이름은 같은 자료지만 계산 종류가 달라 참고 표시를 그대로 둡니다")
            continue
        rv.released_texts.append(text)
        rv.notes.append(f"{TAG} 같은 자료 (규칙: 요청 {', '.join(got[0])} ↔ 표 항목 {', '.join(got[1])}) → 참고 표시를 풀었습니다")
    held_after = {w.sub_question_id for w in m3.chart_plan.withheld
                  if w.sub_question_id and not w.chart_id and w.text not in rv.released_texts}
    for w in m3.chart_plan.withheld:
        if w.text in rv.released_texts and w.sub_question_id and not w.chart_id and w.sub_question_id not in held_after:
            if w.sub_question_id not in rv.released_subs:
                rv.released_subs.append(w.sub_question_id)
    for r in ok:
        if r.sub_question_id in rv.released_subs:
            rv.verdicts.append(Verdict(r.step_id, r.sub_question_id, ANSWER, "규칙", "총계 꼬리 · 단위만 다른 같은 이름"))

    # ② LLM: 풀리지 않은 참고 결과가 있거나, 결과가 둘 이상의 하위 질문에 걸쳐 있을 때만
    pending = [r for r in ok if r.step_id not in {v.step_id for v in rv.verdicts}]
    refs = [r for r in pending if r.sub_question_id in held_after]
    many = len({r.sub_question_id for r in ok}) > 1
    if not (refs or many):
        return _finish(rv, m3)
    if not switches.USE_RESULT_JUDGE:
        rv.notes.append(f"{TAG} 결과 판정 LLM 꺼짐 (switches.USE_RESULT_JUDGE) → 규칙 판정만")
        return _finish(rv, m3)
    recs = _records(records)
    messages = [{"role": "system", "content": JUDGE_SYS},
                {"role": "user", "content": judge_prompt(bundle, pending, m3, recs)}]
    raw, error = _ask(messages, chat)
    if error:
        rv.notes.append(f"{TAG} LLM 호출 실패 → 판정하지 않음 ({error})")
        return _finish(rv, m3)
    got = parse_verdicts(raw, {r.step_id for r in pending})
    if not got:
        rv.notes.append(f"{TAG} LLM 응답을 읽지 못함 → 판정하지 않음")
        return _finish(rv, m3)
    for r in pending:
        rel, why = got.get(r.step_id, ("모름", ""))
        rv.verdicts.append(Verdict(r.step_id, r.sub_question_id, rel, "LLM", why))
    # [CHANGED 12-05] LLM 의 이유도 남긴다 (이전: 'a1 모름' 만 남아 왜 그렇게 판정했는지 알 수 없었다)
    rv.notes.append(f"{TAG} LLM: " + " · ".join(f"{v.step_id} {v.relation}" + (f" ({v.reason})" if v.reason else "")
                                                 for v in rv.verdicts if v.how == "LLM"))

    # 참고 결과: 그 하위 질문의 결과가 모두 '답' 이고 계산 종류가 맞으면 참고 표시를 푼다
    for sid in dict.fromkeys(r.sub_question_id for r in refs):
        mine = [r for r in ok if r.sub_question_id == sid]
        rels = [rv.relation_of(r.step_id) for r in mine]
        measures = _measures(m3, charts, sid, bundle)
        if mine and all(x == ANSWER for x in rels):
            if all(_op_fits(r, measures) for r in mine):
                rv.released_subs.append(sid)
                texts = [w.text for w in m3.chart_plan.withheld if w.sub_question_id == sid and not w.chart_id]
                rv.released_texts += [t for t in texts if t not in rv.released_texts]
                rv.notes.append(f"{TAG} {sid}: 같은 자료 (LLM: {_reasons(rv, mine)}) → 참고 표시를 풀었습니다")
            else:
                rv.notes.append(f"{TAG} {sid}: LLM 은 답이라 했지만 계산 종류가 달라(요청 {sorted(measures)}, "
                                f"결과 {sorted({r.op for r in mine})}) 참고 표시를 그대로 둡니다")

    # 무관: 답(같은 자료 포함)이 하나라도 남고, 참고 결과가 아닌 것만 뺀다
    held_now = held_after - set(rv.released_subs)
    unrelated = [r for r in ok if rv.relation_of(r.step_id) == "무관" and r.sub_question_id not in held_now]
    answers = [r for r in ok if rv.relation_of(r.step_id) == ANSWER and r not in unrelated]
    if unrelated and answers:
        rv.dropped = [r.step_id for r in unrelated]
        rv.notes.append(f"{TAG} 질문과 무관한 결과를 답변에서 뺐습니다: "
                        + " · ".join(f"{r.step_id} ({_reasons(rv, [r])})" for r in unrelated))
    elif unrelated:
        rv.notes.append(f"{TAG} 무관 판정이 있지만 답으로 판정된 결과가 없어 빼지 않았습니다")
    return _finish(rv, m3)


def _reasons(rv: Review, rs: list[CalcResult]) -> str:
    ids = {r.step_id for r in rs}
    return "; ".join(dict.fromkeys(v.reason for v in rv.verdicts if v.step_id in ids and v.reason)) or "-"


def _finish(rv: Review, m3: Module3Output) -> Review:
    """제목 끝 '(참고)' 를 지울 차트: 참고 표시를 푼 하위 질문의 차트 + 같은 사유 문장으로 보류된 차트. 다른 사유로 보류된 차트는 그대로"""
    still = {w.chart_id for w in m3.chart_plan.withheld if w.chart_id and w.text not in rv.released_texts}
    charts = [w.chart_id for w in m3.chart_plan.withheld if w.chart_id and w.text in rv.released_texts]
    charts += [p.chart_id for p in m3.chart_plan.plans if set(p.sub_question_ids) & set(rv.released_subs)]
    titled = {c.chart_id for c in m3.chart_contents if c.title.endswith(_REF_TITLE)}
    titled |= {p.chart_id for p in m3.chart_plan.plans if (p.title or "").endswith(_REF_TITLE)}
    rv.released_charts = [c for c in dict.fromkeys(charts) if c not in still and c in titled]
    return rv


# ── 적용 ────────────────────────────────────────────────────────
def apply_review(m3: Module3Output, rv: Review) -> Module3Output:
    """참고 표시를 푼 보류 기록 · 사유 문장 · 차트 제목 '(참고)' 를 지운 사본. 판정 메모는 chart_plan.notes 끝에 남긴다"""
    if not (rv.changed or rv.notes):
        return m3
    out = m3.model_copy(deep=True)
    plan = out.chart_plan
    plan.withheld = [w for w in plan.withheld if w.text not in rv.released_texts]
    plan.warnings = [t for t in plan.warnings if t not in rv.released_texts]
    for p in plan.plans:
        if p.chart_id in rv.released_charts and p.title and p.title.endswith(_REF_TITLE):
            p.title = p.title[:-len(_REF_TITLE)]
    for c in out.chart_contents:
        if c.chart_id in rv.released_charts and c.title.endswith(_REF_TITLE):
            c.title = c.title[:-len(_REF_TITLE)]
        c.warnings = [t for t in c.warnings if t not in rv.released_texts]
    plan.notes = [*plan.notes, *rv.notes]
    return out


def answer_results(calc_results: list[CalcResult], rv: Review | None) -> list[CalcResult]:
    """모듈 6 에 넘길 계산 결과: 무관으로 뺀 것을 제외한다"""
    if rv is None or not rv.dropped:
        return list(calc_results)
    return [r for r in calc_results if r.step_id not in rv.dropped]


def run_review(bundle, m3: Module3Output, charts=None, chat=None, records=None) -> tuple[Module3Output, Review]:
    """판정 + 적용. 판정 자체가 터져도 원래 결과를 그대로 돌려준다 (답변은 계속)"""
    try:
        rv = review_results(bundle, m3, charts=charts, chat=chat, records=records)
    except Exception as e:  # noqa: BLE001
        return m3, Review(notes=[f"{TAG} 판정 실패 → 건너뜀 ({e.__class__.__name__}: {str(e)[:120]})"])
    return apply_review(m3, rv), rv
