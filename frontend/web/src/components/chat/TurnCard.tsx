// [NEW] 멀티턴 페이지의 턴 하나: 사용자 입력 → 이해한 질문 → 답변 / 되묻기 / 표 선택 / 확인 (KOS-63)
// [CHANGED KOS-70] 이전: 말풍선 + 흰 상자(첫 차트·첫 표만) — 질문 알약 · 생성 중 화면 · 결과 페이지 카드 2열로 기존 흐름과 같은 모양
import { useMemo, useState, type ReactNode } from 'react';
import { toChoices, toClarifications, toResultView } from '../../api/adapters';
import { conversationOf } from '../../api/conversation';
import { Character, type CharacterMotion } from '../../character';
import type { SendInput, Turn } from '../../store/conversations';
import { QueryPill } from '../Layout';
import { AnswerCard } from '../result/AnswerCard';
import { VizCard } from '../result/VizCard';
import { GeneratingTurn } from './GeneratingTurn';
import { ProgressSteps } from './ProgressSteps';

// [CHANGED] 이전: NEW '새로 검색' · REFILTER '조건만 바꿔 다시 계산' · RECHART '같은 자료로 차트만 변경' · CLARIFY '확인 필요' ·
// COMPUTE '직전 답변의 값으로 계산' · REPHRASE '직전 답변을 다시 정리'
const ACTION_LABEL: Record<string, string> = {
  NEW: '새 통계 조회하기', REFILTER: '조회 조건 바꾸기', RECHART: '차트 모양 바꾸기', CLARIFY: '확인 요청하기',
  COMPUTE: '이전 답변 값으로 계산하기', REPHRASE: '이전 답변 다시 정리하기',
};
const RESUME_LABEL = '대기 중인 작업 이어가기';

// [NEW] 버튼·표 선택·조건 보충으로 이어간 턴은 대기 중이던 작업을 이어간 것으로 표시
function badgeOf(turn: Turn, action: string) {
  const name = ACTION_LABEL[action] ?? action;
  return turn.kind === 'ask' ? name : `${RESUME_LABEL} · ${name}`;
}

type Props = { turn: Turn; active: boolean; onSend: (input: SendInput) => void };

export function TurnCard({ turn, active, onSend }: Props) {
  const response = turn.response;
  const cv = conversationOf(response);
  return (
    <article className="chat-turn">
      <QueryPill className="chat-pill" question={turn.question} />
      {turn.status === 'sending' && <GeneratingTurn steps={turn.progress ?? []} />}
      {turn.status === 'error' && <NoticeCard motion="error" title="답변을 만들지 못했어요"><p className="chat-error">{turn.error}</p></NoticeCard>}
      {response && (
        <>
          <Body turn={turn} active={active} onSend={onSend} />
          {/* [CHANGED KOS-70] 이전: 답변 위 · 아래에 나눠 표시 — 카드 아래 한 줄로 모으고 처리 과정은 접어 둔다 */}
          <div className="chat-meta-row">
            {cv && (
              <p className="chat-meta">
                {cv.action && <span className="chat-badge">{badgeOf(turn, cv.action)}</span>}
                {cv.completed_question && cv.completed_question !== turn.question && <>이렇게 이해했어요: <b>{cv.completed_question}</b></>}
              </p>
            )}
            {!!cv?.refs?.length && (
              <p className="chat-meta">사용한 값: {cv.refs.map((r) => `${r.label} ${r.display}`).join(' · ')}</p>
            )}
            {!!cv?.progress?.length && <ProgressSteps steps={cv.progress} live={false} />}
            {cv?.commit_status === 'unconfirmed' && (
              <p className="chat-warn">이 결과는 저장이 확정되지 않아 다음 질문은 새 채팅방에서 시작해요.</p>
            )}
          </div>
        </>
      )}
    </article>
  );
}

// [NEW KOS-70] 되묻기·표 선택·확인·오류: 결과 카드와 같은 틀 + 나무늘보
function NoticeCard({ motion, title, children }: { motion: CharacterMotion; title: string; children: ReactNode }) {
  return (
    <section className="result-card chat-notice">
      <Character className="chat-notice-sloth" size="S" motion={motion} />
      <div className="chat-notice-body">
        <header className="card-head"><h2>{title}</h2></header>
        {children}
      </div>
    </section>
  );
}

