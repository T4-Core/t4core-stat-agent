// [NEW] 멀티턴 페이지 오른쪽: 채팅방의 턴 목록 (KOS-63). 버튼으로 답할 수 있는 것은 마지막 턴뿐입니다
import { useEffect, useRef } from 'react';
import type { SendInput, Turn } from '../../store/conversations';
import { TurnCard } from './TurnCard';

export function Thread({ turns, sending, onSend }: { turns: Turn[]; sending: boolean; onSend: (input: SendInput) => void }) {
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => { end.current?.scrollIntoView({ block: 'end' }); }, [turns.length, turns[turns.length - 1]?.status]);
  if (turns.length === 0) {
    return (
      <div className="chat-thread chat-empty">
        <h2>무엇이 궁금하세요?</h2>
        <p>이어서 물으면 앞의 조건을 기억해요. 예) 2024년 서울 인구 → 대구도 보여줘 → 원그래프로</p>
      </div>
    );
  }
  return (
    <div className="chat-thread">
      {turns.map((turn, i) => (
        <TurnCard key={turn.id} turn={turn} active={!sending && i === turns.length - 1 && turn.status === 'done'} onSend={onSend} />
      ))}
      <div ref={end} />
    </div>
  );
}
