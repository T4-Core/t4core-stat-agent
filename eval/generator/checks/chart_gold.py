"""[NEW KOS-61] 정답 차트 대조: 골든셋(Case.golden) 문항의 gold.charts 와 출력 ChartContent 를 점 단위로 비교한다

  gold_chart_type    최종 유형이 정답 유형인가 (grouped_bar = 막대 + 계열 2개 이상)       metric   chart_outcome 이 판정을 맡는다
  gold_chart_values  정답 점과 좌표(라벨)가 같은 점의 값이 정답 원값과 다르다              stage1   틀린 값을 그렸다
  gold_chart_points  정답 점이 차트에 없다 / 정답에 없는 점이 더 있다(검토)              stage2   빠짐은 보류, 추가 점은 미확정(None)
  gold_chart_roles   값이 정답과 다른 축 역할에 있다 (scatter x·y, bubble size, combo y·y2, dumbbell start·end, treemap parent)  stage1
  gold_chart_zero    0 기준이어야 하는 차트(막대 · 누적 막대 · 면적, K 문항 domain=include_zero)의 값 축이 0 위에서 시작한다  stage1
  gold_chart_unit    표시 배율(만 명 · 천 명)이 정답과 다르다                             metric   표시 선택이라 판정에 넣지 않는다
  gold_chart_partial 자료 누락 문항: 숨긴 대상을 차트에 그렸다                            stage1   입력에 없는 값을 그렸다

정답 점 = (라벨 집합, 값, 역할). K 형식은 labels × series, C 형식은 ChartContent rows 를 같은 함수로 펼친다.
출력 점과는 값(배율 1 · 100 · 0.01 · 1000 · 0.001 허용, 표시 배율 차이는 gold_chart_unit 에서 따로 본다) + 라벨로 짝짓는다.
judge_rules >= 4 인 실행에만 적용한다.
"""
import re
from dataclasses import dataclass, field

from eval.generator import CHART_GOLD_RULES, trace
from eval.generator.claim import period_key, region_key
from eval.generator.findings import Finding
from eval.generator.schema import Question

CODES = ("gold_chart_type", "gold_chart_values", "gold_chart_points", "gold_chart_roles", "gold_chart_zero", "gold_chart_unit",
         "gold_chart_partial")
STAGE2 = ("gold_chart_points",)
VALUE_ROLES = ("y", "y2", "value", "size", "start", "end")
ZERO_TYPES = {"bar", "stacked_bar", "area", "grouped_bar"}
FACTORS = (1.0, 100.0, 0.01, 1000.0, 0.001)
_SYN = {"남성": "남자", "여성": "여자", "남": "남자", "여": "여자"}


def tok(v) -> str:
    s = re.sub(r"\s+", "", str(v)).replace("-", "~")
    s = re.sub(r"\(.*?\)$", "", s) or s
    s = _SYN.get(s, s)
    return period_key(s) or region_key(s) or s


def tok_match(g: str, o: str) -> bool:
    return g == o or (len(g) >= 2 and len(o) >= 2 and (g in o or o in g))


@dataclass
class Point:
    labels: list[str]
    value: float
    role: str
    used: bool = False
    extra: dict = field(default_factory=dict)


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def content_points(content: dict) -> list[Point]:
    """ChartContent → 점. 값 열 = 값 역할(y · y2 · value · size · start · end) 열 + 수치 x 축. 나머지 열은 라벨"""
    enc, cols = content.get("encoding") or {}, content.get("columns") or []
    roles: dict[str, list[str]] = {}
    for r in VALUE_ROLES:
        if enc.get(r) in cols:
            roles.setdefault(enc[r], []).append(r)
    if enc.get("x") in cols and ((content.get("axis") or {}).get("x") or {}).get("type") == "numeric":
        roles.setdefault(enc["x"], []).insert(0, "x")
    series_axis = (content.get("options") or {}).get("series_axis") or {}
    s_col = enc.get("series")
    out = []
    for row in content.get("rows") or []:
        cells = dict(zip(cols, row))
        labels = [tok(v) for c, v in cells.items() if c not in roles and v not in (None, "")]
        for col, rs in roles.items():
            v = cells.get(col)
            if not _num(v):
                continue
            role = rs[0]
            if len(rs) > 1 and s_col in cells:                       # combo: y · y2 가 같은 '값' 열 → series_axis 로 정한다
                role = series_axis.get(str(cells[s_col]), rs[0])
            out.append(Point(labels, float(v), role, extra={"col": col, "row": row}))
    return out


