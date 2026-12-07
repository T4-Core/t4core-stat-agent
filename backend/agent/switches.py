"""
[NEW 12-01] Generator(backend/agent) 분기 스위치 — 아래 값만 True / False 로 바꾼다

  ① USE_HCX                대화 모델          True = HCX  /  False = configs/llm.yaml 의 chat_model
  ② USE_HCX_PROMPT         프롬프트           True = HCX용  /  False = 다른 모델용 (backend/agent/prompts_other.py)
  ③ TRUST_VIEW_INDICATOR   모듈 3 'View 신뢰' 켬 / 끔 (권장 1 + 비어 있는 차트 · 계산을 View 값 그대로)
  ④ USE_RESULT_JUDGE       [NEW 12-03] 결과 판정 LLM 켬 / 끔 (모듈 3 결과가 질문의 답 · 참고 · 무관인지, answer_compose/review.py)
  ⑤ USE_VIEW_PICK          [NEW 12-05] View 고르기 LLM 켬 / 끔 ([CHANGED 12-06] LLM 이 1 · 2 · 3순위 View 를 모두 보고 가장 맞는 것을 고름,
                           backend/agent/view_pick.py)
  ⑥ TRUST_LLM_ITEM         [NEW 12-06] 모듈 3 항목 신뢰 켬 / 끔 (LLM 이 고른 항목을 지표 이름 규칙으로 바꾸거나 막지 않음)

적용 범위: 모듈 2 (measure 판단) · 모듈 3 (계산 계획 · 막는 규칙) · 모듈 6 (답변 문장) · 기본 답변 (answer.py).
질의 분석 · 검색(backend/rag)은 이 파일을 따르지 않는다 — 그쪽 대화 모델은 configs/llm.yaml 의 chat_model 그대로.
값은 부를 때마다 읽는다 → 노트북에서 `from backend.agent import switches; switches.USE_HCX = False` 처럼 바꿔도 바로 적용된다.
"""
import os

# ① 대화 모델 (모듈 2 · 모듈 3 · 모듈 6 · 기본 답변)
#   True : HCX (.env 의 HCX_MODEL, 없으면 HCX-007). configs/llm.yaml 의 chat_model 이 gpt 여도 agent 는 HCX 로 부른다
#   False: configs/llm.yaml 의 chat_model (gpt 로 시작하면 OpenAI · 키 .env 의 OPENAI_API_KEY).
#          chat_model 이 비어 있으면 결국 HCX 다 (backend/core/llm.py 의 기본)
USE_HCX = False

# ② 프롬프트 (모듈 2 measure · 모듈 3 계산 계획 · 모듈 6 답변 · 기본 답변)
#   True : HCX용 — 지금 프롬프트 (backend/agent/prompts.py, 모듈 2 는 chart_type_measure.py)
#   False: 다른 모델용 — backend/agent/prompts_other.py (처음에는 HCX용 복사본. 고치면 이쪽만 바뀐다)
USE_HCX_PROMPT = False

# ③ 모듈 3 'View 신뢰' — 검색이 준 View 를 믿고 간다 (backend/agent/chart_calculate/planner.py)
#   True :
#     · 권장 1: 표에 질문 지표와 맞는 항목이 하나도 없어도 보류하지 않고 그 표의 값으로 계산한다.
#               차트 제목은 실제로 쓴 항목 이름, 답변 주의사항에 '질문과 다른 값일 수 있음' 을 붙인다
#     · [NEW 12-02] 그래도 차트나 질문용 계산이 비면 받은 View 를 값 그대로(raw) 계획 · 계산으로 넘긴다 →
#               모듈 5 가 그리고 모듈 6 이 답한다 (값 조회와 같은 경로)
#         ② 막는 규칙(성별 · 지역 · 조건식 · 주기 · 분모 · 연령 합계 · 다른 항목을 고름)에 걸린 경우 → '참고' 로 표시
#            (차트 제목 끝 '(참고)', 답변은 계산하지 못한 사유를 먼저 밝히고 '참고로 …')
#         ③ HCX 가 계획을 주지 않았거나 쓸 표를 정하지 않은 경우 → 값 조회 질문이면 정식 답,
#            증감률 같은 계산을 물은 질문이면 '참고' 로 표시
#   False: 지금처럼 보류한다 (②·③ 은 차트도 답변 숫자도 없다)
TRUST_VIEW_INDICATOR = True

