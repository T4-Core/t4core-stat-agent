// [MOVED] pages/ResultPage.tsx 의 답변 카드 — 결과 페이지와 멀티턴 답변 턴이 함께 쓴다 (KOS-70)
import { useState, type ReactNode } from 'react';
import answerIcon from '../../assets/figma/answer-icon.svg';
import bulb from '../../assets/figma/bulb.svg';
import copyButton from '../../assets/figma/copy-button.svg';
import type { ResultView } from '../../data/types';

export function AnswerBody({ view }: { view: ResultView }) {
  return (
    <div className={view.live ? 'answer-scroll' : 'answer-plain'}>
      <div className="answer-paragraphs">
        {view.paragraphs.map((paragraph, paragraphIndex) => (
          <p key={paragraphIndex}>
            {paragraph.parts.map((part, index) => <span key={index} className={part.tone ?? undefined}>{part.text}</span>)}
            {paragraph.marker !== undefined && <i className="answer-marker">{paragraph.marker}</i>}
          </p>
        ))}
      </div>
      {view.summary.length > 0 && (
        <section className="key-summary">
          <h3><img src={bulb} alt="" width={18} height={18} />핵심 요약</h3>
          {view.summary.map((row, index) => <div key={`${row.label}-${index}`}><span>{row.label}</span><b>{row.value}</b></div>)}
        </section>
      )}
      {((view.caveats?.length ?? 0) > 0 || (view.notices?.length ?? 0) > 0) && (
        <section className="answer-caveats">
          <h3>주의사항</h3>
          <ul>{[...(view.notices ?? []), ...(view.caveats ?? [])].map((item) => <li key={item}>{item}</li>)}</ul>
        </section>
      )}
    </div>
  );
}

type Props = {
  view: ResultView;
  className?: string;
  /** 복사 버튼 뒤에 둘 머리 버튼 (결과 페이지 '한번에': 크게 보기) */
  actions?: ReactNode;
  /** 본문 아래 (결과 페이지: 사용한 통계표 링크) */
  children?: ReactNode;
};

export function AnswerCard({ view, className = 'answer-card', actions, children }: Props) {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(view.plainAnswer);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      setCopied(false);
    }
  };
  const copyLabel = copied ? '복사됨' : '답변 복사';
  return (
    <section className={`result-card ${className}`}>
      <header className="card-head">
        <img src={answerIcon} alt="" width={34} height={34} />
        <h2>답변</h2>
        <span className="grow" />
        <button type="button" className="icon-button" aria-label={copyLabel} title={copyLabel} onClick={copy}><img src={copyButton} alt="" width={32} height={32} /></button>
        {actions}
      </header>
      <AnswerBody view={view} />
      {children}
    </section>
  );
}
