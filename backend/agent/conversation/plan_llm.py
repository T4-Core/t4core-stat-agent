"""[NEW] 판별 LLM 턴 판별 · 완성 질문 요청 (KOS-63) — 규칙으로 정하지 못할 때만
[CHANGED KOS-69] 이전: "HCX 턴 판별" — 호출은 core/llm.chat 이라 configs/llm.yaml 의 chat_model(HCX·GPT)을 따른다

입력은 직전 완성 질문 · 상태 요약 · 확인 중 질문 · 이번 질문뿐이라 프롬프트 크기가 턴 수와 무관하다.
출력은 후보다: validate.validate 가 실패 코드를 내면 그 코드를 붙여 1회만 다시 부르고, 또 실패하면 CLARIFY.
턴당 판별 LLM 호출은 판별 재요청과 완성 질문 요청을 합쳐 최대 2회 (Budget).
"""
from __future__ import annotations

import json

from backend.agent.conversation.chart_norm import normalize, phrase_of
from backend.agent.conversation.validate import explain_codes, is_deterministic
from backend.schemas.conversation import ChartRequestNorm, ClarifyInfo, RefSpec, SlotChange, TurnPlan

MAX_CALLS = 2
MAX_PROMPT_CHARS = 6000

SYSTEM = """너는 통계 질의 대화의 턴 판별기다. 이번 사용자 메시지가 직전 질문과 어떤 관계인지 하나의 action 으로 고른다.
- NEW: 다른 통계(지표·대상)를 묻거나 이전 질문과 무관하다
  [최근 대화]의 서로 다른 통계(표) 여러 개를 합쳐·같이·한 번에 보여 달라는 요청도 NEW 다. completed_question 에 그 턴들의 통계를 모두 넣고
  공통 조건(시점·지역 등)은 한 번만 쓴다. 이 요청을 REPHRASE·COMPUTE 로 내면 MERGE_AS_REF 오류다 (두 action 은 직전 답변 하나만 다룬다)
  단, "새로 조회하지 말고"·"재조회 없이"처럼 재조회 없이 이전 답변의 서로 다른 통계를 하나의 표로 재조합해 달라는 요청은 COMPUTE·REPHRASE 로
  지원하지 않으므로 CLARIFY 로 고르고, 두 통계를 새 질문으로 함께 물어보면 새로 조회해 정리할 수 있다고 짧게 안내한다
- REFILTER: 측정은 그대로이고 조건(시점·지역·성별·연령·국적·조건)만 바뀐다. op 는 add(도·랑·까지) · replace(만·은) · remove(빼고·제외하고)
  'X 빼고'는 remove [X], 'X 말고 Y'·'X 대신 Y'는 replace [Y] (X 는 값에 넣지 않는다). 현재 조건에 없는 값을 remove 하지 않는다
- RECHART: 같은 자료로 차트 유형만 바꾼다. chart.target 은 내부 코드(pie·bar·line·stacked_bar·area·scatter 등)
  메시지에 차트 이름(원·막대·꺾은선·누적 막대 등)이 있을 때만 RECHART 다. '나눠서 보여줘'·'X별로'는 차트 요청이 아니다. '그래프 빼줘'·'차트 없이'도 RECHART 가 아니다
- COMPUTE: 새 자료 없이 방금 답변에 보인 값으로 연산한다. refs.ops 에 growth_rate(증감률)·diff(차이)·extreme_max(더 큰 쪽)·extreme_min(더 작은 쪽),
  refs.count 에 값 개수, '방금 두 값'이면 refs.scope=pair, '둘 중'이면 last, refs.digits 에 요청한 소수점 자릿수
- REPHRASE: 방금 답변을 형식만 바꿔 다시 쓴다. refs.style 에 one_sentence·no_table·brief·plain
  COMPUTE·REPHRASE 에는 changed_slots·chart 를 쓰지 않는다. 새 시점·지역·성별·지표가 필요하면 위 action 을 쓴다
- CLARIFY: 위 중 하나로 정할 수 없거나 지원하지 않는 요청이다. clarify.question 에 짧게 안내·질문 문장, kind 는 choice
NEW도 이전 질문의 후속일 수 있다. NEW이면 completed_question에 독립적으로 분석 가능한 완성 질문을 쓴다.
completed_question 에는 통계 요청(시점·지역·대상·지표·분류 축)만 적는다. 출력 형식·제어 지시("표로 만들어줘", "표 하나를 만들어줘", "마크다운으로", "CSV로", "그래프는 빼줘", "차트 없이", "새로 조회하지 말고" 등)는 넣지 않는다.
후속 질문은 생략된 시점·지역·통계 대상을 이전 상태에서 복원하되, 이번에 명시한 조건은 우선한다.
분류 축 변경(남녀 비율 → 연령별 비율)은 NEW로 새 표를 검색한다. 인구·비율은 유지하고 남녀 구분을 연령 구분으로 교체한다.
분류 축 추가('성별도 나눠서', '지역별로도')는 NEW다. 기존 분류 축은 유지하고 새 축을 더한 완성 질문을 쓴다.
시점은 이전 상태의 확정 연도를 사용한다. 무관한 새 질문에는 이전 조건·대상을 붙이지 않는다. 의미가 불명확하면 CLARIFY한다.
확인 중인 질문이 있으면 이번 메시지가 그 답인지 answers_pending 에 적는다.
JSON 만 출력한다:
{"action": "...", "changed_slots": {"슬롯": {"op": "add|replace|remove", "values": ["값"]}}, "chart": {"target": "코드", "removed": ["코드"]} | null,
 "completed_question": "NEW일 때 완성 질문, 그 외 null", "refs": {"ops": ["growth_rate"], "count": 2, "scope": "last|pair", "digits": 1, "style": ["one_sentence"]} | null, "answers_pending": false, "clarify": {"kind": "choice", "question": "...", "options": [{"id": "...", "label": "..."}]} | null, "reason": "짧게"}"""

