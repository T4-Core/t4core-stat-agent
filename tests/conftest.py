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


# [NEW 11-23] OKF 지식 카탈로그: 내 PC 의 실제 빌드(storage/okf_build/CURRENT)가 테스트에 섞이지 않게 비어 있는 폴더로.
# 빌드를 쓰는 테스트(test_okf*.py)는 자기 빌드를 만들어 config.OKF_BUILD_DIR 을 다시 바꾼다
@pytest.fixture(autouse=True)
def _isolated_okf(tmp_path_factory, monkeypatch):
    from backend.core import config
    d = tmp_path_factory.mktemp("okf_none")
    monkeypatch.setattr(config, "OKF_DIR", d / "okf")
    monkeypatch.setattr(config, "OKF_BUILD_DIR", d / "okf_build")