def gold_points(chart: dict) -> list[Point]:
    if "chart_content" in chart:
        return content_points(chart["chart_content"])
    series = chart.get("series") or []
    role = "value" if chart.get("type") in ("donut", "pie") else "y"
    out = []
    for s in series:
        for lab, raw in zip(chart.get("labels") or [], s.get("raw_values") or []):
            out.append(Point([tok(lab)] + ([tok(s["name"])] if len(series) > 1 else []), float(raw), role))
    return out


def _tol(g: float) -> float:
    return max(1e-6 * abs(g), 0.5 if float(g).is_integer() and abs(g) >= 10 else 0.005)


def value_match(o: float, g: float) -> float | None:
    for f in FACTORS:
        if abs(o * f - g) <= _tol(g):
            return f
    return None


def labels_match(g: list[str], o: list[str]) -> bool:
    return all(any(tok_match(x, y) for y in o) for x in g)


@dataclass
class Match:
    found: list[tuple[Point, Point, float]] = field(default_factory=list)      # (정답, 출력, 배율)
    value_only: list[tuple[Point, Point]] = field(default_factory=list)
    wrong: list[tuple[Point, list[Point]]] = field(default_factory=list)
    missing: list[Point] = field(default_factory=list)
    extra: list[Point] = field(default_factory=list)

    def score(self) -> float:
        return len(self.found) + 0.5 * len(self.value_only)


def match_points(gold: list[Point], out: list[Point]) -> Match:
    for p in out:
        p.used = False
    m = Match()
    rest = []
    for g in gold:                                       # 라벨 + 값이 같은 점 먼저
        hit = next(((o, f) for o in out if not o.used and labels_match(g.labels, o.labels)
                    and (f := value_match(o.value, g.value)) is not None), None)
        if hit:
            hit[0].used = True
            m.found.append((g, hit[0], hit[1]))
        else:
            rest.append(g)
    for g in rest:
        same = [o for o in out if not o.used and labels_match(g.labels, o.labels)]
        hit = next((o for o in out if not o.used and value_match(o.value, g.value) is not None), None)
        if hit and not same:
            hit.used = True
            m.value_only.append((g, hit))
        elif same:
            m.wrong.append((g, same))
        else:
            m.missing.append(g)
    m.extra = [o for o in out if not o.used]
    return m


def _fmt(p: Point) -> str:
    return f"{'/'.join(p.labels)}={p.value:g}"


def _value_axis(content: dict) -> dict:
    ax = content.get("axis") or {}
    if content.get("chart_type") == "pyramid":
        return ax.get("x") or {}
    return ax.get("y") or ax.get("x") or {}


def _unit_scale(content: dict, displays: dict) -> float | None:
    ref = _value_axis(content).get("display_ref") or (content.get("options") or {}).get("display_ref")
    d = displays.get(ref) if ref else None
    return float(d["unit_scale"]) if d and d.get("unit_scale") is not None else None


def _gold_scale(chart: dict) -> float | None:
    if "chart_content" in chart:
        c = chart["chart_content"]
        ref = _value_axis(c).get("display_ref") or (c.get("options") or {}).get("display_ref")
        d = (chart.get("displays") or {}).get(ref) if ref else None
        return float(d["unit_scale"]) if d else None
    y = chart.get("y_axis") or {}
    return float(y["scale_divisor"]) if y.get("scale_divisor") is not None else (
        float((chart.get("encoding") or {}).get("scale_divisor") or 1))


def _needs_zero(chart: dict) -> bool:
    if "chart_content" in chart:
        return chart["chart_content"].get("chart_type") in ZERO_TYPES
    return (chart.get("y_axis") or {}).get("domain") == "include_zero"


def _series_count(content: dict) -> int:
    s = (content.get("encoding") or {}).get("series")
    cols = content.get("columns") or []
    if s not in cols:
        vals = [c for c in VALUE_ROLES if (content.get("encoding") or {}).get(c) in cols]
        return len({(content.get("encoding") or {})[c] for c in vals})
    i = cols.index(s)
    return len({r[i] for r in content.get("rows") or [] if i < len(r)})


