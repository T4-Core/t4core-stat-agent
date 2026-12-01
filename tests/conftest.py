import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent  # 저장소 루트
sys.path.insert(0, str(ROOT))

# 내 PC 의 configs/llm.yaml 이 GPT 를 골라도 테스트(가짜 HCX _post · 시나리오 하위 프로세스)는 HCX 경로로
os.environ["LLM_CONFIG"] = "none"
os.environ["SEARCH_CONFIG"] = "none"  # configs/search.yaml (재정렬 켬 등) 을 읽지 않음 — 테스트는 엔진 기본값


# [NEW 11-17] 모듈 3 의 run_steps 는 한 단계의 예기치 못한 예외를 사유("내부 오류로 계산하지 못함")로 바꿔 요청 전체가 멈추지 않게 한다.
# 그러면 버그가 사유 문구 뒤로 숨으므로, 테스트에서는 그 로그가 남으면 실패시킨다 (일부러 일으키는 테스트는 @pytest.mark.internal_error_ok)
import pytest  # noqa: E402


def pytest_configure(config):
    config.addinivalue_line("markers", "internal_error_ok: run_steps 의 내부 오류 처리를 일부러 확인하는 테스트")


@pytest.fixture(autouse=True)
def _no_hidden_internal_errors(request, caplog):
    yield
    if request.node.get_closest_marker("internal_error_ok"):
        return
    hidden = [r.getMessage() for r in caplog.records if "내부 오류로 계산하지 못함" in r.getMessage()]
    assert not hidden, f"계산 중 예기치 못한 예외가 사유 뒤에 숨었다: {hidden}"


# [NEW 12-01] backend/agent/switches.py 의 '권장 1 View 신뢰' 스위치(기본 켬)를 끈 상태로 돌린다.
# 표에 질문 지표와 맞는 항목이 없으면 계산을 보류하는 동작(스위치 끔)을 확인하는 테스트가 @pytest.mark.usefixtures("trust_view_off") 로 쓴다
@pytest.fixture
def trust_view_off(monkeypatch):
    from backend.agent import switches
    monkeypatch.setattr(switches, "TRUST_VIEW_INDICATOR", False)


# [NEW 11-23] OKF 지식 카탈로그: 내 PC 의 실제 빌드(storage/okf_build/CURRENT)가 테스트에 섞이지 않게 비어 있는 폴더로.
# 빌드를 쓰는 테스트(test_okf*.py)는 자기 빌드를 만들어 config.OKF_BUILD_DIR 을 다시 바꾼다
@pytest.fixture(autouse=True)
def _isolated_okf(tmp_path_factory, monkeypatch):
    from backend.core import config
    d = tmp_path_factory.mktemp("okf_none")
    monkeypatch.setattr(config, "OKF_DIR", d / "okf")
    monkeypatch.setattr(config, "OKF_BUILD_DIR", d / "okf_build")
