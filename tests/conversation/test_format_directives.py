"""[NEW] 답변 일반 문장 프롬프트 · 출력 형식/제어 지시 제거 · 차트 끄기(draw=False) · 재조회 없는 이종 통계 병합 안내"""
import pytest

from backend.agent import prompts, prompts_other
from backend.agent.conversation import actions, agent, rules
from backend.agent.conversation import validate as V
from backend.agent.conversation.plan_llm import SYSTEM, Budget, classify_llm
from backend.agent.conversation.state import measure_sig
from backend.schemas.conversation import ConversationChatRequest, RefSpec, TurnPlan
from tests.conversation.test_merge import R, digest, lo


def data_turn(n, key, question=None):
    cq = question or f"2020년 부산 지표{n}"
    return {**digest(n, R(지역=["부산"]), key=key), "answer": "답", "completed_question": cq}


TWO_MEASURES = [
    data_turn(1, "BIRTH", "2020년 부산 출생아수"),
    data_turn(2, "DEATH", "2020년 부산 사망자수"),
]


# ── 1. 프롬프트: 본문 일반 문장 강제 (HCX·다른 모델 양쪽) ─────────────
@pytest.mark.parametrize("mod", [prompts, prompts_other])
@pytest.mark.parametrize("attr", ["ANSWER_SYS", "ANSWER_COMPOSE_SYS"])
def test_answer_prompts_forbid_markdown_and_note_separate_tables(mod, attr):
    text = getattr(mod, attr)
    assert "일반 문장" in text
    assert "마크다운" in text and "HTML" in text
    assert "별도로" in text or "따로" in text
    assert "코드 블록" in text and "제목" in text and "굵게" in text


def test_planner_prompt_forbids_format_directives_and_guides_no_requery_clarify():
    assert "출력 형식" in SYSTEM or "제어 지시" in SYSTEM
    assert "표로 만들어줘" in SYSTEM or "마크다운" in SYSTEM
    assert "새로 조회하지 말고" in SYSTEM or "재조회" in SYSTEM


# ── 2. 출력 형식·제어 지시 결정적 제거 ──────────────────────────────
@pytest.mark.parametrize("raw,expected", [
    ("2020년 부산 출생아수와 사망자수를 표로 만들어줘", "2020년 부산 출생아수와 사망자수"),
    ("2020년 부산 출생아수 표 하나를 만들어줘", "2020년 부산 출생아수"),
    ("2020년 부산 출생아수 데이터 표 하나를 만들어줘", "2020년 부산 출생아수"),
    ("2020년 부산 출생아수를 마크다운으로", "2020년 부산 출생아수"),
    ("2020년 부산 출생아수를 CSV로 뽑아줘", "2020년 부산 출생아수"),
    ("2020년 부산 출생아수 그래프는 빼줘", "2020년 부산 출생아수"),
    ("2020년 부산 출생아수 차트 없이", "2020년 부산 출생아수"),
    ("새로 조회하지 말고 2020년 부산 출생아수", "2020년 부산 출생아수"),
    ("새로 조회하지 말고 2020년 부산 출생아수를 마크다운 표로 정리해줘, 그래프는 빼줘", "2020년 부산 출생아수"),
    ("2023년 서울 출생아수 (차트 없이)", "2023년 서울 출생아수"),
])
def test_strip_directives_keeps_only_statistical_request(raw, expected):
    assert V.strip_directives(raw) == expected


@pytest.mark.parametrize("keep", [
    "2023년 서울 소비자물가지표",
    "2022년 전국 투표율",
    "2023년 서울 표본 가구 수",
    "2023년 부산 대표 산업 종사자수",
    "2020년 부산 출생아수와 사망자수",
])
def test_strip_directives_preserves_statistical_terms(keep):
    assert V.strip_directives(keep) == keep


