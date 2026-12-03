"""
[NEW] 모듈 6 공통 재료 — 계산 결과를 사람이 읽는 말로 바꾸는 작은 함수들 (표 · 자리표시자 · 템플릿이 같이 쓴다)

  표시 모양은 모듈 3 의 format_value 를 그대로 쓴다. 차트 · 표 · 답변이 같은 숫자 모양을 내려면 함수가 하나여야 해서다.
  입력값(CalcInput)에는 display_ref 가 없다 → 같은 단위의 displays 설정이 있으면 그것을, 없으면 단위별 기본 자릿수를 쓴다.
"""
import re
from typing import Any

from backend.agent.chart_calculate.display import data_digits, format_value, indicator_name, make_display, strip_unit
from backend.core.korean import _YEAR, josa, key_text  # noqa: F401  [MOVED 11-17] core/korean.py (예전 import 경로 유지)
from backend.agent.chart_calculate.planner import SOURCE_DIGITS_OPS
from backend.agent.chart_calculate.select import ITEM_COL, VALUE_COL, find_item_column, to_number
from backend.agent.chart_calculate.validate import TOTAL_LABELS
from backend.schemas.answer import Module6Request
from backend.schemas.chart import CalcInput, CalcResult, Display, Step
from backend.schemas.record import Record

OP_LABEL = {"raw": "조회값", "change": "증감", "growth_rate": "증감률", "cagr": "연평균 증감률", "index": "지수",
            "share": "비중", "diff": "차이", "ratio": "비율", "rank": "순위", "extreme": "극값", "aggregate": "집계",
            "combine": "합산"}
BETWEEN_OPS = {"change", "growth_rate", "cagr", "index"}      # 두 시점(처음 → 끝)을 잇는 연산

# [NEW 12-03] 표 항목 이름 → 문장에 쓸 이름. 총계 꼬리('이혼건수-계')는 떼고, 분류를 이은 밑줄('다문화가구_외국인(기타)')은 ' 중 ' 으로.
#   답변 · 표 제목에 '이혼건수-계' · '주택 이외의 거처_오피스텔' 이 그대로 나왔다 (12-03 시험 답변)
_TOTAL_TAIL = re.compile(r"(?:[\s\-_·]+(?:계|합계|소계|총계)|\((?:계|합계|소계|총계)\))$")


def display_name(name: str | None) -> str:
    t = str(name or "").strip()
    while (s := _TOTAL_TAIL.sub("", t).strip()) != t and s:
        t = s
    return re.sub(r"\s*_\s*", " 중 ", t)

def key_label(key: dict[str, Any] | None) -> str:
    """{'시점': '2021'} → '2021', {'행정구역별': '서울', '시점': '2021'} → '서울 2021'"""
    return " ".join(str(v) for v in (key or {}).values())


def matching_rows(rec: Record, inp: CalcInput, selects: list[dict] | None = None) -> list[int]:
    """계산 입력이 가리키는 View 행 번호: 항목 · key 가 맞고 **값까지 같은** 행.
    입력 key 에는 고정 좌표(전국 · 서울)가 없을 수 있어 값을 함께 봐야 다른 지역의 행을 가려낸다.
    selects = 이 입력을 고른 피연산자의 select 후보. 있으면 그 조건에 드는 행만 (서울만 골랐는데 같은 값의 부산 행까지 잡히지 않게)"""
    cols, rows = rec.table.columns, rec.table.rows
    conds: dict[int, str] = {cols.index(c): str(v) for c, v in (inp.key or {}).items() if c in cols}
    if inp.item is not None:
        found = find_item_column(cols, rows, inp.item)
        if found is None:
            return []
        conds[cols.index(found[0])] = str(found[1])
    if not conds:
        return []              # 조건이 없으면 모든 행이 맞는다
    vi = cols.index(VALUE_COL) if VALUE_COL in cols else None

    def selected(row: list) -> bool:
        if not selects:
            return True
        return any(all(str(row[cols.index(c)]) in {str(v) for v in vals} for c, vals in sel.items() if c in cols) for sel in selects)

    return [k for k, row in enumerate(rows) if all(str(row[c]) == v for c, v in conds.items()) and selected(row)
            and (inp.value is None or vi is None or to_number(row[vi]) == inp.value)]


def points(r: CalcResult) -> list[dict]:
    """CalcResult.value 를 [{'key', 'value', ('rank')}] 로 통일. 값이 없으면 빈 목록"""
    if r.value is None:
        return []
    if isinstance(r.value, list):
        return [p for p in r.value if isinstance(p, dict)]
    return [{"key": {}, "value": r.value}]


