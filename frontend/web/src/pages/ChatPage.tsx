// [NEW] 멀티턴 대화 페이지 /chat · /chat/:conversationId (KOS-63)
// 기존 화면(메인 → 생성 → 결과)은 기존 /api/v1/chat 만 쓰고, 이 페이지만 대화 API(/api/v1/conversation/*)를 씁니다
import { useEffect, useState, type FormEvent } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import send from '../assets/figma/send-button.svg';
import { RoomList } from '../components/chat/RoomList';
import { Thread } from '../components/chat/Thread';
import { Frame } from '../components/Layout';
import { getRoomState, isSending, refreshRooms, sendTurn, useRooms, useTurns, type SendInput } from '../store/conversations';
import '../styles/chat.css';

export function ChatPage() {
  const { conversationId } = useParams();
  const navigate = useNavigate();
  const rooms = useRooms();
  const turns = useTurns(conversationId);
  const sending = isSending(conversationId);
  const room = getRoomState(conversationId);
  const [text, setText] = useState('');

  useEffect(() => { void refreshRooms(); }, []);

  const go = (input: SendInput) => {
    const id = sendTurn(conversationId, input);
    if (id !== conversationId) navigate(`/chat/${id}`);
  };
  const submit = (event: FormEvent) => {
    event.preventDefault();
    const q = text.trim();
    if (!q || sending) return;
    setText('');
    go({ question: q });
  };

  return (
    <Frame variant="wide">
      <div className="chat-page">
        <RoomList rooms={rooms} activeId={conversationId} />
        <section className="chat-main" aria-label="대화">
          <Thread turns={turns} sending={sending} onSend={go} />
          {room?.unconfirmed && <p className="chat-warn bar">직전 결과가 저장되지 않아 다음 질문은 새 채팅방에서 시작해요.</p>}
          <form className="chat-composer" onSubmit={submit}>
            <input value={text} placeholder={turns.length ? '이어서 물어보세요 예) 대구도 보여줘 · 원그래프로 · 2020년은?' : '무엇이든 물어보세요 예) 2024년 서울 인구 알려줘'}
              aria-label="대화 입력" onChange={(event) => setText(event.target.value)} disabled={sending} />
            <button type="submit" aria-label="보내기" disabled={!text.trim() || sending}><img src={send} alt="" width={40} height={40} /></button>
          </form>
        </section>
      </div>
    </Frame>
  );
}