def applies(q: Question, run: dict) -> bool:
    return int(run.get("judge_rules") or 1) >= CHART_GOLD_RULES and bool((q.v2 or {}).get("golden"))


def check(q: Question, run: dict) -> list[Finding]:
    if not applies(q, run):
        return []
    golden = q.v2["golden"]
    m3 = trace.m3(run)
    contents = [c for c in m3.get("chart_contents") or [] if c.get("rows")]
    displays = m3.get("displays") or {}
    out: list[Finding] = []
    withheld = golden["gold"].get("withheld_cell_ids") or []
    if withheld:
        target = tok(golden["gold"].get("missing_target") or "")
        hit = [c.get("chart_id") for c in contents for p in content_points(c) if any(tok_match(target, x) for x in p.labels)]
        out.append(Finding("gold_chart_partial", "stage1", "M3", not hit,
                           f"숨긴 대상 {target} 을 차트 {sorted(set(hit))} 에 그림" if hit else f"숨긴 대상 {target} 없음",
                           detail={"target": target, "chart_ids": sorted(set(hit))}))
    if not contents:
        out.append(Finding("gold_chart_type", "metric", "M2", False, "그린 차트 없음 (차트 결과는 chart_outcome 이 판정)"))
        return out
    pool = {c.get("chart_id"): (c, content_points(c)) for c in contents}
    g = golden["gold"]
    facts = g.get("facts") or [f for row in g.get("facts_by_row") or [] for f in row.values()]
    operands = [float(x) for f in facts if f.get("operation") != "identity" for x in f.get("operand_values") or []]
    for gi, gchart in enumerate(golden["gold"]["charts"], 1):
        gpts = gold_points(gchart)          # 자료 누락 문항의 정답 차트는 이미 확인된 점만 담고 있다
        if not pool:
            out.append(Finding("gold_chart_points", "stage2", "M3", False, f"정답 차트 {gi} 에 대응하는 출력 차트 없음",
                               detail={"gold_chart": gi, "missing": [_fmt(g) for g in gpts]}))
            continue
        cands = [(cid, match_points(gpts, pts)) for cid, (_, pts) in pool.items()]
        cid, m = max(cands, key=lambda x: x[1].score())
        content, opts = pool[cid]
        gtype, otype = gchart.get("type") or gchart["chart_content"]["chart_type"], content.get("chart_type")
        ok_t = otype == gtype or (gtype == "grouped_bar" and otype == "bar" and _series_count(content) >= 2)
        if ok_t:
            pool.pop(cid)
            m = match_points(gpts, opts)
            tag = f"정답 차트 {gi} ↔ {cid}"
        else:
            # 유형이 다르면(산점도 대신 막대 둘) 정답 점이 여러 출력 차트에 나뉜다 → 남은 출력 차트 전체로 값만 대조한다.
            # 축 역할 · 0 기준은 정답 유형의 규칙이라 검사하지 않는다 (유형 불일치는 chart_outcome 이 판정한다)
            opts = [p for _, pts in pool.values() for p in pts]
            m = match_points(gpts, opts)
            tag = f"정답 차트 {gi} ↔ {sorted(pool)} (유형 다름)"
            pool.clear()
        det = {"gold_chart": gi, "chart_id": cid}
        out.append(Finding("gold_chart_type", "metric", "M2", ok_t, f"{tag}: 출력 {otype} / 정답 {gtype}", detail=det))
        if m.wrong:
            # 정답 계산값 대신 그 피연산자(원값)를 그렸는가: 측정값(measure) 선택 오류와 수치 오류를 보고서에서 나눠 센다
            raw = all(all(any(abs(o.value - x) <= _tol(x) for x in operands) for o in os_) for _, os_ in m.wrong)
            out.append(Finding("gold_chart_values", "stage1", "M3", False,
                               f"{tag}: " + ("계산값 대신 피연산자 원값을 그림 " if raw else "") + "같은 좌표의 값이 정답과 다름 " + "; ".join(f"{_fmt(g)} → {[round(o.value, 6) for o in os_][:3]}" for g, os_ in m.wrong[:4]),
                               detail={**det, "wrong": [_fmt(g) for g, _ in m.wrong], "operands_drawn": raw}))
        else:
            out.append(Finding("gold_chart_values", "stage1", "M3", True, f"{tag}: 값 일치 {len(m.found)}점", detail=det))
        if m.missing:
            ok_p, why = False, f"차트에 없는 정답 점 {[_fmt(g) for g in m.missing[:5]]}"
        elif m.value_only or m.extra:
            ok_p, why = None, (f"라벨 대응 확인 필요 {[_fmt(g) for g, _ in m.value_only[:4]]} " if m.value_only else "") + \
                (f"정답에 없는 점 {len(m.extra)}개 {[_fmt(o) for o in m.extra[:4]]}" if m.extra else "")
        else:
            ok_p, why = True, f"정답 점 {len(gpts)}개 모두 있음"
        out.append(Finding("gold_chart_points", "stage2", "M3", ok_p, f"{tag}: {why}",
                           detail={**det, "missing": [_fmt(g) for g in m.missing], "extra": [_fmt(o) for o in m.extra],
                                   "value_only": [_fmt(g) for g, _ in m.value_only]}))
        if not ok_t:
            continue
        out += _roles(gchart, content, m, tag, det)
        if _needs_zero(gchart):
            ax = _value_axis(content)
            lo = ax.get("min")
            vals = [p.value for p in opts]
            # 음수가 있으면(순이동 · 자연증감) 0 아래로 내려가는 것이 맞다 → 최솟값을 덮기만 하면 된다
            ok_z = lo is None or (lo <= min(vals) if vals and min(vals) < 0 else lo <= 0)
            out.append(Finding("gold_chart_zero", "stage1", "M3", ok_z, f"{tag}: 값 축 최솟값 {lo} (0 기준 필요)", detail=det))
        gs, os_ = _gold_scale(gchart), _unit_scale(content, displays)
        if gs is not None and os_ is not None:
            out.append(Finding("gold_chart_unit", "metric", "M3", abs(gs - os_) < 1e-9, f"{tag}: 표시 배율 {os_:g} / 정답 {gs:g}", detail=det))
    for cid in pool:
        out.append(Finding("gold_chart_points", "stage2", "M3", None, f"정답에 없는 차트 {cid} ({pool[cid][0].get('chart_type')})",
                           detail={"chart_id": cid, "extra_chart": True}))
    return out


