// 백엔드가 준 Plotly JSON 에 화면 색상과 글꼴을 입혀 그립니다. 용량이 커서 필요할 때만 불러옵니다.
// 사용자 화면은 담백하게 그립니다: 모듈 5가 넣은 화살표·출처 주석은 빼고, 항목 색은 chartColors 규칙을 따릅니다.
import { useEffect, useMemo, useRef, useState } from 'react';
import type { PlotlyFigure } from '../api/types';
import { highlightColors, paintFigure, signedBarColors, sliceColors, type ChartPaint } from './chartColors';
import { startChartDraw } from './chartMotion';

const PALETTE = ['#7ba39d', '#3f6661', '#b9ccc8', '#5f8b85', '#dce9e6', '#8a9794'];
const FONT = 'Pretendard Variable, Pretendard, sans-serif';
// 덤벨의 두 점을 잇는 선처럼 색으로 구분할 필요가 없는 보조 선
const HELPER_COLOR = '#d3dbd9';
// [NEW 12-04] 지도 차트의 바탕 파일(world_110m.json)은 이 앱이 직접 줍니다 (public/plotly-topojson, Natural Earth).
// Plotly 는 지도 칸이 있으면 바탕을 그리지 않아도 이 파일을 받는데, 기본 주소(cdn.plot.ly)가 막힌 곳에서는 지도를 그리지 못했습니다.
// 그림 저장(PNG · 관리자 보고서의 SVG)도 그린 차트의 설정을 이어받아 같은 주소를 씁니다.
const PLOT_CONFIG = { displayModeBar: false, responsive: false, topojsonURL: `${import.meta.env.BASE_URL}plotly-topojson/` };

type Trace = Record<string, unknown> & { type?: string; x?: unknown[]; y?: unknown[]; labels?: unknown[]; marker?: Record<string, unknown>; line?: Record<string, unknown>; fill?: unknown };
type Props = {
  figure: PlotlyFigure;
  width: number;
  height: number;
  scale?: number;
  chartType?: string;
  /** 차트 번호 색과 재료 차트 색 */
  paint?: ChartPaint;
  /** 항목이 여러 개일 때 Plotly 범례를 그림 안에 넣을지 (화면에서 범례를 따로 그리면 false) */
  plotlyLegend?: boolean;
  /** true 면 모듈 5가 만든 모양 그대로 (화살표 주석 포함). 관리자 콘솔의 모듈 5 점검용 */
  original?: boolean;
  /** [NEW 12-08] 값이 있으면 '그려지는' 효과를 켭니다 (결과 페이지만, chartMotion.ts). 화면에 붙은 뒤 이 시간(ms)이 지나면 좌표계부터 나타납니다 */
  drawAfter?: number;
};

function rgba(hex: string, alpha: number) {
  const value = Number.parseInt(hex.slice(1), 16);
  return `rgba(${(value >> 16) & 255}, ${(value >> 8) & 255}, ${value & 255}, ${alpha})`;
}

/** 모듈 5가 만든 모양에 가까운 예전 색 입히기 (관리자 점검용) */
function originalTraces(data: Trace[], fontSize: number) {
  const singleBar = data.length === 1 && data[0].type === 'bar';
  return data.map((trace, index) => {
    const color = PALETTE[index % PALETTE.length];
    const next: Trace = { ...trace, textfont: { family: FONT, size: fontSize, color: '#1e2928' } };
    if (trace.type === 'bar') {
      const count = (trace.x ?? trace.y ?? []).length;
      const colors = Array.from({ length: count }, (_, point) => (point === 0 || point === count - 1 ? PALETTE[0] : PALETTE[4]));
      const signed = signedBarColors(trace, PALETTE[0]);
      const marked = highlightColors(trace, singleBar ? PALETTE[0] : color);
      next.marker = { ...trace.marker, color: signed ?? marked ?? (singleBar ? colors : color), line: { width: 0 } };
    } else if (trace.type === 'scatter' || trace.type === 'scattergl') {
      next.line = { ...trace.line, color, width: 2 };
      next.marker = { ...trace.marker, color: highlightColors(trace, color) ?? color, line: { width: 0 } };
    } else if (trace.type === 'pie' || trace.type === 'treemap') {
      const labels = (trace.labels ?? []).map(String);
      next.marker = { ...trace.marker, colors: trace.type === 'pie' ? sliceColors(labels, () => PALETTE) : PALETTE };
    }
    return next;
  });
}

