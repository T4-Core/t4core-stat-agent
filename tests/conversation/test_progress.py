"""진행 단계 기록 (§16) — 순서·상태·경과, 요약 상한, 세션 확인, 메모리 보관 상한, 동시 기록, 모듈 감싸기"""
import json
import threading
import time

import pytest

from backend.agent.conversation import progress as pg
from backend.agent.conversation.store import RedisStore, StoreError
from tests.conversation.fake_redis import FakeRedis

SID = "session-0123456789abcdef"


def test_steps_order_status_and_classify_auto_close():
    p = pg.Progress("req-0001", SID, pg.MemorySink())
    p.start("classify")
    with pg.use(p):
        with pg.step("analyze") as s:
            time.sleep(0.01)
            s.summary = {"상태": "ok"}
    p.end("classify", {"action": "NEW"})          # 판별 요약은 끝에 채움 (이미 닫힌 단계)
    p.skip("search", "되묻기")
    p.finish()
    steps = p.view()
    assert [s["key"] for s in steps] == ["classify", "analyze", "search"]
    assert [s["status"] for s in steps] == ["done", "done", "skipped"]
    assert steps[0]["summary"] == {"action": "NEW"} and steps[1]["elapsed_ms"] >= 10
    assert steps[1]["label"] == "질의 분석"


def test_step_error_recorded_and_raised():
    p = pg.Progress("req-0002", SID, pg.MemorySink())
    with pytest.raises(ValueError), pg.use(p), pg.step("search"):
        raise ValueError("boom")
    assert p.view()[0]["status"] == "error" and "boom" in p.view()[0]["summary"]["오류"]


def test_step_without_progress_is_noop():
    with pg.step("analyze") as s:
        s.summary = {"x": 1}
    assert pg.current() is None


def test_summary_clipped():
    p = pg.Progress("req-0003", SID, pg.MemorySink())
    p.end("analyze", {"big": "가" * 5000})
    assert "truncated" in p.view()[0]["summary"]


def test_read_checks_session_and_unknown():
    sink = pg.MemorySink()
    p = pg.Progress("req-0004", SID, sink)
    p.start("analyze")
    got = pg.read("req-0004", SID, sink)
    assert got["state"] == "running" and got["steps"][0]["status"] == "running"
    with pytest.raises(StoreError) as e:
        pg.read("req-0004", "other-session-0123456789", sink)
    assert e.value.status == 403
    assert pg.read("req-none", SID, sink)["state"] == "unknown"


def test_memory_sink_cap(monkeypatch):
    monkeypatch.setattr(pg, "MEMORY_MAX", 3)
    sink = pg.MemorySink()
    for i in range(5):
        sink.put(f"r{i}", "{}")
    assert list(sink.data) == ["r2", "r3", "r4"]


def test_redis_sink_separate_key_with_ttl():
    r = FakeRedis()
    sink = pg.sink_for(RedisStore(r))
    p = pg.Progress("req-0005", SID, sink)
    p.start("analyze")
    assert r.ttl[pg.KEY_PREFIX + "req-0005"] == pg.TTL
    assert json.loads(r.strings[pg.KEY_PREFIX + "req-0005"])["steps"][0]["key"] == "analyze"
    assert SID not in r.strings[pg.KEY_PREFIX + "req-0005"]                 # 세션 id 원문은 남기지 않음


def test_concurrent_module_steps_are_safe():
    """QA 그래프가 모듈 5 · 6 을 동시에 돌린다"""
    p = pg.Progress("req-0006", SID, pg.MemorySink())

    def run(key):
        for _ in range(50):
            p.start(key, auto_close=False)
            p.end(key, {"k": key})
    threads = [threading.Thread(target=run, args=(k,)) for k in ("module5", "module6")]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    steps = p.view()
    assert len(steps) == 100 and all(s["status"] == "done" for s in steps)


def test_wrap_mods_records_and_calls_original():
    p = pg.Progress("req-0007", SID, pg.MemorySink())
    calls = []
    mods = pg.wrap_mods({"module3": lambda req, decision=None, chat=None: calls.append(req) or {"charts": [{"chart_type": "pie"}]},
                         "chart_decision": lambda b, v, use_llm=True: {"chart_plan": {"charts": [{"chart_id": "c1", "chart_type": "bar"}]}},
                         "module5": lambda *a, **k: [{"chart_type": "pie"}], "module6": lambda *a, **k: {"answer": "답" * 200}},
                        p, decision_given=True)
    mods["chart_decision"]({}, {}, use_llm=True)
    mods["module3"]("REQ")
    mods["module5"]()
    mods["module6"]()
    steps = {s["key"]: s for s in p.view()}
    assert calls == ["REQ"]
    assert steps["chart_decision"]["summary"]["차트"] == ["c1: bar"]
    assert steps["module3"]["summary"]["계산 결정"].startswith("재사용")
    assert steps["module5"]["summary"]["그린 차트"] == ["pie"]
    assert len(steps["module6"]["summary"]["답변 앞부분"]) == 120
