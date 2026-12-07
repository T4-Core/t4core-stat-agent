// [NEW] 멀티턴 대화 API (KOS-63). VITE_CONVERSATION_API=true 일 때만 씁니다.
// 질문을 이어 붙이지 않고, 대화 id · 확정 버전(rev) · 이번 입력만 보냅니다. 서버가 직전 턴 상태로 판별합니다.
import { getJson, postJson } from './client';
import type { ChatResponse, SelectionItem } from './types';

export const CONVERSATION_API = import.meta.env.VITE_CONVERSATION_API === 'true';

export type ConversationConfirm = {
  kind: 'slot' | 'choice' | 'selection';
  question: string;
  options: { id: string; label: string }[];
};

export type ProgressStep = {
  key: string;
  label: string;
  status: 'running' | 'done' | 'skipped' | 'error';
  started_at: number;
  elapsed_ms: number | null;
  summary: Record<string, unknown> | null;
};

export type ConversationInfo = {
  conversation_id: string;
  chat_id: string;
  rev: number;
  turn_no: number;
  action?: 'NEW' | 'REFILTER' | 'RECHART' | 'CLARIFY' | 'REPHRASE' | 'COMPUTE' | null;
  by?: string | null;
  rerun: string[];
  skipped: string[];
  completed_question?: string | null;
  last_ok_advanced: boolean;
  pending_id?: string | null;
  confirm?: ConversationConfirm | null;
  commit_status: 'committed' | 'unconfirmed';
  mode: 'redis' | 'context' | 'single';
  context?: string | null;
  compare?: { selection: SelectionItem; status: string; base: boolean }[] | null;
  progress?: ProgressStep[] | null;
  // [NEW KOS-66] 직전 답변의 값을 참조한 턴 — 계산·재서술에 쓴 값과 이력 길이
  refs?: { fact_id: string; turn_no: number; label: string; display: string }[];
  history_turns?: number;
};

export type ConversationResponse = ChatResponse & { conversation?: ConversationInfo };

export type ConversationInput = {
  question: string;
  conversationId: string;
  chatId: string;
  rev: number;
  pendingId?: string;
  context?: string | null;
  selections?: Record<string, string[]>;
  view_selections?: SelectionItem[];
  compare?: SelectionItem[];
  confirm?: { pending_id: string; choice: string };
  previous?: ChatResponse;
};

// 사용자 = 세션 id (브라우저당 하나). 채팅방 = conversation_id, 질문·답변 하나 = chat_id (제출마다 새 값).
// 세션 id 는 채팅방 소유 확인에 쓰이므로 추측할 수 없는 난수로 만들고 화면·로그에 쓰지 않습니다.
const SESSION_KEY = 't4:session-id';

function randomToken() {
  const bytes = new Uint8Array(24);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
}

export function sessionId() {
  let id = localStorage.getItem(SESSION_KEY);
  if (!id) {
    id = randomToken();
    localStorage.setItem(SESSION_KEY, id);
  }
  return id;
}

const sessionHeader = () => ({ 'X-Session-Id': sessionId() });

export function newChatId() {
  return `req-${randomToken().slice(0, 24)}`;
}

export function conversationOf(response: ChatResponse | undefined): ConversationInfo | undefined {
  return (response as ConversationResponse | undefined)?.conversation;
}

export function sendConversation(input: ConversationInput, signal?: AbortSignal): Promise<ConversationResponse> {
  const body = {
    question: input.question,
    conversation_id: input.conversationId,
    chat_id: input.chatId,
    expected_rev: input.rev,
    pending_id: input.pendingId,
    context: input.context ?? undefined,
    selections: input.selections,
    view_selections: input.view_selections,
    compare: input.compare,
    confirm: input.confirm,
    previous: input.previous, // Redis 가 없는 로컬에서 표 선택을 이어갈 때만 (선택 토큰은 서버가 검증)
    answer_mode: 'modules',
    // 되묻기 시나리오(빠진 조건은 묻기)를 위해 기존 /chat 의 soft · 자동 선택과 달리 strict · 수동 선택을 명시합니다
    auto_select: false,
    draw: true,
    overrides: { clarify_mode: 'strict' },
  };
  return postJson<ConversationResponse>('/conversation/chat', body, signal, sessionHeader());
}

export type ConversationChatState = {
  chat_id: string;
  state: 'running' | 'done';
  commit_status?: 'committed' | 'unconfirmed';
  response?: ConversationResponse;
};

/** 새로고침으로 응답을 놓쳤을 때 그 요청의 결과만 다시 받습니다. HCX 를 다시 부르지 않습니다. */
export function getConversationChat(conversationId: string, chatId: string, signal?: AbortSignal) {
  return getJson<ConversationChatState>(
    `/conversation/rooms/${encodeURIComponent(conversationId)}/chats/${encodeURIComponent(chatId)}`, signal,
    sessionHeader());
}

export type ConversationRoom = {
  conversation_id: string;
  title?: string | null;
  last_question?: string | null;
  updated_at?: number | null;
  turn_no: number;
  rev: number;
  pending?: { pending_id: string; kind: string } | null;
};

/** 이 세션의 채팅방 목록 (서버 Redis, 최근 순, 24시간 안에 이어간 방만) */
export function listRooms(signal?: AbortSignal) {
  return getJson<{ rooms: ConversationRoom[] }>('/conversation/rooms', signal, sessionHeader());
}

export type ConversationRoomState = ConversationRoom & {
  latest_chat_id?: string | null;
  commit_status?: 'committed' | 'unconfirmed' | null;
  response?: ConversationResponse | null;
  running: boolean;
};

/** 채팅방 다시 열기: 최근 확정 응답 (HCX 를 다시 부르지 않음) */
export function getRoom(conversationId: string, signal?: AbortSignal) {
  return getJson<ConversationRoomState>(`/conversation/rooms/${encodeURIComponent(conversationId)}`, signal, sessionHeader());
}

export type ProgressState = { chat_id: string; state: 'running' | 'done' | 'error' | 'unknown'; steps: ProgressStep[] };

/** 요청의 진행 단계 · 단계별 입출력 요약 (전송 중 1초마다 조회, §16) */
export function getProgress(chatId: string, signal?: AbortSignal) {
  return getJson<ProgressState>(`/conversation/progress/${encodeURIComponent(chatId)}`, signal, sessionHeader());
}
