"""[NEW] 대화 상태 저장 (KOS-63) — Redis t4:room:<conversation_id> 또는 서명된 context

식별: 사용자 = 세션 id (헤더 X-Session-Id, 서버에는 sha256 만) · 채팅방 = conversation_id · 질문·답변 하나 = chat_id

채팅방 키 하나 = 대화 하나 (hash)
  last_ok · pending          직전 성공 TurnState · 확인 대기 PendingState (JSON, 없으면 "")
  history                    최근 성공 턴 요약 TurnDigest 배열 (KOS-66, 최대 CONVERSATION_HISTORY_TURNS 개, 0 이면 보관 안 함)
  rev · turn_no              확정 버전 · 성공 턴 번호
  owner · generation         소유 세션 id 의 sha256 · 키 생성 난수 (만료 후 재생성 구분)
  title · last_question · updated_at   방 목록 표시용 (첫 질문 · 마지막 질문 · 마지막 확정 시각)
  active_request             진행 중 요청 {id, hash, deadline}
  latest_request             최근 확정 요청 {id, hash, rev, commit, response}
세션별 방 목록 t4:session-rooms:<sha256(세션 id)> (sorted set, member = conversation_id, score = 확정 시각)
  확정 트랜잭션에서 함께 갱신, 최근 CONVERSATION_ROOMS_MAX(50)개까지, TTL 은 방 키와 같음

만료: CONVERSATION_TTL_SECONDS (기본 86400), 쓸 때마다 갱신. 배포 Redis 는 volatile-lru 라 TTL 없는 키를 두면
기존 t4:session: 키가 먼저 축출된다 — 모든 쓰기에 EXPIRE 를 건다.
상한: last_ok + pending ≤ CONVERSATION_STATE_MAX_BYTES (256 KiB), 복구 응답 ≤ CONVERSATION_RESULT_MAX_BYTES (2 MiB).
Redis 가 없으면 CONVERSATION_CONTEXT_SIGNING_KEY 로 서명한 context 를 응답에 실어 보낸다 (없으면 단발 모드).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import secrets
import time
from dataclasses import dataclass, field

from backend.db import conn

log = logging.getLogger("t4core.conversation")
PREFIX = "t4:room:"
ROOMS_PREFIX = "t4:session-rooms:"
CONTEXT_VERSION = 2            # v2 = history 포함. v1 context(배포 직후 열린 탭)도 history=[] 로 받는다
ACCEPTED_CONTEXT_VERSIONS = (1, 2)


class StoreError(Exception):
    status = 500

    def __init__(self, message, status=None):
        super().__init__(message)
        if status:
            self.status = status


def _env_int(name, default):
    try:
        return int(conn.env(name, str(default)))
    except ValueError:
        return default


def ttl():
    return _env_int("CONVERSATION_TTL_SECONDS", 86400)


def state_max():
    return _env_int("CONVERSATION_STATE_MAX_BYTES", 256 * 1024)


def result_max():
    return _env_int("CONVERSATION_RESULT_MAX_BYTES", 2 * 1024 * 1024)


def rooms_max():
    return _env_int("CONVERSATION_ROOMS_MAX", 50)


def history_limit():
    """채팅방에 보관하는 최근 성공 턴 요약 수 (KOS-66). 0 이면 이력과 참조(COMPUTE·REPHRASE)를 쓰지 않는다 = 기존 동작"""
    return max(0, _env_int("CONVERSATION_HISTORY_TURNS", 10))


def history_max_bytes():
    return _env_int("CONVERSATION_HISTORY_MAX_BYTES", 96 * 1024)


def reference_enabled():
    return history_limit() > 0 and conn.env("CONVERSATION_REFERENCE", "on").lower() not in ("0", "off", "false", "no")


def request_deadline():
    return _env_int("CONVERSATION_REQUEST_TIMEOUT_SECONDS", 300)


def digest(token):
    return hashlib.sha256(str(token or "").encode()).hexdigest()


def body_hash(body: dict):
    """재전송 판정용 — 요청 본문에서 chat_id · context 를 뺀 정규화 JSON"""
    keep = {k: v for k, v in body.items() if k not in ("chat_id", "context")}
    return hashlib.sha1(json.dumps(keep, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()


def _dumps(v):
    return "" if v is None else json.dumps(v, ensure_ascii=False, default=str)


def _loads(v):
    if v in (None, b"", ""):
        return None
    return json.loads(v.decode() if isinstance(v, bytes) else v)


def _size(*vals):
    return sum(len(_dumps(v).encode()) for v in vals)


@dataclass
class Snapshot:
    """요청 시작 시 읽은 대화 상태"""
    last_ok: dict | None = None
    pending: dict | None = None
    rev: int = 0
    turn_no: int = 0
    history: list = field(default_factory=list)      # 최근 성공 턴 요약 (TurnDigest dict, 오래된 것부터)
    generation: str = ""
    replay: dict | None = None          # 같은 요청의 기존 결과 (있으면 실행하지 않음)
    running: bool = False               # 같은 요청이 아직 진행 중
    mode: str = "redis"
    extra: dict = field(default_factory=dict)


class RedisStore:
    mode = "redis"

    def __init__(self, client):
        self.r = client

    def _key(self, cid):
        return PREFIX + str(cid)

    def _read(self, p, k):
        raw = p.hgetall(k)
        return {(a.decode() if isinstance(a, bytes) else a): (b.decode() if isinstance(b, bytes) else b)
                for a, b in (raw or {}).items()}

    def begin(self, cid, token, chat_id, rhash, expected_rev, pending_id=None) -> Snapshot:
        import redis
        k = self._key(cid)
        try:
            with self.r.pipeline() as p:
                p.watch(k)
                d = self._read(p, k)
                now = int(time.time())
                if not d:
                    if expected_rev > 0:
                        raise StoreError("대화가 만료되었습니다. 새 대화를 시작해 주세요.", 410)
                    snap = Snapshot(generation=secrets.token_hex(8))
                    init = {"owner": digest(token), "generation": snap.generation, "rev": 0, "turn_no": 0,
                            "last_ok": "", "pending": "", "history": ""}
                else:
                    if not hmac.compare_digest(d.get("owner", ""), digest(token)):
                        raise StoreError("이 세션의 채팅방이 아닙니다.", 403)
                    snap = Snapshot(last_ok=_loads(d.get("last_ok")), pending=_loads(d.get("pending")),
                                    rev=int(d.get("rev") or 0), turn_no=int(d.get("turn_no") or 0),
                                    history=_loads(d.get("history")) or [], generation=d.get("generation", ""))
                    init = {}
                    latest = _loads(d.get("latest_request"))
                    if latest and latest.get("id") == chat_id:
                        if latest.get("hash") != rhash:
                            raise StoreError("같은 chat_id 로 다른 요청을 보냈습니다.", 409)
                        snap.replay = latest
                        p.reset()
                        return snap
                    if latest:                  # 표 선택 이어가기의 ViewSet (서버가 보관한 직전 응답)
                        snap.extra["latest_response"] = latest.get("response")
                    active = _loads(d.get("active_request"))
                    if active and active.get("deadline", 0) > now:
                        if active.get("id") == chat_id and active.get("hash") == rhash:
                            snap.running = True
                            p.reset()
                            return snap
                        raise StoreError("이 대화에서 다른 요청이 진행 중입니다.", 409)
                    if snap.rev != expected_rev:
                        raise StoreError(f"대화 버전이 맞지 않습니다 (현재 {snap.rev}, 요청 {expected_rev}).", 409)
                    if pending_id is not None and (snap.pending or {}).get("pending_id") != pending_id:
                        raise StoreError("이미 처리된 확인 요청입니다.", 409)
                p.multi()
                p.hset(k, mapping={**init, "active_request": _dumps({"id": chat_id, "hash": rhash,
                                                                      "deadline": now + request_deadline()})})
                p.expire(k, ttl())
                p.execute()
                return snap
        except redis.WatchError as e:
            raise StoreError("이 대화에서 다른 요청이 동시에 등록되었습니다.", 409) from e
        except redis.RedisError as e:
            raise StoreError(f"대화 저장소(Redis)에 연결하지 못했습니다: {e.__class__.__name__}", 503) from e

    def commit(self, cid, snap: Snapshot, chat_id, rhash, last_ok, pending, response, advance,
               question: str | None = None, history=None) -> tuple[int, str]:
        """상태와 요청 결과를 함께 확정 → (rev, commit_status). 실패하면 기존 상태 유지 + unconfirmed.
        advance = 성공한 턴이라 turn_no 를 올릴지 (데이터 턴의 last_ok 승격과 COMPUTE·REPHRASE 답변 모두). history 를 주지 않으면 그대로"""
        import redis
        k = self._key(cid)
        history = snap.history if history is None else history
        if _size(last_ok, pending, history) > state_max() or _size(response) > result_max():
            log.warning("대화 %s 상태·결과가 상한을 넘어 확정하지 않음", cid)
            self.release(cid, chat_id)
            return snap.rev, "unconfirmed"
        try:
            with self.r.pipeline() as p:
                p.watch(k)
                d = self._read(p, k)
                active = _loads(d.get("active_request")) or {}
                if d.get("generation") != snap.generation or active.get("id") != chat_id \
                        or int(d.get("rev") or 0) != snap.rev:
                    p.reset()
                    return snap.rev, "unconfirmed"
                rev = snap.rev + 1
                turn_no = snap.turn_no + (1 if advance else 0)
                p.multi()
                p.hset(k, mapping={"last_ok": _dumps(last_ok), "pending": _dumps(pending), "rev": rev,
                                   "turn_no": turn_no, "history": _dumps(history), "latest_request": _dumps(
                                       {"id": chat_id, "hash": rhash, "rev": rev, "commit": "committed",
                                        "response": response})})
                now = int(time.time())
                summary = {"updated_at": now}
                if question:
                    summary["last_question"] = question[:200]
                    if not d.get("title"):
                        summary["title"] = question[:200]
                p.hset(k, mapping=summary)
                p.hdel(k, "active_request")
                p.expire(k, ttl())
                if d.get("owner"):                # 세션별 방 목록 (같은 트랜잭션)
                    rk = ROOMS_PREFIX + d["owner"]
                    p.zadd(rk, {str(cid): now})
                    p.zremrangebyrank(rk, 0, -(rooms_max() + 1))
                    p.expire(rk, ttl())
                p.execute()
                return rev, "committed"
        except (redis.WatchError, redis.RedisError) as e:
            log.warning("대화 %s 확정 실패: %s", cid, e.__class__.__name__)
            return snap.rev, "unconfirmed"

    def release(self, cid, chat_id):
        """활성 요청 해제 (실패해도 실행 기한이 지나면 다음 요청이 대신함)"""
        try:
            k = self._key(cid)
            active = _loads(self.r.hget(k, "active_request")) or {}
            if active.get("id") == chat_id:
                self.r.hdel(k, "active_request")
        except Exception as e:  # noqa: BLE001
            log.warning("대화 %s 활성 요청 해제 실패: %s", cid, e.__class__.__name__)

    def info(self, cid, token, chat_id=None):
        import redis
        try:
            d = {(a.decode() if isinstance(a, bytes) else a): (b.decode() if isinstance(b, bytes) else b)
                 for a, b in (self.r.hgetall(self._key(cid)) or {}).items()}
        except redis.RedisError as e:
            raise StoreError(f"대화 저장소(Redis)에 연결하지 못했습니다: {e.__class__.__name__}", 503) from e
        if not d:
            raise StoreError("대화가 없거나 만료되었습니다.", 404)
        if not hmac.compare_digest(d.get("owner", ""), digest(token)):
            raise StoreError("이 세션의 채팅방이 아닙니다.", 403)
        pending = _loads(d.get("pending"))
        out = {"conversation_id": cid, "rev": int(d.get("rev") or 0), "turn_no": int(d.get("turn_no") or 0),
               "title": d.get("title") or None, "last_question": d.get("last_question") or None,
               "updated_at": int(d.get("updated_at") or 0) or None,
               "pending": {k: pending.get(k) for k in ("pending_id", "kind", "question", "confirm")} if pending else None}
        latest, active = _loads(d.get("latest_request")) or {}, _loads(d.get("active_request")) or {}
        if chat_id is None:                    # 채팅방 열기: 최근 확정 응답으로 화면을 다시 그림 (HCX 없음)
            return {**out, "latest_chat_id": latest.get("id"), "commit_status": latest.get("commit"),
                    "response": latest.get("response"), "running": bool(active)}
        if latest.get("id") == chat_id:
            return {**out, "chat_id": chat_id, "state": "done", "commit_status": latest.get("commit"),
                    "response": latest.get("response")}
        if active.get("id") == chat_id:
            return {**out, "chat_id": chat_id, "state": "running"}
        raise StoreError("요청 기록이 없습니다 (보관 창을 벗어남).", 404)


    def list_rooms(self, session) -> list[dict]:
        """이 세션의 채팅방 목록 (최근 순). 목록에 있지만 방 키가 만료된 것은 지우고 뺀다"""
        import redis
        rk = ROOMS_PREFIX + digest(session)
        fields = ("title", "last_question", "updated_at", "turn_no", "rev", "pending", "owner")
        try:
            ids = [i.decode() if isinstance(i, bytes) else i for i in self.r.zrevrange(rk, 0, rooms_max() - 1)]
            out, gone = [], []
            for cid in ids:
                raw = self.r.hmget(self._key(cid), fields)
                d = dict(zip(fields, [(v.decode() if isinstance(v, bytes) else v) for v in raw]))
                if not d.get("owner"):
                    gone.append(cid)
                    continue
                if not hmac.compare_digest(d["owner"], digest(session)):
                    continue
                pending = _loads(d.get("pending"))
                out.append({"conversation_id": cid, "title": d.get("title") or None,
                            "last_question": d.get("last_question") or None,
                            "updated_at": int(d.get("updated_at") or 0) or None, "turn_no": int(d.get("turn_no") or 0),
                            "rev": int(d.get("rev") or 0),
                            "pending": {"pending_id": pending.get("pending_id"), "kind": pending.get("kind")} if pending else None})
            if gone:
                self.r.zrem(rk, *gone)
            return out
        except redis.RedisError as e:
            raise StoreError(f"대화 저장소(Redis)에 연결하지 못했습니다: {e.__class__.__name__}", 503) from e


# ── 서명된 context (Redis 가 없는 로컬) ────────────────────────────
class ContextStore:
    mode = "context"

    def __init__(self, key: str):
        self.key = key.encode()

    def sign(self, cid, token, rev, turn_no, last_ok, pending, history=None):
        body = {"v": CONTEXT_VERSION, "cid": cid, "tok": digest(token), "exp": int(time.time()) + ttl(), "rev": rev,
                "turn_no": turn_no, "last_ok": last_ok, "pending": pending, "history": history or []}
        raw = json.dumps(body, ensure_ascii=False, separators=(",", ":"), default=str).encode()
        if len(raw) > state_max():
            return None
        mac = hmac.new(self.key, raw, hashlib.sha256).hexdigest()
        return base64.urlsafe_b64encode(raw).decode() + "." + mac

    def open(self, ctx, cid, token, expected_rev, pending_id=None) -> Snapshot:
        if not ctx:
            if expected_rev > 0:
                raise StoreError("이어가려면 직전 응답의 conversation.context 가 필요합니다.", 422)
            return Snapshot(mode="context")
        if len(ctx) > state_max() * 2:
            raise StoreError("context 가 크기 상한을 넘었습니다.", 422)
        try:
            b64, mac = ctx.rsplit(".", 1)
            raw = base64.urlsafe_b64decode(b64.encode())
        except (ValueError, TypeError) as e:
            raise StoreError("context 형식이 올바르지 않습니다.", 422) from e
        if not hmac.compare_digest(hmac.new(self.key, raw, hashlib.sha256).hexdigest(), mac):
            raise StoreError("context 서명이 맞지 않습니다.", 422)
        body = json.loads(raw)
        if body.get("v") not in ACCEPTED_CONTEXT_VERSIONS or body.get("cid") != cid or body.get("tok") != digest(token):
            raise StoreError("context 가 이 대화의 것이 아닙니다.", 422)
        if body.get("exp", 0) < time.time():
            raise StoreError("context 가 만료되었습니다. 새 대화를 시작해 주세요.", 410)
        if int(body.get("rev") or 0) != expected_rev:
            raise StoreError("대화 버전이 맞지 않습니다.", 409)
        if pending_id is not None and (body.get("pending") or {}).get("pending_id") != pending_id:
            raise StoreError("이미 처리된 확인 요청입니다.", 409)
        return Snapshot(last_ok=body.get("last_ok"), pending=body.get("pending"), rev=int(body["rev"]),
                        turn_no=int(body.get("turn_no") or 0), history=body.get("history") or [], mode="context")


def get_store():
    """Redis 가 있으면 RedisStore, 없고 서명 키가 있으면 ContextStore, 둘 다 없으면 None (단발 모드)"""
    c = conn.redis_client()
    if c is not None:
        return RedisStore(c)
    key = conn.env("CONVERSATION_CONTEXT_SIGNING_KEY")
    return ContextStore(key) if key else None
