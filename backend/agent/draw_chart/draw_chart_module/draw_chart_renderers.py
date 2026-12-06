"""
모듈 5 렌더러 15종 — (df, content, displays) → (traces, layout, warnings)

  입력은 모든 유형이 같은 ChartContent 하나. 유형별 약속(역할 · 행 모양 · 숫자 · 음수 · y 기준선)은
  draw_chart_tool.precheck가 먼저 확인하므로, 렌더러는 약속이 지켜진 입력만 받는다.
  새 유형을 추가할 때는 렌더러 함수를 만들어 아래 RENDERERS에 등록한다.
"""
import functools
import json
import math
from collections import Counter
from pathlib import Path

import plotly.graph_objects as go

from . import draw_chart_geo as geo
from .draw_chart_format import (COLOR_SCALE, LABEL_MAX_POINTS, MAP_COLOR_SCALE, MAP_MISSING_COLOR, SERIES_COLORS, aligned,
                                aligned_ticks, axis_title, categories,
                                digits_of, display_for, fallback_digits, few_bars, fmt, is_missing, missing_warning, nice_step,
                                scaled, series_groups, tick_format, tick_format_for, unit_text, value_range, x_ticks, y_floor)
from .draw_chart_highlight import HIGHLIGHT_COLOR
from .draw_chart_schema import CHART_TYPES

REMAINDER_COLOR = "#7D8694"        # [NEW 11-27] 원 · 도넛의 '그 외' 조각 (하얀 글자가 읽히는 진한 회색. 대비 3.7:1)
# [NEW 11-27] 원 · 도넛 조각 안의 글자: 하얀색 + 옅은 그림자 (밝은 조각색 위에서도 읽히게). 조각 밖 글자는 기본(어두운 색) 그대로
PIE_INSIDE_TEXT = {"color": "white", "shadow": "0px 0px 3px rgba(0,0,0,0.45)"}
SIGNED_BAR_MEASURES = ("change", "growth_rate", "diff", "combine")     # [NEW 11-27] 증감 · 증감률 · 차이 · 합산 막대는 부호별 색
UP_COLOR, DOWN_COLOR = SERIES_COLORS[0], SERIES_COLORS[1]   # 늘어남 파랑 · 줄어듦 빨강

# =============================================
# 렌더러: (df, content, displays) → (traces, layout, warnings)
#   trace와 그 차트에만 필요한 레이아웃만 만든다. 제목·폰트·범례·출처는 decorate가 공통으로 한다
#   입력은 모든 유형이 같은 ChartContent 하나. 유형마다 다른 '약속'(역할·행 모양·숫자·음수·y 기준선)은
#   precheck가 먼저 확인하므로, 렌더러는 약속이 지켜졌다고 보고 그린다. 각 렌더러 docstring의 '약속' 줄 참고
# =============================================
HOVER = "%{customdata}<extra>%{fullData.name}</extra>"


# ── line · area: x(time), y, series ──────────────
def _time_series(df, content, displays, area=False):
    enc, warns = content.encoding, []
    x_col, y_col, s_col = enc["x"], enc["y"], enc.get("series")
    y_spec = content.axis.get("y")
    d = display_for(content, displays, "y")
    xs = categories(df, x_col)          # 연도를 숫자로 두면 2021.5 같은 눈금이 생긴다 → 문자열 + category 축
    show = len(xs) <= LABEL_MAX_POINTS
    traces = []
    for name, g in series_groups(df, s_col):
        raw = aligned(g, x_col, xs, y_col)                    # 빠진 시점 → None (끊긴 선)
        warns += missing_warning(raw, name)
        traces.append(go.Scatter(
            x=xs, y=[scaled(v, d) for v in raw], name=name or (y_spec.label if y_spec else y_col),
            mode="lines+markers+text" if show else "lines+markers",
            text=[fmt(v, d, with_unit=False) for v in raw] if show else None,
            textposition="top center", cliponaxis=False,
            customdata=[fmt(v, d) for v in raw], hovertemplate="%{x}<br>" + HOVER,
            connectgaps=False, fill="tozeroy" if area else None,
        ))
    layout = {
        "xaxis": {"title": axis_title(content.axis.get("x"), None), "type": "category",
                  "categoryorder": "array", "categoryarray": xs, **x_ticks(len(xs))},      # 시점이 많으면 건너뛴 눈금
        "yaxis": {"title": axis_title(y_spec, d), "tickformat": tick_format(d),
                  **value_range(y_spec, d, y_floor(content))},
    }
    return traces, layout, warns


def draw_line(df, content, displays):
    """꺾은선
    약속: 필수 x(시점)·y / 선택 series / long 행 / 숫자 y / y 기준선 없음 (0부터 시작하지 않아도 됨)"""
    return _time_series(df, content, displays)


def draw_area(df, content, displays):
    """면적: 선 아래를 0까지 채운다. 계열이 여럿이면 겹쳐 그린다 (쌓지 않음)
    약속: 필수 x(시점)·y / 선택 series / long 행 / 숫자 y / y 음수 불가 / y 기준선 zero (0부터)"""
    return _time_series(df, content, displays, area=True)


# ── bar · stacked_bar: x(category), y, series ────
def _bars(df, content, displays, stacked=False):
    enc, warns = content.encoding, []
    x_col, y_col, s_col = enc["x"], enc["y"], enc.get("series")
    y_spec = content.axis.get("y")
    d = display_for(content, displays, "y")
    horizontal = content.options.get("orientation") == "horizontal"     # 순위(rank)면 가로 막대
    cats = categories(df, x_col)
    show = len(cats) <= LABEL_MAX_POINTS
    # [NEW 11-27] 증감 · 증감률 막대(계열 하나): 늘어난 막대는 파란색, 줄어든 막대는 빨간색, 라벨에 '+' ('+14.8' · '-0.4')
    signed = content.measure in SIGNED_BAR_MEASURES and not s_col and not stacked
    traces = []
    for name, g in series_groups(df, s_col):
        raw = aligned(g, x_col, cats, y_col)
        warns += missing_warning(raw, name)
        vals = [scaled(v, d) for v in raw]
        xy = {"x": vals, "y": cats, "orientation": "h"} if horizontal else {"x": cats, "y": vals}
        text = [fmt(v, d, with_unit=False) for v in raw]
        if signed:
            text = [f"+{s}" if not is_missing(v) and v > 0 else s for v, s in zip(raw, text)]
        bar = go.Bar(
            **xy, name=name or (y_spec.label if y_spec else y_col),
            text=text if show else None,
            textposition="inside" if stacked else "outside", cliponaxis=False,
            customdata=[fmt(v, d) for v in raw],
            hovertemplate=("%{y}" if horizontal else "%{x}") + "<br>" + HOVER,
        )
        if signed:          # 막대마다 색 (목록) — apply_colors 는 목록 색을 덮어쓰지 않는다
            bar.marker.color = [DOWN_COLOR if not is_missing(v) and v < 0 else UP_COLOR for v in raw]
            bar.meta = {"signed": True}     # 화면(frontend)이 부호 색 막대임을 알아본다 (강조 색 목록과 구분)
        elif (emph := content.options.get("emphasis")) and not s_col:
            # [NEW 11-27] options.emphasis 의 범주만 강조 색 (2차 결과 막대 '출생아수 − 사망자수'). 화면은 meta.highlight 로 칠한다
            hot = [i for i, c in enumerate(cats) if c in emph]
            bar.marker.color = [HIGHLIGHT_COLOR if i in hot else UP_COLOR for i in range(len(cats))]
            bar.meta = {"highlight": hot, "base_color": UP_COLOR}
        traces.append(bar)
    cat_axis = {"title": axis_title(content.axis.get("x"), None), "type": "category",
                "categoryorder": "array", "categoryarray": cats}
    val_axis = {"title": axis_title(y_spec, d), "tickformat": tick_format(d), **value_range(y_spec, d, y_floor(content))}
    if not horizontal and not stacked:       # 음수 막대가 있으면 아래 라벨 자리 (없으면 그대로)
        val_axis = _room_below([v for t in traces for v in (t.y or ()) if v is not None], val_axis)
    few, gap = few_bars(len(cats), reverse=horizontal)        # 막대가 2개 이하면 범주 축을 넓혀 막대 폭을 줄인다
    if horizontal:
        cat_axis.update(few or {"autorange": "reversed"})      # 1위가 위에 오도록 (few 는 이미 뒤집힌 범위)
        layout = {"xaxis": val_axis, "yaxis": cat_axis}
    else:
        cat_axis.update({**few, **x_ticks(len(cats), kind="name")})   # 이름이 많으면 기울인다
        layout = {"xaxis": cat_axis, "yaxis": val_axis}
    layout["barmode"] = "stack" if stacked else "group"
    if gap is not None:
        layout["bargap"] = gap
    return traces, layout, warns


