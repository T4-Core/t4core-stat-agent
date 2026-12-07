"""멀티턴 대화 시나리오 — tests/conversation/test_dialog.py 가 별도 프로세스로 실행 (가짜 KOSIS · 가짜 HCX · 가짜 Redis)

    STORAGE_DIR=<임시폴더>/storage  python -m tests.conversation_scenario

실제로 도는 것: 분석(state 경로) · 검색(Recorder) · 고정 표 View(pinned) · 판별 규칙 · 완성 질문 · 차트 교체 · 상태 확정.
바꿔 끼우는 것: HCX(fake_kosis) · 모듈 2~6(QA) · 모듈 3 trace · 턴 판별 HCX · Redis.
"""
import json
import time
from types import SimpleNamespace

from fastapi.testclient import TestClient

import backend.core.llm as llm
from tests import fake_kosis

llm._post = fake_kosis.fake_hcx_post

import backend.agent.chart_calculate.pipeline as m3pipe  # noqa: E402
import backend.agent.conversation.actions as actions  # noqa: E402
import backend.agent.conversation.plan_llm as plan_llm  # noqa: E402
import backend.agent.conversation.store as store  # noqa: E402
import backend.agent.modules as modules  # noqa: E402
import backend.agent.qa as qa  # noqa: E402
from backend.agent.chart_decision.chart_decision_module.chart_type_preference import parse_chart_request  # noqa: E402
from tests.conversation.fake_redis import FakeRedis  # noqa: E402

CALLS = {"module3": [], "classify": 0}
REDIS = FakeRedis()
store.get_store = lambda: store.RedisStore(REDIS)
import backend.api.conversation as api  # noqa: E402

api.get_store = store.get_store
import backend.agent.conversation.agent as agent_mod  # noqa: E402

agent_mod.get_store = store.get_store


def fake_trace(request, decision, chat):
    CALLS["module3"].append(decision is not None)
    dec = decision or {"charts": [{"chart_id": "c1", "record_id": request["records"][0], "operands": []}], "answers": []}
    return SimpleNamespace(decide=SimpleNamespace(decision=dec), output={"charts": [{"chart_type": request["t"]}],
                                                                        "decision_used": dec})


def fake_qa(vs, analysis=None, draw=True, max_rows=50, decision=None, chat=None, mods=None, **kw):
    vb = vs.get("view_bundle") or {}
    r = parse_chart_request((vb.get("sub_questions") or [vb.get("rewritten")])[0] or "", vb.get("original") or "",
                            vb.get("rewritten") or "") or {}
    t = r["preferred"][0]["code"] if r.get("preferred") else "bar"
    req = {"records": [x["id"] for x in vs["records"]], "t": t}
    m3 = mods["module3"](req, decision=decision) if mods and "module3" in mods else fake_trace(req, decision, None).output
    return {"charts": [], "chart_errors": [], "chart_plan": {"charts": [{"chart_id": "c1"}]}, "records": vs["records"],
            "module3": m3, "drawn": [{"chart_type": t}], "answer": {"text": f"답 ({t})"}, "notes": [],
            "qa": {"message": "", "issues": [], "retries": [], "stopped_at": None}}


m3pipe.run_module3_trace = fake_trace
qa.run_modules_with_qa = fake_qa
modules.as_answer_result = lambda m: {"answer": m["answer"]["text"], "caveats": []}
actions._module2_pre = lambda vs, use_llm=True: ({}, {}, {"chart_plan": {"charts": [{"chart_id": "c1"}]}})


def fake_classify(messages, schema=None, max_tokens=800):
    CALLS["classify"] += 1
    q = messages[-1]["content"]
    if "고용률" in q:
        return {"action": "NEW", "changed_slots": {}, "reason": "지표 변경"}
    return {"action": "CLARIFY", "clarify": {"kind": "choice", "question": "무엇을 볼까요?", "options": []}}


plan_llm._default_chat = fake_classify

from backend.app_conversation import app  # noqa: E402

c = TestClient(app)
TODAY = "2026-11-02"
CID, TOKEN = "conv-scenario-01", "token-0123456789abcdef"
H = {"X-Session-Id": TOKEN}
STATE = {"rev": 0, "n": 0}


def ok(r):
    assert r.status_code == 200, f"{r.request.url} → {r.status_code}: {r.text[:1500]}"
    return r.json()


