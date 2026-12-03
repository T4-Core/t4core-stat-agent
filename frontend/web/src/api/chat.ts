// 백엔드 호출 모음입니다. POST /chat 은 호출마다 유료 HCX 를 사용할 수 있습니다.
import { getJson, postJson } from './client';
import type { ChatRequest, ChatResponse, JudgeResult, SelectionItem } from './types';

export type ChatInput = {
  question: string;
  /** 서버(Redis)에 진행 상태를 두는 채팅 id. 지금은 질문 기록 id 를 그대로 씁니다. */
  chatId?: string;
  previous?: ChatResponse;
  selections?: Record<string, string[]>;
  view_selections?: SelectionItem[];
};

export type ClarifyMode = 'strict' | 'soft';

// 시점·지역·대상이 빠지면 가정으로 진행하지 않고 되묻기로 멈춤 (서버 기본값 soft).
// 관리자 일괄 채점 미리보기만 soft — 사람 입력 없이 끝까지 돌게 (admin/src/preview/PreviewApp.tsx)
let clarifyMode: ClarifyMode = 'strict';

export function setClarifyMode(mode: ClarifyMode) {
  clarifyMode = mode;
}

export function sendChat(input: ChatInput, signal?: AbortSignal): Promise<ChatResponse> {
  const body: ChatRequest = {
    question: input.question,
    chat_id: input.chatId,
    previous: input.previous as ChatRequest['previous'],
    selections: input.selections,
    view_selections: input.view_selections,
    answer_mode: 'modules', // 차트 그림과 근거 표까지 받는 모드
    auto_select: true, // 표마다 값이 다르면 사용자에게 선택을 묻기
    draw: true,
    overrides: { clarify_mode: clarifyMode },
  };
  return postJson<ChatResponse>('/chat', body, signal);
}

/** 규칙 기반 판정이라 HCX 를 호출하지 않습니다. */
export function judgeChat(response: ChatResponse): Promise<JudgeResult> {
  return postJson<JudgeResult>('/rag/judge/from-chat', response);
}

export type ChatState = {
  chat_id: string;
  status: string;
  question?: string;
  response?: ChatResponse | null;
  error?: string | null;
};

/** 새로고침으로 응답을 놓쳤을 때 서버에 남은 결과를 다시 받습니다. HCX 를 다시 부르지 않습니다. */
export function getChat(id: string, signal?: AbortSignal): Promise<ChatState> {
  return getJson<ChatState>(`/sessions/${encodeURIComponent(id)}`, signal);
}