def _room_below(vals, axis, share=0.12):
    """[NEW 11-27] 음수 막대가 있으면 값 축 아래쪽에 여유(범위의 12%)를 둔다. 막대 아래의 라벨('-0.4')이
    범주 이름('2022')과 겹쳤다 (모듈 3 이 축 범위를 최솟값 -0.4 에 딱 맞춰 준다). 음수가 없으면 그대로"""
    if not vals or min(vals) >= 0:
        return axis
    lo = min(vals)
    hi = max(max(vals), 0)
    if rng := axis.get("range"):
        lo, hi = min(rng[0], lo), max(rng[1], hi)
    bottom = lo - share * ((hi - lo) or 1)
    out = {k: v for k, v in axis.items() if k != "autorangeoptions"}
    if rng:
        out["range"] = [bottom, hi]
    else:
        out["autorangeoptions"] = {"include": [*(axis.get("autorangeoptions") or {}).get("include", []), bottom]}
    return out


def draw_bar(df, content, displays):
    """막대: options.orientation = horizontal이면 가로 막대 (순위)
    약속: 필수 x(범주)·y / 선택 series / long 행 / 숫자 y / y 기준선 include_zero (범위에 0 포함)"""
    return _bars(df, content, displays)


def draw_stacked_bar(df, content, displays):
    """누적 막대: 같은 x에서 series를 쌓는다
    약속: 필수 x·y·series / long 행 / 숫자 y / y 음수 불가 / y 기준선 zero"""
    return _bars(df, content, displays, stacked=True)


# ── pyramid: y(category), group(2개), value ──────
def draw_pyramid(df, content, displays):
    """피라미드: 첫 번째 group을 왼쪽(음수로 그림), 두 번째를 오른쪽. 눈금은 절댓값으로 표시
    약속: 필수 y(범주, 예: 연령)·group(값 2개)·value / long 행 / 숫자 value / value 음수 불가"""
    enc, warns = content.encoding, []
    y_col, g_col, v_col = enc["y"], enc["group"], enc["value"]
    d = display_for(content, displays, "x")
    cats = categories(df, y_col)
    groups = categories(df, g_col)
    if len(groups) != 2:
        raise ValueError(f"group 값이 2개가 아님: {groups}")
    traces, vmax = [], 0
    for i, gname in enumerate(groups):
        raw = aligned(df[df[g_col].astype(str) == gname], y_col, cats, v_col)
        warns += missing_warning(raw, gname)
        vals = [scaled(v, d) for v in raw]
        vmax = max(vmax, *(abs(v) for v in vals if v is not None))
        sign = -1 if i == 0 else 1
        traces.append(go.Bar(y=cats, x=[None if v is None else sign * v for v in vals], orientation="h", name=gname,
                             customdata=[fmt(v, d) for v in raw], hovertemplate="%{y}<br>" + HOVER))
    step = nice_step(vmax)
    n = math.ceil(vmax / step)
    ticks = [k * step for k in range(-n, n + 1)]
    dg = digits_of(d) if float(step).is_integer() else max(1, digits_of(d))
    layout = {
        "barmode": "relative", "bargap": 0.1,
        "xaxis": {"title": unit_text(d), "tickvals": ticks, "ticktext": [f"{abs(t):,.{dg}f}" for t in ticks],
                  "range": [-n * step, n * step]},
        "yaxis": {"title": axis_title(content.axis.get("y"), None), "type": "category",
                  "categoryorder": "array", "categoryarray": cats},
        "legend": {"orientation": "h", "x": 0.5, "xanchor": "center", "y": 1.08},
    }
    return traces, layout, warns


# ── pie · donut: label, value ────────────────────
def _pie(df, content, displays, hole=0.0):
    enc = content.encoding
    l_col, v_col = enc["label"], enc["value"]
    d = display_for(content, displays)
    labels = df[l_col].astype(str).tolist()
    raw = [None if is_missing(v) else v for v in df[v_col]]
    trace = go.Pie(labels=labels, values=[scaled(v, d) for v in raw], hole=hole, sort=False, direction="clockwise",
                   textinfo="label+percent", insidetextfont=PIE_INSIDE_TEXT, customdata=[fmt(v, d) for v in raw],
                   hovertemplate="%{label}<br>%{customdata} (%{percent})<extra></extra>")
    if rest := content.options.get("remainder_label"):
        # [NEW 11-27] 전체 대비 부분 비중의 '그 외' 조각(모듈 3 이 100% − 부분 합으로 만든 것)은 회색. 부분은 계열 색 순서대로
        parts = iter(SERIES_COLORS)
        trace.marker.colors = [REMAINDER_COLOR if name == rest else next(parts, SERIES_COLORS[0]) for name in labels]
    layout = {}
    if hole and (center := content.options.get("center_text")):
        layout["annotations"] = [{"text": center, "x": 0.5, "y": 0.5, "xref": "paper", "yref": "paper",
                                  "showarrow": False, "font": {"size": 14}}]
    return [trace], layout, missing_warning(raw, None)


def draw_pie(df, content, displays):
    """원형: 축 없음. 표시 설정은 options.display_ref
    약속: 필수 label·value / long 행 / 숫자 value / value 음수 불가"""
    return _pie(df, content, displays)


def draw_donut(df, content, displays):
    """도넛: 가운데에 options.center_text
    약속: pie와 같음 (필수 label·value / long 행 / 숫자 value / value 음수 불가)"""
    return _pie(df, content, displays, hole=0.5)


# ── treemap: parent, label, value ────────────────
def draw_treemap(df, content, displays):
    """트리맵: 면적이 값. parent 노드는 자식 합계로 크기가 정해진다 (branchvalues=remainder, 부모 값 0)
    약속: 필수 parent·label·value / long 행 / 숫자 value / value 음수 불가"""
    enc = content.encoding
    p_col, l_col, v_col = enc.get("parent"), enc["label"], enc["value"]
    d = display_for(content, displays)
    ids, labels, parents, values, custom = [], [], [], [], []
    if p_col:
        for p in categories(df, p_col):
            total = sum(v for v in df[df[p_col].astype(str) == p][v_col] if not is_missing(v))
            ids.append(f"p::{p}"); labels.append(p); parents.append(""); values.append(0); custom.append(fmt(total, d))
    for _, r in df.iterrows():
        pid = f"p::{r[p_col]}" if p_col else ""
        ids.append(f"{pid}/{r[l_col]}"); labels.append(str(r[l_col])); parents.append(pid)
        values.append(scaled(r[v_col], d) or 0); custom.append(fmt(r[v_col], d))
    trace = go.Treemap(ids=ids, labels=labels, parents=parents, values=values, branchvalues="remainder",
                       customdata=custom, texttemplate="%{label}<br>%{customdata}",
                       hovertemplate="%{label}<br>%{customdata}<extra></extra>")
    return [trace], {"margin": {"t": 70, "b": 60, "l": 10, "r": 10}}, []


# ── radar: label(지표 축), series, value ─────────
RADAR_REFERENCE = {"전국", "계", "합계", "총계", "전체"}      # [NEW 11-27] 기준선으로 그리는 총계 계열 (점선 · 채우지 않음)


# [NEW 11-28] (최댓값 − 최솟값) / 최댓값 이 이보다 작으면 반지름을 0 에서 시작하지 않는다 (+ 안내).
#   0.2 → 0.3: 서울 · 부산 · 대구 조출생률 3.9~5.0(차이 22%)이 0 부터 그려 세 다각형이 거의 겹쳤다
RADAR_ZOOM_SPREAD = 0.3


def _radar_zoom(vals) -> tuple[float, float] | None:
    """반지름 범위 (아래, 위) | None(0 부터 그대로). 보기 좋은 눈금 간격으로 반올림 (17.1~17.9 → 16~18.5)"""
    if len(vals) < 3 or min(vals) <= 0 or (max(vals) - min(vals)) / max(vals) >= RADAR_ZOOM_SPREAD:
        return None
    lo, hi = min(vals), max(vals)
    span = (hi - lo) or hi * 0.05
    step = nice_step(span * 2.5)
    return math.floor((lo - span * 0.5) / step) * step, math.ceil((hi + span * 0.3) / step) * step