# ④ [NEW 12-03] 결과 판정 LLM (backend/agent/answer_compose/review.py) — 모듈 3 다음, 차트 · 답변 전에 한 번
#   True : 규칙으로 풀리지 않은 '참고' 결과가 있거나 결과가 둘 이상의 하위 질문에 걸쳐 있으면 대화 모델을 1번 더 부른다
#          (같은 자료면 '찾지 못했어요' · '(참고)' 를 풀고, 질문과 무관한 결과는 답변에서 뺀다)
#   False: 규칙 판정만 ('-계' · '(계)' · 단위 괄호만 다른 이름) — LLM 을 더 부르지 않는다
USE_RESULT_JUDGE = True

# ⑤ [NEW 12-05] View 고르기 (backend/agent/view_pick.py) — QA 앞 · 모듈 2 입력을 만든 직후에 한 번
#   True : 하위 질문마다 View 가 2개 이상이면 대화 모델을 1번 더 불러, 1 · 2 · 3순위 View 를 모두 보고 질문에 가장 맞는 View 를 고르게 한다.
#          고른 View 를 1순위로 올린다 (모듈 2 · 3 · 5 · 6 이 모두 그 View 를 쓴다)
#          [CHANGED 12-06] 이전: LLM 은 View 마다 빠진 것만 적고, 1순위에 빠진 것이 있을 때만 빠진 것 없는 View 로 바꿨다
#   False: 검색 순서 그대로 — LLM 을 더 부르지 않는다
#   첫 질문 경로(backend/agent/pipeline.run_chat)와 멀티턴(backend/agent/conversation) 모두 이 값을 따른다. 사용자가 표를 직접 고른 턴 · 멀티턴 RECHART(같은 자료로 차트만)는 끈다
#   [CHANGED KOS-69] 이전: 첫 질문 경로에서만 돈다. 멀티턴은 켜서 넘기지 않으므로 이 값과 상관없이 그대로
USE_VIEW_PICK = True

# ⑥ [NEW 12-06] 모듈 3 항목 신뢰 (backend/agent/chart_calculate/planner.py 의 trust_picks · trust_rows)
#   True : 모듈 3 LLM 이 고른 항목을 그대로 쓴다. 지표 이름 · 성별이 질문과 달라 보여도 다른 항목으로 바꾸거나 보류하지 않고,
#          '찾지 못했어요. 대신 …' (참고) 표시도 하지 않는다
#          (예: '다문화 출생아수' 를 골랐는데 지표 '출생아수' 와 다르다며 '전체 출생아수' 로 바꾸던 규칙을 끈다)
#          LLM 이 항목을 비워 둔 선택만 지금 규칙으로 채운다 (지표가 9가지 섞인 차트가 비지 않게 — 골든 T2-treemap)
#   False: 지금처럼 지표 이름 규칙으로 확인한다 (다르면 맞는 항목으로 바꾸거나 계산을 보류)
#   ⑤ 와 같이 첫 질문 경로와 멀티턴 모두 이 값을 따른다 (멀티턴 COMPUTE 는 서버가 만든 Decision 으로 계산해 무관)
#   [CHANGED KOS-69] 이전: ⑤ 와 같이 첫 질문 경로에서만 돈다. 멀티턴은 켜서 넘기지 않으므로 이 값과 상관없이 지금 규칙 그대로
TRUST_LLM_ITEM = True

