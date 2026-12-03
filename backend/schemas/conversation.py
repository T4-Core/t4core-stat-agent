"""
[NEW] 멀티턴 대화 Agent 입출력 (KOS-63)

  ConversationChatRequest ─▶ 턴 판별(TurnPlan) ─▶ NEW | REFILTER | RECHART | CLARIFY ─▶ ChatResponse + conversation(ConversationInfo)
  상태: TurnState(last_ok) · PendingState(pending) — Redis t4:conv:<id> 또는 서명된 context (backend/agent/conversation/store.py)
"""
from typing import Any, Literal

from pydantic import BaseModel, Field

from backend.schemas.chat import ChatRequest
from backend.schemas.view import SelectionItem

Action = Literal["NEW", "REFILTER", "RECHART", "CLARIFY"]
ID_PATTERN = r"^[A-Za-z0-9_.:-]{8,100}$"


class SlotChange(BaseModel):
    op: Literal["add", "replace", "remove"]   # [NEW KOS-65] remove = 제외 (빼고·제외하고)
    values: list[str]
    surfaces: list[str] = Field(default_factory=list, description="사용자 입력에서 찾은 값의 표면 (완성 질문 치환용)")


class ChartRequestNorm(BaseModel):
    target: str = Field(..., description="내부 차트 코드 (pie · bar · line …, parse_chart_request 의 code)")
    removed: list[str] = Field(default_factory=list, description="'X 말고 Y' 의 X (내부 코드)")
    phrase: str = Field(..., description="표시·문장 교체용 이름 (예: 원그래프)")


class ClarifyInfo(BaseModel):
    kind: Literal["slot", "choice", "selection"]
    question: str
    options: list[dict[str, Any]] = Field(default_factory=list, description="[{id, label}] (kind=choice)")
    reason: str = ""


class TurnPlan(BaseModel):
    action: Action
    completed_question: str | None = Field(None, description="NEW 문맥 해석 결과: 생략된 조건·대상을 복원한 독립 질문")
    by: Literal["rule", "hcx", "pending", "confirm", "fallback"] = "rule"
    rule: str | None = None
    changed_slots: dict[str, SlotChange] = Field(default_factory=dict)
    chart: ChartRequestNorm | None = None
    clarify: ClarifyInfo | None = None
    answers_pending: bool = False
    reason: str = ""


class UnitMap(BaseModel):
    unit_id: str
    search_unit_key: str
    role: str | None = None
    index: int
    measure_sig: str
    filters: dict[str, Any] | None = None


class SelectedRecord(BaseModel):
    record_id: str
    unit_id: str
    rank: int | None = None
    kind: str = ""
    role: str | None = None
    tbl_ids: list[str]
    source: dict[str, Any] = Field(default_factory=dict)
    identity: str
    fingerprint: str
    candidate: dict[str, Any] = Field(default_factory=dict, description="검색 후보 원본 (pinned 재생용)")
    selected: bool = True


class TurnState(BaseModel):
    """last_ok — 직전 성공 턴 (복원 좌표·지문만, View 값은 두지 않음)"""
    conversation_id: str
    turn_no: int
    question: str
    completed_question: str
    plan: TurnPlan
    query_id: str
    analysis_state: dict[str, Any]
    units: list[UnitMap] = Field(default_factory=list)
    selected: list[SelectedRecord] = Field(default_factory=list)
    choices: list[dict[str, Any]] = Field(default_factory=list)
    decision: dict[str, Any] | None = None
    chart_plan: dict[str, Any] | None = None
    chart_request: ChartRequestNorm | None = None
    stitched: bool = False


class PendingState(BaseModel):
    pending_id: str
    kind: Literal["slot", "choice", "selection"]
    question: str
    completed_question: str
    plan: TurnPlan
    base_turn_no: int
    resume: dict[str, Any] = Field(default_factory=dict, description="재개 입력 (분석 결과 · 선택 대기 ViewSet 등, 서버 보관)")
    confirm: ClarifyInfo | None = None


class ConfirmChoice(BaseModel):
    pending_id: str
    choice: str


class ConversationChatRequest(ChatRequest):
    conversation_id: str = Field(..., pattern=ID_PATTERN)
    # [11차] 예전 request_id. 부모 ChatRequest.chat_id(선택)를 대화 API 에서는 필수로 — 질문·답변 하나, 제출마다 새 값
    chat_id: str = Field(..., pattern=ID_PATTERN, description="질문·답변 하나의 id (제출마다 새 값, 같은 값 재전송은 기존 결과)")
    expected_rev: int = Field(0, ge=0, description="확정된 대화 버전 (첫 요청 0)")
    pending_id: str | None = Field(None, description="selections · view_selections · compare 로 이어갈 때 현재 pending")
    confirm: ConfirmChoice | None = None
    compare: list[SelectionItem] | None = Field(None, description="'둘 다 비교' — 같은 pending 에서 두 선택을 함께 평가")
    context: str | None = Field(None, description="Redis 가 없을 때 서버가 서명한 상태 (응답 conversation.context 그대로)")
    answer_mode: Literal["default", "modules"] = "modules"
    auto_select: bool = False


class ConversationInfo(BaseModel):
    conversation_id: str
    chat_id: str
    rev: int
    turn_no: int
    action: Action | None = None
    by: str | None = None
    rerun: list[str] = Field(default_factory=list)
    skipped: list[str] = Field(default_factory=list)
    llm_calls: int = 0
    completed_question: str | None = None
    last_ok_advanced: bool = False
    pending_id: str | None = None
    confirm: ClarifyInfo | None = None
    commit_status: Literal["committed", "unconfirmed"] = "committed"
    mode: Literal["redis", "context", "single"] = "redis"
    context: str | None = None
    compare: list[dict[str, Any]] | None = None
    notes: list[str] = Field(default_factory=list)
    progress: list[dict[str, Any]] | None = Field(None, description="단계별 진행·입출력 요약 (§16)")