FEW_SHOT = [
    ("2025년 서울 남녀 인구 비율", "연령별 비율로 보면?", {"action": "NEW", "changed_slots": {},
     "completed_question": "2025년 서울 연령별 인구 비율"}),
    ("2025년 서울 연령별 인구 비율", "성별도 나눠서 보여줘", {"action": "NEW", "changed_slots": {},
     "completed_question": "2025년 서울 연령별 성별 인구 비율"}),
    ("2023년 부산 출생아 수", "광주는?", {"action": "REFILTER", "changed_slots": {"지역": {"op": "replace", "values": ["광주광역시"]}}}),
    ("2023년 부산 출생아 수", "울산도 같이", {"action": "REFILTER", "changed_slots": {"지역": {"op": "add", "values": ["울산광역시"]}}}),
    ("2022년 대전 출생아수 5,000명, 2023년 4,500명", "방금 두 값으로 증감률 알려줘", {"action": "COMPUTE", "refs": {"ops": ["growth_rate"], "count": 2, "scope": "pair"}}),
    ("2023년 대전 광주 인구", "한 문장으로 짧게 정리해줘", {"action": "REPHRASE", "refs": {"style": ["one_sentence", "brief"]}}),
    ("2023년 대전 광주 울산 출생아 수", "광주 빼고", {"action": "REFILTER", "changed_slots": {"지역": {"op": "remove", "values": ["광주광역시"]}}}),
    ("2022년 대전 광주 출생아 수", "대전 말고 광주만", {"action": "REFILTER", "changed_slots": {"지역": {"op": "replace", "values": ["광주광역시"]}}}),
    ("2022년 전국 혼인 건수", "이혼 건수는?", {"action": "NEW", "changed_slots": {}}),
    ("2021년 경기 1인가구 수", "꺾은선으로 바꿔", {"action": "RECHART", "chart": {"target": "line", "removed": []}}),
    ("2021년 경기 1인가구 수", "막대 말고 원으로", {"action": "RECHART", "chart": {"target": "pie", "removed": ["bar"]}}),
    ("2020년 강원 고령인구비율", "여자만 보면?", {"action": "REFILTER", "changed_slots": {"성별": {"op": "replace", "values": ["여자"]}}}),
    ("2020년 강원 고령인구비율", "그럼 실업률이랑 2021년도", {"action": "CLARIFY", "clarify": {
        "kind": "choice", "question": "실업률을 새로 볼까요, 2021년 고령인구비율을 볼까요?",
        "options": [{"id": "new", "label": "실업률"}, {"id": "refilter", "label": "2021년 고령인구비율"}]}}),
    ("2019년 제주 관광객 수", "그거 좋네", {"action": "CLARIFY", "clarify": {
        "kind": "choice", "question": "이어서 무엇을 볼까요?", "options": []}}),
    # [NEW KOS-69] 4번째 항목 = [최근 대화] 블록. 다른 통계 두 턴을 합치는 요청은 이력이 있어야 의미가 있다
    ("2020년 부산 사망자 수", "두 표 합쳐서 보여줘", {"action": "NEW", "changed_slots": {},
     "completed_question": "2020년 부산 출생아 수와 사망자 수"},
     "#1 2020년 부산 출생아 수\n#2 2020년 부산 사망자 수"),
]