def has_value(r: CalcResult) -> bool:
    """계산에 성공한 값이 하나라도 있는가. 목록이 있어도 값이 전부 None 이면(기준값 0인 지수 등) 실패한 계산이다"""
    return any(isinstance(p.get("value"), (int, float)) and not isinstance(p.get("value"), bool) for p in points(r))


def is_list(r: CalcResult) -> bool:
    return isinstance(r.value, list)


class Facts:
    """요청 하나의 계산 결과와 표시 설정을 묶어 문장·표가 같은 방식으로 값을 꺼내게 한다"""

    def __init__(self, req: Module6Request):
        self.req = req
        self.results: dict[str, CalcResult] = {r.step_id: r for r in req.calc_results}
        self.steps: dict[str, Step] = {s.step_id: s for s in req.answer_steps}
        self.displays = req.displays
        self.records: dict[str, Record] = {rec.id: rec for rec in req.records}
        self._coords: dict[int, dict[str, Any]] = {}
        self._owner: dict[int, CalcResult] = {id(i): r for r in req.calc_results for i in r.inputs}
        self._dups = self._duplicates()

    # ── 계산이 있는가 ──
    @property
    def ok_results(self) -> list[CalcResult]:
        return [r for r in self.req.calc_results if has_value(r)]

    @property
    def answer_results(self) -> list[CalcResult]:
        """[NEW 12-03] 답변 문장에 쓸 결과: 앞의 결과와 같은 값(중복)은 뺀다"""
        return [r for r in self.req.calc_results if not self.is_duplicate(r)]

    def _duplicates(self) -> dict[str, str]:
        """[NEW 12-03] 앞의 결과와 항목 · 단위 · 값 · 시점이 모두 같은 원래 값(raw) 결과 → 그 앞 결과의 step_id.
        같은 값을 두 번 인용하게 해 '…2,965,170가구이며, 조회값은 2,965,170가구입니다' 가 됐다 (12-03 시험 답변)"""
        seen: dict[tuple, str] = {}
        out: dict[str, str] = {}
        for r in self.req.calc_results:
            if r.op != "raw" or not has_value(r):
                continue
            pts = tuple((tuple(sorted((str(c), str(v)) for c, v in (p.get("key") or {}).items())), p.get("value")) for p in points(r))
            ins = tuple(sorted({(display_name(strip_unit(i.item or "")), tuple(sorted((str(c), str(v)) for c, v in (i.key or {}).items())))
                                for i in r.inputs}))
            sig = (r.unit, pts, ins)
            if sig in seen:
                out[r.step_id] = seen[sig]
            else:
                seen[sig] = r.step_id
        return out

    def is_duplicate(self, r: CalcResult) -> bool:
        return r.step_id in self._dups

    # ── 결과의 역할 (KOS-26 · KOS-38: 보류된 요청을 대신 보여 주는 값만 '참고로' 로 낮춘다) ──
    @property
    def withheld_subs(self) -> set[str]:
        """답변 계산을 보류한 하위 질문. 차트 계획의 보류(chart_id 가 있는 것)는 제외한다 — 같은 하위 질문의 답변 계산은 올바르게 나왔을 수 있다
        (차트가 잘못된 View 를 골라 보류됐는데 답변 값이 '참고로' 로 낮아지던 문제)"""
        return {w.sub_question_id for w in self.req.withheld if w.sub_question_id and not w.chart_id}

    def role_of(self, r: CalcResult) -> str:
        """요청 · 독립 · 보조 · 대체. 대체 = 보류된 하위 질문을 대신 보여 주는 값 (같은 하위 질문의 다른 성공 결과,
        또는 보류된 질문만 지원하는 역할 단위(분모 · 조건)의 결과). 보류와 관계없는 다른 하위 질문의 결과는 독립 — 정식 답이다.
        보류가 없거나 소속(sub_question_id)을 모르는 예전 입력이면 모두 요청이다"""
        held, sid = self.withheld_subs, r.sub_question_id
        if not held or sid is None:
            return "요청"
        if sid in held:
            return "대체"
        linked = {rid for l in self.req.role_links for rid in l.record_ids}
        used = {*r.record_ids, *(i.record_id for i in r.inputs)}
        if used and used <= linked:
            supports = {s for l in self.req.role_links if used & set(l.record_ids) for s in l.supports}
            return "대체" if supports and supports <= held else "보조"
        return "독립"

    def direction(self, r: CalcResult) -> float | None:
        """증가(+) · 감소(-) 방향. 증감 계산은 값의 부호가 아니라 **끝 − 처음** 으로 판단한다 (-100 → -50 은 증가).
        스칼라 결과만. 입력이 둘 미만이면 값의 부호"""
        pts = points(r)
        if is_list(r) or len(pts) != 1 or not isinstance(pts[0].get("value"), (int, float)):
            return None
        if len(r.inputs) >= 2:
            first, last = r.inputs[0], r.inputs[-1]
            if isinstance(first.value, (int, float)) and isinstance(last.value, (int, float)):
                return last.value - first.value
        return pts[0]["value"]

    def selects_of(self, inp: CalcInput) -> list[dict] | None:
        """이 입력을 고른 피연산자들의 select (answer_steps 가 있을 때). 같은 View · 항목의 피연산자가 여럿이면 모두"""
        r = self._owner.get(id(inp))
        st = self.steps.get(r.step_id) if r else None
        if not st or not st.operands:
            return None
        found = [o.select for o in st.operands if o.record_id == inp.record_id
                 and (o.item is None or inp.item is None or strip_unit(o.item) == strip_unit(inp.item))]
        return [s for s in found if s] or None

    # ── 표시 ──
    def result_display(self, r: CalcResult) -> Display:
        if d := self.displays.get(r.display_ref or ""):
            return d
        # [CHANGED 11-17] 이전: make_display(r.unit) — displays 를 받지 못하면 단위 기본 자릿수(명 = 0)라 합계출산율 0.748명이 1명이 됐다 (자체 검토 A-4).
        #   원 자료 값을 잇는 연산이면 모듈 3 계획 단계(planner.source_digits)와 같은 규칙으로 입력 값의 소수 자릿수를 쓴다
        digits = None
        if r.op in SOURCE_DIGITS_OPS:
            mean = r.op == "aggregate" and self.agg(r) == "mean"
            digits = data_digits([i.value for i in r.inputs] or [p.get("value") for p in points(r)], r.unit, integer_rule=not mean)
        return make_display(r.unit, auto_digits=digits)

    def input_display(self, unit: str | None) -> Display:
        for d in self.displays.values():          # 같은 단위의 설정(예: 만 명 환산)이 있으면 그 모양을 따른다
            if unit and d.source_unit == unit:
                return d
        return make_display(unit)

    def fmt_result(self, r: CalcResult, value: Any, absolute: bool = False) -> str:
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            return "-"
        return format_value(abs(value) if absolute else value, self.result_display(r)) or "-"

    def fmt_input(self, i: CalcInput, absolute: bool = False) -> str:
        if i.value is None:
            return "-"
        d = self.input_display(i.unit)
        if d.unit_scale == 1:        # 입력은 원 자료 값이라 그 값의 소수 자릿수를 따른다 (0.721명 이 1명이 되지 않게. 결정 D-2)
            d = d.model_copy(update={"digits": data_digits([i.value], i.unit)})
        return format_value(abs(i.value) if absolute else i.value, d) or "-"

    # ── 고정 좌표 (지역 · 성별 · 연령 …) ──
    def coords(self, inp: CalcInput) -> dict[str, Any]:
        """입력 값이 있는 View 행에서 key 에 없는 분류 열(지역 · 성별 …)의 값. 행을 못 찾거나 행마다 다르면 그 열은 뺀다"""
        got = self._coords.get(id(inp))
        if got is None:
            got, rec = {}, self.records.get(inp.record_id)
            hits = matching_rows(rec, inp, self.selects_of(inp)) if rec else []
            if hits:
                for n, col in enumerate(rec.table.columns):
                    if col in (VALUE_COL, ITEM_COL):
                        continue
                    vals = {str(rec.table.rows[k][n]) for k in hits}
                    if len(vals) == 1:
                        got[col] = vals.pop()
            self._coords[id(inp)] = got
        return got

    def fixed_text(self, r: CalcResult) -> str:
        """계산 전체에서 하나로 고정된 대상: '전국', '서울특별시 남자 20~29세'. 입력 key 에 없는 열만 (key 에 있는 것은 문장이 이미 쓴다).
        총계 행('계' · '전체')은 의미가 없어 뺀다.
        [CHANGED 11-25 6-5] 계산 이름(item)으로 쓴 지표 열 값('종류별: 조혼인율(천명당)')도 뺀다 — 이름과 겹쳐
          '조혼인율(천명당) 조혼인율 조회값' 이 된다"""
        if not r.inputs:
            return ""
        in_key = {c for i in r.inputs for c in (i.key or {})}
        per = [self.coords(i) for i in r.inputs]
        name = self.item(r)
        fixed = {c: v for c, v in per[0].items()
                 if c not in in_key and c != "시점" and v not in TOTAL_LABELS and all(p.get(c) == v for p in per)
                 and display_name(strip_unit(str(v))) != name}
        return key_text(fixed)

    # ── 이름 ──
    def item(self, r: CalcResult) -> str:
        """계산 대상 항목 이름 (단위 괄호 없이). 입력에서 못 찾으면 연산 이름
        [CHANGED 11-25 6-5] 항목 값이 표 묶음 이름('출생사망혼인이혼')이면 같은 행의 지표 열 값('조혼인율(천명당)')을 쓴다
          (display.indicator_name — 차트의 축 · 범례와 같은 규칙). 이전: 답변 프롬프트가 'a2 | 출생사망혼인이혼 조회값',
          계산 표 제목이 '조혼인율(천명당) 출생사망혼인이혼 조회값 결과' 였다 (15유형 T1-scatter)"""
        # [CHANGED 12-03] 문장에 쓸 이름 (display_name: '이혼건수-계' → '이혼건수', '다문화가구_외국인(기타)' → '다문화가구 중 외국인(기타)')
        for i in r.inputs:
            if i.item:
                return display_name(strip_unit(indicator_name(i.item, self.coords(i)) or i.item))
        st = self.steps.get(r.step_id)           # [NEW 11-16] 입력이 없는 실패 계산은 계산 계획의 피연산자 항목에서 (검수 M6-08)
        for o in (st.operands or []) if st else []:
            if o.item:
                return display_name(strip_unit(o.item))
        return OP_LABEL.get(r.op, r.op)

    def label(self, r: CalcResult) -> str:
        """표의 '계산' 칸: '혼인건수 증감률'.
        [CHANGED 12-03] 원래 값(raw)은 항목 이름만 ('혼인건수'). 이전: '혼인건수 조회값' — 답변에 '조회값은 …' 이 그대로 나왔다 (12-03 시험 답변)"""
        name = OP_LABEL.get(r.op, r.op)
        if r.op == "extreme" and r.step_id in self.steps:      # [NEW 11-17] '극값' 대신 방향: '혼인건수 최솟값' (보고서 12.3)
            name = {"max": "최댓값", "min": "최솟값"}.get(self.extreme_kind(r) or "", name)
        item = self.item(r)
        if r.op == "raw" and item != name:
            return item
        return f"{item} {name}" if item != name else name

    def denominator(self, r: CalcResult) -> str | None:
        """share 의 분모 설명: '전국 대비 — 인구수 2025년 51,325,329명'. 계산할 때 쓴 분모(scope_label + role=total 입력)를 그대로 쓴다"""
        if r.op != "share":
            return None
        totals = [i for i in r.inputs if i.role == "total"]
        if not totals:
            return r.scope_label
        t = totals[0]
        desc = " ".join(x for x in (strip_unit(t.item or ""), key_text(t.key), self.fmt_input(t)) if x)
        desc += f" 외 {len(totals) - 1}개" if len(totals) > 1 else ""
        return f"{r.scope_label} — {desc}" if r.scope_label else desc

    def extreme_kind(self, r: CalcResult) -> str | None:
        """'max' | 'min'. answer_steps 를 못 받았으면 None — 방향을 추측하면 '가장 적은 해'를 '가장 큰 값'으로 답한다.
        단계는 있는데 kind 가 없으면 모듈 3 기본값(max)"""
        st = self.steps.get(r.step_id)
        if r.op == "rank":       # [NEW 11-17] 1위 = 정렬 방향의 끝. 모듈 3 의 rank 기본은 큰 값부터(desc) (H6)
            return "min" if st is not None and st.order == "asc" else "max"
        return None if st is None else str(st.kind or (st.model_extra or {}).get("kind", "max"))

    def agg(self, r: CalcResult) -> str | None:
        """집계 방식. CalcResult.agg 가 우선이고, 없으면(예전 입력) answer_steps 의 agg.
        [NEW 11-17 외부 피드백] 이전에는 answer_steps 로만 알 수 있어, 그것까지 생략하면 평균이 '집계값 51천명' 으로 나왔다"""
        st = self.steps.get(r.step_id)
        return r.agg or (st.agg if st else None)

    def agg_name(self, r: CalcResult) -> str:
        return {"sum": "합계", "mean": "평균"}.get(self.agg(r) or "", "집계값")
