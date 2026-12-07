// [NEW] 멀티턴 페이지 오른쪽: 채팅방의 턴 목록 (KOS-63). 버튼으로 답할 수 있는 것은 마지막 턴뿐입니다
// [CHANGED KOS-70] 이전: 턴이 없으면 빈 상태 문구 — 첫 화면은 ChatPage 가 메인과 같은 QuestionHome 으로 그린다
import { useEffect, useRef } from 'react';
import type { SendInput, Turn } from '../../store/conversations';
import { TurnCard } from './TurnCard';

export function Thread({ turns, sending, onSend }: { turns: Turn[]; sending: boolean; onSend: (input: SendInput) => void }) {
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => { end.current?.scrollIntoView({ block: 'end' }); }, [turns.length, turns[turns.length - 1]?.status]);
  return (
    <div className="chat-thread">
      {turns.map((turn, i) => (
        <TurnCard key={turn.id} turn={turn} active={!sending && i === turns.length - 1 && turn.status === 'done'} onSend={onSend} />
      ))}
      <div ref={end} />
    </div>
  );
}