class Budget:
    def __init__(self, limit=MAX_CALLS):
        self.limit, self.used = limit, 0

    def take(self) -> bool:
        if self.used >= self.limit:
            return False
        self.used += 1
        return True


def _default_chat(messages, schema=None, max_tokens=800):
    """구조화 출력 스키마 없이 부르고 응답 글의 JSON 을 읽는다 (프롬프트에 형식을 적음)"""
    from backend.core.llm import chat, parse_json
    out = chat(messages, schema=schema, max_tokens=max_tokens)
    return parse_json(out) if isinstance(out, str) else out


def summary_of(last_ok: dict | None) -> dict:
    if not last_ok:
        return {}
    st = last_ok.get("analysis_state") or {}
    return {"슬롯": {k: v for k, v in (st.get("raw_slots") or {}).items() if v},
            "차트": (last_ok.get("chart_request") or {}).get("phrase"),
            "표": [s.get("source", {}).get("tbl_nm") or s.get("tbl_ids", [None])[0] for s in last_ok.get("selected") or []][:4]}


def history_block(history: list[dict] | None, limit_chars: int = 2000) -> str:
    """[최근 대화] — 한 줄에 한 성공 턴: #번호 완성 질문 | 표시된 값 (최신부터 채워 상한을 넘으면 오래된 턴을 뺀다)"""
    lines = []
    for h in reversed(history or []):
        facts = ", ".join(f"{f.get('label')} {f.get('display')}" for f in (h.get("facts") or [])[:4])
        lines.append(f"#{h.get('turn_no')} {h.get('completed_question')}" + (f" | 값: {facts}" if facts else ""))
    out, size = [], 0
    for line in lines:
        size += len(line) + 1
        if size > limit_chars:
            break
        out.append(line)
    return "\n".join(reversed(out))


def build_messages(question, last_ok, pending, errors=None, history=None):
    from backend.rag.query_analyzer.slots import wrap_question
    msgs = [{"role": "system", "content": SYSTEM}]
    for prev, q, out, *hist in FEW_SHOT:                 # [CHANGED KOS-69] 이전: for prev, q, out in FEW_SHOT
        block = f"[최근 대화]\n{hist[0]}\n" if hist else ""
        msgs += [{"role": "user", "content": f"[이전 질문] {prev}\n{block}{wrap_question(q)}"},
                 {"role": "assistant", "content": json.dumps(out, ensure_ascii=False)}]
    user = [f"[이전 질문] {(last_ok or {}).get('completed_question') or '(없음)'}",
            f"[이전 상태] {json.dumps(summary_of(last_ok), ensure_ascii=False)[:1500]}"]
    if history:
        user.append("[최근 대화]\n" + history_block(history))
    if pending:
        user.append(f"[확인 중] {pending.get('question') or ''} (kind={pending.get('kind')})")
    if errors:
        user.append(f"[이전 출력 오류] {', '.join(errors)} — 오류를 고쳐 다시 출력")
    user.append(wrap_question(question[:500]))
    msgs.append({"role": "user", "content": "\n".join(user)[:MAX_PROMPT_CHARS]})
    return msgs


class PlanFormatError(ValueError):
    """판별 출력의 형식 오류 — 메시지가 그대로 검증 오류 코드(BAD_OP:<op> 등)가 된다"""


def to_plan(out: dict) -> TurnPlan:
    if not isinstance(out, dict):
        raise ValueError("판별 출력이 JSON 객체가 아님")
    ch = out.get("chart") or None
    chart = None
    if ch and ch.get("target"):
        phrase = phrase_of(ch["target"])
        chart = ChartRequestNorm(target=ch["target"], removed=[c for c in ch.get("removed") or [] if c],
                                 phrase=phrase or str(ch["target"]))
    slots = {}
    for k, v in (out.get("changed_slots") or {}).items():
        if not isinstance(v, dict):
            continue
        if v.get("op") not in ("add", "replace", "remove"):
            raise PlanFormatError(f"BAD_OP:{v.get('op')}")        # 알 수 없는 op 를 replace 로 바꿔 읽지 않는다
        slots[k] = SlotChange(op=v["op"], values=[str(x) for x in v.get("values") or []])
    cl = out.get("clarify") or None
    clarify = ClarifyInfo(kind="choice", question=cl.get("question") or "어떻게 이어갈까요?",
                          options=[o for o in cl.get("options") or [] if isinstance(o, dict)]) if cl else None
    completed = out.get("completed_question")
    refs = None
    if isinstance(out.get("refs"), dict):
        r = out["refs"]
        try:
            refs = RefSpec(ops=[str(o) for o in r.get("ops") or []][:4], count=r.get("count"),
                           scope=r.get("scope") if r.get("scope") in ("last", "pair") else "last",
                           turns=[int(t) for t in r.get("turns") or []][:4], digits=r.get("digits"),
                           style=[str(x) for x in r.get("style") or []][:4])
        except (ValueError, TypeError) as e:
            raise PlanFormatError(f"BAD_REFS:{e.__class__.__name__}") from e
    return TurnPlan(action=out.get("action"), by="hcx", changed_slots=slots, chart=chart, clarify=clarify, refs=refs,
                    completed_question=completed.strip() or None if isinstance(completed, str) else None,
                    answers_pending=bool(out.get("answers_pending")), reason=str(out.get("reason") or "")[:200])


