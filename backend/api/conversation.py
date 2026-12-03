"""
[NEW] 멀티턴 대화 API (KOS-63) — backend.app_conversation:app 에서만 노출 (backend.main:app 은 그대로)

  POST /api/v1/conversation/chat                                        이번 메시지 → 턴 판별 → 필요한 단계만 실행
  GET  /api/v1/conversation/rooms                                       이 세션의 채팅방 목록 (최근 순, Redis)
  GET  /api/v1/conversation/rooms/{conversation_id}                     채팅방 상태 + 최근 확정 응답 (다시 열기)
  GET  /api/v1/conversation/rooms/{conversation_id}/chats/{chat_id}      그 요청의 진행 상태 · 확정 결과 (새로고침 복구)

식별: 사용자 = 헤더 X-Session-Id (브라우저가 만든 추측 불가능한 값, 채팅방 소유 확인에 씀) · 채팅방 = conversation_id ·
질문·답변 하나 = chat_id. 세션 id 는 응답·로그·이력에 남기지 않는다.
기존 /chat 본문의 chat_id(질문 하나 = 채팅 하나의 진행 상태 보관 키, 예전 이름 session_id)와는 다른 값이다.
"""
from fastapi import APIRouter, Header, HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse

from backend.agent.conversation.store import RedisStore, StoreError, get_store
from backend.api.deps import guard
from backend.schemas.conversation import ConversationChatRequest

TAG = "③-2 멀티턴 대화"
router = APIRouter(prefix="/api/v1/conversation", tags=[TAG])
SESSION_MIN = 16


def _session(x_session_id: str | None):
    if not x_session_id or len(x_session_id) < SESSION_MIN:
        raise HTTPException(401, f"X-Session-Id 헤더가 필요합니다 ({SESSION_MIN}자 이상)")
    return x_session_id


@router.post("/chat", summary="★ 멀티턴: 이번 메시지 → 턴 판별 → NEW · REFILTER · RECHART · CLARIFY")
def conversation_chat(body: ConversationChatRequest, x_session_id: str | None = Header(None, alias="X-Session-Id")):
    """첫 요청은 `expected_rev=0`, 이후에는 직전 응답의 `conversation.rev` 를 보낸다.

    - 채팅방은 `conversation_id`, 메시지는 `chat_id`, 사용자는 헤더 `X-Session-Id`
    - 확인 대기(`conversation.pending_id`)에 답할 때: `selections` · `view_selections` · `compare` 와 `pending_id`,
      또는 `confirm{pending_id, choice}`
    - 같은 `chat_id` 를 다시 보내면 기존 결과(또는 202 진행 중)를 돌려준다
    - `conversation.commit_status=unconfirmed` 면 그 결과를 다음 턴의 기준으로 쓸 수 없다 (요청 조회로 확인)
    - Redis 가 없으면 `conversation.context`(서명된 상태)를 다음 요청의 `context` 로 그대로 보낸다"""
    from backend.agent.conversation.agent import handle
    session = _session(x_session_id)
    with guard("conversation: "):              # guard 는 일반 예외를 500 으로 바꾸므로 StoreError 는 안에서 먼저
        try:
            data = handle(body, session)
        except StoreError as e:
            if e.status == 202:
                return JSONResponse({"chat_id": body.chat_id, "state": "running", "detail": str(e)}, 202)
            raise HTTPException(e.status, str(e)) from e
        return JSONResponse(jsonable_encoder(data))


def _redis():
    st = get_store()
    if not isinstance(st, RedisStore):
        raise HTTPException(400, "서버에 대화 저장(REDIS_URL)이 꺼져 있습니다 (로컬 서명 context 모드)")
    return st


def _call(fn):
    try:
        return JSONResponse(jsonable_encoder(fn()))
    except StoreError as e:
        raise HTTPException(e.status, str(e)) from e


@router.get("/progress/{chat_id}", summary="요청의 진행 단계 · 단계별 입출력 요약 (1초 간격 조회용)")
def conversation_progress(chat_id: str, x_session_id: str | None = Header(None, alias="X-Session-Id")):
    """state: running | done | error | unknown(아직 기록 없음·만료). Redis 모드와 로컬 모드 모두 동작"""
    from backend.agent.conversation import progress
    session = _session(x_session_id)
    return _call(lambda: progress.read(chat_id, session, progress.sink_for(get_store())))


@router.get("/rooms", summary="이 세션의 채팅방 목록 (최근 순)")
def conversation_rooms(x_session_id: str | None = Header(None, alias="X-Session-Id")):
    """24시간(CONVERSATION_TTL_SECONDS) 안에 확정한 채팅방만 보인다. 만료된 방은 목록에서 빠진다"""
    session = _session(x_session_id)
    return _call(lambda: {"rooms": _redis().list_rooms(session)})


@router.get("/rooms/{conversation_id}", summary="채팅방 상태 + 최근 확정 응답 (다시 열기)")
def conversation_room(conversation_id: str, x_session_id: str | None = Header(None, alias="X-Session-Id")):
    session = _session(x_session_id)
    return _call(lambda: _redis().info(conversation_id, session))


@router.get("/rooms/{conversation_id}/chats/{chat_id}", summary="질문·답변 하나(chat_id)의 진행 상태 · 확정 결과 (새로고침 복구)")
def conversation_chat_state(conversation_id: str, chat_id: str,
                         x_session_id: str | None = Header(None, alias="X-Session-Id")):
    session = _session(x_session_id)
    return _call(lambda: _redis().info(conversation_id, session, chat_id))
