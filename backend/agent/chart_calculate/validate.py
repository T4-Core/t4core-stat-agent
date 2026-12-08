"""
[NEW] 차트 검증 (명세 7장 ①·②) — 완성한 ChartContent 가 그 차트로 그릴 만한지 코드로 확인한다

  check_chart(content, requirements, data_errors) → CheckResult(passed, checked, failed, reasons)
    ① data_present    계산 단계에서 넘어온 오류가 없고 행이 있다. 실패하면 ② 로 가지 않는다
    ② required_roles  차트별 필수 역할이 encoding 에 있고, 가리키는 열이 실제로 있다
       requirements    코드별 판정 (아래 _CHECKS)

  검증 ③(단위 호환, 분모 0)은 계산할 때 calculate.py 가 한다.

  TODO(후속 명세): requirements 코드별 판정 기준은 팀 합의 전이다. 아래 기준은 임시값이고,
                   바뀌면 이 파일의 _CHECKS 함수와 PARTS_TOLERANCE 만 고친다.
"""
import re
from typing import Any, Callable

from backend.agent.chart_calculate.specs import SPECS, ChartSpec
from backend.schemas.chart import ChartContent, CheckResult

PARTS_TOLERANCE = 0.005                              # parts_sum_to_total: 총계 대비 상대 오차 0.5% 까지 허용
TOTAL_LABELS = {"계", "합계", "총계", "전체", "소계"}   # 구성 항목에 섞이면 안 되는 총계 이름
REGION_TOTAL_LABELS = {"전국"}                          # [NEW 11-16] 지역 열에서는 '전국' 도 총계다 (시도를 더하면 전국이 되므로 함께 더하면 두 번 센다. 검수 M3-06)
_REGION_COL = ("행정구역", "지역", "시도", "시군구")


def totals_in(col: str | None, values) -> set[str]:
    """values 중 총계 이름. 지역 열이면 '전국' 도 총계로 본다"""
    names = {str(v) for v in values}
    found = names & TOTAL_LABELS
    if col and any(h in col for h in _REGION_COL):
        found |= names & REGION_TOTAL_LABELS
    return found


_COUNT = re.compile(r"^(min|max)_(points|categories)_(\d+)$")


class _Data:
    """ChartContent 를 역할 이름으로 읽는다"""

    def __init__(self, content: ChartContent, spec: ChartSpec, totals: dict[Any, float] | None):
        self.content, self.spec, self.totals = content, spec, totals
        self.enc = content.encoding

    def has(self, *roles: str) -> bool:
        return all(r in self.enc for r in roles)

    def values(self, role: str) -> list:
        if role not in self.enc:
            return []
        i = self.content.columns.index(self.enc[role])
        return [r[i] for r in self.content.rows]

    def distinct(self, role: str) -> list:
        return list(dict.fromkeys(self.values(role)))

    def distinct_valid(self, role: str) -> list:
        """값이 있는 행만 센 서로 다른 값. 꺾은선은 계산할 수 없는 시점을 값 None 행으로 넘겨 선을 끊으므로, 점 수·계열 수에는 세지 않는다"""
        vrole = "y" if "y" in self.enc else "value" if "value" in self.enc else None
        if role not in self.enc or vrole is None:
            return self.distinct(role)
        i, j = self.content.columns.index(self.enc[role]), self.content.columns.index(self.enc[vrole])
        return list(dict.fromkeys(r[i] for r in self.content.rows if r[j] is not None))

    def axis_type(self, role: str) -> str | None:
        ax = self.content.axis.get(role)
        return ax.type if ax else None

    def distinct_columns(self, *roles: str) -> bool:
        return self.has(*roles) and len({self.enc[r] for r in roles}) == len(roles)


def _count(d: _Data, kind: str, what: str, n: int) -> str | None:
    if what == "points":      # long = 가로축의 서로 다른 값 수 / joined = 점(행) 수
        got = len(d.distinct_valid("x")) if d.spec.rows == "long" and d.has("x") else len(d.content.rows)
        label = "점"
    else:
        role = d.spec.category or ("label" if d.has("label") else "x")
        got, label = len(d.distinct(role)), "항목"
    if kind == "min" and got < n:
        return f"{label} {got}개 (최소 {n}개)"
    if kind == "max" and got > n:
        return f"{label} {got}개 (최대 {n}개)"
    return None


def _time_axis(d: _Data) -> str | None:
    return None if d.axis_type("x") == "time" else "가로축이 시점이 아님"


def _category_axis(d: _Data) -> str | None:
    return None if "category" in (d.axis_type("x"), d.axis_type("y")) else "범주 축이 없음"


def _non_negative(d: _Data) -> str | None:
    roles = d.spec.non_negative or tuple(r for r in ("y", "value") if d.has(r))
    for role in roles:
        if neg := [v for v in d.values(role) if isinstance(v, (int, float)) and v < 0]:
            return f"{role}에 음수 {len(neg)}개"
    return None


def _two_series(d: _Data) -> str | None:
    if d.has("group"):                       # 피라미드: 좌우 두 집단
        n = len(d.distinct("group"))
        return None if n == 2 else f"group 이 {n}개 (2개여야 함)"
    if "y2" in d.spec.required:              # 복합: long 형식이라 y·y2 가 같은 '값' 열 → series 로 지표 2개를 구분
        return None if len(d.distinct_valid("series")) >= 2 else "y 와 y2 에 올릴 지표 2개가 필요"
    n = len(d.distinct_valid("series"))
    return None if n >= 2 else f"series 가 {n}개 (2개 이상이어야 함)"


def _measures(*roles: str):
    def check(d: _Data) -> str | None:
        return None if d.distinct_columns(*roles) else f"서로 다른 지표 {len(roles)}개가 필요 ({', '.join(roles)})"
    return check