function Body({ turn, active, onSend }: Props) {
  const response = turn.response!;
  const cv = conversationOf(response);
  // [NEW] 선택지·확인 대기 없는 안내 (예: 병합에 필요한 값을 찾지 못함) — 문구만 보이고 이어갈 버튼은 두지 않는다
  if (response.status === 'needs_clarification' && cv?.confirm?.kind === 'choice' && !cv.confirm.options.length && !cv.pending_id) {
    return <NoticeCard motion="asking" title="안내"><div className="chat-ask"><p>{cv.confirm.question}</p></div></NoticeCard>;
  }
  if (response.status === 'needs_clarification' && cv?.confirm?.kind === 'choice') {
    return (
      <NoticeCard motion="asking" title="확인이 필요해요">
      <div className="chat-ask">
        <p>{cv.confirm.question}</p>
        <div className="chat-options">
          {cv.confirm.options.map((o) => (
            <button key={o.id} type="button" disabled={!active}
              onClick={() => onSend({ question: response.question, label: o.label, kind: 'confirm', confirm: o.id })}>{o.label}</button>
          ))}
          <button type="button" className="ghost" disabled={!active}
            onClick={() => onSend({ question: response.question, label: '그만두기', kind: 'confirm', confirm: 'cancel' })}>그만두기</button>
        </div>
      </div>
      </NoticeCard>
    );
  }
  if (response.status === 'needs_clarification') return <NoticeCard motion="asking" title="조건을 알려 주세요"><Clarify turn={turn} active={active} onSend={onSend} /></NoticeCard>;
  if (response.status === 'needs_selection') return <NoticeCard motion="judging" title="통계표를 골라 주세요"><Select turn={turn} active={active} onSend={onSend} /></NoticeCard>;
  return <Answer turn={turn} />;
}

function Answer({ turn }: { turn: Turn }) {
  const view = useMemo(() => toResultView([turn.response!]), [turn.response]);
  const [chartIndex, setChartIndex] = useState(0);
  return (
    <div className="chat-answer">
      <VizCard view={view} chartIndex={chartIndex} onChartIndex={setChartIndex} className="chat-viz" chartWidth={456} />
      <AnswerCard view={view} className="chat-answer-card" />
    </div>
  );
}

function Clarify({ turn, active, onSend }: Props) {
  const response = turn.response!;
  const groups = useMemo(() => toClarifications(response), [response]);
  const [picked, setPicked] = useState<Record<string, string[]>>({});
  // [CHANGED] 이전: groups.every(...) 만 — 보충할 조건이 없으면 빈 목록이라 true 가 되어 버튼이 켜졌다
  const complete = groups.length > 0 && groups.every((g) => picked[g.slot]?.length);
  if (!groups.length) {
    const notes = (response.notes ?? []).filter((n) => n.startsWith('[대화]')).map((n) => n.replace(/^\[대화\]\s*/, ''));
    return <div className="chat-ask"><p>{notes[0] ?? '더 진행할 수 없어요. 질문을 다시 입력해 주세요.'}</p></div>;
  }
  const toggle = (slot: string, value: string, multi: boolean) => setPicked((cur) => {
    const has = cur[slot]?.includes(value);
    const next = multi ? (has ? cur[slot].filter((v) => v !== value) : [...(cur[slot] ?? []), value]) : [value];
    return { ...cur, [slot]: next };
  });
  return (
    <div className="chat-ask">
      <p>{groups.map((g) => g.slot).join('·')}을 알려 주세요. 아래에서 고르거나 입력창에 직접 적어도 돼요.</p>
      {groups.map((g) => (
        <div key={g.slot} className="chat-group">
          <small>{g.slot}</small>
          <div className="chat-options">
            {g.options.slice(0, 12).map((o) => (
              <button key={o.id} type="button" disabled={!active}
                className={picked[g.slot]?.includes(o.value) ? 'on' : undefined}
                onClick={() => toggle(g.slot, o.value, g.multi)}>{o.label}</button>
            ))}
          </div>
        </div>
      ))}
      <button type="button" className="chat-submit" disabled={!active || !complete}
        onClick={() => onSend({ question: response.question, kind: 'clarify', selections: picked,
          label: Object.values(picked).flat().join(', ') })}>이 조건으로 검색</button>
    </div>
  );
}

function Select({ turn, active, onSend }: Props) {
  const response = turn.response!;
  const groups = useMemo(() => toChoices(response), [response]);
  const cards = groups[0] ?? [];
  return (
    <div className="chat-ask">
      <p>비슷한 통계표가 {cards.length}개 있어요. 어떤 표로 볼까요?</p>
      <div className="chat-choices">
        {cards.map((card) => (
          <div key={card.optionId} className="chat-choice">
            <b>{card.name}</b>
            <small>{card.badge}{card.org && ` · ${card.org}`}</small>
            <span>{card.valueLabel}: {card.value}{card.unit && ` ${card.unit}`}</span>
            <button type="button" disabled={!active}
              onClick={() => onSend({ question: response.question, kind: 'select', label: card.name,
                view_selections: groups.map((g, i) => ({ selection_token: (i === 0 ? card : g[0]).token,
                  option_id: (i === 0 ? card : g[0]).optionId })) })}>이 통계표로 보기</button>
          </div>
        ))}
      </div>
      {cards.length >= 2 && groups.length === 1 && (
        <button type="button" className="chat-submit" disabled={!active}
          onClick={() => onSend({ question: response.question, kind: 'compare', label: '둘 다 비교',
            compare: cards.slice(0, 2).map((c) => ({ selection_token: c.token, option_id: c.optionId })) })}>둘 다 비교해서 보기</button>
      )}
    </div>
  );
}