def test_validate_deterministically_strips_completed_question():
    plan = TurnPlan(action="NEW", by="hcx",
                    completed_question="2020년 부산 출생아수와 사망자수를 표 하나를 만들어줘, 그래프는 빼줘")
    errs = V.validate(plan, [], None, "출생아수와 사망자수 표 하나 만들어줘 그래프는 빼줘")
    assert errs == []
    assert plan.completed_question == "2020년 부산 출생아수와 사망자수"


def test_validate_rejects_directive_only_completed_question():
    plan = TurnPlan(action="NEW", by="hcx", completed_question="표 하나를 만들어줘")
    errs = V.validate(plan, [], None, "표 하나를 만들어줘")
    assert "EMPTY_COMPLETED_QUESTION" in errs


def test_classify_llm_strips_directives_from_llm_completed_question():
    def chat(messages, schema=None, max_tokens=800):
        return {"action": "NEW", "completed_question": "2020년 부산 사망자수를 CSV로 만들어줘, 그래프는 빼줘"}

    check = lambda pl: V.validate(pl, [], lo(1, R(지역=["부산"])), "사망자수 CSV로 그래프 빼줘")
    plan, errs = classify_llm("사망자수 CSV로 그래프 빼줘", lo(1, R(지역=["부산"])), None, check, Budget(), chat)
    assert errs == [] and plan.action == "NEW"
    assert plan.completed_question == "2020년 부산 사망자수"


# ── 3. 그래프 빼줘 / 차트 없이 → draw=False 옵션 전달 ────────────────
@pytest.mark.parametrize("q,expected", [
    ("2023년 서울 출생아수 그래프 빼줘", True),
    ("2023년 서울 출생아수 그래프는 빼줘", True),
    ("광주는? 차트 없이", True),
    ("광주는? 차트는 빼고", True),
    ("막대그래프 빼줘", True),
    ("그래프 그리지 말고 알려줘", True),
    ("2023년 서울 출생아수 막대그래프로 보여줘", False),
    ("막대그래프 말고 원으로", False),
    ("2023년 서울 출생아수", False),
])
def test_wants_no_chart_detection(q, expected):
    assert V.wants_no_chart(q) is expected


def _fake_pipeline_ok(question):
    rec = {
        "id": "r1",
        "parent_id": "p1",
        "lexical_text": question,
        "source": {"tbl_id": "DT_1", "tbl_nm": "출생"},
        "table": {"columns": ["시점", "지역", "값"], "rows": [["2023", "서울특별시", 40000]]},
    }
    bundle = {"query_id": "qid-1", "original": question, "rewritten": question, "sub_questions": [question]}
    filters = {"시점": ["2023"], "지역": ["서울특별시"], "지표": ["출생아수"]}
    return {
        "question": question,
        "status": "ok",
        "analysis": {"question": question, "status": "ok", "bundle": bundle,
                     "state": {"bundle": bundle, "raw_slots": filters}},
        "views": {
            "status": "ok",
            "query_id": "qid-1",
            "units": [{"unit_id": "u1", "query": question, "filters": filters,
                       "conflict": {"unit_id": "u1", "status": "ok"},
                       "views": [{"rank": 1, "tbl_id": "DT_1", "record": rec, "notes": []}],
                       "candidates": [{"rank": 1, "tbl_id": "DT_1", "tbl_nm": "출생", "survey_nm": "인구동향", "score": 1.0}]}],
            "records": [rec],
        },
        "records": [rec],
        "result": {"answer": "2023년 서울특별시 출생아수는 40,000명입니다.", "summary": "", "key_points": [],
                   "insufficient": False, "unverified_numbers": [], "used_ids": ["r1"], "chart_id": None,
                   "chart": None, "sources": [], "caveats": [], "calculations": []},
        "notes": [],
        "timings": {},
        "saved": None,
    }


def _req(question, cid="conv-fmt-0001", chat_id="chat-fmt-0001", draw=True):
    return ConversationChatRequest(question=question, conversation_id=cid, chat_id=chat_id, draw=draw)