def send(question, **kw):
    STATE["n"] += 1
    body = {"question": question, "today": TODAY, "conversation_id": CID, "chat_id": f"req-{STATE['n']:04d}",
            "expected_rev": STATE["rev"], "answer_mode": "modules", "auto_select": True, **kw}
    out = ok(c.post("/api/v1/conversation/chat", json=body, headers=H))
    cv = out["conversation"]
    STATE["rev"] = cv["rev"]
    print(f"[{question}] action={cv['action']} by={cv['by']} status={out['status']} skipped={cv['skipped']} "
          f"completed={cv['completed_question']!r} adv={cv['last_ok_advanced']} pending={cv['pending_id']} "
          f"commit={cv['commit_status']} notes={cv['notes']}")
    return out, cv, body


def last_ok():
    return json.loads(REDIS.data[store.PREFIX + CID]["last_ok"] or "null")


ok(c.post("/api/v1/ingest/prepare", params={"workers": 2}))
for _ in range(300):
    st = ok(c.get("/api/v1/ingest/prepare/status"))
    if not st["running"]:
        break
    time.sleep(0.2)
assert st["error"] is None, st

# 진입점 분리: 새 경로는 app_conversation 에만
assert "/api/v1/conversation/chat" in app.openapi()["paths"]
assert c.post("/api/v1/conversation/chat", json={}).status_code in (401, 422)

# T1 NEW
o1, cv1, _ = send("2024년 서울 인구 알려줘")
assert cv1["action"] == "NEW" and o1["status"] == "ok" and cv1["last_ok_advanced"], cv1
lo1 = last_ok()
assert lo1["selected"] and lo1["units"][0]["search_unit_key"] == "main", lo1["units"]
assert lo1["decision"] and CALLS["module3"] == [False], (lo1["decision"], CALLS)
print("T1 selected:", [(s["tbl_ids"], s["rank"]) for s in lo1["selected"]])

# 재전송: 같은 chat_id · 본문 → 기존 결과, 실행 안 함
n3 = len(CALLS["module3"])
STATE["n"] -= 1
STATE["rev"] -= 1
o1b, cv1b, _ = send("2024년 서울 인구 알려줘")
assert cv1b["chat_id"] == cv1["chat_id"] and len(CALLS["module3"]) == n3

# T2 REFILTER (add)
o2, cv2, _ = send("대구도 보여줘")
assert cv2["action"] == "REFILTER" and cv2["by"] == "rule", cv2
assert cv2["completed_question"] == "2024년 서울, 대구 인구 알려줘", cv2["completed_question"]
assert "search" in cv2["skipped"] or "REFILTER 미반영" in " ".join(cv2["notes"]), cv2
lo2 = last_ok()
assert set(lo2["analysis_state"]["raw_slots"]["지역"]) >= {"서울특별시", "대구광역시"}, lo2["analysis_state"]["raw_slots"]
assert {s["tbl_ids"][0] for s in lo2["selected"]} <= {s["tbl_ids"][0] for s in lo1["selected"]} or \
    "NEW" in json.dumps(cv2["notes"], ensure_ascii=False)

# T3 RECHART: 차트만, Decision 재사용 (모듈 3 HCX 생략)
o3, cv3, _ = send("막대그래프 말고 원으로")
assert cv3["action"] == "RECHART" and o3["status"] == "ok", cv3
assert "module3_llm" in cv3["skipped"] and CALLS["module3"][-1] is True, (cv3, CALLS)
assert o3["modules"]["drawn"][0]["chart_type"] == "pie"
assert "원그래프" in cv3["completed_question"] and "막대" not in cv3["completed_question"]
vb3 = o3["analysis"]["view_bundle"]
assert "원그래프" in vb3["original"] and "원그래프" in vb3["rewritten"], vb3

# T4 지표 변경 → HCX 판별 NEW → 되묻기(pending slot) 또는 답
o4, cv4, _ = send("그럼 고용률은?")
assert cv4["action"] == "NEW" and cv4["by"] == "hcx" and CALLS["classify"] == 1, cv4
assert cv4["llm_calls"] <= 2
assert o4["status"] == "needs_clarification" and cv4["pending_id"], o4["status"]
asked = json.loads(REDIS.data[store.PREFIX + CID]["pending"])["resume"]["asked_slots"]
print("T4 asked:", asked)

# T5 되묻기 화면의 직접 입력 → pending 보충 답변 (HCX 판별 없음)
o5, cv5, _ = send("서울 2024년")
assert cv5["by"] == "pending" and CALLS["classify"] == 1, cv5
assert "고용률" in cv5["completed_question"] and "2024" in cv5["completed_question"], cv5["completed_question"]

# 버전 충돌 · 토큰 불일치
bad = c.post("/api/v1/conversation/chat", headers=H, json={"question": "x", "conversation_id": CID,
                                                           "chat_id": "req-conflict1", "expected_rev": 0})
