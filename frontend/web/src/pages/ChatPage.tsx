// [NEW] 멀티턴 대화 페이지 /chat · /chat/:conversationId (KOS-63)
// 기존 화면(메인 → 생성 → 결과)은 기존 /api/v1/chat 만 쓰고, 이 페이지만 대화 API(/api/v1/conversation/*)를 씁니다
// [CHANGED KOS-70] 이전: 목록 + 흰 카드(빈 상태 문구 · 하단 입력창) — 첫 화면은 메인과 같은 QuestionHome, 대화 중은 결과 페이지 카드와 후속 입력창
import { useEffect, useState, type FormEvent } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import send from '../assets/figma/send-button-round.svg';
import { RoomList } from '../components/chat/RoomList';
import { Thread } from '../components/chat/Thread';
import { QuestionHome, type HomeSubmit } from '../components/home/QuestionHome';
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
  // 메인과 같이 조건 칩을 붙인 질문을 보내고, 화면에는 사용자가 적은 문장을 보인다
  const start = ({ question, requestQuestion }: HomeSubmit) => {
    if (sending) return;
    go({ question: requestQuestion, label: question });
  };

  if (!turns.length) {
    return (
      // [CHANGED] 이전: 상단 Agent/History 탭 — 왼쪽 History 목록이 대신하므로 비움(center={null})
      <Frame variant="main" center={null}>
        <div className="chat-home-stage">
          <QuestionHome onSubmit={start} disabled={sending} />
        </div>
        <Link className="chat-shortcut" to="/">한 번만 묻기 ›</Link>
        <RoomList rooms={rooms} activeId={conversationId} />
      </Frame>
    );
  }

  return (
    <Frame variant="wide" center={null}>
      <RoomList rooms={rooms} activeId={conversationId} />
      <section className="chat-stage" aria-label="대화">
        <Thread turns={turns} sending={sending} onSend={go} />
        {room?.unconfirmed && <p className="chat-warn bar">직전 결과가 저장되지 않아 다음 질문은 새 채팅방에서 시작해요.</p>}
        <form className="followup chat-followup" onSubmit={submit}>
          <input value={text} placeholder="이어서 물어보세요 예) 대구도 보여줘 · 원그래프로 · 2020년은?"
            aria-label="이어서 질문" onChange={(event) => setText(event.target.value)} disabled={sending} />
          <button type="submit" aria-label="질문 보내기" disabled={!text.trim() || sending}><img src={send} alt="" width={44} height={44} /></button>
        </form>
      </section>
    </Frame>
  );
}
