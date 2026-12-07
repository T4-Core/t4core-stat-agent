// [NEW] 멀티턴 페이지의 턴 하나: 사용자 입력 → 이해한 질문 → 답변 / 되묻기 / 표 선택 / 확인 (KOS-63)
import { useMemo, useState } from 'react';
import { toChoices, toClarifications, toResultView } from '../../api/adapters';
import { conversationOf } from '../../api/conversation';
import type { SendInput, Turn } from '../../store/conversations';
import { EvidenceTable } from '../EvidenceTable';
import { StatChart } from '../StatChart';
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
      <p className="chat-user">{turn.question}</p>
      {turn.status === 'sending' && <ProgressSteps steps={turn.progress ?? []} live />}
      {turn.status === 'error' && <p className="chat-error">{turn.error}</p>}
      {response && (
        <div className="chat-bot">
          {!!cv?.progress?.length && <ProgressSteps steps={cv.progress} live={false} />}
          {cv && (
            <p className="chat-meta">
              {cv.action && <span className="chat-badge">{badgeOf(turn, cv.action)}</span>}
              {cv.completed_question && cv.completed_question !== turn.question && <>이렇게 이해했어요: <b>{cv.completed_question}</b></>}
            </p>
          )}
          <Body turn={turn} active={active} onSend={onSend} />
          {!!cv?.refs?.length && (
            <p className="chat-meta">사용한 값: {cv.refs.map((r) => `${r.label} ${r.display}`).join(' · ')}</p>
          )}
          {cv?.commit_status === 'unconfirmed' && (
            <p className="chat-warn">이 결과는 저장이 확정되지 않아 다음 질문은 새 채팅방에서 시작해요.</p>
          )}
        </div>
      )}
    </article>
  );
}

function Body({ turn, active, onSend }: Props) {
  const response = turn.response!;
  const cv = conversationOf(response);
  // [NEW] 선택지·확인 대기 없는 안내 (예: 병합에 필요한 값을 찾지 못함) — 문구만 보이고 이어갈 버튼은 두지 않는다
  if (response.status === 'needs_clarification' && cv?.confirm?.kind === 'choice' && !cv.confirm.options.length && !cv.pending_id) {
    return <div className="chat-ask"><p>{cv.confirm.question}</p></div>;
  }
  if (response.status === 'needs_clarification' && cv?.confirm?.kind === 'choice') {
    return (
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
    );
  }
  if (response.status === 'needs_clarification') return <Clarify turn={turn} active={active} onSend={onSend} />;
  if (response.status === 'needs_selection') return <Select turn={turn} active={active} onSend={onSend} />;
  return <Answer turn={turn} />;
}

function Answer({ turn }: { turn: Turn }) {
  const view = useMemo(() => toResultView([turn.response!]), [turn.response]);
  const chart = view.charts[0];
  const table = view.tables?.[0];
  return (
    <div className="chat-answer">
      <p className="chat-text">{view.plainAnswer}</p>
      {chart && <div className="chat-chart"><StatChart chart={chart} width={640} height={300} /></div>}
      {view.charts.length > 1 && <p className="chat-more">차트 {view.charts.length}개 중 첫 번째를 보여 줘요.</p>}
      {table && <EvidenceTable table={table} className="chat-table" />}
      {!!view.caveats?.length && <ul className="chat-caveats">{view.caveats.map((c) => <li key={c}>{c}</li>)}</ul>}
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