def test_handle_first_turn_no_chart_sets_draw_false_and_strips_directives(monkeypatch):
    seen = []

    def fake_run(question, **kwargs):
        seen.append((question, kwargs.get("draw")))
        return _fake_pipeline_ok(question)

    monkeypatch.setattr(actions, "run_turn_pipeline", fake_run)
    out = agent.handle(_req("2023년 서울 출생아수 표로 만들어줘, 그래프는 빼줘"), "sess", store=None)
    assert out["status"] == "ok"
    assert seen == [("2023년 서울 출생아수", False)]
    assert out["conversation"]["completed_question"] == "2023년 서울 출생아수"


def test_handle_followup_no_chart_turns_off_draw_for_that_turn_only(monkeypatch):
    seen = []

    def fake_run(question, **kwargs):
        seen.append((question, kwargs.get("draw")))
        return _fake_pipeline_ok(question)

    monkeypatch.setattr(actions, "run_turn_pipeline", fake_run)
    base_filters = {"시점": ["2023"], "지역": ["부산광역시"], "지표": ["출생아수"]}
    last_ok = {
        "turn_no": 1,
        "completed_question": "2023년 부산 출생아수",
        "query_id": "qid-1",
        "analysis_state": {"raw_slots": base_filters,
                           "bundle": {"original": "2023년 부산 출생아수", "rewritten": "2023년 부산 출생아수"}},
        "units": [{"unit_id": "u1", "search_unit_key": "u1", "index": 0, "measure_sig": measure_sig(base_filters),
                   "filters": base_filters}],
        "selected": [{"record_id": "r1", "unit_id": "u1", "tbl_ids": ["DT_1"], "identity": "id1",
                      "fingerprint": "fp1", "candidate": {"tbl_id": "DT_1"}}],
    }

    # R2 REFILTER 경로: "광주는? 차트 없이" → draw=False, 잔여 토큰 없이 REFILTER
    p = rules.parse("광주는? 차트 없이")
    assert p.residual == [] and p.chart is None

    # _route 를 통해 draw_override 가 해당 턴에만 적용되고 다음 턴에는 유지되지 않음을 검증
    ctx_no_draw = actions.Ctx(_req("광주는? 차트 없이", chat_id="chat-fmt-0002"), last_ok, None, Budget(), None)
    ctx_normal = actions.Ctx(_req("대구는?", chat_id="chat-fmt-0003"), last_ok, None, Budget(), None)
    assert V.wants_no_chart(ctx_no_draw.body.question) is True
    assert V.wants_no_chart(ctx_normal.body.question) is False

    monkeypatch.setattr(actions, "check_refilter", lambda out, ch, lo_: ("ok", ""))
    res1, _ = agent._route(ctx_no_draw)
    res2, _ = agent._route(ctx_normal)
    assert res1.plan.action == "REFILTER" and seen[0][1] is False
    assert res2.plan.action == "REFILTER" and seen[1][1] is True


def test_handle_llm_new_no_chart_strips_and_disables_draw(monkeypatch):
    seen = []

    def fake_run(question, **kwargs):
        seen.append((question, kwargs.get("draw")))
        return _fake_pipeline_ok(question)

    def fake_chat(messages, schema=None, max_tokens=800):
        return {"action": "NEW", "completed_question": "2022년 부산 사망자수 마크다운 표로 만들어줘 그래프 빼줘"}

    monkeypatch.setattr(actions, "run_turn_pipeline", fake_run)
    last_ok = lo(1, R(지역=["부산"]))
    ctx = actions.Ctx(_req("2022년 사망자수도 알려줘, 마크다운 표로 만들어줘 그래프 빼줘", chat_id="chat-fmt-0004"),
                      last_ok, None, Budget(), fake_chat, history=[TWO_MEASURES[0]])
    res, _ = agent._route(ctx)
    assert res.plan.action == "NEW"
    assert seen == [("2022년 부산 사망자수", False)]
    assert res.completed_question == "2022년 부산 사망자수"