def draw_radar(df, content, displays):
    """레이더: 계열별로 닫힌 다각형. 단위가 다른 지표의 정규화는 모듈 3 몫 (아직 없음)
    약속: 필수 label(지표 축)·series·value / long 행 / 숫자 value"""
    enc, warns = content.encoding, []
    l_col, s_col, v_col = enc["label"], enc.get("series"), enc["value"]
    d = display_for(content, displays)
    axes = categories(df, l_col)
    groups = list(series_groups(df, s_col))
    scale = content.options.get("index_scale")
    traces, outside = [], []
    for name, g in groups:
        raw = aligned(g, l_col, axes, v_col)
        warns += missing_warning(raw, name)
        vals = [scaled(v, d) for v in raw]
        if scale == "minmax":      # [NEW 11-27] 0~100 지수: 기준선(전국)이 비교 대상 범위 밖이면 가장자리에 (마우스를 올리면 실제 값)
            outside += [f"{name} · {a} {fmt(v, d)}" for a, v in zip(axes, raw) if not is_missing(v) and not 0 <= v <= 100]
            vals = [v if is_missing(v) else min(max(v, 0), 100) for v in vals]
        # [NEW 11-27] 전국 · 계 같은 총계 계열은 기준선: 채우지 않은 점선 (다른 계열이 있을 때만. 레이더 20선 '전국과 함께')
        ref = len(groups) > 1 and str(name).strip() in RADAR_REFERENCE
        # [NEW 11-28] 다각형이 하나면 꼭짓점에 값 ('2021 17.5%'). 여럿이면 글씨가 겹쳐 마우스를 올렸을 때만
        labels = len(groups) == 1 and len(axes) <= LABEL_MAX_POINTS
        # [CHANGED 11-28] 다각형이 하나면 불투명 (선 · 점 · 값 글씨가 옅어 보였다). 채우기는 Plotly 기본 반투명 그대로. 여럿이면 겹쳐 보이게 0.6
        traces.append(go.Scatterpolar(r=vals + vals[:1], theta=axes + axes[:1], name=name or v_col,
                                      fill="none" if ref else "toself", opacity=1.0 if ref or len(groups) == 1 else 0.6,
                                      line={"dash": "dash", "width": 2} if ref else None,
                                      mode="lines+markers+text" if labels else None,
                                      text=[fmt(v, d) for v in raw] + [""] if labels else None,
                                      textposition="top center" if labels else None,
                                      customdata=[fmt(v, d) for v in raw + raw[:1]],
                                      hovertemplate="%{theta}<br>" + HOVER))
    # 반지름 눈금은 위쪽 세로축에 가로 글씨로 (기본 위치는 지표 이름·축 제목과 겹친다), 단위는 눈금 뒤에 붙인다
    radial = {"angle": 90, "tickangle": 90, "nticks": 5, "tickformat": tick_format(d),
              "ticksuffix": unit_text(d), "tickfont": {"size": 10}}
    if scale == "minmax":                  # [NEW 11-27] 0~100 지수: 반지름 0~100 고정
        radial["range"] = [0, 100]
        if outside:
            warns.append(f"0~100 밖의 값은 가장자리에 그림 (비교 대상 범위 밖): {', '.join(outside[:6])}"
                         + (f" 외 {len(outside) - 6}개" if len(outside) > 6 else ""))
    elif scale == "mean" and axes:         # [NEW 11-27] 평균=100 지수: 100 기준선 (점선 원)
        traces.append(go.Scatterpolar(r=[100] * (len(axes) + 1), theta=axes + axes[:1], name="평균=100", mode="lines",
                                      line={"dash": "dot", "width": 1, "color": "#888"}, hoverinfo="skip"))
    elif zoom := _radar_zoom([v for t in traces for v in t.r if not is_missing(v)]):
        # [NEW 11-28] 값이 모두 양수이고 서로 가까우면(차이가 큰 값의 20% 미만) 반지름을 0 에서 시작하지 않는다.
        #   서울 출생아 비중 17.1~17.9% 가 0~18% 반지름에서는 정오각형처럼 보여 해마다의 차이가 보이지 않았다
        radial["range"] = list(zoom)
        warns.append(f"차이가 보이도록 반지름을 {zoom[0]:g}~{zoom[1]:g}{unit_text(d)} 로 그림 (0에서 시작하지 않음)")
    # [CHANGED 11-28] 축은 범주(지역 · 지표) · 시점(연도) 이름이다 → type category. 이전: 지정하지 않아 '2021' 같은 숫자 모양 시점을
    #   화면(Plotly)이 각도(2021°)로 읽어 축이 각도로 나왔다 ('최근 5년 … 비중 추이를 레이더차트로', one_20261128_191329)
    layout = {"polar": {"radialaxis": radial, "angularaxis": {"type": "category", "direction": "clockwise", "rotation": 90}}}
    return traces, layout, warns


# ── map: region, value (시도 지도 · 시군구 지도) ───────────────
# [CHANGED 12-02] 시도 17곳 경계(geo/sido.geojson) 위에 값만큼 색칠한다. 경계는 국토교통부 센서스 시군구경계(2025-06-30 기준)를
#   시도로 합치고 줄인 것 (만드는 법 · 출처 · 점검 결과는 geo/README.md). 이전: 시도 17곳을 격자 칸에 놓은 칸 지도 (아래 SIDO_TILES).
#   칸 지도는 이제 경계 파일을 읽지 못할 때만 쓴다.
# [NEW 12-04] 시군구 지도: 표의 지역이 시군구(서울의 구, 경기의 시군, 수원시의 구 …)면 그 시도(또는 시)만 확대해 시군구 경계에
#   색칠한다 (geo/sigungu.geojson, 이름 맞추기는 draw_chart_geo). 경계를 읽지 못하면 대략 위치의 칸 지도, 위치도 모르면 값 순서 칸.
#   읍면동 경계는 아직 없다 → 읍면동 표는 값 순서 칸으로 그린다
SIDO_GEOJSON = Path(__file__).resolve().parent / "geo" / "sido.geojson"
MAP_LINE = "#ffffff"                # 시도 경계선
MAP_TEXT = "#1e2928"                # 이름 · 값 글씨 (사용자 화면의 글씨 색과 같다)
MAP_GUIDE = "#7f8c8a"               # 지시선 · 독도 점 테두리
MAP_VIEW = {"lon": [124.45, 130.0], "lat": [33.05, 38.7]}        # 본 지도: 백령도 ~ 동해안, 제주
INSET_VIEW = {"lon": [130.62, 132.08], "lat": [37.10, 37.70]}    # 작은 지도: 울릉도 · 독도 (가장자리에 걸리지 않게 여유)
INSET_EAST_LON = 130.5              # 경북 조각 중 이보다 동쪽(울릉도 · 독도)만 작은 지도에 넣는다 (경계 전체를 두 번 싣지 않게)
# 이름 · 값 글씨 자리 (경도, 위도): 시도 가운데쯤이되 이웃 글씨와 겹치지 않게 옮긴 곳
SIDO_LABEL_AT = {
    "서울": (126.99, 37.555), "인천": (126.22, 37.36), "경기": (127.30, 37.08), "강원": (128.35, 37.68),
    "충북": (127.98, 36.90), "충남": (126.76, 36.43), "세종": (127.24, 36.70), "대전": (127.43, 36.30),
    "전북": (127.13, 35.72), "광주": (126.85, 35.16), "전남": (127.02, 34.76), "경북": (128.85, 36.42),
    "대구": (128.60, 35.93), "경남": (128.20, 35.28), "울산": (129.25, 35.56), "부산": (129.08, 35.19),
    "제주": (126.55, 33.37),
}
SIDO_LEADER = {"인천": ((126.39, 37.39), (126.66, 37.45))}       # 좁은 시도: 바다 쪽 글씨에서 시도 안까지 선 (시작, 끝)
ULLEUNG_LABEL = (130.93, 37.50)     # '울릉도' 글씨 자리 (섬 오른쪽)
DOKDO = (131.8695, 37.2420)         # 독도: 작은 지도에서도 1px 이 안 되어 점으로 표시
# 이름 · 값 글씨 색: 칸 색이 진하면 흰 글씨. 사용자 화면(frontend)은 모든 글씨 색을 진한 회색 하나로 덮어쓰므로
#   글씨 안에 색을 적는다 (Plotly 글씨의 <span style>). 글자 테두리(stroke, 글자 뒤에 그림)는 작은 시도(서울 등)의 글씨가
#   색이 다른 이웃 시도에 걸쳐도 읽히게 한다 (text-shadow 는 브라우저가 span 글씨에 그리지 않았다)
_HALO = "stroke-width:3px;stroke-linejoin:round;paint-order:stroke"
LABEL_ON_LIGHT = f"color:{MAP_TEXT};stroke:#ffffff;stroke-opacity:0.85;{_HALO}"
LABEL_ON_DARK = f"color:#ffffff;stroke:{MAP_TEXT};stroke-opacity:0.6;{_HALO}"


def _rgb(hex_color):
    return tuple(int(hex_color[i:i + 2], 16) for i in (1, 3, 5))


