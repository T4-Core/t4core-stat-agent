"""Recover the exact request across a failed Redis write."""
import pytest

from backend.agent.conversation.store import RedisStore, StoreError
from tests.conversation.fake_redis import FakeRedis


def test_failed_write_keeps_last_success_and_does_not_recover_it_as_current_request():
    redis = FakeRedis()
    store = RedisStore(redis)
    cid, token = "conversation-recovery", "test-owner-token"
    first_id, second_id = "request-seoul", "request-daegu"
    seoul = {"completed_question": "2024년 서울 인구"}
    daegu = {"completed_question": "2024년 서울, 대구 인구"}

    first = store.begin(cid, token, first_id, "seoul", 0)
    first_response = {"status": "ok", "result": {"answer": "서울 결과"}}
    assert store.commit(cid, first, first_id, "seoul", seoul, None, first_response, True) == (
        1, "committed"
    )
    second = store.begin(cid, token, second_id, "daegu", 1)
    assert store.info(cid, token, second_id)["state"] == "running"

    redis.fail = True
    try:
        assert store.commit(cid, second, second_id, "daegu", daegu, None, {"status": "ok"}, True) == (
            1, "unconfirmed"
        )
    finally:
        redis.fail = False

    recovering = store.info(cid, token, second_id)
    assert recovering["chat_id"] == second_id
    assert recovering["state"] == "running"
    assert "response" not in recovering
    assert store.info(cid, token, first_id)["response"] == first_response

    with pytest.raises(StoreError) as conflict:
        store.begin(cid, token, "request-pie-chart", "pie", 2)
    assert conflict.value.status == 409

    store.release(cid, second_id)
    with pytest.raises(StoreError) as missing:
        store.info(cid, token, second_id)
    assert missing.value.status == 404
    following = store.begin(cid, token, "request-retry", "retry", 1)
    assert following.last_ok == seoul
    assert following.turn_no == 1


def test_access_token_from_another_conversation_cannot_recover_or_continue():
    store = RedisStore(FakeRedis())
    owner, stranger = "test-owner-token", "test-other-token"
    for cid, token in [("conversation-owner", owner), ("conversation-other", stranger)]:
        first = store.begin(cid, token, "request-first", "first", 0)
        assert store.commit(cid, first, "request-first", "first", {"owner": cid}, None, {}, True) == (
            1, "committed"
        )

    with pytest.raises(StoreError) as recovery:
        store.info("conversation-owner", stranger, "request-first")
    with pytest.raises(StoreError) as continuation:
        store.begin("conversation-owner", stranger, "request-next", "next", 1)
    assert recovery.value.status == continuation.value.status == 403
