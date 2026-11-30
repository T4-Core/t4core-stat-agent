"""대화 모델 선택 (configs/llm.yaml) · GPT 경로 — 실제 호출 없음 (llm._post_openai 를 가짜로)"""
import json

import pytest

from backend.core import llm as L
from backend.rag.query_analyzer import config as QC

MSG = [{"role": "user", "content": "q"}]


@pytest.fixture
def opost(monkeypatch):
    calls, reject = [], {}

    def fake(path, body, timeout=60):
        b = json.loads(json.dumps(body))
        calls.append({"path": path, "body": b, "timeout": timeout})
        for p in reject.get(b["model"], ()):
            if p in b:
                raise L.HcxError(400, "unsupported_parameter", f"Unsupported parameter: '{p}'", param=p)
        return {"choices": [{"message": {"content": '```json\n{"order": [1, 2]}\n```'}, "finish_reason": "stop"}]}
    monkeypatch.setattr(L, "_post_openai", fake)
    monkeypatch.setattr(L, "_OPENAI_DROPPED", {})
    monkeypatch.setattr(L, "LLM_CONFIG", {"openai": {"reasoning_effort": "none"}})
    return calls, reject


def test_provider_of():
    assert L.provider_of("gpt-6.1-sol") == "openai" and L.provider_of("GPT-6luna") == "openai"
    assert L.provider_of("HCX-007") == "hcx" and L.provider_of("") == "hcx" and L.provider_of(None) == "hcx"


def test_config_choice(tmp_path, monkeypatch):
    monkeypatch.delenv("HCX_MODEL", raising=False)
    assert L.chat_model_of({}) == "HCX-007"                              # 설정 없음 = 기존 동작
    p = tmp_path / "llm.yaml"
    p.write_text('chat_model: "gpt-6-sol"\nopenai:\n  reasoning_effort: "none"\n', encoding="utf-8")
    assert L.chat_model_of(L.load_llm_config(p)) == "gpt-6-sol"
    p.write_text('chat_model: ""\n', encoding="utf-8")
    monkeypatch.setenv("HCX_MODEL", "HCX-005")
    assert L.chat_model_of(L.load_llm_config(p)) == "HCX-005"            # 비우면 .env 의 HCX_MODEL
    assert L.load_llm_config(tmp_path / "없음.yaml") == {}
    p.write_text("- a\n", encoding="utf-8")
    with pytest.raises(ValueError):
        L.load_llm_config(p)


def test_config_path_env(monkeypatch, tmp_path):
    monkeypatch.setenv("LLM_CONFIG", "none")
    assert L.llm_config_path() is None
    monkeypatch.setenv("LLM_CONFIG", str(tmp_path / "x.yaml"))
    assert L.llm_config_path() == tmp_path / "x.yaml"
    monkeypatch.delenv("LLM_CONFIG")
    assert L.llm_config_path().name == "llm.yaml"


def test_tests_stay_on_hcx():
    assert L.provider_of(L.CHAT_MODEL) == "hcx"                         # conftest 의 LLM_CONFIG=none


def test_openai_structured(opost):
    calls, _ = opost
    out = L.chat(MSG, schema={"type": "object"}, max_tokens=200, model="gpt-6-sol")
    c = calls[0]
    b = c["body"]
    assert out == {"order": [1, 2]} and c["path"] == "/chat/completions" and c["timeout"] == 60
    assert b["model"] == "gpt-6-sol" and b["messages"] == MSG and b["max_completion_tokens"] == 200
    assert b["reasoning_effort"] == "none" and b["temperature"] == 0.0
    assert b["response_format"]["type"] == "json_schema" and b["response_format"]["json_schema"]["schema"] == {"type": "object"}


def test_openai_text(opost):
    calls, _ = opost
    assert L.chat(MSG, model="gpt-6-sol").startswith("```json")
    assert "response_format" not in calls[0]["body"]


def test_openai_thinking_keeps_schema(opost):
    calls, _ = opost
    out = L.chat(MSG, schema={"type": "object"}, max_tokens=200, model="gpt-6-sol", thinking="low", with_thinking=True)
    b = calls[0]["body"]
    assert b["reasoning_effort"] == "low" and "response_format" in b                # GPT 는 추론 + 구조화 출력 함께
    assert b["max_completion_tokens"] == 5120 and calls[0]["timeout"] == 180
    assert out["_finish"] == "stop" and out["_thinking"] == ""
    with pytest.raises(ValueError):
        L.chat(MSG, model="gpt-6-sol", thinking="max")


def test_openai_drops_rejected_params(opost):
    calls, reject = opost
    reject["gpt-6-luna"] = {"temperature", "reasoning_effort"}
    assert L.chat(MSG, schema={"type": "object"}, max_tokens=200, model="gpt-6-luna") == {"order": [1, 2]}
    last = calls[-1]["body"]
    assert len(calls) == 3 and "temperature" not in last and "reasoning_effort" not in last
    assert last["max_completion_tokens"] == 5120                                      # 기본 추론 → 토큰 여유
    n = len(calls)
    L.chat(MSG, schema={"type": "object"}, max_tokens=200, model="gpt-6-luna")
    assert len(calls) == n + 1 and calls[-1]["timeout"] == 180                       # 거부된 인자는 다음부터 안 보냄
    L.chat(MSG, model="gpt-6-sol")
    assert "temperature" in calls[-1]["body"]                                         # 다른 모델은 영향 없음


def test_openai_other_400_raises(opost, monkeypatch):
    def bad(path, body, timeout=60):
        raise L.HcxError(400, "model_not_found", "The model does not exist", param="model")
    monkeypatch.setattr(L, "_post_openai", bad)
    with pytest.raises(L.HcxError) as e:
        L.chat(MSG, model="gpt-없음")
    assert e.value.code == "model_not_found"


def test_openai_key_missing(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(L.HcxKeyMissing):
        L._post_openai("/chat/completions", {})


def test_openai_error_shape(monkeypatch):
    class R:
        status_code = 400
        text = ""

        @staticmethod
        def json():
            return {"error": {"message": "Unsupported value: 'temperature'", "type": "invalid_request_error",
                              "param": "temperature", "code": "unsupported_value"}}

    class S:
        def post(self, *a, **k):
            return R()
    monkeypatch.setenv("OPENAI_API_KEY", "x")
    monkeypatch.setattr(L, "_session", lambda: S())
    with pytest.raises(L.HcxError) as e:
        L._post_openai("/chat/completions", {})
    assert e.value.http == 400 and e.value.code == "unsupported_value" and e.value.param == "temperature"


def test_insufficient_quota_not_retried(monkeypatch):
    monkeypatch.setattr(L.time, "sleep", lambda s: None)
    n = [0]

    def fn():
        n[0] += 1
        raise L.HcxError(429, "insufficient_quota", "quota")
    with pytest.raises(L.HcxError):
        L.with_retry(fn)
    assert n[0] == 1


def test_check_settings_follow_provider(monkeypatch):
    monkeypatch.setattr(L, "CHAT_MODEL", "gpt-6-sol")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    s = QC.settings()
    assert s["provider"] == "openai" and s["api_key_env"] == "OPENAI_API_KEY" and s["has_api_key"] is False
    assert "OPENAI_API_KEY" in QC.check_hcx()["error"]
    monkeypatch.setattr(L, "CHAT_MODEL", "HCX-007")
    monkeypatch.setenv("HCX_API_KEY", "x")
    assert QC.settings()["provider"] == "hcx" and QC.settings()["has_api_key"] is True
