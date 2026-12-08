// [NEW 12-08] 결과 페이지 차트가 '그려지는' 효과 (화면 움직임 3단계)
// 좌표계(축 · 눈금 · 격자)가 먼저 나타나고, 그 위에 막대가 자라고 · 선이 그어지고 · 점이 찍힌 뒤 숫자 글씨가 나타납니다.
// 여기서는 그림의 각 부분에 표시(cd-… 클래스)와 시작 시각 · 걸리는 시간만 적어 두고, 실제 움직임은 styles/motion.css 가 맡습니다.
// 그래서 motion.css 를 불러오지 않는 화면(관리자 콘솔의 미리보기)에서는 표시만 붙고 그림은 그대로입니다.
import { useLayoutEffect, type CSSProperties, type RefObject } from 'react';

/** 결과 페이지 카드가 제자리에 오는 때(ms). 카드는 0.5초 동안 떠오르지만 처음에 빨리 움직이고 천천히 멈춰서, 0.35초면 거의 다 와 있습니다 (motion.css) */
export const AFTER_PAGE_ENTER = 350;

// 차트 그리기 빠르기: 이 숫자들만 바꾸면 됩니다. (motion.css 는 여기서 정한 시간을 그대로 씁니다)
const AXES_MS = 250; // 좌표계가 나타나는 시간
const BAR_MS = 400; // 막대 하나가 자라는 시간
const LINE_MS = 500; // 선 하나가 그어지는 시간
const DOT_MS = 200; // 점 하나가 찍히는 시간
const FADE_MS = 300; // 영역 · 지도 칸 등이 나타나는 시간
const PIE_MS = 450; // 원 · 도넛이 펼쳐지는 시간
const LABEL_MS = 250; // 숫자 글씨가 나타나는 시간
const SERIES_GAP = 80; // 항목(막대 묶음 · 선)이 여러 개면 항목마다 이만큼 늦게 시작
const SPREAD_MS = 200; // 막대 · 점 · 지도 칸 여러 개가 차례로 나올 때 첫째와 마지막의 시작 간격(최대)
const STEP_MS = 40; // 막대 · 점이 적을 때 하나마다의 간격

type Vars = Record<string, string>;
/** 항목 하나: 막대들 · 선 · 영역 · 점 · 숫자 글씨 */
type Series = { bars?: Element[]; grow?: (index: number) => Vars | null; lines?: Element[]; fills?: Element[]; dots?: Element[]; labels?: Element[] };
type BarDatum = { s0?: number; s1?: number; isBlank?: boolean };
type TraceDatum = { trace?: { orientation?: string } }[];

const all = (root: ParentNode, selector: string) => [...root.querySelectorAll(selector)];

/** count 개 중 index 번째의 시작 시각: start 부터 span 동안 고르게 나눕니다 */
function along(start: number, index: number, count: number, span: number) {
  return count <= 1 ? start : start + (index / (count - 1)) * span;
}

/** 막대가 자라기 시작하는 쪽(기준선)과 늘어나는 방향 */
function growVars(horizontal: boolean, forward: boolean): Vars {
  if (horizontal) return { '--cd-origin': forward ? '0% 50%' : '100% 50%', '--cd-from': '0 1' };
  return { '--cd-origin': forward ? '50% 100%' : '50% 0%', '--cd-from': '1 0' };
}

/** Plotly(d3)가 그림 요소에 붙여 둔 원래 값. Plotly 내부 값이라 없으면 기본(세로 막대 · 위로 자람)으로 둡니다 */
function datumOf<T>(element: Element): T | undefined {
  return (element as Element & { __data__?: T }).__data__;
}

/** 차트 옆 범례(그림 바깥의 글씨 상자)도 좌표계와 같은 때 · 같은 빠르기로 나타나게 하는 값 (motion.css 의 cd-legend) */
export function legendDrawStyle(drawAfter: number) {
  return { '--cd-start': `${drawAfter}ms`, '--cd-axes': `${AXES_MS}ms` } as CSSProperties;
}

/**
 * root 안의 차트 그림에 효과 표시를 붙입니다. 효과가 모두 끝나면 표시를 떼고, 돌려준 함수를 부르면 바로 멈춥니다.
 * startMs: 지금부터 몇 ms 뒤에 좌표계부터 나타나기 시작할지
 */
