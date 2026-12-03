"""Browser smoke tests for a test web app with VITE_CONVERSATION_API=true.

Set CONVERSATION_TEST_WEB_URL and install Playwright with its Chromium browser
in the test environment. These tests use the configured conversation backend.
"""
import re
from os import getenv
from urllib.parse import urlsplit

import pytest

CHAT = re.compile(r"/api/v1/conversation/chat(?:\?.*)?$")
RECOVERY = re.compile(r"/api/v1/conversation/rooms/[^/]+/chats/[^/]+(?:\?.*)?$")
RESULT = re.compile(r"/result/[^/]+$")
CLARIFY = re.compile(r"/clarify/[^/]+$")


@pytest.fixture
def web():
    url = getenv("CONVERSATION_TEST_WEB_URL")
    if not url:
        pytest.skip("Set CONVERSATION_TEST_WEB_URL to a test web app with conversation API enabled")
    from playwright.sync_api import expect, sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            page = browser.new_page()
            page.goto(url)
            yield page, expect
        finally:
            browser.close()


def ask(page, question):
    page.get_by_role("textbox", name="통계 질문", exact=True).fill(question)
    page.get_by_role("button", name="질문 보내기", exact=True).click()


def follow_up(page, question):
    page.get_by_role("textbox", name="이어서 질문", exact=True).fill(question)
    page.get_by_role("button", name="질문 보내기", exact=True).click()


def test_direct_input_continues_the_employment_question(web):
    page, expect = web
    ask(page, "2024년 서울 인구 알려줘")
    expect(page).to_have_url(RESULT, timeout=60_000)
    with page.expect_response(CHAT, timeout=60_000) as clarification:
        follow_up(page, "그럼 고용률은?")
    assert clarification.value.json()["status"] == "needs_clarification"
    expect(page).to_have_url(CLARIFY)

    page.get_by_role("textbox", name="조건 직접 입력").fill("서울 2024년")
    with page.expect_response(CHAT, timeout=60_000) as completed:
        page.get_by_role("button", name="입력한 조건으로 검색").click()
    assert completed.value.request.post_data_json["question"] == "서울 2024년"
    assert completed.value.json()["conversation"]["conversation_id"] == (
        clarification.value.json()["conversation"]["conversation_id"]
    )
    question = completed.value.json()["conversation"]["completed_question"]
    assert all(term in question for term in ("서울", "2024", "고용률"))
    assert "인구" not in question
    expect(page).to_have_url(RESULT)


def test_reload_recovers_the_exact_request_without_resubmitting(web):
    page, expect = web
    ask(page, "2024년 서울 인구 알려줘")
    expect(page).to_have_url(RESULT, timeout=60_000)
    previous_url = page.url
    posts = []
    page.on("request", lambda request: posts.append(request.post_data_json["chat_id"])
            if request.method == "POST" and CHAT.search(request.url) else None)
    interrupted = {}

    def withhold_response(route):
        response = route.fetch(timeout=60_000)
        assert response.ok
        interrupted.update(route.request.post_data_json)
        # Keep the POST response from reaching the app until navigation has started.
        page.evaluate("setTimeout(() => window.location.reload(), 0)")

    page.route(CHAT, withhold_response, times=1)
    with page.expect_response(RECOVERY, timeout=70_000) as recovered:
        follow_up(page, "대구도 보여줘")
    expect(page).to_have_url(RESULT, timeout=60_000)
    assert page.url != previous_url

    chat_id = interrupted["chat_id"]
    assert urlsplit(recovered.value.url).path.endswith(
        f"/rooms/{interrupted['conversation_id']}/chats/{chat_id}"
    )
    assert recovered.value.ok
    assert recovered.value.json()["response"]["conversation"]["chat_id"] == chat_id
    assert posts == [chat_id]


def test_unconfirmed_result_blocks_followup_to_that_result(web):
    page, expect = web
    ask(page, "2024년 서울 인구 알려줘")
    expect(page).to_have_url(RESULT, timeout=60_000)

    def mark_unconfirmed(route):
        response = route.fetch(timeout=60_000)
        assert response.ok
        body = response.json()
        body["conversation"].update(commit_status="unconfirmed", last_ok_advanced=False)
        route.fulfill(response=response, json=body)

    page.route(RECOVERY, lambda route: route.fulfill(status=404, json={"detail": "Request not confirmed"}))
    page.route(CHAT, mark_unconfirmed, times=1)
    with page.expect_response(CHAT, timeout=70_000) as unconfirmed:
        follow_up(page, "대구도 보여줘")
    assert unconfirmed.value.json()["conversation"]["commit_status"] == "unconfirmed"
    expect(page).to_have_url(RESULT, timeout=60_000)
    expect(page.locator('input[aria-label="이어서 질문"]:enabled')).to_have_count(0)
