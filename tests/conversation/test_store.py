"""대화 상태 저장 — 요청 등록·확정·재전송·경합·상한·접근 토큰·서명 context (HCX·Redis 없음)"""
import time

import pytest

from backend.agent.conversation import store as st
from tests.conversation.fake_redis import FakeRedis

CID, TOK = "conv-0001", "token-abc"


@pytest.fixture
def rs():
    return st.RedisStore(FakeRedis())


def _begin(rs, rid, rev=0, h="h1", pending_id=None, tok=TOK):
    return rs.begin(CID, tok, rid, h, rev, pending_id)


def test_first_request_registers_and_commits_with_ttl(rs):
    snap = _begin(rs, "req-0001")
    assert snap.rev == 0 and snap.last_ok is None
    rev, status = rs.commit(CID, snap, "req-0001", "h1", {"q": 1}, None, {"status": "ok"}, True)
    assert (rev, status) == (1, "committed")
    assert rs.r.ttl[st.PREFIX + CID] == st.ttl()
    info = rs.info(CID, TOK, "req-0001")
    assert info["state"] == "done" and info["response"] == {"status": "ok"} and info["turn_no"] == 1


def test_replay_same_request_returns_stored_result(rs):
    snap = _begin(rs, "req-0001")
    rs.commit(CID, snap, "req-0001", "h1", {"q": 1}, None, {"status": "ok", "n": 1}, True)
    again = _begin(rs, "req-0001", rev=0)
    assert again.replay["response"] == {"status": "ok", "n": 1}


def test_same_id_different_body_is_conflict(rs):
    snap = _begin(rs, "req-0001")
    rs.commit(CID, snap, "req-0001", "h1", {}, None, {}, True)
    with pytest.raises(st.StoreError) as e:
        _begin(rs, "req-0001", h="other")
    assert e.value.status == 409


def test_running_request_blocks_other_and_reports_running(rs):
    _begin(rs, "req-0001")
    assert _begin(rs, "req-0001").running
    with pytest.raises(st.StoreError) as e:
        _begin(rs, "req-0002")
    assert e.value.status == 409


def test_expired_active_request_cannot_commit(rs, monkeypatch):
    monkeypatch.setattr(st, "request_deadline", lambda: -1)
    snap = _begin(rs, "req-0001")        # 등록 즉시 기한이 지남
    snap2 = _begin(rs, "req-0002")       # 기한 지난 등록은 교체됨
    assert rs.commit(CID, snap, "req-0001", "h1", {"a": 1}, None, {}, True)[1] == "unconfirmed"
    assert rs.commit(CID, snap2, "req-0002", "h1", {"b": 1}, None, {}, True) == (1, "committed")


def test_rev_and_pending_mismatch_are_conflicts(rs):
    snap = _begin(rs, "req-0001")
    rs.commit(CID, snap, "req-0001", "h1", None, {"pending_id": "p1"}, {}, False)
    with pytest.raises(st.StoreError) as e:
        _begin(rs, "req-0002", rev=0)
    assert e.value.status == 409
    with pytest.raises(st.StoreError):
        _begin(rs, "req-0002", rev=1, pending_id="p-old")
    assert _begin(rs, "req-0003", rev=1, pending_id="p1").pending["pending_id"] == "p1"


def test_pending_promotion_is_atomic(rs):
    snap = _begin(rs, "req-0001")
    rs.commit(CID, snap, "req-0001", "h1", {"turn": 1}, {"pending_id": "p1"}, {}, False)
    snap = _begin(rs, "req-0002", rev=1, pending_id="p1")
    rs.commit(CID, snap, "req-0002", "h2", {"turn": 2}, None, {}, True)
    d = rs.r.data[st.PREFIX + CID]
    assert d["pending"] == "" and "turn" in d["last_ok"] and "active_request" not in d


def test_access_token_mismatch_forbidden(rs):
    snap = _begin(rs, "req-0001")
    rs.commit(CID, snap, "req-0001", "h1", {}, None, {}, True)
    with pytest.raises(st.StoreError) as e:
        _begin(rs, "req-0002", rev=1, tok="wrong")
    assert e.value.status == 403
    with pytest.raises(st.StoreError):
        rs.info(CID, "wrong")


def test_expired_conversation_is_gone(rs):
    with pytest.raises(st.StoreError) as e:
        _begin(rs, "req-0001", rev=3)
    assert e.value.status == 410


def test_state_over_limit_keeps_previous_and_releases(rs, monkeypatch):
    snap = _begin(rs, "req-0001")
    rs.commit(CID, snap, "req-0001", "h1", {"keep": 1}, None, {}, True)
    monkeypatch.setattr(st, "state_max", lambda: 10)
    snap = _begin(rs, "req-0002", rev=1)
    assert rs.commit(CID, snap, "req-0002", "h2", {"big": "x" * 100}, None, {}, True) == (1, "unconfirmed")
    d = rs.r.data[st.PREFIX + CID]
    assert "keep" in d["last_ok"] and "active_request" not in d


