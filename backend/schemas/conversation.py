"""
[NEW] 멀티턴 대화 Agent 입출력 (KOS-63)

  ConversationChatRequest ─▶ 턴 판별(TurnPlan) ─▶ NEW | REFILTER | RECHART | CLARIFY ─▶ ChatResponse + conversation(ConversationInfo)
  상태: TurnState(last_ok) · PendingState(pending) — Redis t4:conv:<id> 또는 서명된 context (backend/agent/conversation/store.py)
"""
from typing import Any, Literal

from pydantic import BaseModel, Field

from backend.schemas.chat import ChatRequest
from backend.schemas.view import SelectionItem

Action = Literal["NEW", "REFILTER", "RECHART", "CLARIFY", "REPHRASE", "COMPUTE"]   # [NEW KOS-66] REPHRASE·COMPUTE = 직전 답변·수치 참조
MAX_DIGITS = 6                    # 참조 연산 결과의 소수점 자릿수 상한
ID_PATTERN = r"^[A-Za-z0-9_.:-]{8,100}$"


class SlotChange(BaseModel):
    op: Literal["add", "replace", "remove"]   # [NEW KOS-65] remove = 제외 (빼고·제외하고)
    values: list[str]
    surfaces: list[str] = Field(default_factory=list, description="사용자 입력에서 찾은 값의 표면 (완성 질문 치환용)")
    # [NEW 19차] 하위 질문이 여럿인 상태에서 변경을 적용할 범위 — 실행(refilter_state)과 국적 누락 검증이 같은 범위를 쓴다
    scope: list[int] | None = Field(None, description="변경을 적용할 하위 질문 번호 (analysis_state.sub_slots 0-based). None = 전체")


class ChartRequestNorm(BaseModel):
    target: str = Field(..., description="내부 차트 코드 (pie · bar · line …, parse_chart_request 의 code)")
    removed: list[str] = Field(default_factory=list, description="'X 말고 Y' 의 X (내부 코드)")
    phrase: str = Field(..., description="표시·문장 교체용 이름 (예: 원그래프)")


class ClarifyInfo(BaseModel):
    kind: Literal["slot", "choice", "selection"]
    question: str
    options: list[dict[str, Any]] = Field(default_factory=list, description="[{id, label}] (kind=choice)")
    reason: str = ""


class RefSpec(BaseModel):
    """[NEW KOS-66] 직전 턴의 답변·수치를 참조하는 요청의 명세 (규칙 R6·R7 또는 HCX 판별이 채우고 서버가 검증한다)"""
    ops: list[str] = Field(default_factory=list, description="COMPUTE 연산: growth_rate | diff | extreme_max | extreme_min (최대 3)")
    count: int | None = Field(None, description="요청한 값 개수 (두 값 = 2). 비우면 연산이 정한다")
    scope: Literal["last", "pair"] = Field("last", description="last = 직전 성공 답변의 값 · pair = 연속한 두 성공 답변의 값(`방금 두 값`)")
    turns: list[int] = Field(default_factory=list, description="명시한 대상 턴 번호 (HCX 판별만)")
    digits: int | None = Field(None, description=f"요청한 소수점 자릿수 (지원 범위 0~{MAX_DIGITS}, 범위 밖은 validate 가 UNSUPPORTED_DIGITS 로 확인)")
    style: list[str] = Field(default_factory=list, description="REPHRASE: one_sentence | no_table | brief | plain")


class TurnPlan(BaseModel):
    action: Action
    refs: RefSpec | None = None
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


class FactRef(BaseModel):
    """[NEW KOS-66] 사용자에게 보인 원값 하나 — 좌표(표·항목·key)와 표시 확인용 값. 연산 때 좌표로 다시 조회한다"""
    fact_id: str                      # t{turn_no}.{n}
    turn_no: int
    label: str                        # "2024년 서울특별시 총인구수"
    item: str | None = None
    key: dict[str, Any] = Field(default_factory=dict, description="CalcInput.key — 이 값을 특정하는 열 값 ({'시점': '2024', …})")
    value: float
    display: str                      # "39,456명"
    unit: str | None = None
    tbl_id: str
    org_id: str | None = None
    prd_se: str | None = None
    kosis_url: str | None = None
    filters: dict[str, Any] = Field(default_factory=dict, description="값을 만든 View 의 단위 필터 (원문표현 제외)")
    measure_sig: str = ""


class ResultRef(BaseModel):
    """[NEW KOS-66] 표시된 연산 결과 — 재서술이 쓸 숫자. 원값 참조(inputs)로 다시 계산할 수 있다"""
    op: str
    value: float | list | None = None
    display: str
    unit: str | None = None
    inputs: list[str] = Field(default_factory=list, description="FactRef.fact_id")


class TurnDigest(BaseModel):
    """[NEW KOS-66] 채팅방 최근 성공 턴 요약 (이력). View 값은 두지 않고 표시된 사실의 좌표·값만 둔다"""
    turn_no: int
    kind: Literal["data", "derived"] = "data"     # derived = COMPUTE·REPHRASE 답변 (last_ok 를 바꾸지 않음)
    question: str
    completed_question: str
    action: Action
    slots: dict[str, list[str]] = Field(default_factory=dict)
    measure_sig: str = ""
    merge_key: str | None = None                 # [NEW] R5 병합 연쇄 기준 (refs.merge_key_of). None = 측정 확정 불가 → 연쇄 중단
    tbl_ids: list[str] = Field(default_factory=list)
    answer: str = ""
    facts: list[FactRef] = Field(default_factory=list)
    results: list[ResultRef] = Field(default_factory=list)
    caveats: list[str] = Field(default_factory=list)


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
    refs: list[dict[str, Any]] = Field(default_factory=list, description="[KOS-66] COMPUTE·REPHRASE 가 쓴 값 [{fact_id, turn_no, label, display}]")
    history_turns: int = Field(0, description="[KOS-66] 채팅방에 보관 중인 성공 턴 요약 수")
    progress: list[dict[str, Any]] | None = Field(None, description="단계별 진행·입출력 요약 (§16)")