def classify_llm(question, last_ok, pending, check, budget: Budget, chat_fn=None,
                 history=None) -> tuple[TurnPlan, list[str]]:
    """check(plan) → 실패 코드. 1회 재요청 후에도 실패하면 CLARIFY"""
    chat_fn = chat_fn or _default_chat
    errors: list[str] = []
    for _ in range(2):
        if not budget.take():
            break
        try:
            plan = to_plan(chat_fn(build_messages(question, last_ok, pending, errors, history), schema=None, max_tokens=800))
            if plan.chart is None and plan.action == "RECHART":
                plan.chart = normalize(question)
        except PlanFormatError as e:
            errors = [str(e)]                                    # BAD_OP:<op> — 오류 코드를 붙여 재요청
            continue
        except Exception as e:  # noqa: BLE001 (HcxError · 형식 오류 → 실패 코드로)
            errors = [f"FORMAT:{e.__class__.__name__}"]
            continue
        errors = check(plan)
        if not errors:
            return plan, []
        if is_deterministic(errors):
            break                                                # 같은 입력이면 같은 오류 — 재요청하지 않고 바로 알린다
    if is_deterministic(errors):
        label = "제거 불가" if all(e.startswith("REMOVE_") for e in errors) else "실행 불가"
        return TurnPlan(action="CLARIFY", by="fallback", reason=f"{label}: {errors}",
                        clarify=ClarifyInfo(kind="choice", question=explain_codes(errors), reason=",".join(errors))), errors
    return TurnPlan(action="CLARIFY", by="fallback", reason=f"판별 실패: {errors}", clarify=ClarifyInfo(
        kind="choice", question="질문을 어떻게 이어갈지 정하지 못했어요. 이전 질문에 조건을 바꿀까요, 새 질문으로 볼까요?",
        options=[{"id": "refilter", "label": "이전 질문에서 조건만 바꾸기"}, {"id": "new", "label": "새 질문으로 보기"}],
        reason=",".join(errors))), errors


COMPOSE_SYSTEM = """이전 질문의 문장을 그대로 두고 바뀐 조건만 반영한 완성 질문 한 문장을 만든다.
분모 관계(…중 … 비율), '원값 그대로', 지수 환산 같은 표현은 바꾸지 않는다.
출력 형식·제어 지시('표로 만들어줘', '마크다운으로', 'CSV로', '그래프 빼줘', '새로 조회하지 말고' 등)는 넣지 않는다.
op 가 remove 인 값은 질문에서 빼고, [확정 조건]이 있으면 그 슬롯에는 확정 값만 남긴다. JSON 만: {"question": "..."}"""


def compose_llm(prev_completed, changes: dict, budget: Budget, chat_fn=None, final: dict | None = None) -> str | None:
    if not budget.take():
        return None
    from backend.rag.query_analyzer.slots import wrap_question
    chat_fn = chat_fn or _default_chat
    ch = {k: {"op": v.op, "values": v.values} for k, v in changes.items()}
    msgs = [{"role": "system", "content": COMPOSE_SYSTEM},
            {"role": "user", "content": f"[이전 질문] {wrap_question(prev_completed)}\n[바뀐 조건] {json.dumps(ch, ensure_ascii=False)}"
                                + (f"\n[확정 조건] {json.dumps(final, ensure_ascii=False)}" if final else "")}]
    try:
        out = chat_fn(msgs, schema=None, max_tokens=300)
        return str((out or {}).get("question") or "").strip() or None
    except Exception:  # noqa: BLE001
        return None