# [NEW 12-02] 테스트는 내 PC 의 분기 값(위에서 바꾼 True/False)을 따라가지 않고 기본값으로 돈다 — tests/conftest.py 가 AGENT_SWITCHES=default 를 둔다
#   (configs/llm.yaml 의 LLM_CONFIG=none 과 같은 이유: 별도 프로세스로 도는 시나리오 테스트도 같은 값을 받는다). 평소 실행에는 영향 없음
#   [NEW 12-03] 테스트에서는 결과 판정 LLM 을 끈다 (가짜 chat 의 응답 순서가 밀리지 않게 · 실제 LLM 을 부르지 않게). 켜서 보는 테스트는 직접 켠다
if os.getenv("AGENT_SWITCHES", "").strip().lower() == "default":
    USE_HCX, USE_HCX_PROMPT, TRUST_VIEW_INDICATOR, USE_RESULT_JUDGE = True, True, True, False
    USE_VIEW_PICK = False    # [NEW 12-05] 테스트에서는 View 고르기 LLM 도 끈다 (켜서 보는 테스트는 직접 켠다)
    TRUST_LLM_ITEM = False   # [NEW 12-06] 테스트에서는 모듈 3 항목 신뢰도 끈다 (지금 규칙을 보는 테스트가 그대로 돈다. 켜서 보는 테스트는 직접 켠다)


def chat_model() -> str | None:
    """agent 가 부를 대화 모델 이름. None 이면 backend/core/llm.py 의 기본 (= configs/llm.yaml 의 chat_model)"""
    if USE_HCX:
        return (os.getenv("HCX_MODEL") or "").strip() or "HCX-007"
    return None


def prompt(name: str, hcx: str) -> str:
    """지금 쓸 프롬프트. hcx = HCX용 글 (부르는 쪽이 가진 것), name = prompts_other.py 의 같은 이름"""
    if USE_HCX_PROMPT:
        return hcx
    from backend.agent import prompts_other
    return getattr(prompts_other, name)


def other_llm() -> bool:
    """[NEW 12-02] agent 가 실제로 부르는 대화 모델이 HCX 가 아닌가.
    USE_HCX = False 이고 configs/llm.yaml 의 chat_model 이 HCX 가 아닐 때(gpt …) True. chat_model 이 비어 있으면 결국 HCX 라 False.
    True 일 때만 동작하는 것 (HCX 는 지금 그대로):
      · 모듈 3: View 를 대신 보여 줄 때의 문장 '요청한 ○○ 자료를 찾지 못했어요. 대신, 요청하신 질문과 관련된 △△ 자료가 있어 보여드릴게요.'
                권장 1(지표 대체)도 '참고' 로 표시 · 성별 · 지역을 찾지 못하면 대신 보여 주지 않고 '찾지 못했어요' 만 · 성별 열 검사
      · 모듈 6: 대화 모델 호출이 실패해 규칙 문장으로 답할 때 실패 안내 · 계산 결과가 없으면 '찾지 못했어요' 문장만"""
    if USE_HCX:
        return False
    from backend.core.llm import CHAT_MODEL, provider_of
    return provider_of(CHAT_MODEL) != "hcx"


def reference_flow() -> bool:
    """[NEW 12-02] 참고 답변을 '찾지 못했어요 → 대신, … 보여드릴게요 → 수치' 흐름으로 쓰는가: 다른 LLM 을 부르거나 다른 모델용 프롬프트를
    쓸 때. 모듈 6 의 참고 문장 검사(answer_compose/placeholder.reference_problems)가 이 흐름도 통과시킨다 (프롬프트와 검사가 어긋나지 않게)"""
    return other_llm() or not USE_HCX_PROMPT


def summary() -> str:
    """실행 기록용 한 줄 (모듈 결과 notes 에 남긴다. 어느 분기로 돌린 결과인지 나중에 비교할 수 있게)"""
    if USE_HCX:
        model = f"HCX ({chat_model()})"
    else:
        try:
            from backend.core.llm import CHAT_MODEL
            model = f"configs/llm.yaml ({CHAT_MODEL})"
        except Exception:  # noqa: BLE001  (기록용이라 실패해도 답변은 낸다)
            model = "configs/llm.yaml"
    return (f"분기: 모델 {model} · 프롬프트 {'HCX용' if USE_HCX_PROMPT else '다른 모델용'} · "
            f"View 신뢰 {'켬' if TRUST_VIEW_INDICATOR else '끔'}")
    # [NEW 12-03] ④ 결과 판정 LLM 의 켬 · 끔은 이 줄에 넣지 않는다 (tests/test_agent_switches.py 가 이 줄을 그대로 비교한다).
    #   꺼져 있어 LLM 판정을 건너뛰면 review.py 가 '[결과 판정] … 꺼짐' 메모를 남긴다