export function startChartDraw(root: HTMLElement | SVGElement, startMs: number): () => void {
  root.classList.remove('chart-hold');
  // 기기에서 '동작 줄이기'를 켰으면 움직이지 않습니다.
  if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return () => {};

  // --cd-at = 이 부분이 움직이기 시작할 때 (지금부터 ms): 좌표계를 기다리는 시간 + 차트 안에서의 순서
  // --cd-dur = 움직이는 데 걸리는 시간
  const mark = (element: Element, effect: string, at: number, duration: number, vars: Vars = {}) => {
    element.classList.add(effect);
    const { style } = element as HTMLElement | SVGElement;
    style.setProperty('--cd-at', `${Math.round(startMs + at)}ms`);
    style.setProperty('--cd-dur', `${duration}ms`);
    for (const [name, value] of Object.entries(vars)) style.setProperty(name, value);
  };

  let end = AXES_MS;
  let series = 0;
  /** 다음 항목의 시작 시각: 좌표계가 거의 다 보일 때부터, 항목마다 조금씩 늦게 */
  const next = () => AXES_MS * 0.6 + series++ * SERIES_GAP;

  // 항목 하나를 그리고, 다 그려지는 시각을 기록합니다.
  const play = ({ bars = [], grow, lines = [], fills = [], dots = [], labels = [] }: Series, start: number) => {
    let last = start;
    const barSpan = Math.min(SPREAD_MS, (bars.length - 1) * STEP_MS);
    bars.forEach((bar, index) => {
      const vars = grow ? grow(index) : growVars(false, true);
      if (!vars) return;
      const at = along(start, index, bars.length, barSpan);
      mark(bar, 'cd-grow', at, BAR_MS, vars);
      last = Math.max(last, at + BAR_MS);
    });
    // 선은 길이를 재서, 그 길이만큼 왼쪽부터 그어지게 합니다.
    let drewLine = false;
    for (const line of lines) {
      const length = (line as SVGGeometryElement).getTotalLength?.() ?? 0;
      if (!(length > 0)) continue;
      mark(line, 'cd-line', start, LINE_MS, { '--cd-len': String(Math.ceil(length) + 2) });
      drewLine = true;
      last = Math.max(last, start + LINE_MS);
    }
    // 점은 선이 지나갈 때 찍힙니다. (선이 없으면 차례로)
    const span = drewLine ? LINE_MS * 0.95 : Math.max(0, Math.min(SPREAD_MS, (dots.length - 1) * STEP_MS));
    for (const fill of fills) {
      mark(fill, 'cd-fade', start + span * 0.4, FADE_MS);
      last = Math.max(last, start + span * 0.4 + FADE_MS);
    }
    dots.forEach((dot, index) => {
      const at = along(start, index, dots.length, span);
      mark(dot, 'cd-dot', at, DOT_MS);
      last = Math.max(last, at + DOT_MS);
    });
    // 숫자 글씨는 그림이 다 그려지면 한꺼번에
    for (const label of labels) mark(label, 'cd-label', last, LABEL_MS);
    end = Math.max(end, last);
  };

  // 1) 막대 (세로 · 가로 막대, 폭포 · 깔때기 차트): 기준선(0)에서 값 쪽으로 자랍니다.
  for (const trace of all(root, '.cartesianlayer :is(.barlayer, .waterfalllayer, .funnellayer) .trace')) {
    const horizontal = datumOf<TraceDatum>(trace)?.[0]?.trace?.orientation === 'h';
    const points = all(trace, '.points > .point');
    play({
      bars: points.map((point) => point.querySelector(':scope > path') ?? point),
      grow: (index) => {
        const value = datumOf<BarDatum>(points[index]);
        if (value?.isBlank) return null;
        return growVars(horizontal, value?.s0 === undefined || value.s1 === undefined || value.s1 >= value.s0);
      },
      labels: all(trace, '.bartext'),
    }, next());
  }

  // 2) 선 · 영역 · 점 (꺾은선, 영역, 점 그림, 레이더): 선이 그어지고 선이 지나가면 점이 찍힙니다.
  for (const trace of all(root, '.scatterlayer .trace')) {
    play({ lines: all(trace, '.js-line'), fills: all(trace, '.js-fill'), dots: all(trace, '.points > .point'), labels: all(trace, '.textpoint') }, next());
  }

  // 3) 원 · 도넛: 살짝 돌며 커지고, 조각 글씨는 그 뒤에
  for (const trace of all(root, '.pielayer .trace')) {
    const start = next();
    mark(trace, 'cd-pie', start, PIE_MS);
    for (const label of all(trace, '.slicetext')) mark(label, 'cd-label', start + PIE_MS, LABEL_MS);
    end = Math.max(end, start + PIE_MS);
  }

  // 4) 지도 (시도 · 시군구): 지역이 잇달아 칠해집니다.
  const regions = all(root, '.choroplethlayer path');
  if (regions.length > 0) {
    const start = next();
    regions.forEach((region, index) => mark(region, 'cd-fade', along(start, index, regions.length, SPREAD_MS), FADE_MS));
    end = Math.max(end, start + SPREAD_MS + FADE_MS);
  }

  // 5) 그 밖의 그림 (칸 지도 · 히트맵 · 트리맵 · 상자 그림 등): 서서히 나타납니다.
  // (Plotly 는 쓰지 않는 종류의 칸도 빈 묶음으로 만들어 두므로, 안에 그림이 있는 것만)
  const others = all(root, '.cartesianlayer :is(.imagelayer, .heatmaplayer, .contourlayer, .boxlayer, .violinlayer, .ohlclayer), .polarlayer .barlayer, :is(.treemaplayer, .sunburstlayer, .iciclelayer, .funnelarealayer) > *, .scattergeolayer')
    .filter((layer) => layer.childElementCount > 0);
  if (others.length > 0) {
    const start = next();
    others.forEach((layer) => mark(layer, 'cd-fade', start, FADE_MS));
    end = Math.max(end, start + FADE_MS);
  }

  // 6) 시안 차트 (백엔드 그림이 없을 때 그리는 예시 SVG, StatChart): 항목(sc-series)마다 같은 방식으로
  for (const group of all(root, '.sc-series')) {
    play({ bars: all(group, '.sc-bar'), lines: all(group, '.sc-line'), fills: all(group, '.sc-area'), dots: all(group, '.sc-dot'), labels: all(group, '.sc-label') }, next());
  }
  for (const arc of all(root, '.sc-arc')) {
    const length = Number.parseFloat(arc.getAttribute('stroke-dasharray') ?? '');
    if (!(length > 0)) continue;
    const start = next();
    mark(arc, 'cd-arc', start, PIE_MS, { '--cd-len': String(length) });
    end = Math.max(end, start + PIE_MS);
  }

  // 7) 그림 위 글씨 (도넛 가운데 합계 등): 맨 마지막에
  all(root, '.annotation').forEach((note) => mark(note, 'cd-label', end, LABEL_MS));

  root.style.setProperty('--cd-start', `${Math.round(startMs)}ms`);
  root.style.setProperty('--cd-axes', `${AXES_MS}ms`);
  root.classList.add('chart-draw');

  // 걸어 둔 움직임이 모두 끝나면 표시를 뗍니다. (motion.css 가 없는 화면에서는 바로 뗍니다)
  let stopped = false;
  const stop = () => {
    if (stopped) return;
    stopped = true;
    root.classList.remove('chart-draw');
  };
  void Promise.all(root.getAnimations({ subtree: true }).map((animation) => animation.finished)).then(stop, stop);
  return stop;
}

/**
 * 시안 SVG 차트(StatChart)용: 화면에 처음 그리기 직전에 효과 표시를 붙입니다.
 * (그린 뒤에 붙이면 다 그려진 모습이 한 번 비쳤다가 사라집니다)
 */
export function useChartDraw(ref: RefObject<SVGSVGElement | null>, drawAfter: number | undefined) {
  useLayoutEffect(() => {
    const svg = ref.current;
    if (!svg || drawAfter === undefined) return;
    return startChartDraw(svg, drawAfter);
  }, [ref, drawAfter]);
}
