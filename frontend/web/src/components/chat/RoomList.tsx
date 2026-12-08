// [NEW] 멀티턴 페이지 왼쪽: 이 세션의 채팅방 목록 (KOS-63)
import { Link } from 'react-router-dom';
import { Character } from '../../character';
import type { Room } from '../../store/conversations';

function ago(ms: number) {
  if (!ms) return '';
  const min = Math.floor((Date.now() - ms) / 60_000);
  if (min < 1) return '방금';
  if (min < 60) return `${min}분 전`;
  const hour = Math.floor(min / 60);
  return hour < 24 ? `${hour}시간 전` : `${Math.floor(hour / 24)}일 전`;
}

export function RoomList({ rooms, activeId }: { rooms: Room[]; activeId?: string }) {
  return (
    <aside className="chat-rooms" aria-label="채팅방 목록">
      {/* [CHANGED] 이전: 맨 위에 "+ 새 대화" 버튼 — 그 자리에 나무늘보를 두고 버튼은 안내 문구 위로 옮김 */}
      <Character className="chat-rooms-sloth" size="S" motion="success" />
      {/* 상단 Agent/History 탭을 없앤 멀티턴 화면에서 이 목록이 History 역할을 한다 */}
      <h2 className="chat-rooms-title">History</h2>
      <div className="chat-room-scroll">
        {rooms.length === 0 && <p className="chat-room-empty">아직 대화가 없어요. 오른쪽에 질문을 적어 시작해 보세요.</p>}
        {rooms.map((room) => (
          <Link key={room.id} to={`/chat/${room.id}`} className={room.id === activeId ? 'chat-room active' : 'chat-room'}
            aria-current={room.id === activeId ? 'page' : undefined}>
            <b>{room.title || '새 대화'}</b>
            {room.lastQuestion && room.lastQuestion !== room.title && <span>{room.lastQuestion}</span>}
            <small>
              {ago(room.updatedAt)}
              {room.turnNo > 0 && ` · ${room.turnNo}턴`}
              {room.pendingId && ' · 답변 대기'}
            </small>
          </Link>
        ))}
      </div>
      <Link className="chat-new" to="/chat">+ 새 대화</Link>
      <p className="chat-room-note">채팅방은 마지막 대화 후 24시간 동안 이어서 질문할 수 있어요.</p>
    </aside>
  );
}
