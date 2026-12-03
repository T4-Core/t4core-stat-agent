"""[NEW] 요청 하나의 진행 단계 기록 (KOS-63 §16) — 멀티턴 페이지가 1초마다 조회해 실시간으로 보여 준다

  p = Progress(chat_id, session, sink)        handle() 이 요청마다 하나
  with use(p): …                                  같은 스레드의 run_turn_pipeline 이 current() 로 찾음
  with step("analyze") as s: …; s.summary = {...}
  wrap_mods(mods, p)                              모듈 2·3·5·6 교체 키를 감싸 시작·끝 기록 (QA 가 5·6 을 동시에 돌림 → 잠금)

저장: Redis 면 t4:progress:<chat_id> (TTL 1시간, 방 키와 분리해 상태 확정 WATCH 와 경합하지 않음),
      아니면 프로세스 메모리(최근 200건). 기록에 세션 해시를 두고 조회 때 확인한다. 세션 id · context 는 넣지 않는다.
"""
from __future__ import annotations

import contextvars
import json
import threading
import time
from collections import OrderedDict
from contextlib import contextmanager

from backend.agent.conversation.store import StoreError, digest

KEY_PREFIX = "t4:progress:"
TTL = 3600
SUMMARY_MAX = 4096
MEMORY_MAX = 200
LABELS = {"classify": "턴 판별", "analyze": "질의 분석", "search": "표 검색·View", "chart_decision": "차트 계획 (모듈 2)",
          "module3": "계산 (모듈 3)", "module5": "차트 그리기 (모듈 5)", "module6": "답변 작성 (모듈 6)",
          "qa": "품질 검사", "commit": "저장"}

_current: contextvars.ContextVar["Progress | None"] = contextvars.ContextVar("conversation_progress", default=None)


