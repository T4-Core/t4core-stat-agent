// [NEW] 멀티턴 대화 페이지(/chat)의 상태 (KOS-63). 기존 화면의 store/agent.ts · history.ts 와 따로 둡니다.
//   사용자 = 세션 id (api/conversation.ts) · 채팅방 = conversation_id · 질문·답변 하나 = chat_id (제출마다 새 값)
//   채팅방 목록: 서버(GET /conversation/rooms, Redis 24시간) + 브라우저 목록(localStorage)을 conversation_id 로 합침
//   턴별 내역: 서버에는 최근 응답 1건만 있어 브라우저 IndexedDB 에 채팅방 단위로 저장
import { useEffect, useSyncExternalStore } from 'react';
import { ApiError } from '../api/client';
import {
  conversationOf, getConversationChat, getProgress, getRoom, listRooms, newChatId, sendConversation,
  type ConversationInput, type ConversationResponse, type ProgressStep,
} from '../api/conversation';
import type { SelectionItem } from '../api/types';
import { randomUUID } from '../utils/uuid';

export type TurnKind = 'ask' | 'clarify' | 'select' | 'compare' | 'confirm';

export type Turn = {
  id: string; // chat_id
  kind: TurnKind;
  question: string; // 화면에 보일 사용자 입력 (선택이면 고른 항목 이름)
  sentAt: number;
  status: 'sending' | 'done' | 'error';
  response?: ConversationResponse;
  error?: string;
  progress?: ProgressStep[]; // 전송 중 실시간 단계 (끝나면 response.conversation.progress)
};

export type Room = {
  id: string; // conversation_id
  title: string;
  lastQuestion: string;
  updatedAt: number;
  rev: number;
  turnNo: number;
  pendingId?: string;
  pendingKind?: string;
  context?: string | null;
  unconfirmed?: boolean;
  onServer?: boolean;
};

const ROOMS_KEY = 't4:chat-rooms';
const DB_NAME = 'kosis-chat';
const STORE = 'turns';
const RECOVER_POLL_MS = 4_000;
const RECOVER_MAX_POLLS = 60;
const PROGRESS_POLL_MS = 1_000;

let rooms: Room[] = loadRooms();
const turns = new Map<string, Turn[]>();
const loaded = new Set<string>();
const inflight = new Set<string>();
const listeners = new Set<() => void>();
let version = 0;

function loadRooms(): Room[] {
  try {
    const saved = JSON.parse(localStorage.getItem(ROOMS_KEY) ?? '[]');
    return Array.isArray(saved) ? saved : [];
  } catch {
    return [];
  }
}

