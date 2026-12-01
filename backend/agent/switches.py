"""
[NEW 12-01] Generator(backend/agent) 분기 스위치 — 아래 값만 True / False 로 바꾼다

  ① USE_HCX                대화 모델          True = HCX  /  False = configs/llm.yaml 의 chat_model
  ② USE_HCX_PROMPT         프롬프트           True = HCX용  /  False = 다른 모델용 (backend/agent/prompts_other.py)
  ③ TRUST_VIEW_INDICATOR   모듈 3 막는 규칙   권장 1 'View 신뢰' 켬 / 끔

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

# ③ 모듈 3 막는 규칙 — 권장 1 'View 신뢰' (backend/agent/chart_calculate/planner.py)
#   True : 표에 질문 지표와 맞는 항목이 하나도 없어도 보류하지 않고 그 표의 값으로 계산한다.
#          차트 제목은 실제로 쓴 항목 이름, 답변 주의사항에 '질문과 다른 값일 수 있음' 을 붙인다
#   False: 지금처럼 계산을 보류한다
#   어느 쪽이든 그대로 막는 것: 맞는 항목이 따로 있는데 다른 항목을 고른 경우 · 성별 · 지역 · 조건식 · 주기 · 분모 · 연령 합계
TRUST_VIEW_INDICATOR = True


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