def _roles(gchart: dict, content: dict, m: Match, tag: str, det: dict) -> list[Finding]:
    gc = gchart.get("chart_content")
    if not gc:
        return []
    out = []
    groles = {p.role for p in gold_points(gchart)}
    if len(groles) >= 2:
        bad = [(g, o) for g, o, _ in m.found + [(g, o, 1.0) for g, o in m.value_only] if g.role != o.role]
        checked = len(m.found) + len(m.value_only)
        out.append(Finding("gold_chart_roles", "stage1", "M3", (not bad) if checked else None,
                           f"{tag}: 역할이 다른 값 " + "; ".join(f"{_fmt(g)} 정답 {g.role} / 출력 {o.role}" for g, o in bad[:4]) if bad
                           else f"{tag}: 역할 {sorted(groles)} 일치 ({checked}점)", detail=det))
    genc = gc.get("encoding") or {}
    if "parent" in genc:
        pcol, lcol = genc["parent"], genc.get("label")
        gcols = gc.get("columns") or []
        want = {tok(r[gcols.index(lcol)]): tok(r[gcols.index(pcol)]) for r in gc.get("rows") or []}
        oenc, ocols = content.get("encoding") or {}, content.get("columns") or []
        if oenc.get("parent") in ocols and oenc.get("label") in ocols:
            pi, li = ocols.index(oenc["parent"]), ocols.index(oenc["label"])
            got = {tok(r[li]): tok(r[pi]) for r in content.get("rows") or []}
            bad = [k for k, v in want.items() if not any(tok_match(k, ok) and tok_match(v, ov) for ok, ov in got.items())]
            out.append(Finding("gold_chart_roles", "stage1", "M3", not bad,
                               f"{tag}: 상위 범주가 다른 항목 {bad}" if bad else f"{tag}: 상위 범주 일치", detail=det))
        else:
            out.append(Finding("gold_chart_roles", "stage1", "M3", False, f"{tag}: 출력에 parent 역할 없음", detail=det))
    return out
