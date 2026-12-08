// [MOVED] pages/ResultPage.tsx 의 '한 개씩' 시각화 카드 — 결과 페이지와 멀티턴 답변 턴이 함께 쓴다 (KOS-70)
// 보던 차트 번호는 부모가 가진다: 결과 페이지는 '한번에'로 바꿨다 돌아와도 같은 차트를 보여 줘야 한다
import { useEffect, useRef, useState, type ReactNode } from 'react';
import next from '../../assets/figma/next-button.svg';
import prev from '../../assets/figma/prev-button.svg';
import vizIcon from '../../assets/figma/viz-icon.svg';
import type { ChartSpec, ResultView } from '../../data/types';
import { badgeStyle } from '../chartColors';
import { AFTER_PAGE_ENTER } from '../chartMotion';
import { ChartSlide } from '../ChartSlide';
import { EvidenceTable } from '../EvidenceTable';
import { StatChart } from '../StatChart';

export function unitLine(chart: ChartSpec) {
  const period = chart.figure ? chart.period : chart.period ?? '2015~2020년';
  return [chart.unit ? `단위: ${chart.unit}` : '', period ? `${period}${period.endsWith('년') ? '' : '년'}` : ''].filter(Boolean).join(' · ');
}

export function NoChartPanel({ view }: { view: ResultView }) {
  const table = view.tables?.find((item) => item.kind === 'view') ?? view.tables?.[0];
  return (
    <div className="no-chart">
      <p>이 답변은 차트 없이 표로 정리했어요.</p>
      {table && <EvidenceTable table={table} />}
    </div>
  );
}

type Props = {
  view: ResultView;
  chartIndex: number;
  onChartIndex: (index: number) => void;
  className?: string;
  /** 카드 머리 오른쪽 버튼 (결과 페이지: 보기 방식 전환 · 크게 보기) */
  actions?: ReactNode;
  chartWidth?: number;
  chartHeight?: number;
  /** [NEW 12-08] 결과 페이지 전용 움직임을 켭니다: 차트가 그려지는 효과 + 넘길 때 옆으로 미끄러지는 효과. 멀티턴 답변 턴은 켜지 않아 그대로 */
  animated?: boolean;
};

export function VizCard({ view, chartIndex, onChartIndex, className = 'viz-card', actions, chartWidth = 424, chartHeight = 275, animated = false }: Props) {
  const tabsRef = useRef<HTMLDivElement>(null);
  const total = view.charts.length;
  const chart = view.charts[Math.min(chartIndex, total - 1)];
  // [NEW 12-08] 처음 차트는 카드가 떠오른 뒤에, 넘겨서 들어온 차트는 들어오자마자 그리기 시작합니다.
  const [navigated, setNavigated] = useState(false);
  const drawAfter = !animated ? undefined : navigated ? 0 : AFTER_PAGE_ENTER;
  const go = (index: number) => {
    if (animated) setNavigated(true);
    onChartIndex(index);
  };
  const chartBody = chart ? (
    <>
      <h3 className="chart-heading">{chart.heading}</h3>
      <p className="chart-unit">{unitLine(chart)}</p>
      <StatChart chart={chart} width={chartWidth} height={chartHeight} drawAfter={drawAfter} />
    </>
  ) : null;

  // 차트 탭이 넘칠 때 지금 보는 차트의 탭이 가운데 오도록 가로로 스크롤합니다.
  useEffect(() => {
    const box = tabsRef.current;
    const tab = box?.children[chartIndex] as HTMLElement | undefined;
    if (!box || !tab || box.scrollWidth <= box.clientWidth) return;
    box.scrollTo({ left: tab.offsetLeft - (box.clientWidth - tab.offsetWidth) / 2, behavior: 'smooth' });
  }, [chartIndex, view]);

  return (
    <section className={`result-card ${className}`}>
      <header className="card-head">
        <img src={vizIcon} alt="" width={34} height={34} />
        <h2>시각화</h2>
        {total > 0 && <span className="count-chip">{total}개</span>}
        <span className="grow" />
        {actions}
      </header>
      {total > 0 ? <>
      <div
        ref={tabsRef}
        className={total > 2 ? 'chart-tabs scroll' : 'chart-tabs'}
        role="tablist"
        onWheel={(event) => { if (Math.abs(event.deltaY) > Math.abs(event.deltaX)) event.currentTarget.scrollLeft += event.deltaY; }}
      >
        {view.charts.map((item, index) => (
          <button type="button" role="tab" key={item.id} title={item.title} aria-selected={chartIndex === index} className={chartIndex === index ? 'chart-tab on' : 'chart-tab'} onClick={() => go(index)}>
            <span style={badgeStyle(item)}>{item.no}</span><b>{item.title}</b>
          </button>
        ))}
      </div>
      {animated ? <ChartSlide slideKey={chart.id} index={chartIndex}>{chartBody}</ChartSlide> : chartBody}
      <div className={animated ? 'pager result-pager pager-motion' : 'pager result-pager'}>
        <button type="button" aria-label="이전 차트" disabled={chartIndex === 0} onClick={() => go(chartIndex - 1)}><img src={prev} alt="" width={30} height={30} /></button>
        <span className="pager-dots" aria-hidden="true">{view.charts.map((item, index) => <i key={item.id} className={index === chartIndex ? 'on' : ''} />)}</span>
        <span className="pager-text">{chartIndex + 1} / {total}</span>
        <button type="button" aria-label="다음 차트" disabled={chartIndex >= total - 1} onClick={() => go(chartIndex + 1)}><img src={next} alt="" width={30} height={30} /></button>
      </div>
      </> : <NoChartPanel view={view} />}
      <footer className="card-foot"><span>{view.source}</span><a href={view.sourceUrl ?? 'https://kosis.kr'} target="_blank" rel="noreferrer">KOSIS에서 보기 ›</a></footer>
    </section>
  );
}
