"""Real Redis contract. Set CONVERSATION_TEST_REDIS_URL to a test instance."""
from concurrent.futures import ThreadPoolExecutor
from os import getenv
from threading import Barrier
from types import SimpleNamespace
from uuid import uuid4

import pytest
import redis

from backend.agent.conversation import store as conversation_store
from backend.agent.conversation.store import PREFIX, RedisStore, StoreError

TOKEN = "conversation-test-owner"


@pytest.fixture
def redis_clients():
    url = getenv("CONVERSATION_TEST_REDIS_URL")
    if not url:
        pytest.skip("Set CONVERSATION_TEST_REDIS_URL to a test Redis instance")
    cid = f"pytest-{uuid4().hex}"
    first = redis.Redis.from_url(url, socket_timeout=3, socket_connect_timeout=3)
    second = redis.Redis.from_url(url, socket_timeout=3, socket_connect_timeout=3)
    first.ping()
    try:
        yield cid, first, second
    finally:
        try:
            first.delete(PREFIX + cid)
        finally:
            first.close()
            second.close()


def test_two_clients_can_consume_pending_only_once(redis_clients):
    cid, first, second = redis_clients
    pending = {"pending_id": "pending-compare", "kind": "selection"}
    initial = RedisStore(first)
    snap = initial.begin(cid, TOKEN, "request-seed", "seed", 0)
    assert initial.commit(cid, snap, "request-seed", "seed", None, pending, {}, False) == (1, "committed")
    start_together = Barrier(2)

    def submit(client, request_id):
        store = RedisStore(client)
        start_together.wait(timeout=5)
        try:
            snap = store.begin(cid, TOKEN, request_id, request_id, 1, pending["pending_id"])
        except StoreError as error:
            return request_id, error.status
        assert store.commit(cid, snap, request_id, request_id, {"winner": request_id}, None, {}, True) == (
            2, "committed"
        )
        return request_id, 200

    with ThreadPoolExecutor(max_workers=2) as executor:
        attempts = [
            executor.submit(submit, first, "request-choice-a"),
            executor.submit(submit, second, "request-choice-b"),
        ]
        outcomes = dict(attempt.result(timeout=10) for attempt in attempts)

    assert sorted(outcomes.values()) == [200, 409]
    winner = next(request_id for request_id, status in outcomes.items() if status == 200)
    state = initial.info(cid, TOKEN, winner)
    assert (state["rev"], state["turn_no"], state["pending"]) == (2, 1, None)
    assert initial.begin(cid, TOKEN, winner, winner, 1, pending["pending_id"]).replay["id"] == winner


def test_watch_conflict_during_exec_does_not_overwrite_confirmed_version(redis_clients, monkeypatch):
    cid, first, second = redis_clients
    store = RedisStore(first)
    snap = store.begin(cid, TOKEN, "request-old", "old", 0)
    make_pipeline = first.pipeline
    key = PREFIX + cid

    def conflicting_pipeline():
        pipe = make_pipeline()
        execute = pipe.execute

        def execute_after_concurrent_write():
            second.hset(key, mapping={"rev": 1, "last_ok": '{"winner": "other"}'})
            return execute()

        monkeypatch.setattr(pipe, "execute", execute_after_concurrent_write)
        return pipe

    monkeypatch.setattr(first, "pipeline", conflicting_pipeline)
    assert store.commit(cid, snap, "request-old", "old", {"winner": "stale"}, None, {}, True) == (
        0, "unconfirmed"
    )
    assert second.hmget(key, "rev", "last_ok") == [b"1", b'{"winner": "other"}']


def test_expired_request_and_expired_redis_key_do_not_allow_late_commit(redis_clients, monkeypatch):
    cid, first, second = redis_clients
    clock = [1000]
    monkeypatch.setattr(conversation_store, "time", SimpleNamespace(time=lambda: clock[0]))
    monkeypatch.setattr(conversation_store, "request_deadline", lambda: 2)
    old, new = RedisStore(first), RedisStore(second)

    stale = old.begin(cid, TOKEN, "request-old", "old", 0)
    assert 0 < first.ttl(PREFIX + cid) <= conversation_store.ttl()
    clock[0] += 3
    current = new.begin(cid, TOKEN, "request-new", "new", 0)
    assert new.commit(cid, current, "request-new", "new", {"winner": "new"}, None, {}, True) == (1, "committed")
    assert old.commit(cid, stale, "request-old", "old", {"winner": "old"}, None, {}, True) == (0, "unconfirmed")

    second.pexpireat(PREFIX + cid, 1)
    with pytest.raises(StoreError) as expired:
        old.begin(cid, TOKEN, "request-after-expiry", "again", 1)
    assert expired.value.status == 410
    recreated = new.begin(cid, TOKEN, "request-new-generation", "fresh", 0)
    assert recreated.generation != stale.generation
    assert old.commit(cid, stale, "request-old", "old", {"winner": "old"}, None, {}, True) == (0, "unconfirmed")