/** 담백한 색 입히기: 항목마다 한 색, 강조 없음. 범례에서 숨긴 보조 선(덤벨의 잇는 선 등)은 연한 회색 그대로 둡니다. */
function plainTraces(figure: PlotlyFigure, paint: ChartPaint | undefined, fontSize: number) {
  const data = (figure.data ?? []) as Trace[];
  const { colors, slice, indices } = paintFigure(figure, paint);
  return data.map((trace, traceIndex) => {
    const themed: Trace = { ...trace, textfont: { family: FONT, size: fontSize, color: '#1e2928' } };
    if (slice) {
      themed.marker = { ...trace.marker, colors, line: { color: '#fff', width: 1 } };
      return themed;
    }
    const type = String(trace.type ?? 'scatter');
    const at = indices.indexOf(traceIndex);
    if (at < 0) {
      if (trace.line) themed.line = { ...trace.line, color: HELPER_COLOR };
      return themed;
    }
    const color = colors[at] ?? colors[0];
    if (type === 'bar' || type === 'histogram' || type === 'funnel' || type === 'waterfall') {
      // 증감·증감률 막대는 늘어난 막대 = 차트 색, 줄어든 막대 = 빨강 (백엔드가 부호 색을 넣은 경우만)
      // 최댓값·최솟값 등 답이 되는 막대는 강조 색 (백엔드가 meta.highlight 에 적은 막대만)
      themed.marker = { ...trace.marker, color: signedBarColors(trace, color) ?? highlightColors(trace, color) ?? color, line: { width: 0 } };
    } else {
      themed.line = { ...trace.line, color, width: 2 };
      themed.marker = { ...trace.marker, color: highlightColors(trace, color) ?? color, line: { width: 0 } };
      if (trace.fill && trace.fill !== 'none') themed.fillcolor = rgba(color, 0.15);
    }
    return themed;
  });
}

function axis(value: unknown, fontSize: number) {
  return {
    ...(value as object),
    title: undefined,
    gridcolor: '#edf1f0',
    linecolor: '#edf1f0',
    zerolinecolor: '#edf1f0',
    tickfont: { family: FONT, size: fontSize, color: '#55625f' },
    automargin: true,
  };
}

function themeLayout(layout: Record<string, unknown>, width: number, height: number, fontSize: number, original: boolean, legend: boolean, polar: boolean) {
  const { title: _title, width: _width, height: _height, annotations, xaxis, yaxis, showlegend: _showlegend, legend: _legend, ...rest } = layout;
  // 출처 글씨는 화면 아래에 따로 있으니 뺍니다.
  // 담백하게: 모듈 5의 화살표 주석(최대·최소·증감 표시)도 뺍니다. 화살표 없는 글씨(도넛 가운데 합계 등)는 남깁니다.
  const notes = (Array.isArray(annotations) ? annotations : []).filter((item) => {
    const note = item as { text?: unknown; showarrow?: unknown };
    if (String(note.text ?? '').includes('출처')) return false;
    return original || note.showarrow === false;
  });
  return {
    ...rest,
    annotations: notes,
    width,
    height,
    autosize: false,
    // 방사형(레이더) 차트는 바깥 항목 이름이 잘리지 않도록 여백을 더 둡니다.
    margin: polar ? { l: 44, r: 44, t: 30, b: 26, pad: 2 } : { l: 8, r: 8, t: 22, b: 8, pad: 2 },
    paper_bgcolor: 'rgba(0,0,0,0)',
    plot_bgcolor: 'rgba(0,0,0,0)',
    font: { family: FONT, size: fontSize, color: '#55625f' },
    barcornerradius: 3,
    showlegend: legend,
    legend: original
      ? { orientation: 'h', x: 0, y: 1.12, font: { family: FONT, size: fontSize } }
      : { orientation: 'v', x: 1.02, xanchor: 'left', y: 1, yanchor: 'top', font: { family: FONT, size: fontSize } },
    xaxis: axis(xaxis, fontSize),
    yaxis: axis(yaxis, fontSize),
  };
}

/**
 * [NEW 12-04] 지도 그림이면 백엔드(모듈 5)가 layout.meta.fallback 에 칸 지도(히트맵)를 함께 보냅니다.
 * 그림에서 꺼내 따로 두었다가, 지도를 그리지 못했을 때만 그립니다. 칸 지도의 layout = 지도 layout 에서 지도 칸(geo, geo2 …)을 뺀 것 + 칸 지도 layout
 */