function emit() {
  version += 1;
  listeners.forEach((listener) => listener());
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

function saveRooms(next: Room[]) {
  rooms = [...next].sort((a, b) => b.updatedAt - a.updatedAt);
  try {
    localStorage.setItem(ROOMS_KEY, JSON.stringify(rooms));
  } catch {
    // 저장 공간 부족 → 현재 화면은 메모리로 계속
  }
  emit();
}

function patchRoom(id: string, patch: Partial<Room>) {
  const has = rooms.some((room) => room.id === id);
  const base: Room = { id, title: '', lastQuestion: '', updatedAt: Date.now(), rev: 0, turnNo: 0 };
  saveRooms(has ? rooms.map((room) => (room.id === id ? { ...room, ...patch } : room)) : [{ ...base, ...patch }, ...rooms]);
}

export function getRoomState(id: string | undefined) {
  return id ? rooms.find((room) => room.id === id) : undefined;
}

// ── IndexedDB (턴 내역) ───────────────────────────────────────────
function openDb() {
  return new Promise<IDBDatabase>((resolve, reject) => {
    const request = indexedDB.open(DB_NAME, 1);
    request.onupgradeneeded = () => request.result.createObjectStore(STORE);
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

async function withStore<T>(mode: IDBTransactionMode, work: (store: IDBObjectStore) => IDBRequest<T>) {
  const db = await openDb();
  try {
    return await new Promise<T>((resolve, reject) => {
      const transaction = db.transaction(STORE, mode);
      const request = work(transaction.objectStore(STORE));
      transaction.oncomplete = () => resolve(request.result);
      transaction.onerror = () => reject(transaction.error);
      transaction.onabort = () => reject(transaction.error);
    });
  } finally {
    db.close();
  }
}

function setTurns(roomId: string, next: Turn[]) {
  turns.set(roomId, next);
  emit();
  void withStore('readwrite', (store) => store.put(next, roomId)).catch(() => undefined);
}

function patchTurn(roomId: string, turnId: string, patch: Partial<Turn>) {
  setTurns(roomId, (turns.get(roomId) ?? []).map((turn) => (turn.id === turnId ? { ...turn, ...patch } : turn)));
}

async function loadTurns(roomId: string) {
  if (loaded.has(roomId)) return;
  loaded.add(roomId);
  const saved = await withStore<Turn[] | undefined>('readonly', (store) => store.get(roomId)).catch(() => undefined);
  if (saved?.length) {
    turns.set(roomId, saved);
    emit();
    void recoverSending(roomId);
    return;
  }
  // 다른 브라우저 등 서버에만 있는 방: 최근 확정 응답 1건으로 시작
  const room = getRoomState(roomId);
  if (!room?.onServer) return;
  try {
    const state = await getRoom(roomId);
    if (state.response) {
      setTurns(roomId, [{ id: state.latest_chat_id ?? randomUUID(), kind: 'ask',
        question: state.last_question ?? state.title ?? '', sentAt: (state.updated_at ?? 0) * 1000, status: 'done',
        response: state.response }]);
      applyConversation(roomId, state.response);
    }
  } catch {
    // 만료(404)·다른 세션(403) → 빈 방
  }
}

// ── 훅 ──────────────────────────────────────────────────────────
export function useRooms() {
  return useSyncExternalStore(subscribe, () => rooms);
}

export function useTurns(roomId: string | undefined) {
  useSyncExternalStore(subscribe, () => version);
  useEffect(() => {
    if (roomId) void loadTurns(roomId);
  }, [roomId]);
  return roomId ? turns.get(roomId) ?? [] : [];
}

export function isSending(roomId: string | undefined) {
  return !!roomId && inflight.has(roomId);
}

/** 서버 채팅방 목록을 브라우저 목록과 합칩니다. 로컬 서명 모드(400)·장애면 브라우저 목록만 씁니다 */
export async function refreshRooms() {
  try {
    const { rooms: server } = await listRooms();
    const byId = new Map(rooms.map((room) => [room.id, room]));
    for (const r of server) {
      const local = byId.get(r.conversation_id);
      byId.set(r.conversation_id, {
        ...(local ?? { id: r.conversation_id, title: '', lastQuestion: '', updatedAt: 0, rev: 0, turnNo: 0 }),
        title: local?.title || r.title || '',
        lastQuestion: r.last_question ?? local?.lastQuestion ?? '',
        updatedAt: Math.max((r.updated_at ?? 0) * 1000, local?.updatedAt ?? 0),
        rev: Math.max(r.rev, local?.rev ?? 0),
        turnNo: r.turn_no,
        pendingId: r.pending?.pending_id ?? undefined,
        pendingKind: r.pending?.kind ?? undefined,
        onServer: true,
      });
    }
    saveRooms([...byId.values()]);
  } catch {
    // 목록 API 없음 → 브라우저 목록
  }
}

// ── 전송 ────────────────────────────────────────────────────────
function applyConversation(roomId: string, response: ConversationResponse) {
  const cv = conversationOf(response);
  if (!cv) return;
  const room = getRoomState(roomId);
  patchRoom(roomId, {
    rev: cv.rev, turnNo: cv.turn_no, pendingId: cv.pending_id ?? undefined, pendingKind: cv.confirm?.kind,
    context: cv.context ?? room?.context ?? null, unconfirmed: cv.commit_status === 'unconfirmed', updatedAt: Date.now(),
  });
}

export type SendInput = {
  question: string;
  label?: string;
  kind?: TurnKind;
  selections?: Record<string, string[]>;
  view_selections?: SelectionItem[];
  compare?: SelectionItem[];
  confirm?: string;
};

function errorText(error: unknown) {
  if (error instanceof ApiError) return error.message;
  return error instanceof Error ? error.message : '알 수 없는 오류가 발생했어요.';
}

/** 이번 입력을 보냅니다. roomId 가 없거나 이전 결과가 확정되지 않았으면 새 채팅방을 만듭니다 → 채팅방 id */
export function sendTurn(roomId: string | undefined, input: SendInput): string {
  const current = getRoomState(roomId);
  const id = roomId && !current?.unconfirmed ? roomId : randomUUID();
  if (inflight.has(id)) return id;
  const room = id === roomId ? current : undefined;
  const chatId = newChatId();
  const usesPending = !!(input.selections || input.view_selections || input.compare || input.confirm);
  const body: ConversationInput = {
    question: input.question, conversationId: id, chatId, rev: room?.rev ?? 0,
    pendingId: usesPending ? room?.pendingId : undefined, context: room?.context,
    selections: input.selections, view_selections: input.view_selections, compare: input.compare,
    confirm: input.confirm && room?.pendingId ? { pending_id: room.pendingId, choice: input.confirm } : undefined,
    previous: usesPending ? lastResponse(id) : undefined,
  };
  const turn: Turn = { id: chatId, kind: input.kind ?? 'ask', question: input.label ?? input.question,
    sentAt: Date.now(), status: 'sending' };
  if (!loaded.has(id)) loaded.add(id);
  setTurns(id, [...(turns.get(id) ?? []), turn]);
  patchRoom(id, { title: room?.title || input.question, lastQuestion: input.label ?? input.question, updatedAt: Date.now() });
  inflight.add(id);
  emit();
  void pollProgress(id, chatId);
  void sendConversation(body)
    .then((response) => {
      patchTurn(id, chatId, { status: 'done', response });
      applyConversation(id, response);
    })
    .catch((error) => patchTurn(id, chatId, { status: 'error', error: errorText(error) }))
    .finally(() => {
      inflight.delete(id);
      emit();
    });
  return id;
}

/** 전송 중 1초마다 진행 단계를 받아 턴에 붙입니다. 응답이 오면(상태가 sending 이 아니면) 멈춥니다 */
async function pollProgress(roomId: string, chatId: string) {
  for (;;) {
    await new Promise((resolve) => window.setTimeout(resolve, PROGRESS_POLL_MS));
    const turn = (turns.get(roomId) ?? []).find((t) => t.id === chatId);
    if (!turn || turn.status !== 'sending') return;
    try {
      const state = await getProgress(chatId);
      if (state.steps.length) patchTurn(roomId, chatId, { progress: state.steps });
    } catch {
      // 진행 조회 실패는 답변에 영향 없음 → 다음 주기에 다시
    }
  }
}

/** 표 선택을 이어갈 때 로컬 서명 모드에서만 서버가 읽는 직전 응답 (Redis 모드는 서버 보관본을 씀) */
function lastResponse(roomId: string) {
  const done = (turns.get(roomId) ?? []).filter((turn) => turn.response);
  return done[done.length - 1]?.response;
}

/** 새로고침 등으로 응답을 못 받은 턴: 그 chat_id 의 결과만 조회합니다 (다시 보내지 않음) */
async function recoverSending(roomId: string) {
  for (const turn of (turns.get(roomId) ?? []).filter((t) => t.status === 'sending')) {
    void pollProgress(roomId, turn.id);
    for (let i = 0; i < RECOVER_MAX_POLLS; i += 1) {
      let state;
      try {
        state = await getConversationChat(roomId, turn.id);
      } catch {
        patchTurn(roomId, turn.id, { status: 'error', error: '새로고침 전에 보낸 요청의 결과를 찾지 못했어요. 다시 질문해 주세요.' });
        break;
      }
      if (state.state === 'running') {
        await new Promise((resolve) => window.setTimeout(resolve, RECOVER_POLL_MS));
        continue;
      }
      if (state.response) {
        patchTurn(roomId, turn.id, { status: 'done', response: state.response });
        applyConversation(roomId, state.response);
      }
      break;
    }
  }
}
