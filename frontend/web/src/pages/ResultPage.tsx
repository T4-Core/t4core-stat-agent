// 4. Result: 차트 한 개씩 / 한번에 보기, 답변, 크게 보기
// [MOVED] '한 개씩' 시각화 카드와 답변 카드는 components/result/ 로 옮겼다 (KOS-70, 멀티턴 답변 턴과 공용)
import { useEffect, useRef, useState, type FormEvent } from 'react';
import { Link, Navigate, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import bubbleTailless from '../assets/figma/chevron-right.svg';
import expandButton from '../assets/figma/expand-button.svg';
import moreButton from '../assets/figma/more-button.svg';
import send from '../assets/figma/send-button-round.svg';
import tableIcon from '../assets/figma/table.svg';
import vizIcon from '../assets/figma/viz-icon.svg';
import { Character } from '../character';
import { Frame, QueryPill } from '../components/Layout';
import { badgeStyle } from '../components/chartColors';
import { AFTER_PAGE_ENTER } from '../components/chartMotion';
import { ResultDetailModal } from '../components/ResultDetailModal';
import { AnswerCard } from '../components/result/AnswerCard';
import { unitLine, VizCard } from '../components/result/VizCard';
import { StatChart } from '../components/StatChart';
import { chartCountForSuggestion } from '../data/examples';
import type { ChartSpec } from '../data/types';
import { useRunView } from '../store/agent';
import { createRun, routeForRun, useRun } from '../store/history';

const SUGGESTIONS = ['시도별로 나눠서 보여줘', '연령대별로는 어때?', '전체 가구 중 비율은?'];

type MiniProps = { chart: ChartSpec; width: number; height: number; compact: boolean };

// [CHANGED 12-08] 결과 페이지의 차트는 카드가 떠오른 뒤(AFTER_PAGE_ENTER) 좌표계부터 그려집니다 (components/chartMotion.ts)
function MiniChartCard({ chart, width, height, compact }: MiniProps) {
  const isCombo = chart.kind === 'combo' && !chart.figure;
  return (
    <article className={compact ? 'mini-chart-card compact' : 'mini-chart-card'}>
      <h3 title={chart.title}><span className="no-badge" style={badgeStyle(chart)}>{chart.no}</span><b className="mini-chart-title">{chart.title}</b></h3>
      <p>{isCombo ? '단위: 만 가구 · % · 2015~2020년' : unitLine(chart)}</p>
      {isCombo && (
        <div className="combo-legend">
          <span><i className="bar" style={chart.sourceColors ? { background: chart.sourceColors[0] } : undefined} />1인 가구 수 (만 가구, 왼쪽)</span>
          <span><i className="line" style={chart.sourceColors ? { background: chart.sourceColors[1] } : undefined} />1인 가구 비율 (%, 오른쪽)</span>
        </div>
      )}
      <StatChart chart={chart} width={width} height={height} scale={compact ? 0.72 : 1} drawAfter={AFTER_PAGE_ENTER} />
      <footer>
        <span>{isCombo ? `${chart.summary} · 27.2% → 31.7%` : chart.summary}</span>
        <em>{isCombo ? `${chart.delta} · +4.5%p` : chart.delta}</em>
      </footer>
    </article>
  );
}

function ViewToggle({ mode, onChange }: { mode: 'one' | 'all'; onChange: (mode: 'one' | 'all') => void }) {
  return (
    <div className="segment result-segment" role="group" aria-label="차트 보기 방식">
      <button type="button" className={mode === 'one' ? 'on' : ''} aria-pressed={mode === 'one'} onClick={() => onChange('one')}>한 개씩</button>
      <button type="button" className={mode === 'all' ? 'on' : ''} aria-pressed={mode === 'all'} onClick={() => onChange('all')}>한번에</button>
    </div>
  );
}

export function ResultPage() {
  const { id } = useParams();
  const run = useRun(id);
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const [mode, setMode] = useState<'one' | 'all'>('one');
  const [chartIndex, setChartIndex] = useState(0);
  const [detail, setDetail] = useState(false);
  const [followUp, setFollowUp] = useState('');
  const inputRef = useRef<HTMLInputElement>(null);
  const { view, loading } = useRunView(run);

  useEffect(() => {
    if (params.get('focus') === '1') inputRef.current?.focus();
  }, [params]);

  if (!run) return <Navigate to="/" replace />;
  if (run.status !== 'done') return <Navigate to={routeForRun(run)} replace />;
  if (loading) return <Frame variant="result"><span /></Frame>;
  if (!view) return <Navigate to="/history" replace />;

  const ask = (question: string, chartCount = 2) => {
    const text = question.trim();
    if (!text) return;
    const next = createRun({ question: text, requestQuestion: `${run.requestQuestion ?? run.question} ${text}`, tags: run.tags, chartCount, needsSelection: false });
    navigate(`/generating/${next.id}`);
  };
  const submit = (event: FormEvent) => {
    event.preventDefault();
    ask(followUp);
  };
  const total = view.charts.length;
  const pillTags = run.tags.slice(0, 3);
  // 시안처럼 왼쪽 열에 1·2, 오른쪽 열에 3·4 차트가 오도록 배치합니다.
  const gridCharts = total >= 4 ? [view.charts[0], view.charts[2], view.charts[1], view.charts[3], ...view.charts.slice(4)] : view.charts;

  return (
    <Frame variant={mode === 'one' ? 'result' : 'wide'}>
      <QueryPill className={mode === 'one' ? 'result-pill enter' : 'wide-pill enter'} question={run.question} tags={pillTags} />

      {mode === 'one' ? (
        <>
          <VizCard view={view} className="viz-card enter" animated chartIndex={chartIndex} onChartIndex={setChartIndex} actions={<>
            {total > 1 && <ViewToggle mode={mode} onChange={setMode} />}
            {total > 0 && <button type="button" className="icon-button" aria-label="차트 크게 보기" onClick={() => setDetail(true)}><img src={expandButton} alt="" width={32} height={32} /></button>}
          </>} />

          <Character className="result-sloth enter" size="L" motion="success" />

          <AnswerCard view={view} className="answer-card enter">
            {(!view.live || (view.details?.length ?? 0) > 0) && (
              <Link className="table-link" to={`/result/${run.id}/tables/1`}>
                <img src={tableIcon} alt="" width={16} height={16} />
                <span>사용한 통계표 자세히 보기</span>
                <img src={bubbleTailless} alt="" width={16} height={16} />
              </Link>
            )}
          </AnswerCard>
        </>
      ) : (
        <>
          <section className="result-card wide-card enter">
            <header className="card-head">
              <img src={vizIcon} alt="" width={34} height={34} />
              <h2>시각화</h2>
              {total > 0 && <span className="count-chip">{total}개</span>}
              <span className="grow" />
              {total > 1 && <ViewToggle mode={mode} onChange={setMode} />}
            </header>
            <div className={`wide-grid count-${Math.min(total, 5)}`}>
              {gridCharts.map((item) => {
                const tall = total === 3 && item.no === 3;
                const large = total === 2;
                return (
                  <div className={tall ? 'grid-tall' : ''} key={item.id}>
                    <MiniChartCard chart={item} compact={!large && !tall} width={large || tall ? 360 : total > 4 ? 346 : 358} height={large ? 310 : tall ? 310 : 143} />
                  </div>
                );
              })}
            </div>
            <footer className="card-foot"><span>{view.source}</span><a href={view.sourceUrl ?? 'https://kosis.kr'} target="_blank" rel="noreferrer">KOSIS에서 보기 ›</a></footer>
          </section>

          <Character className="wide-sloth enter" size="S" motion="success" />
          <div className="wide-bubble enter-pop">
            <p>차트 {total}개를 나란히 놓았어요.</p>
            <p>오른쪽 위 버튼을 누르면 원래 크기로 돌아가요.</p>
          </div>

          <AnswerCard view={view} className="wide-answer enter"
            actions={<button type="button" className="icon-button" aria-label="차트 크게 보기" onClick={() => setDetail(true)}><img src={moreButton} alt="" width={32} height={32} /></button>} />
        </>
      )}

      <div className="suggestions enter">
        {SUGGESTIONS.map((label) => <button type="button" key={label} onClick={() => ask(label, chartCountForSuggestion(label))}>{label}</button>)}
      </div>
      <form className="followup enter" onSubmit={submit}>
        <input ref={inputRef} value={followUp} placeholder="이어서 물어보세요…" aria-label="이어서 질문" onChange={(event) => setFollowUp(event.target.value)} />
        <button type="submit" aria-label="질문 보내기"><img src={send} alt="" width={44} height={44} /></button>
      </form>

      {detail && <ResultDetailModal runId={run.id} view={view} title={run.question} onClose={() => setDetail(false)} />}
    </Frame>
  );
}