# ── 4. 재조회 없는 이종 통계 병합 요청 → CLARIFY 안내 ────────────────
@pytest.mark.parametrize("q", [
    "새로 조회하지 말고 앞선 두 답을 표 하나로 만들어줘",
    "다시 조회하지 말고 위 두 표를 하나로 합쳐줘",
    "재조회 없이 이전 두 통계를 마크다운 표로 정리해줘",
    "조회 없이 방금 두 결과를 데이터 표 하나를 만들어줘",
])
@pytest.mark.parametrize("action,extra", [
    ("REPHRASE", {"refs": RefSpec(style=["brief"])}),
    ("COMPUTE", {"refs": RefSpec(ops=["diff"])}),
    ("NEW", {"completed_question": "2020년 부산 출생아수와 사망자수"}),
])
def test_validate_blocks_no_requery_different_measure_recombine(q, action, extra):
    plan = TurnPlan(action=action, by="hcx", **extra)
    errs = V.validate(plan, [], lo(2, R(지역=["부산"])), q, history=TWO_MEASURES)
    assert errs == ["NO_REQUERY_MERGE"]
    assert V.is_deterministic(errs)


def test_classify_llm_immediately_clarifies_no_requery_recombine_without_retry():
    calls = []

    def fake_chat(messages, schema=None, max_tokens=800):
        calls.append(messages[-1]["content"])
        return {"action": "REPHRASE", "refs": {"style": ["brief"]}}

    q = "새로 조회하지 말고 앞선 두 답을 표 하나로 만들어줘"
    check = lambda pl: V.validate(pl, [], lo(2, R(지역=["부산"])), q, history=TWO_MEASURES)
    plan, errs = classify_llm(q, lo(2, R(지역=["부산"])), None, check, Budget(), fake_chat, history=TWO_MEASURES)
    assert len(calls) == 1
    assert plan.action == "CLARIFY" and errs == ["NO_REQUERY_MERGE"]
    assert plan.clarify is not None and "새로 조회" in plan.clarify.question


def test_route_clarifies_no_requery_recombine_without_calling_pipeline_or_llm(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("파이프라인이나 답변 LLM 을 부르면 안 됨")

    monkeypatch.setattr(actions, "run_turn_pipeline", boom)
    q = "새로 조회하지 말고 앞선 두 답을 표 하나로 만들어줘"
    ctx = actions.Ctx(_req(q, chat_id="chat-fmt-0005"), lo(2, R(지역=["부산"])), None, Budget(), boom,
                      history=TWO_MEASURES)
    res, _ = agent._route(ctx)
    assert res.plan.action == "CLARIFY"
    assert res.out["status"] == "needs_clarification"
    assert res.out["result"] is None
    assert res.plan.clarify is not None and res.plan.clarify.reason == "NO_REQUERY_MERGE"
    assert "새 질문" in res.plan.clarify.question or "한 질문" in res.plan.clarify.question


def test_no_requery_recombine_does_not_block_normal_merge_or_single_rephrase():
    # 재조회 금지 표현이 없으면 기존 KOS-69 흐름 유지 (NO_REQUERY_MERGE 아님)
    assert not V.is_no_requery_recombine("두 표를 합쳐줘", TWO_MEASURES)
    # 이전 한 답변 재서술은 이종 통계 병합이 아님
    assert not V.is_no_requery_recombine("새로 조회하지 말고 방금 답변 한 문장으로 요약해줘", TWO_MEASURES)
    # 데이터 턴이 1개뿐이면 이종 통계 병합 아님
    assert not V.is_no_requery_recombine("새로 조회하지 말고 표 하나로 만들어줘", TWO_MEASURES[-1:])


def test_strip_format_spec_with_count_word():
    from backend.agent.conversation.validate import strip_directives
    assert strip_directives("2023년 시도별 혼인건수를 마크다운 데이터 표 하나로 만들어줘") == "2023년 시도별 혼인건수"
    assert strip_directives("2023년 시도별 국내 전체 혼인건수를 마크다운 표 한 개로 만들어줘") == "2023년 시도별 국내 전체 혼인건수"