def _clip(summary):
    """요약은 단계당 4 KiB 까지 — 넘으면 앞부분만 문자열로"""
    if summary is None:
        return None
    raw = json.dumps(summary, ensure_ascii=False, default=str)
    return summary if len(raw.encode()) <= SUMMARY_MAX else {"truncated": raw[:SUMMARY_MAX // 3]}


class MemorySink:
    def __init__(self):
        self.data: OrderedDict[str, tuple[float, str]] = OrderedDict()
        self.lock = threading.Lock()

    def put(self, chat_id, payload):
        with self.lock:
            self.data[chat_id] = (time.time(), payload)
            self.data.move_to_end(chat_id)
            while len(self.data) > MEMORY_MAX:
                self.data.popitem(last=False)

    def get(self, chat_id):
        with self.lock:
            hit = self.data.get(chat_id)
        if not hit or time.time() - hit[0] > TTL:
            return None
        return hit[1]


class RedisSink:
    def __init__(self, client):
        self.r = client

    def put(self, chat_id, payload):
        try:
            self.r.set(KEY_PREFIX + chat_id, payload, ex=TTL)
        except Exception:  # noqa: BLE001 (진행 표시 실패가 답변을 막지 않음)
            pass

    def get(self, chat_id):
        v = self.r.get(KEY_PREFIX + chat_id)
        return v.decode() if isinstance(v, bytes) else v


MEMORY = MemorySink()


def sink_for(store) -> MemorySink | RedisSink:
    from backend.agent.conversation.store import RedisStore
    return RedisSink(store.r) if isinstance(store, RedisStore) else MEMORY


class Progress:
    def __init__(self, chat_id: str, session: str, sink):
        self.chat_id, self.owner, self.sink = chat_id, digest(session), sink
        self.steps: list[dict] = []
        self.state = "running"
        self.lock = threading.Lock()

    def _find(self, key):
        return next((s for s in reversed(self.steps) if s["key"] == key), None)

    def _flush(self):
        self.sink.put(self.chat_id, json.dumps({"owner": self.owner, "state": self.state, "steps": self.steps},
                                           ensure_ascii=False, default=str))

    def start(self, key, *, auto_close=True):
        with self.lock:
            if auto_close:                # 판별처럼 끝 지점이 따로 없는 단계는 다음 단계가 시작될 때 닫음
                for s in self.steps:
                    if s["status"] == "running" and s["key"] == "classify":
                        s.update(status="done", elapsed_ms=int((time.time() - s["started_at"]) * 1000))
            self.steps.append({"key": key, "label": LABELS.get(key, key), "status": "running",
                               "started_at": time.time(), "elapsed_ms": None, "summary": None})
            self._flush()

    def end(self, key, summary=None, status="done"):
        with self.lock:
            s = self._find(key)
            if s is None:
                s = {"key": key, "label": LABELS.get(key, key), "started_at": time.time()}
                self.steps.append(s)
            if s.get("status") == "running":
                s["elapsed_ms"] = int((time.time() - s["started_at"]) * 1000)
            s["status"] = status if s.get("status") in (None, "running") or status != "done" else s["status"]
            if summary is not None:
                s["summary"] = _clip(summary)
            self._flush()

    def skip(self, key, why=""):
        self.end(key, {"이유": why} if why else None, status="skipped")

    def finish(self, state="done"):
        with self.lock:
            for s in self.steps:
                if s["status"] == "running":
                    s.update(status="done" if state == "done" else "error",
                             elapsed_ms=int((time.time() - s["started_at"]) * 1000))
            self.state = state
            self._flush()

    def view(self):
        with self.lock:
            return [dict(s) for s in self.steps]


@contextmanager
def use(p: Progress | None):
    token = _current.set(p)
    try:
        yield p
    finally:
        _current.reset(token)


def current() -> Progress | None:
    return _current.get()


class _Step:
    summary = None


@contextmanager
def step(key):
    """현재 요청의 진행 기록에 단계 하나 (기록기가 없으면 아무것도 안 함)"""
    p = current()
    s = _Step()
    if p is None:
        yield s
        return
    p.start(key)
    try:
        yield s
    except Exception as e:
        p.end(key, {"오류": f"{e.__class__.__name__}: {str(e)[:200]}"}, status="error")
        raise
    p.end(key, s.summary)


def read(chat_id: str, session: str, sink) -> dict:
    raw = sink.get(chat_id)
    if not raw:
        return {"chat_id": chat_id, "state": "unknown", "steps": []}
    d = json.loads(raw)
    if d.get("owner") != digest(session):
        raise StoreError("이 세션의 요청이 아닙니다.", 403)
    return {"chat_id": chat_id, "state": d.get("state"), "steps": d.get("steps") or []}


# ── 단계별 요약 ───────────────────────────────────────────────────
def _safe(fn):
    def run(*a):
        try:
            return fn(*a)
        except Exception as e:  # noqa: BLE001 (요약 실패가 답변을 막지 않음)
            return {"요약 실패": e.__class__.__name__}
    return run


@_safe
def analysis_summary(a: dict, state_path: bool) -> dict:
    vb = a.get("view_bundle") or {}
    f = vb.get("filters") or {}
    keep = ("시점", "지역", "성별", "연령", "대상", "지표", "비교축", "보조축", "의도")
    return {"상태": a.get("status"), "재작성 HCX": "생략 (이전 분석 상태 사용)" if state_path else "실행",
            "원 질문": vb.get("original") or a.get("question"), "슬롯": {k: f[k] for k in keep if f.get(k)},
            "검색 문장": vb.get("search_text") or a.get("search_text"),
            "하위 질문": vb.get("sub_questions") or [],
            "되묻기": [c.get("slot") for c in a.get("clarifications") or []]}


@_safe
def search_summary(vs: dict, pinned: bool) -> dict:
    units = []
    for u in vs.get("units") or []:
        units.append({"단위": u.get("unit_id"),
                      "후보 상위": [f"{c.get('rank')}. {c.get('tbl_nm') or c.get('tbl_id')}" for c in (u.get("candidates") or [])[:3]],
                      "View": [f"{v.get('tbl_id')} ({len(((v.get('record') or {}).get('table') or {}).get('rows') or [])}행)"
                               for v in u.get("views") or []],
                      "충돌": (u.get("conflict") or {}).get("status")})
    return {"상태": vs.get("status"), "검색": "생략 (직전 확정 표 고정)" if pinned else "실행",
            "넘긴 Record": len(vs.get("records") or []), "선택 대기": len(vs.get("pending") or []), "단위": units}


@_safe
def chart_plan_summary(out) -> dict:
    plan = (out or {}).get("chart_plan") or {}
    return {"차트": [f"{c.get('chart_id')}: {c.get('chart_type') or c.get('type') or ''}".strip()
                    for c in plan.get("charts") or []], "오류": (out or {}).get("errors") or []}


@_safe
def module3_summary(out, decision_given: bool) -> dict:
    d = out.model_dump(mode="json") if hasattr(out, "model_dump") else (out or {})
    return {"계산 결정": "재사용 (모듈 3 HCX 생략)" if decision_given else "HCX 로 결정",
            "차트": [c.get("chart_type") for c in d.get("charts") or []][:6],
            "질문용 계산": len(d.get("answers") or []), "메모": (d.get("notes") or [])[:3]}


@_safe
def module5_summary(out) -> dict:
    d = out.model_dump(mode="json") if hasattr(out, "model_dump") else out
    items = d if isinstance(d, list) else (d or {}).get("drawn") or (d or {}).get("charts") or []
    return {"그린 차트": [(i or {}).get("chart_type") or (i or {}).get("type") for i in items if isinstance(i, dict)][:6]}


@_safe
def module6_summary(out) -> dict:
    d = out.model_dump(mode="json") if hasattr(out, "model_dump") else (out or {})
    text = d.get("answer") or d.get("text") or d.get("summary") or ""
    if isinstance(text, dict):
        text = text.get("text") or json.dumps(text, ensure_ascii=False)
    return {"답변 앞부분": str(text)[:120]}


@_safe
def qa_summary(qa: dict) -> dict:
    issues = qa.get("issues") or []
    sev = {}
    for i in issues:
        k = str(i.get("severity") or "info")
        sev[k] = sev.get(k, 0) + 1
    return {"메시지": qa.get("message") or "", "이슈": sev, "재시도": len(qa.get("retries") or []),
            "중단": qa.get("stopped_at")}


def wrap_mods(mods: dict | None, p: Progress, decision_given: bool) -> dict:
    """QA 의 공개 교체 키(chart_decision · module3 · module5 · module6)를 감싸 단계 기록. 기존 함수는 그대로 호출"""
    from backend.agent.qa.qa_nodes import mods_of
    base = mods_of(mods)
    summarize = {"chart_decision": chart_plan_summary, "module3": lambda o: module3_summary(o, decision_given),
                 "module5": module5_summary, "module6": module6_summary}

    def wrapped(key):
        fn = base[key]

        def call(*a, **kw):
            p.start(key)
            try:
                out = fn(*a, **kw)
            except Exception as e:
                p.end(key, {"오류": f"{e.__class__.__name__}: {str(e)[:200]}"}, status="error")
                raise
            p.end(key, summarize[key](out))
            return out
        return call
    return {**(mods or {}), **{k: wrapped(k) for k in summarize}}
