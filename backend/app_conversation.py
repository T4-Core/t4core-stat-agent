"""
[NEW] 멀티턴 대화 진입점 (KOS-63) — 기존 앱 + /api/v1/conversation/*

  uvicorn backend.app_conversation:app        기존 엔드포인트 전체 + 멀티턴 대화
  uvicorn backend.main:app                    기존과 같음 (멀티턴 대화 없음)

backend/main.py 를 고치지 않으려고 기존 app 객체에 라우터를 붙인다. 같은 프로세스에서 두 모듈을 함께 import 하면
같은 FastAPI 객체에 라우터가 붙으므로, backend.main:app 은 별도 프로세스로 띄운다.
배포 전환(compose backend command)은 별도 PR.
"""
from backend.api import conversation
from backend.main import app

if not getattr(app.state, "conversation_router", False):   # 모듈을 다시 불러와도 한 번만
    app.include_router(conversation.router)
    app.state.conversation_router = True

__all__ = ["app"]
