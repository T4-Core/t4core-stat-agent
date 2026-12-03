// [NEW] 처리 과정: 단계별 진행 상태와 입출력 요약 (KOS-63 §16)
//   전송 중에는 펼친 채 1초마다 갱신, 끝난 턴은 "처리 과정 (N단계 · T초)" 로 접어 두고 펼쳐 봅니다
import { useEffect, useState } from 'react';
import type { ProgressStep } from '../../api/conversation';

const MARK: Record<ProgressStep['status'], string> = { done: '✓', running: '▸', skipped: '–', error: '✕' };

function seconds(ms: number | null | undefined) {
  return ms == null ? '' : `${(ms / 1000).toFixed(1)}초`;
}

function useNow(active: boolean) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    if (!active) return;
    const timer = window.setInterval(() => setNow(Date.now()), 500);
    return () => window.clearInterval(timer);
  }, [active]);
  return now;
}

function Value({ value }: { value: unknown }) {
  if (value == null || value === '') return <span className="muted">없음</span>;
  if (Array.isArray(value)) return <>{value.length ? value.map((v) => (typeof v === 'object' ? JSON.stringify(v) : String(v))).join(' · ') : <span className="muted">없음</span>}</>;
  if (typeof value === 'object') return <code>{JSON.stringify(value)}</code>;
  return <>{String(value)}</>;
}

function Step({ step, now }: { step: ProgressStep; now: number }) {
  const [open, setOpen] = useState(false);
  const elapsed = step.status === 'running' ? now - step.started_at * 1000 : step.elapsed_ms;
  const rows = Object.entries(step.summary ?? {});
  return (
    <li className={`chat-step ${step.status}`}>
      <button type="button" className="chat-step-head" onClick={() => setOpen((v) => !v)} disabled={!rows.length}
        aria-expanded={open}>
        <span className="mark">{MARK[step.status]}</span>
        <b>{step.label}</b>
        <small>{step.status === 'skipped' ? '생략' : seconds(elapsed)}</small>
        {rows.length > 0 && <span className="chev">{open ? '▾' : '▸'}</span>}
      </button>
      {open && rows.length > 0 && (
        <dl className="chat-step-body">
          {rows.map(([k, v]) => (
            <div key={k}><dt>{k}</dt><dd><Value value={v} /></dd></div>
          ))}
        </dl>
      )}
    </li>
  );
}

export function ProgressSteps({ steps, live }: { steps: ProgressStep[]; live: boolean }) {
  const [open, setOpen] = useState(false);
  const now = useNow(live);
  if (!steps.length) return live ? <p className="chat-wait">요청을 보내고 있어요…</p> : null;
  const total = steps.reduce((sum, s) => sum + (s.elapsed_ms ?? 0), 0);
  const list = <ol className="chat-steps">{steps.map((s, i) => <Step key={`${s.key}-${i}`} step={s} now={now} />)}</ol>;
  if (live) return <div className="chat-progress live">{list}</div>;
  return (
    <div className="chat-progress">
      <button type="button" className="chat-progress-toggle" onClick={() => setOpen((v) => !v)} aria-expanded={open}>
        처리 과정 ({steps.length}단계 · {seconds(total)}) {open ? '▾' : '▸'}
      </button>
      {open && list}
    </div>
  );
}