def test_concurrent_write_makes_commit_unconfirmed(rs):
    snap = _begin(rs, "req-0001")
    rs.r.hset(st.PREFIX + CID, mapping={"rev": 5})             # 다른 쓰기가 끼어듦
    assert rs.commit(CID, snap, "req-0001", "h1", {}, None, {}, True)[1] == "unconfirmed"


def test_redis_down_is_503(rs):
    rs.r.fail = True
    with pytest.raises(st.StoreError) as e:
        _begin(rs, "req-0001")
    assert e.value.status == 503


def test_signed_context_roundtrip_and_tamper(monkeypatch):
    cs = st.ContextStore("secret")
    ctx = cs.sign(CID, TOK, 1, 1, {"a": 1}, None)
    snap = cs.open(ctx, CID, TOK, 1)
    assert snap.last_ok == {"a": 1} and snap.mode == "context"
    b64, mac = ctx.rsplit(".", 1)
    with pytest.raises(st.StoreError):
        cs.open(b64 + "." + "0" * len(mac), CID, TOK, 1)
    with pytest.raises(st.StoreError):
        cs.open(ctx, "conv-other1", TOK, 1)
    with pytest.raises(st.StoreError):
        cs.open(ctx, CID, "other-token", 1)
    with pytest.raises(st.StoreError) as e:
        cs.open(ctx, CID, TOK, 0)
    assert e.value.status == 409
    monkeypatch.setattr(time, "time", lambda: 10 ** 12)
    with pytest.raises(st.StoreError) as e:
        cs.open(ctx, CID, TOK, 1)
    assert e.value.status == 410


def test_context_over_limit_not_signed(monkeypatch):
    monkeypatch.setattr(st, "state_max", lambda: 50)
    assert st.ContextStore("k").sign(CID, TOK, 1, 1, {"x": "y" * 200}, None) is None


# ── 채팅방 · 세션 (8차) ─────────────────────────────────────────────
def _turn(rs, cid, sid, rid, rev, q):
    snap = rs.begin(cid, sid, rid, rid, rev)
    return rs.commit(cid, snap, rid, rid, {"q": q}, None, {"status": "ok", "q": q}, True, question=q)


def test_room_owner_and_summary_and_session_room_list(rs):
    assert _turn(rs, "room-0001", TOK, "req-a1", 0, "2024년 서울 인구") == (1, "committed")
    assert _turn(rs, "room-0001", TOK, "req-a2", 1, "대구도 보여줘") == (2, "committed")
    d = rs.r.data[st.PREFIX + "room-0001"]
    assert d["owner"] == st.digest(TOK) and "access_digest" not in d
    room = rs.info("room-0001", TOK)
    assert room["title"] == "2024년 서울 인구" and room["last_question"] == "대구도 보여줘"
    assert room["latest_chat_id"] == "req-a2" and room["response"]["q"] == "대구도 보여줘"
    rooms = rs.list_rooms(TOK)
    assert [r["conversation_id"] for r in rooms] == ["room-0001"] and rooms[0]["turn_no"] == 2
    rk = st.ROOMS_PREFIX + st.digest(TOK)
    assert rs.r.ttl[rk] == st.ttl() and TOK not in rk


def test_rooms_sorted_recent_first_and_capped(rs, monkeypatch):
    monkeypatch.setattr(st, "rooms_max", lambda: 2)
    clock = iter(range(100, 200))
    monkeypatch.setattr(st.time, "time", lambda: next(clock))
    for i in range(3):
        _turn(rs, f"room-000{i}", TOK, f"req-{i}000", 0, f"질문 {i}")
    assert [r["conversation_id"] for r in rs.list_rooms(TOK)] == ["room-0002", "room-0001"]


def test_other_session_cannot_see_or_open_room(rs):
    _turn(rs, "room-0001", TOK, "req-a1", 0, "질문")
    other = "other-session-0123456789"
    assert rs.list_rooms(other) == []
    with pytest.raises(st.StoreError) as e:
        rs.info("room-0001", other)
    assert e.value.status == 403
    with pytest.raises(st.StoreError) as e:
        rs.begin("room-0001", other, "req-x1", "x", 1)
    assert e.value.status == 403


def test_expired_room_removed_from_list(rs):
    _turn(rs, "room-0001", TOK, "req-a1", 0, "질문 1")
    _turn(rs, "room-0002", TOK, "req-b1", 0, "질문 2")
    rs.r.delete(st.PREFIX + "room-0001")                       # TTL 만료
    assert [r["conversation_id"] for r in rs.list_rooms(TOK)] == ["room-0002"]
    assert "room-0001" not in rs.r.zsets[st.ROOMS_PREFIX + st.digest(TOK)]