assert bad.status_code == 409, bad.text
bad = c.post("/api/v1/conversation/chat", headers={"X-Session-Id": "z" * 20},
             json={"question": "x", "conversation_id": CID, "chat_id": "req-forbid01", "expected_rev": STATE["rev"]})
assert bad.status_code == 403, bad.text

# 새로고침 복구
rq = ok(c.get(f"/api/v1/conversation/rooms/{CID}/chats/{cv5['chat_id']}", headers=H))
assert rq["state"] == "done" and rq["response"]["conversation"]["chat_id"] == cv5["chat_id"]
assert c.get(f"/api/v1/conversation/rooms/{CID}/chats/{cv4['chat_id']}", headers=H).status_code == 404  # 최근 요청만 보관
info = ok(c.get(f"/api/v1/conversation/rooms/{CID}", headers=H))
assert info["rev"] == STATE["rev"]
# §16 진행 단계 기록 — 최종 응답과 조회 API
def keys(cv):
    return [x["key"] for x in cv["progress"]]


def summary(cv, key):
    return next(x["summary"] for x in cv["progress"] if x["key"] == key)


assert keys(cv1)[:3] == ["classify", "analyze", "search"] and keys(cv1)[-1] == "commit", keys(cv1)
assert {"module3", "qa"} <= set(keys(cv1)) and all(x["status"] == "done" for x in cv1["progress"]), cv1["progress"]
assert summary(cv1, "classify")["action"] == "NEW" and summary(cv1, "analyze")["재작성 HCX"] == "실행"
assert summary(cv2, "analyze")["재작성 HCX"].startswith("생략") and summary(cv2, "search")["검색"].startswith("생략"), cv2["progress"]
assert summary(cv3, "classify")["차트 요청"].startswith("원그래프") and summary(cv3, "module3")["계산 결정"].startswith("재사용"), cv3["progress"]
pr = ok(c.get(f"/api/v1/conversation/progress/{cv3['chat_id']}", headers=H))
assert pr["state"] == "done" and [x["key"] for x in pr["steps"]] == keys(cv3), pr
assert c.get(f"/api/v1/conversation/progress/{cv3['chat_id']}", headers={"X-Session-Id": "z" * 20}).status_code == 403
assert ok(c.get("/api/v1/conversation/progress/req-not-exist", headers=H))["state"] == "unknown"

rooms = ok(c.get("/api/v1/conversation/rooms", headers=H))["rooms"]
assert [r["conversation_id"] for r in rooms] == [CID] and rooms[0]["title"] == "2024년 서울 인구 알려줘", rooms
assert ok(c.get("/api/v1/conversation/rooms", headers={"X-Session-Id": "z" * 20}))["rooms"] == []
assert c.get("/api/v1/conversation/rooms").status_code == 401
room = ok(c.get(f"/api/v1/conversation/rooms/{CID}", headers=H))
assert room["latest_chat_id"] == cv5["chat_id"] and room["response"]["conversation"]["chat_id"] == cv5["chat_id"]
# [NEW] R5 이력 병합 — 새 채팅방에서 시나리오 A (작년 전국 → 서울 → 부산도 → 다 합쳐줘 → 확인)
CID = "conv-scenario-merge"
STATE["rev"] = 0
n_classify = CALLS["classify"]
send("작년 전국 인구수")
send("전국 말고 서울")
send("부산도")
oa, cva, _ = send("다 합쳐줘")
assert cva["action"] == "CLARIFY" and cva["confirm"]["options"][0]["id"] == "merge", cva
assert summary(cva, "classify")["규칙"] == "R5" and summary(cva, "classify")["판별 HCX 호출"] == 0, cva["progress"]
pa = json.loads(REDIS.data[store.PREFIX + CID]["pending"])
ob, cvb, _ = send("", confirm={"pending_id": pa["pending_id"], "choice": "merge"}, pending_id=pa["pending_id"])
assert cvb["action"] == "REFILTER" and cvb["last_ok_advanced"], cvb
assert last_ok()["analysis_state"]["raw_slots"]["지역"] == ["전국", "서울특별시", "부산광역시"], last_ok()["analysis_state"]
assert summary(cvb, "classify")["합친 턴"] == [1, 2, 3] and CALLS["classify"] == n_classify, (cvb["progress"], CALLS)
print("R5 merged:", cvb["completed_question"])
print(json.dumps({"CONVERSATION": "PASS", "classify_calls": CALLS["classify"], "module3": CALLS["module3"]}))