def _luminance(rgb):
    """상대 밝기 (WCAG): 0 = 검정, 1 = 흰색"""
    lin = [c / 255 / 12.92 if c / 255 <= 0.04045 else ((c / 255 + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def scale_color(scale, t):
    """색 범위 scale 에서 t(0~1) 자리의 색 (r, g, b). Plotly 처럼 이웃한 두 색 사이를 RGB 로 곧게 섞는다"""
    t = min(max(t, 0.0), 1.0)
    for (a, ca), (b, cb) in zip(scale, scale[1:]):
        if t <= b:
            f = (t - a) / (b - a) if b > a else 0.0
            return tuple(x + (y - x) * f for x, y in zip(_rgb(ca), _rgb(cb)))
    return _rgb(scale[-1][1])


def map_label(lines, background=None):
    """지도 글씨 (줄 목록 → 한 글씨). 바탕(r, g, b)에서 흰 글씨의 대비가 더 크면 흰 글씨, 아니면 진한 글씨. 바탕이 없으면(바다) 진한 글씨"""
    white = False
    if background is not None:
        lb, lt = _luminance(background), _luminance(_rgb(MAP_TEXT))
        white = 1.05 / (lb + 0.05) > (lb + 0.05) / (lt + 0.05)          # 흰 글씨 대비 > 진한 글씨 대비 (WCAG 대비)
    css = LABEL_ON_DARK if white else LABEL_ON_LIGHT
    return "<br>".join(f"<span style='{css}'>{s}</span>" for s in lines)


# 칸 지도 (경계 파일을 읽지 못할 때): 시도 17곳을 격자 칸에 놓는다 (대략적인 위치)
SIDO_TILES = {  # 이름: (열, 행)
    "인천": (0, 0), "서울": (1, 0), "경기": (2, 0), "강원": (3, 0),
    "충남": (0, 1), "세종": (1, 1), "충북": (2, 1), "경북": (3, 1),
    "전북": (0, 2), "대전": (1, 2), "대구": (2, 2), "울산": (3, 2),
    "광주": (0, 3), "전남": (1, 3), "경남": (2, 3), "부산": (3, 3),
    "제주": (0, 4),
}


def sido_short(name):
    """'충청북도' → '충북', '서울특별시' → '서울', '전북특별자치도' → '전북'"""
    n = str(name).replace(" ", "")
    for full, short in (("충청북", "충북"), ("충청남", "충남"), ("전라북", "전북"), ("전라남", "전남"),
                        ("경상북", "경북"), ("경상남", "경남")):
        if n.startswith(full):
            return short
    return n[:2]


@functools.cache
def sido_geo():
    """(시도 경계, 울릉도 · 독도 조각만 남긴 경북 경계) — 둘 다 GeoJSON FeatureCollection. 처음 한 번만 읽는다"""
    feats = json.loads(SIDO_GEOJSON.read_text(encoding="utf-8"))["features"]
    if not feats:
        raise ValueError("시도 경계가 비어 있음")
    east = [{**f, "geometry": {"type": "MultiPolygon", "coordinates": [
                p for p in f["geometry"]["coordinates"] if min(x for x, _ in p[0]) > INSET_EAST_LON]}}
            for f in feats if f["id"] == "경북"]
    return {"type": "FeatureCollection", "features": feats}, {"type": "FeatureCollection", "features": east}


def draw_map(df, content, displays):
    """맵: 표의 지역 이름을 보고 지도를 고른다 [CHANGED 12-04]
      · 시군구가 가장 많으면 → 시군구 지도 (_area_map: 그 시도 · 시만 확대)
      · 시도가 가장 많으면   → 시도 지도 (_sido_map: 12-02 그대로)
      · 지도에서 찾은 지역이 적으면(읍면동 등) → 값 순서 칸 (_value_grid)
    options.geo_level 은 쓰지 않는다 (읍면동 행도 '시군구'로 오는 표가 있다)
    약속: 필수 region·value / long 행 / 숫자 value"""
    names = [str(x) for x in df[content.encoding["region"]]]
    index_error = None
    try:
        kinds = geo.classify(names)
    except (OSError, ValueError, KeyError, TypeError) as e:                 # 지역 목록을 못 읽음 → 시도 · 전국만 알아본다
        index_error = e
        kinds = [("national", None) if geo.squash(n) in geo.NATIONAL else ("sido", s) if (s := geo.sido_of_name(n))
                 else ("unknown", None) for n in names]
    n = Counter(k for k, _ in kinds)
    if n["sub"] and n["sub"] >= n["unknown"] and n["sub"] >= n["sido"]:
        return _area_map(df, content, displays, names, kinds)
    if n["sido"] and n["sido"] >= n["unknown"] + n["sub"]:
        return _sido_map(df, content, displays)
    why = (f"지역 목록 파일을 읽지 못해 ({geo.REGIONS_JSON.name}: {type(index_error).__name__}) 값 순서 칸으로 그림"
           if index_error else f"지도에서 찾은 지역이 적어 (시도 {n['sido']} · 시군구 {n['sub']} / {len(names)}행) 값 순서 칸으로 그림 "
                               f"(읍면동 지도는 아직 없음)")
    return _value_grid(df, content, displays, names, kinds, why)


def _sido_map(df, content, displays):
    """시도 지도: 시도 경계 위에 값만큼 색칠 + 시도마다 이름 · 값. 울릉도 · 독도는 오른쪽 위 작은 지도 (독도는 점)
    지도에 없는 지역(전국 · 시군구 등)은 빼고 경고. 값이 없는 시도 · 표에 없는 시도는 회색 (마우스를 올리면 '자료 없음')
    data[0] = 색칠한 시도 (locations = 시도 약칭, z = 값). 경계 파일을 읽지 못하면 칸 지도로 그린다 (+ 경고)"""
    try:
        geo, east = sido_geo()
    except (OSError, ValueError, KeyError, TypeError) as e:
        traces, layout, warns = _tile_map(df, content, displays)
        return traces, layout, [f"지도 경계 파일을 읽지 못해 칸 지도로 그림 ({SIDO_GEOJSON.name}: {type(e).__name__})", *warns]
    enc, warns = content.encoding, []
    r_col, v_col = enc["region"], enc["value"]
    d = display_for(content, displays)
    if (lvl := content.options.get("geo_level")) not in (None, "시도"):
        warns.append(f"geo_level={lvl}: 시도 지도로 그림")
    shapes = {f["id"]: f for f in geo["features"]}
    painted, missing, skipped, twice = {}, {}, [], []          # 약칭 → (표의 이름, 값) / 약칭 → 표의 이름
    for _, row in df.iterrows():
        key, name = sido_short(row[r_col]), str(row[r_col])
        if key not in shapes:
            skipped.append(name)
            continue
        if key in painted or key in missing:                    # 같은 시도가 두 번 (예: 시군구 행) → 마지막 행
            twice.append(name)
            painted.pop(key, None)
            missing.pop(key, None)
        if is_missing(row[v_col]):
            missing[key] = name
        else:
            painted[key] = (name, row[v_col])
    if not painted:
        raise ValueError("지도에 칠할 수 있는 시도가 없음")
    if skipped:
        warns.append(f"지도에 없는 지역 {len(skipped)}개 제외: {', '.join(skipped)}")
    if missing:
        warns.append(f"값이 없는 시도 {len(missing)}곳은 회색(자료 없음)으로 그림: {', '.join(missing.values())}")
    if twice:
        warns.append(f"같은 시도의 행이 여럿 → 마지막 행으로 그림: {', '.join(twice)}")

    loc = list(painted)
    z = [scaled(v, d) for _, v in painted.values()]
    hover = [f"{name}<br>{fmt(v, d)}" for name, v in painted.values()]
    lo, hi = min(z), max(z)
    one_value = lo == hi
    if one_value:                                               # 값이 하나뿐(또는 모두 같음)이면 가운데 색 + 색 막대 없음
        pad = abs(lo) * 0.1 or 1
        lo, hi = lo - pad, hi + pad
    paint = {"colorscale": MAP_COLOR_SCALE, "zmin": lo, "zmax": hi}
    grey = {"colorscale": [[0, MAP_MISSING_COLOR], [1, MAP_MISSING_COLOR]], "zmin": 0, "zmax": 1, "showscale": False}
    common = {"hovertemplate": "%{customdata}<extra></extra>", "marker": {"line": {"color": MAP_LINE, "width": 1}},
              "showlegend": False}

    def only(keys):                                             # 그 시도 경계만 (figure 에 경계를 두 번 싣지 않게)
        return {"type": "FeatureCollection", "features": [shapes[k] for k in keys]}

    traces = [go.Choropleth(geojson=only(loc), locations=loc, z=z, customdata=hover, **paint, **common, geo="geo",
                            showscale=not one_value, colorbar={"title": {"text": unit_text(d)}, "tickformat": tick_format(d),
                                      "len": 0.6, "thickness": 12, "x": 1.0, "y": 0.35})]
    if empty := [k for k in shapes if k not in painted]:
        traces.append(go.Choropleth(geojson=only(empty), locations=empty, z=[0] * len(empty), **grey, **common, geo="geo",
                                    customdata=[f"{missing.get(k) or shapes[k]['properties'].get('name', k)}<br>자료 없음"
                                                for k in empty]))
    lon, lat, text, guide_lon, guide_lat = [], [], [], [], []
    for key, (_, v), zv in zip(loc, painted.values(), z):
        if key not in SIDO_LABEL_AT:
            continue
        lon.append(SIDO_LABEL_AT[key][0])
        lat.append(SIDO_LABEL_AT[key][1])
        # 글씨가 시도 안에 있으면 그 칸 색을 바탕으로 글씨 색을 고른다. 바다 쪽 글씨(지시선 시도)는 진한 글씨
        back = None if key in SIDO_LEADER else scale_color(MAP_COLOR_SCALE, (zv - lo) / (hi - lo))
        text.append(map_label([key, fmt(v, d, with_unit=False)], back))
        if key in SIDO_LEADER:
            (x0, y0), (x1, y1) = SIDO_LEADER[key]
            guide_lon += [x0, x1, None]
            guide_lat += [y0, y1, None]
    if guide_lon:
        traces.append(go.Scattergeo(lon=guide_lon, lat=guide_lat, mode="lines", line={"width": 1, "color": MAP_GUIDE},
                                    hoverinfo="skip", showlegend=False, geo="geo"))
    traces.append(go.Scattergeo(lon=lon, lat=lat, text=text, mode="text", textfont={"size": 11, "color": MAP_TEXT},
                                hoverinfo="skip", showlegend=False, geo="geo"))

    bare = {"showland": False, "showocean": False, "showlakes": False, "showrivers": False, "showcountries": False,
            "showcoastlines": False, "bgcolor": "rgba(0,0,0,0)", "projection": {"type": "mercator"}}
    layout = {"margin": {"t": 70, "b": 40, "l": 20, "r": 20},               # 축이 없어 여백을 줄인다
              "geo": {**bare, "showframe": False, "domain": {"x": [0, 0.9], "y": [0, 1]},
                      "lonaxis": {"range": MAP_VIEW["lon"]}, "lataxis": {"range": MAP_VIEW["lat"]}}}
    if east["features"] and east["features"][0]["geometry"]["coordinates"]:    # 울릉도 · 독도 작은 지도 (경북 색)
        if "경북" in painted:
            at = loc.index("경북")
            fill, tip = {"z": [z[at]], **paint, "showscale": False}, hover[at]
            dot = {"color": [z[at], z[at]], "colorscale": MAP_COLOR_SCALE, "cmin": lo, "cmax": hi}
        else:
            fill, tip = {"z": [0], **grey}, f"{missing.get('경북') or shapes['경북']['properties'].get('name', '경북')}<br>자료 없음"
            dot = {"color": MAP_MISSING_COLOR}
        traces.append(go.Choropleth(geojson=east, locations=["경북"], customdata=[tip], **fill, **common, geo="geo2"))
        traces.append(go.Scattergeo(lon=[ULLEUNG_LABEL[0], DOKDO[0]], lat=[ULLEUNG_LABEL[1], DOKDO[1]], text=["울릉도", "독도"],
                                    mode="markers+text", textposition=["middle right", "middle left"],
                                    textfont={"size": 10, "color": MAP_TEXT},
                                    marker={"size": [0, 6], **dot, "line": {"width": 1, "color": MAP_GUIDE}},
                                    hoverinfo="skip", showlegend=False, geo="geo2"))
        # [CHANGED 12-02] 작은 지도 테두리 없음 (이전: 회색 네모 테두리). Plotly 는 따로 끄지 않으면 테두리를 그린다
        layout["geo2"] = {**bare, "showframe": False,
                          "domain": {"x": [0.70, 0.98], "y": [0.80, 1.0]},
                          "lonaxis": {"range": INSET_VIEW["lon"]}, "lataxis": {"range": INSET_VIEW["lat"]}}
    return traces, _with_fallback(layout, lambda: _tile_map(df, content, displays)), warns


# [NEW 12-04] 화면에서 지도를 그리지 못할 때 쓸 칸 지도를 지도 그림에 함께 싣는다.
#   사용자 화면(frontend PlotlyChart)은 지도를 그리다 실패하면(지도 바탕 파일 world_110m.json 을 받지 못하는 등)
#   '차트를 표시하지 못했어요' 대신 이 칸 지도로 바꿔 그린다. 칸 지도 = 경계 파일을 읽지 못할 때 서버가 그리는 것과 같은 그림
FALLBACK_ERRORS = (ValueError, KeyError, TypeError, OSError)


def _with_fallback(layout, build):
    """layout.meta.fallback = {data: 칸 지도 trace 목록, layout: 칸 지도 layout} 을 더한 layout
    칸 지도를 만들다 실패하면 싣지 않는다 (지도는 그대로). 칸 지도의 경고는 버린다 (서버는 지도를 그렸으므로)"""
    try:
        traces, fallback, _ = build()
    except FALLBACK_ERRORS:
        return layout
    return {**layout, "meta": {"fallback": {"data": [t.to_plotly_json() for t in traces], "layout": fallback}}}


def _tile_map(df, content, displays):
    """칸 지도 (경계 파일을 읽지 못할 때만): 시도 17곳을 격자 칸에 놓고 칸 색이 값. 칸에 없는 지역(전국, 시군구 등)은 빼고 경고"""
    enc, warns = content.encoding, []
    r_col, v_col = enc["region"], enc["value"]
    d = display_for(content, displays)
    if (lvl := content.options.get("geo_level")) not in (None, "시도"):
        warns.append(f"geo_level={lvl}: 시도 타일 지도로 그림")
    ncol = max(c for c, _ in SIDO_TILES.values()) + 1
    nrow = max(r for _, r in SIDO_TILES.values()) + 1
    z = [[None] * ncol for _ in range(nrow)]
    text = [[""] * ncol for _ in range(nrow)]
    hover = [[""] * ncol for _ in range(nrow)]
    skipped = []
    for _, row in df.iterrows():
        key = sido_short(row[r_col])
        if key not in SIDO_TILES or is_missing(row[v_col]):
            skipped.append(str(row[r_col]))
            continue
        c, r = SIDO_TILES[key]
        z[r][c] = scaled(row[v_col], d)
        text[r][c] = f"{key}<br>{fmt(row[v_col], d, with_unit=False)}"
        hover[r][c] = f"{row[r_col]}<br>{fmt(row[v_col], d)}"
    if all(v is None for line in z for v in line):
        raise ValueError("타일 지도에 놓을 수 있는 시도가 없음")
    if skipped:
        warns.append(f"지도에 없는 지역 {len(skipped)}개 제외: {', '.join(skipped)}")
    vals = [v for line in z for v in line if v is not None]
    lo, hi = min(vals), max(vals)
    for r, line in enumerate(z):                    # 칸 색이 진하면 흰 글씨 (실제 지도와 같은 규칙)
        for c, v in enumerate(line):
            if v is not None:
                back = scale_color(MAP_COLOR_SCALE, (v - lo) / (hi - lo) if hi > lo else 0.5)
                text[r][c] = map_label(text[r][c].split("<br>"), back)
    # 글씨 크기는 정해 준다: 자동이면 Plotly 가 글씨 길이(색을 적은 <span> 까지)로 크기를 줄여 점처럼 작아진다
    trace = go.Heatmap(z=z, text=text, texttemplate="%{text}", textfont={"size": 12}, customdata=hover,
                       hovertemplate="%{customdata}<extra></extra>", colorscale=MAP_COLOR_SCALE, xgap=4, ygap=4,
                       colorbar={"title": {"text": unit_text(d)}, "tickformat": tick_format(d)})
    hidden = {"visible": False, "showgrid": False, "zeroline": False}
    layout = {"xaxis": {**hidden, "constrain": "domain"},
              "yaxis": {**hidden, "autorange": "reversed", "scaleanchor": "x", "constrain": "domain"},
              "plot_bgcolor": "rgba(0,0,0,0)"}
    return [trace], layout, warns


# ── 시군구 지도 [NEW 12-04] ───────────────────────
AREA_LABEL_MAX = 25            # 그릴 범위의 지역이 이 이하면 지역마다 글씨
AREA_EXTREME_MAX = 60          # 이 이하면 값이 가장 큰 곳 · 작은 곳만 글씨, 넘으면(전국 시군구) 글씨 없음. 나머지는 마우스를 올리면
GRID_TEXT_MAX = 60             # 칸 지도 · 값 순서 칸: 칸이 이 이하면 칸 안에 이름 · 값
NEIGHBOR_LINE = "#c3cecb"      # 이웃 시도 테두리 (그릴 범위 밖, 색칠하지 않음)
NEIGHBOR_TEXT = "#8f9b99"      # 이웃 시도 이름
VIEW_PAD = 0.04                # 그릴 범위 둘레 여유 (가로 · 세로의 비율)
BARE_GEO = {"showland": False, "showocean": False, "showlakes": False, "showrivers": False, "showcountries": False,
            "showcoastlines": False, "showframe": False, "bgcolor": "rgba(0,0,0,0)", "projection": {"type": "mercator"}}


def _paint_range(z):
    """색 범위 (lo, hi, 값이 하나뿐인가). 값이 모두 같으면 가운데 색이 되게 위아래로 넓힌다"""
    lo, hi = min(z), max(z)
    if lo == hi:
        pad = abs(lo) * 0.1 or 1
        return lo - pad, hi + pad, True
    return lo, hi, False


def _area_map(df, content, displays, names, kinds):
    """시군구 지도: 그릴 범위(그 시도 또는 그 시)의 시군구 경계 + 값만큼 색칠. 범위 안에서 값이 없는 곳은 회색 '자료 없음'
    범위가 시도 4곳 이상이면 가벼운 경계. 울릉군은 다른 지역과 함께면 오른쪽 위 작은 지도
    data[0] = 색칠한 지역 (locations = 표의 지역 이름, z = 값). 경계를 읽지 못하면 대략 위치의 칸 지도 (+ 경고)"""
    plan = geo.plan_area(names, kinds)
    warns = list(plan.warns)
    regions, _ = geo.region_index()
    d = display_for(content, displays)
    vals = df[content.encoding["value"]].tolist()
    painted, missing = {}, {}                                   # 코드 → (표의 이름, 값) / 코드 → 표의 이름
    for i, name, code in plan.rows:
        if is_missing(vals[i]):
            missing[code] = name
        else:
            painted[code] = (name, vals[i])
    if not painted:                                             # 예: '고성군' 한 행 (강원 · 경남 중 어디인지 모름)
        traces, layout, more = _value_grid(df, content, displays, names, kinds, "지도에 칠할 수 있는 지역이 없어 값 순서 칸으로 그림")
        return traces, layout, [*more[:1], *warns, *more[1:]]
    if missing:
        warns.append(f"값이 없는 지역 {len(missing)}곳은 회색(자료 없음)으로 그림: {', '.join(missing.values())}")
    # 칸 지도 (값이 있는 지역만, 대략 위치): 경계를 읽지 못하면 이것을 그리고, 지도를 그리면 화면용 예비 그림으로 싣는다
    cells = [(regions[c]["short"], _full_name(c), v, tuple(regions[c]["label"])) for c, (_, v) in painted.items()]
    try:
        shapes, _ = geo.shapes_for(plan.sidos)
        if lost := [regions[c]["name"] for c in painted if c not in shapes]:
            raise KeyError(f"경계에 없는 지역: {lost}")
    except (OSError, ValueError, KeyError, TypeError) as e:
        traces, layout, more = _grid_map(cells, d)
        return traces, layout, [f"지도 경계 파일을 읽지 못해 칸 지도로 그림 ({geo.SIGUNGU_GEOJSON.name}: {type(e).__name__})",
                                *warns, *more]

    context = [c for c in plan.context if c in shapes]
    inset = [c for c in context if c in geo.INSET_CODES] if len(context) > 1 else []
    if inset and all(c in inset for c in painted):              # 칠한 곳이 울릉군뿐이면 작은 지도 없이
        inset = []
    main = [c for c in context if c not in inset]
    loc = [c for c in main if c in painted]
    z_of = {c: scaled(v, d) for c, (_, v) in painted.items()}
    lo, hi, one_value = _paint_range(list(z_of.values()))
    paint = {"colorscale": MAP_COLOR_SCALE, "zmin": lo, "zmax": hi}
    grey = {"colorscale": [[0, MAP_MISSING_COLOR], [1, MAP_MISSING_COLOR]], "zmin": 0, "zmax": 1, "showscale": False}
    common = {"hovertemplate": "%{customdata}<extra></extra>", "marker": {"line": {"color": MAP_LINE, "width": 1}},
              "showlegend": False}

    def shapes_of(codes, ids):                                  # 그 지역 경계만, id 는 locations 와 같게
        return {"type": "FeatureCollection", "features": [{**shapes[c], "id": i} for c, i in zip(codes, ids)]}

    def tip(c):
        return f"{_full_name(c)}<br>{fmt(painted[c][1], d) if c in painted else '자료 없음'}"

    ids = [painted[c][0] for c in loc]
    traces = [go.Choropleth(geojson=shapes_of(loc, ids), locations=ids, z=[z_of[c] for c in loc], customdata=[tip(c) for c in loc],
                            **paint, **common, geo="geo", showscale=not one_value,
                            colorbar={"title": {"text": unit_text(d)}, "tickformat": tick_format(d),
                                      "len": 0.6, "thickness": 12, "x": 1.0, "y": 0.35})]
    if empty := [c for c in main if c not in painted]:
        traces.append(go.Choropleth(geojson=shapes_of(empty, empty), locations=empty, z=[0] * len(empty),
                                    customdata=[tip(c) for c in empty], **grey, **common, geo="geo"))
    lon_range, lat_range = _view([shapes[c] for c in main])
    traces += _neighbors(plan.sidos, lon_range, lat_range)
    # 글씨: 지역이 적으면 모두 (값이 없는 곳은 이름만), 조금 많으면 값이 가장 큰 곳 · 작은 곳만, 아주 많으면 없음
    if len(main) <= AREA_LABEL_MAX:
        shown = main
    elif len(main) <= AREA_EXTREME_MAX and loc:
        shown = list(dict.fromkeys([max(loc, key=z_of.get), min(loc, key=z_of.get)]))
    else:
        shown = []
    lon, lat, text = [], [], []
    for c in shown:
        lon.append(regions[c]["label"][0])
        lat.append(regions[c]["label"][1])
        if c in painted:
            back = scale_color(MAP_COLOR_SCALE, (z_of[c] - lo) / (hi - lo))
            text.append(map_label([regions[c]["short"], fmt(painted[c][1], d, with_unit=False)], back))
        else:
            text.append(map_label([regions[c]["short"]], _rgb(MAP_MISSING_COLOR)))
    if text:
        traces.append(go.Scattergeo(lon=lon, lat=lat, text=text, mode="text", textfont={"size": 10, "color": MAP_TEXT},
                                    hoverinfo="skip", showlegend=False, geo="geo"))
    layout = {"margin": {"t": 70, "b": 40, "l": 20, "r": 20},
              "geo": {**BARE_GEO, "domain": {"x": [0, 0.78 if inset else 0.9], "y": [0, 1]},
                      "lonaxis": {"range": lon_range}, "lataxis": {"range": lat_range}}}
    if inset:                                                   # 울릉군 (울릉도 · 독도) 작은 지도
        c = inset[0]
        iid = painted[c][0] if c in painted else c
        if c in painted:
            fill = {"z": [z_of[c]], **paint, "showscale": False}
            dot = {"color": [z_of[c], z_of[c]], "colorscale": MAP_COLOR_SCALE, "cmin": lo, "cmax": hi}
        else:
            fill, dot = {"z": [0], **grey}, {"color": MAP_MISSING_COLOR}
        traces.append(go.Choropleth(geojson=shapes_of([c], [iid]), locations=[iid], customdata=[tip(c)], **fill, **common,
                                    geo="geo2"))
        traces.append(go.Scattergeo(lon=[ULLEUNG_LABEL[0], DOKDO[0]], lat=[ULLEUNG_LABEL[1], DOKDO[1]], text=["울릉도", "독도"],
                                    mode="markers+text", textposition=["middle right", "middle left"],
                                    textfont={"size": 10, "color": MAP_TEXT},
                                    marker={"size": [0, 6], **dot, "line": {"width": 1, "color": MAP_GUIDE}},
                                    hoverinfo="skip", showlegend=False, geo="geo2"))
        layout["geo2"] = {**BARE_GEO, "domain": {"x": [0.80, 0.98], "y": [0.78, 1.0]},
                          "lonaxis": {"range": INSET_VIEW["lon"]}, "lataxis": {"range": INSET_VIEW["lat"]}}
    return traces, _with_fallback(layout, lambda: _grid_map(cells, d)), warns


def _view(features):
    """경계들을 모두 담는 (경도 범위, 위도 범위) + 둘레 여유"""
    xs, ys = [], []
    for f in features:
        for poly in f["geometry"]["coordinates"]:
            for x, y in poly[0]:
                xs.append(x)
                ys.append(y)
    pad_x, pad_y = (max(xs) - min(xs)) * VIEW_PAD or 0.01, (max(ys) - min(ys)) * VIEW_PAD or 0.01
    return [round(min(xs) - pad_x, 4), round(max(xs) + pad_x, 4)], [round(min(ys) - pad_y, 4), round(max(ys) + pad_y, 4)]


def _neighbors(sidos, lon_range, lat_range):
    """그림 안에 통째로 들어오는 다른 시도 (경기 안의 서울, 경북 안의 대구, 전남 안의 광주 …): 테두리만 옅게 + 이름
    → 그 자리가 빈 구멍으로 보이지 않게. 색칠 · 마우스 없음
    그림 가장자리에 걸치는 시도는 그리지 않는다 (가장자리에서 잘린 테두리가 네모 틀처럼 보인다). 시도 경계 파일을 못 읽으면 없음"""
    try:
        geo_all, _ = sido_geo()
    except (OSError, ValueError, KeyError, TypeError):
        return []

    def within(f):
        pts = [p for poly in f["geometry"]["coordinates"] for p in poly[0]]
        return (min(x for x, _ in pts) > lon_range[0] and max(x for x, _ in pts) < lon_range[1]
                and min(y for _, y in pts) > lat_range[0] and max(y for _, y in pts) < lat_range[1])

    near = [f for f in geo_all["features"] if f["id"] not in sidos and within(f)]
    if not near:
        return []
    ids = [f["id"] for f in near]
    out = [go.Choropleth(geojson={"type": "FeatureCollection", "features": near}, locations=ids, z=[0] * len(ids),
                         colorscale=[[0, "rgba(0,0,0,0)"], [1, "rgba(0,0,0,0)"]], showscale=False, showlegend=False,
                         marker={"line": {"color": NEIGHBOR_LINE, "width": 1}}, hoverinfo="skip", geo="geo")]
    if named := [k for k in ids if k in SIDO_LABEL_AT]:
        # 색은 글씨 안에 적는다 (사용자 화면은 글씨 색을 한 색으로 덮어쓴다 → map_label 과 같은 이유)
        out.append(go.Scattergeo(lon=[SIDO_LABEL_AT[k][0] for k in named], lat=[SIDO_LABEL_AT[k][1] for k in named],
                                 text=[f"<span style='color:{NEIGHBOR_TEXT}'>{k}</span>" for k in named],
                                 mode="text", textfont={"size": 11, "color": NEIGHBOR_TEXT}, hoverinfo="skip",
                                 showlegend=False, geo="geo"))
    return out


def _full_name(code):
    """'서울특별시 종로구', '경기도 수원시 장안구' (마우스를 올릴 때)"""
    r = geo.region_index()[0][code]
    return f"{geo.SIDO_FULL[r['sido']]} {r['name']}"


def _grid_map(cells, d, positions=True):
    """칸 지도 · 값 순서 칸: cells = [(칸 글씨 이름, 마우스 이름, 값, (경도, 위도) 또는 None)]
    positions=True 면 대략 위치(경도 · 위도)대로 칸에 놓고, False 면 값이 큰 순서로 왼쪽 위부터 놓는다"""
    zs = [scaled(v, d) for _, _, v, _ in cells]
    if positions:
        at = geo.tile_layout({i: p for i, (*_, p) in enumerate(cells)})
    else:
        order = sorted(range(len(cells)), key=lambda i: -zs[i])
        ncol = len(cells) if len(cells) <= 4 else math.ceil(math.sqrt(len(cells) * 1.8))
        at = {i: (k % ncol, k // ncol) for k, i in enumerate(order)}
    ncol = max(c for c, _ in at.values()) + 1
    nrow = max(r for _, r in at.values()) + 1
    z = [[None] * ncol for _ in range(nrow)]
    text = [[""] * ncol for _ in range(nrow)]
    hover = [[""] * ncol for _ in range(nrow)]
    lo, hi, _ = _paint_range(zs)
    show = len(cells) <= GRID_TEXT_MAX
    for i, (short, full, v, _) in enumerate(cells):
        c, r = at[i]
        z[r][c] = zs[i]
        hover[r][c] = f"{full}<br>{fmt(v, d)}"
        if show:
            text[r][c] = map_label([short, fmt(v, d, with_unit=False)], scale_color(MAP_COLOR_SCALE, (zs[i] - lo) / (hi - lo)))
    # 글씨 크기는 정해 준다 (자동이면 <span> 까지 글씨 길이로 세어 점처럼 작아진다)
    trace = go.Heatmap(z=z, text=text, texttemplate="%{text}", textfont={"size": 11 if len(cells) <= 30 else 9},
                       customdata=hover, hovertemplate="%{customdata}<extra></extra>", hoverongaps=False,
                       colorscale=MAP_COLOR_SCALE, zmin=lo, zmax=hi, xgap=3, ygap=3,
                       colorbar={"title": {"text": unit_text(d)}, "tickformat": tick_format(d)})
    hidden = {"visible": False, "showgrid": False, "zeroline": False}
    layout = {"xaxis": {**hidden, "constrain": "domain"},
              "yaxis": {**hidden, "autorange": "reversed", "scaleanchor": "x", "constrain": "domain"},
              "plot_bgcolor": "rgba(0,0,0,0)"}
    return [trace], layout, ([] if show else [f"칸이 {len(cells)}개라 칸 안 글씨는 생략 (마우스를 올리면 이름 · 값)"])


def _value_grid(df, content, displays, names, kinds, why):
    """값 순서 칸 (지도에 놓을 수 없을 때): 지역마다 칸 하나, 값이 큰 순서. 상위 합계로 보이는 행은 뺀다
      · 전국 · 시도 행 (다른 행이 2개 이상일 때)
      · 지도에서 찾은 시군구가 1개뿐이고 나머지(읍면동 등)가 2개 이상이면 그 시군구 행 ('강남구' + 강남구의 동들)"""
    d = display_for(content, displays)
    vals = df[content.encoding["value"]].tolist()
    items = [(n, v, k) for n, v, (k, _) in zip(names, vals, kinds) if not is_missing(v)]
    warns = [why]
    if miss := [n for n, v in zip(names, vals) if is_missing(v)]:
        warns.append(f"값이 없는 지역 {len(miss)}개 제외: {', '.join(miss)}")
    n_sub = sum(k == "sub" for *_, k in items)
    upper = {"national", "sido"} | ({"sub"} if n_sub <= 1 and sum(k == "unknown" for *_, k in items) >= 2 else set())
    rest = [it for it in items if it[2] not in upper]
    if 2 <= len(rest) < len(items):
        warns.append(f"상위 지역 합계 행 {len(items) - len(rest)}개 제외: {', '.join(n for n, _, k in items if k in upper)}")
        items = rest
    traces, layout, more = _grid_map([(n, n, v, None) for n, v, _ in items], d, positions=False)
    return traces, layout, warns + more


# ── heatmap: x(category), y(category), value ─────
def draw_heatmap(df, content, displays):
    """히트맵: 색이 값. 칸이 적으면(80칸 이하) 칸 안에 값 표시
    약속: 필수 x(범주)·y(범주)·value / long 행 / 숫자 value"""
    enc, warns = content.encoding, []
    x_col, y_col, v_col = enc["x"], enc["y"], enc["value"]
    d = display_for(content, displays, "x") or display_for(content, displays, "y")
    xs, ys = categories(df, x_col), categories(df, y_col)
    table = {(str(r[y_col]), str(r[x_col])): r[v_col] for _, r in df.iterrows()}
    raw = [[table.get((y, x)) for x in xs] for y in ys]
    n_missing = sum(is_missing(v) for line in raw for v in line)
    if n_missing:
        warns.append(f"결측 {n_missing}칸")
    dg = None if d else fallback_digits(v for line in raw for v in line)    # 모듈 3이 display를 주지 않으면 값에서 자릿수를 정한다
    trace = go.Heatmap(
        x=xs, y=ys, z=[[scaled(v, d) for v in line] for line in raw],
        text=[[fmt(v, d, with_unit=False, digits=dg) for v in line] for line in raw],
        texttemplate="%{text}" if len(xs) * len(ys) <= 80 else None,
        customdata=[[fmt(v, d, digits=dg) for v in line] for line in raw],
        hovertemplate="%{y} · %{x}<br>%{customdata}<extra></extra>",
        colorscale=COLOR_SCALE, xgap=2, ygap=2, colorbar={"title": {"text": unit_text(d)}})
    layout = {"xaxis": {"title": axis_title(content.axis.get("x"), None), "type": "category"},
              "yaxis": {"title": axis_title(content.axis.get("y"), None), "type": "category", "autorange": "reversed"}}
    return [trace], layout, warns


# ── combo: x(time), y, y2, series ────────────────
def draw_combo(df, content, displays):
    """복합: options.series_axis로 지표별 축(y/y2)을, options.marks로 축별 표시(bar/line)를 정한다. y2는 오른쪽 축
    약속: 필수 x(시점)·y·y2 / 선택 series / long 행 (y·y2가 같은 값 열) / 숫자 y·y2"""
    enc, warns = content.encoding, []
    x_col, v_col, s_col = enc["x"], enc["y"], enc.get("series")
    marks = content.options.get("marks") or {"y": "bar", "y2": "line"}
    series_axis = content.options.get("series_axis") or {}
    xs = categories(df, x_col)
    show = len(xs) <= LABEL_MAX_POINTS
    traces, axis_vals = [], {"y": [], "y2": []}
    for name, g in series_groups(df, s_col):
        role = series_axis.get(name)
        if role not in ("y", "y2"):
            warns.append(f"series_axis에 없는 계열 '{name}' → 왼쪽 축(y)")
            role = "y"
        d = display_for(content, displays, role)
        raw = aligned(g, x_col, xs, v_col)
        warns += missing_warning(raw, name)
        axis_vals[role] += [scaled(v, d) for v in raw]
        common = dict(x=xs, y=[scaled(v, d) for v in raw], name=name or v_col, yaxis="y2" if role == "y2" else "y",
                      cliponaxis=False, customdata=[fmt(v, d) for v in raw], hovertemplate="%{x}<br>" + HOVER)
        labels = [fmt(v, d, with_unit=False) for v in raw] if show else None
        if marks.get(role) == "bar":
            # 막대 라벨은 선·선 라벨과 겹치므로 붙이지 않는다 (값은 hover로). 선 라벨만 표시
            traces.append(go.Bar(**common, opacity=0.6))
        else:
            traces.append(go.Scatter(**common, text=labels, mode="lines+markers+text" if show else "lines+markers",
                                     textposition="top center"))
    y_spec, y2_spec = content.axis.get("y"), content.axis.get("y2")
    dy, dy2 = display_for(content, displays, "y"), display_for(content, displays, "y2")

    def ticks(role, spec, d):
        """두 축 모두 눈금 6개 (같은 높이) · 막대 축이거나 y 기준선 규칙이 있으면 0 포함"""
        zero = marks.get(role) == "bar" or (role == "y" and y_floor(content) in ("zero", "include_zero"))
        fixed = (scaled(spec.min, d), scaled(spec.max, d)) if spec else None
        rng, vals = aligned_ticks(axis_vals[role], include_zero=zero, fixed=fixed)
        if not rng:
            return {"tickformat": tick_format(d), **value_range(spec, d)}
        return {"range": rng, "tickmode": "array", "tickvals": vals, "tickformat": tick_format_for(d, vals)}

    layout = {
        "xaxis": {"title": axis_title(content.axis.get("x"), None), "type": "category",
                  "categoryorder": "array", "categoryarray": xs, **x_ticks(len(xs))},
        "yaxis": {"title": axis_title(y_spec, dy), **ticks("y", y_spec, dy)},
        "yaxis2": {"title": axis_title(y2_spec, dy2), "overlaying": "y",
                   "side": "right", "showgrid": False, **ticks("y2", y2_spec, dy2)},
        "legend": {"orientation": "h", "x": 0.5, "xanchor": "center", "y": 1.08},
    }
    return traces, layout, warns


# ── scatter · bubble: x(numeric), y(numeric) [, size], label, series (joined 행) ──
def _points(df, content, displays, with_size=False):
    enc, warns = content.encoding, []
    x_col, y_col = enc["x"], enc["y"]
    z_col = enc.get("size") if with_size else None
    l_col, s_col = enc.get("label"), enc.get("series")
    dx, dy = display_for(content, displays, "x"), display_for(content, displays, "y")
    need = [x_col, y_col] + ([z_col] if z_col else [])
    bad = df[need].map(is_missing).any(axis=1)
    if bad.any():
        warns.append(f"값이 빠진 점 {int(bad.sum())}개 제외")
        df = df[~bad]
    show = bool(l_col) and len(df) <= 20
    if z_col:
        zmax = max(abs(v) for v in df[z_col]) or 1
        sizeref = 2 * zmax / (45 ** 2)          # 가장 큰 원의 지름 ≈ 45px
    traces = []
    for name, g in series_groups(df, s_col):
        labels = g[l_col].astype(str).tolist() if l_col else [""] * len(g)
        custom = [[lb, fmt(x, dx), fmt(y, dy), fmt(z, None) if z_col else ""]
                  for lb, x, y, z in zip(labels, g[x_col], g[y_col], g[z_col] if z_col else [None] * len(g))]
        marker = ({"size": [abs(v) for v in g[z_col]], "sizemode": "area", "sizeref": sizeref, "sizemin": 6,
                   "opacity": 0.65, "line": {"width": 1, "color": "white"}} if z_col else {"size": 10, "opacity": 0.8})
        tmpl = f"<b>%{{customdata[0]}}</b><br>{x_col}: %{{customdata[1]}}<br>{y_col}: %{{customdata[2]}}"
        if z_col:
            tmpl += f"<br>{z_col}: %{{customdata[3]}}"
        traces.append(go.Scatter(
            x=[scaled(v, dx) for v in g[x_col]], y=[scaled(v, dy) for v in g[y_col]], name=name or y_col,
            mode="markers+text" if show else "markers", text=labels if show else None,
            textposition="top center", cliponaxis=False,
            marker=marker, customdata=custom, hovertemplate=tmpl + "<extra></extra>"))
    layout = {"xaxis": {"title": axis_title(content.axis.get("x"), dx), "tickformat": tick_format(dx)},
              "yaxis": {"title": axis_title(content.axis.get("y"), dy), "tickformat": tick_format(dy)}}
    if z_col:     # [NEW 11-25] 원 크기가 무슨 값인지 (범례에는 계열만 나와 크기의 뜻을 알 수 없었다)
        dz = display_for(content, displays)
        size_name = f"{z_col}({unit_text(dz)})" if unit_text(dz) else z_col
        layout["annotations"] = [{"text": f"원 크기: {size_name}", "xref": "paper", "yref": "paper", "x": 1, "y": 1.02,
                                  "xanchor": "right", "yanchor": "bottom", "showarrow": False,
                                  "font": {"size": 12, "color": "#555"}}]
    return traces, layout, warns


def draw_scatter(df, content, displays):
    """산점도: 점 20개 이하면 label을 점 옆에 표시
    약속: 필수 x·y / 선택 label·series / joined 행 [키…, 지표1, 지표2] / 숫자 x·y"""
    return _points(df, content, displays)


def draw_bubble(df, content, displays):
    """버블: 원 면적이 size 값
    약속: 필수 x·y·size / 선택 label·series / joined 행 / 숫자 x·y·size / size 음수 불가"""
    return _points(df, content, displays, with_size=True)


# ── dumbbell: label(category), start, end (joined 행) ──
def draw_dumbbell(df, content, displays):
    """덤벨: 범주마다 start·end 두 점을 선으로 잇는다 (가로). 범례 이름은 start·end 열 이름 (예: 2015, 2024)
    약속: 필수 label(범주)·start·end / joined 행 [범주, 시작값, 끝값] / 숫자 start·end"""
    enc, warns = content.encoding, []
    l_col, s_col, e_col = enc["label"], enc["start"], enc["end"]
    d = display_for(content, displays, "x")
    cats = categories(df, l_col)
    starts, ends = aligned(df, l_col, cats, s_col), aligned(df, l_col, cats, e_col)
    if n := sum(a is None or b is None for a, b in zip(starts, ends)):
        warns.append(f"한쪽 점이 없는 범주 {n}개")
    lx, ly = [], []
    for c, a, b in zip(cats, starts, ends):
        if a is not None and b is not None:
            lx += [scaled(a, d), scaled(b, d), None]
            ly += [c, c, None]
    show = len(cats) <= LABEL_MAX_POINTS
    traces = [go.Scatter(x=lx, y=ly, mode="lines", line={"color": "#bbb", "width": 4}, showlegend=False, hoverinfo="skip")]
    for col, vals, other in ((s_col, starts, ends), (e_col, ends, starts)):
        pos = ["middle left" if (v is not None and o is not None and v <= o) else "middle right" for v, o in zip(vals, other)]
        traces.append(go.Scatter(
            x=[scaled(v, d) for v in vals], y=cats, mode="markers+text" if show else "markers", name=str(col),
            marker={"size": 13}, text=[fmt(v, d, with_unit=False) for v in vals] if show else None,
            textposition=pos, cliponaxis=False, customdata=[fmt(v, d) for v in vals],
            hovertemplate="%{y}<br>" + HOVER))
    layout = {"xaxis": {"title": axis_title(content.axis.get("x"), d), "tickformat": tick_format(d)},
              "yaxis": {"title": l_col, "type": "category", "categoryorder": "array", "categoryarray": cats,
                        "autorange": "reversed"},
              "legend": {"orientation": "h", "x": 0.5, "xanchor": "center", "y": 1.08}}
    return traces, layout, warns


# ── 렌더러 등록 ───────────────────────────────────
RENDERERS = {
    "line": draw_line, "bar": draw_bar, "stacked_bar": draw_stacked_bar, "pyramid": draw_pyramid,
    "area": draw_area, "pie": draw_pie, "donut": draw_donut, "bubble": draw_bubble, "combo": draw_combo,
    "radar": draw_radar, "map": draw_map, "heatmap": draw_heatmap, "treemap": draw_treemap,
    "scatter": draw_scatter, "dumbbell": draw_dumbbell,
}

assert set(RENDERERS) <= set(CHART_TYPES), f"15종 밖의 렌더러: {set(RENDERERS) - set(CHART_TYPES)}"
IMPLEMENTED_TYPES = set(RENDERERS)