function takeFallback(figure: PlotlyFigure): PlotlyFigure | null {
  const layout = figure.layout;
  const meta = layout?.meta;
  if (!layout || !meta || typeof meta !== 'object' || Array.isArray(meta)) return null;
  const { fallback, ...restMeta } = meta as { fallback?: PlotlyFigure } & Record<string, unknown>;
  if (Object.keys(restMeta).length > 0) layout.meta = restMeta;
  else delete layout.meta;
  if (!fallback || !Array.isArray(fallback.data) || fallback.data.length === 0) return null;
  const base = Object.fromEntries(Object.entries(layout).filter(([key]) => !/^geo\d*$/.test(key)));
  return { data: fallback.data, layout: { ...base, ...(fallback.layout ?? {}) } };
}

export function PlotlyChart({ figure, width, height, scale = 1, chartType, paint, plotlyLegend = true, original = false, drawAfter }: Props) {
  const ref = useRef<HTMLDivElement>(null);
  const [failed, setFailed] = useState(false);
  const paintKey = useMemo(() => JSON.stringify(paint ?? {}), [paint]);

  useEffect(() => {
    const element = ref.current;
    if (!element) return;
    let cancelled = false;
    let purge: (() => void) | undefined;
    let stopDraw: (() => void) | undefined;
    const mountedAt = performance.now();
    setFailed(false);
    // 다 그리면 data-ready="true" (관리자 보고서는 이것을 보고 그림을 뜹니다. 지도 대신 칸 지도를 그릴 때도 다 그린 뒤)
    delete element.dataset.ready;
    // [NEW 12-08] 그려지는 효과: Plotly 가 그리는 동안 다 그려진 모습이 먼저 비치지 않게 숨겨 둡니다 (motion.css)
    if (drawAfter !== undefined) element.classList.add('chart-hold');

    import('plotly.js-dist-min')
      .then(async ({ default: Plotly }) => {
        if (cancelled) return;
        purge = () => Plotly.purge(element);
        const copy = structuredClone(figure);
        const backup = takeFallback(copy);
        const fontSize = Math.max(8, Math.round(11 * scale));
        const draw = (target: PlotlyFigure) => {
          const layout = target.layout ?? {};
          const legendItems = paintFigure(target, paint).legend.length;
          const showLegend = original ? (layout.showlegend as boolean | undefined) ?? legendItems > 0 : plotlyLegend && legendItems > 0;
          const traces = original ? originalTraces((target.data ?? []) as Trace[], fontSize) : plainTraces(target, paint, fontSize);
          const polar = ((target.data ?? []) as Trace[]).some((trace) => String(trace.type ?? '').includes('polar'));
          return Plotly.newPlot(element, traces, themeLayout(layout, width, height, fontSize, original, showLegend, polar), PLOT_CONFIG);
        };
        try {
          await draw(copy);
        } catch (error) {
          // 지도를 그리지 못하면(지도 바탕 파일을 받지 못하는 등) '표시하지 못했어요' 대신 함께 온 칸 지도를 그립니다.
          if (!backup || cancelled) throw error;
          await draw(backup);
        }
        if (cancelled) return;
        element.dataset.ready = 'true';
        // [NEW 12-08] 페이지 등장 효과가 끝날 때(drawAfter)까지 남은 시간만 기다렸다가 그리기 시작합니다. Plotly 를 늦게 불러왔으면 바로 시작
        if (drawAfter !== undefined) stopDraw = startChartDraw(element, Math.max(0, drawAfter - (performance.now() - mountedAt)));
      })
      .catch(() => { if (!cancelled) setFailed(true); });

    return () => {
      cancelled = true;
      stopDraw?.();
      element.classList.remove('chart-hold');
      purge?.();
    };
    // paint 는 내용(paintKey)이 바뀔 때만 다시 그립니다.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [figure, height, scale, width, paintKey, plotlyLegend, original, drawAfter]);

  if (failed) return <p className="chart-failed" style={{ width, height }}>차트를 표시하지 못했어요.</p>;
  return <div className="plotly-chart" ref={ref} data-chart-type={chartType} style={{ width, height }} role="img" aria-label="통계 차트" />;
}

export async function downloadPlotAsPng(element: HTMLElement, filename: string) {
  const { default: Plotly } = await import('plotly.js-dist-min');
  await Plotly.downloadImage(element, { format: 'png', filename, scale: 2 });
}