def _region(d: _Data) -> str | None:
    return None if d.has("region") and d.distinct("region") else "지역 열이 없음"


def _two_points(d: _Data) -> str | None:
    lack = sum(1 for a, b in zip(d.values("start"), d.values("end")) if a is None or b is None)
    return f"두 값이 모두 있지 않은 범주 {lack}개" if lack or not d.has("start", "end") else None


def _parts(d: _Data) -> str | None:
    """명세 7장 'parts_sum_to_total 의 확인 방법': 1) 구성 항목 중복 없음 2) 총계가 있으면 합과 비교"""
    part = "series" if d.has("series") and d.spec.category is None else (d.spec.category or "label")
    group = "x" if part == "series" else None         # 누적 막대는 같은 x 안에서, 원형·트리맵은 전체에서
    value = "y" if d.has("y") and not d.has("value") else "value"
    groups, parts, values = (d.values(group) if group else [None] * len(d.content.rows)), d.values(part), d.values(value)
    parents = d.values("parent") if d.has("parent") else [None] * len(parts)        # [NEW 11-16] 트리맵은 상위 안에서만 중복을 본다 (검수 M3-15)
    seen, sums = set(), {}
    for g, p, v, up in zip(groups, parts, values, parents):
        if (g, up, p) in seen:
            return f"구성 항목 중복: {p}" + (f" ({up})" if up is not None else "")
        seen.add((g, up, p))
        sums[g] = sums.get(g, 0) + (v or 0)
    part_col = d.enc.get(part)
    if len(set(parts)) > 1 and (mixed := totals_in(part_col, parts)):
        return f"구성 항목에 총계가 섞임: {sorted(mixed)}"
    for g, total in (d.totals or {}).items():      # totals 없음 = scope=selected → 합이 정의상 100%
        if g in sums and total and abs(sums[g] - total) / abs(total) > PARTS_TOLERANCE:
            return f"구성 항목의 합 {sums[g]:g} ≠ 총계 {total:g}" + (f" ({g})" if g is not None else "")
    return None


def _single_split(d: _Data) -> str | None:
    """[NEW 12-08] 원 · 도넛의 조각이 나눔 하나로만 나뉘는가. 값이 달라지는 열이 둘 이상이면 content 가 조각 이름을
    '서울특별시 · 중국' 처럼 합친다 (content._merge_series) → 같은 '중국' 이 지역마다 다른 색 조각이 되고, 비율도 칸 전체 대비라
    읽기 어렵다 → 실패시켜 대체 차트(묶음 막대)로 간다. 이전에는 최대 5개 조건(max_categories_5)이 이런 원 · 도넛을 대신 막았다
    (지역 3 × 국적 5 = 조각 15개). 사용자가 원 · 도넛을 이름으로 요청했으면 이 조건을 넘기지 않는다 (specs.WAIVED_IF_REQUESTED)"""
    label, value = d.enc.get("label"), d.enc.get("value")
    mixed = [c for i, c in enumerate(d.content.columns)
             if c not in (label, value) and len({str(r[i]) for r in d.content.rows}) > 1]
    return f"조각 이름이 나눔 {len(mixed)}개를 합친 것 ({' × '.join(mixed)})" if mixed else None


_CHECKS: dict[str, Callable[[_Data], str | None]] = {
    "time_axis_required": _time_axis,
    "category_axis_required": _category_axis,
    "non_negative": _non_negative,
    "parts_sum_to_total": _parts,
    "two_series_required": _two_series,
    "two_measures_required": _measures("x", "y"),
    "three_measures_required": _measures("x", "y", "size"),
    "two_dimensions_required": _measures("x", "y"),
    "region_dimension_required": _region,
    "two_points_per_category": _two_points,
    "single_split": _single_split,             # [NEW 12-08] 원 · 도넛
}


def check_chart(content: ChartContent, requirements: list[str], data_errors: list[str] | None = None,
                totals: dict[Any, float] | None = None) -> CheckResult:
    """
    data_errors  계산 단계의 오류 (truncated, 없는 시점 …). 있으면 ① 실패
    totals       parts_sum_to_total 에서 비교할 총계 {묶음 값: 총계}. 원형·트리맵은 묶음이 없어 키가 None
    """
    spec = SPECS[content.chart_type]
    out = CheckResult(chart_type=content.chart_type, passed=False, checked=["data_present"])

    def fail(code: str, why: list[str]) -> CheckResult:
        out.failed.append(code)
        out.reasons += why
        return out

    if data_errors or not content.rows:
        return fail("data_present", list(data_errors or []) or ["행이 없음"])

    out.checked.append("required_roles")
    missing = [r for r in spec.required if r not in content.encoding]
    unknown = [f"{r}→{c}" for r, c in content.encoding.items() if c not in content.columns]
    if missing or unknown:   # 역할이 없으면 아래 조건들은 판정할 수 없다
        return fail("required_roles", ([f"필수 역할 없음: {missing}"] if missing else [])
                    + ([f"없는 열을 가리킴: {unknown}"] if unknown else []))

    data = _Data(content, spec, totals)
    for code in dict.fromkeys(requirements):
        m = _COUNT.match(code)
        check = (lambda d, m=m: _count(d, m[1], m[2], int(m[3]))) if m else _CHECKS.get(code)
        if check is None:
            # 모듈 2 가 새 코드를 보내도 차트를 버리지는 않는다. 판정하지 않았다는 사실만 남긴다
            out.reasons.append(f"알 수 없는 조건: {code} (판정하지 않음)")
            continue
        out.checked.append(code)
        if why := check(data):
            fail(code, [why])
    out.passed = not out.failed
    return out
