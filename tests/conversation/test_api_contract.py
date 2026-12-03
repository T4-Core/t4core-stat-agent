"""Conversation API contracts with deterministic analysis, search data, and QA.

Only external inputs and calculated outputs are fixtures. Turn classification, state
updates, selection tokens, and the HTTP endpoints use production code.
"""
import importlib
import json
from copy import deepcopy
from types import SimpleNamespace
from uuid import uuid4

import pytest
import redis
from fastapi.testclient import TestClient

from backend.agent import modules, qa
from backend.agent.conversation import store
from backend.agent.chart_calculate import pipeline as calculate
from backend.db import conn
from backend.rag import search
from backend.rag.query_analyzer import analyze as analyzer
from backend.rag.query_analyzer import lexicon
from backend.rag.query_analyzer.values import parse_years
from backend.rag.view import selection, viewset
from tests.conversation.fake_redis import FakeRedis

START = "2024년 서울 인구"
PIE = "막대그래프 말고 원으로"
POPULATION_TABLE = "101_DT_POP_A"
SECOND_TABLE = "101_DT_POP_B"
CHAT = "/api/v1/conversation/chat"


@pytest.fixture
def dialog(monkeypatch):
    memory = FakeRedis()
    data = SimpleNamespace(
        conflict=False, qa_fail=lambda vs: False, replace_rank=False,
        missing_period=False, missing_unit=False, composite=False, calls=[], qa_calls=[], searches=0,
    )
    ids = [POPULATION_TABLE, SECOND_TABLE]
    years = list(range(2015, 2026))
    idx = SimpleNamespace(years=lambda **kwargs: dict.fromkeys(years, 2),
                          table_ids=lambda *args: ids, table=lambda _: {"years": years})

    def resolve(value, slot):
        if slot in ("대상", "지표") and value not in {
            "인구", "고용률", "일반가구", "아파트 가구", "출생아수", "사망자수", "연령별", "비율",
        }:
            return []
        return [SimpleNamespace(value=value, source="rule", tables=ids, csv=[], match="exact", grounded=True)]

    def analyze_question(question, today=None, *, query_id=None, previous=None, selections=None, **kwargs):
        state = (previous or {}).get("state") or analyzer.rule_state(question, today)
        raw = {**state["raw_slots"], **(selections or {})}
        if not previous and "연령별" in question:
            raw["비교축"] = ["연령"]
        if "지표" not in raw:
            measure = "고용률" if "고용률" in question else "인구"
            for name in ("출생아수", "사망자수"):
                if name in question:
                    measure = name
            if "아파트 가구" in question:
                measure = "아파트 가구"
            raw["지표"] = [measure]
        state = {**state, "raw_slots": raw, "hcx_ok": True, "hcx_error": ""}
        qid = query_id or uuid4().hex[:8]
        filters = {**raw, "시점": parse_years(raw.get("시점") or [], []) or [],
                   "의도": (state.get("intents") or ["값 조회"])[0]}
        if raw.get("비교축"):
            filters["비교축"], *other_axes = raw["비교축"]
            if other_axes:
                filters["보조축"] = other_axes
        bundle = {**state["bundle"], "original": question, "query_id": qid, "filters": filters,
                  "search_text": question}
        if data.composite:
            support = {**raw, "역할": ["분모"]}
            state = {**state, "sub_slots": [raw, support], "sub_intents": ["값 조회", "값 조회"]}
            bundle.update(sub_questions=[question, "분모 인구"],
                          sub_filters=[filters, {**filters, "역할": "분모"}])
        needed = [slot for slot in ("시점", "지역") if not raw.get(slot)]
        data.calls.append(question)
        return {
            "question": question, "query_id": query_id, "bundle": state["bundle"], "state": state,
            "status": "needs_clarification" if needed else "ok",
            "view_bundle": None if needed else bundle,
            "clarifications": [{"slot": slot, "reason": "missing", "options": []} for slot in needed],
        }

    def candidates(query, top_k, **kwargs):
        data.searches += 1
        tables = ids if data.conflict else ids[:1]
        return [{"tbl_id": tbl, "tbl_nm": tbl, "survey_nm": "Fixture", "score": 1.0, "rank": rank}
                for rank, tbl in enumerate(tables, 1)]

    def build_views(analysis, search_fn=None, on_ambiguous=None, **kwargs):
        bundle = analysis["view_bundle"]
        question, qid, filters = bundle["original"], bundle["query_id"], bundle["filters"]
        searches_before = data.searches
        ranked = (search_fn or candidates)(question, 5, filters=filters, question=question, unit="main")
        pinned = data.searches == searches_before
        views, records = [], []
        regions = filters["지역"]
        periods = [str(year)[:4] for year in filters["시점"]]
        for rank, hit in enumerate(ranked, 1):
            tbl = hit["tbl_id"]
            number = rank + int(data.replace_rank and pinned)
            applied = ["2024"] if data.missing_period and "2023" in periods and pinned else periods
            record_id = f"view::{tbl}::A::{qid}-{number}::trend"
            record = {
                "id": record_id, "lexical_text": question, "parent_id": f"table::{tbl}",
                "table": {"columns": ["시점", "지역", "항목", "값"],
                          "rows": [[year, region, filters["지표"][0], 100 + rank]
                                   for year in applied for region in regions]},
                "metadata": {"unit": "명", "view_type": "trend", "prd_se": "A",
                             "prd_from": applied[0], "prd_to": applied[-1]},
                "source": {"tbl_id": tbl, "table_key": tbl, "period": {"in": applied}, "prd_se": "A",
                           "dims": {"c1": {"codes": regions}}},
                "match": {"rank": rank}, "notes": [],
            }
            if applied != periods:
                record["notes"].append({"slot": "시점", "type": "latest_shift",
                                        "requested": periods, "applied": applied, "text": "대체 연도"})
            records.append(record)
            views.append({"record": record, "rank": rank, "tbl_id": tbl,
                          "notes": [note["text"] for note in record["notes"]]})
        conflict = {"unit_id": "main", "status": "ok"}
        unit = {"unit_id": "main", "query": question, "filters": filters, "conflict": conflict,
                "views": views, "candidates": ranked, "notes": []}
        units = [unit]
        if data.composite and views:
            unit_id = f"{qid}-2"
            support_filters = {**filters, "역할": "분모"}
            support_ranked = (search_fn or candidates)(
                "분모 인구", 5, filters=support_filters, question=question, unit=unit_id
            )
            support_views = []
            if support_ranked and not (data.missing_unit and pinned):
                support_view = deepcopy(views[0])
                support = support_view["record"]
                support["id"] = support["id"].replace(f"{qid}-", f"{unit_id}-")
                support_views.append(support_view)
                records.append(support)
            units.append({**unit, "unit_id": unit_id, "query": "분모 인구", "filters": support_filters,
                          "conflict": {"unit_id": unit_id, "status": "ok"}, "views": support_views,
                          "candidates": support_ranked, "notes": [] if support_views else ["조건 미반영"]})
        result = {"status": "ok", "query_id": qid, "original": question,
                  "view_bundle": bundle, "units": units, "records": records, "pending": []}
        if data.conflict and len(views) > 1:
            options = [{"option_id": f"opt-{i}", "record_ids": [view["record"]["id"]], "tbl_ids": [view["tbl_id"]]}
                       for i, view in enumerate(views, 1)]
            token = selection.issue("main", qid, filters, options)
            conflict.update(status="ambiguous", options=options, selection_token=token)
            result.update(status="needs_selection", records=[],
                          pending=[{"unit_id": "main", "selection_token": token, "options": options}])
            chosen = on_ambiguous(conflict) if on_ambiguous else None
            if chosen:
                result, _ = viewset.apply_selections(result, [{"selection_token": token, "option_id": chosen}])
        return result

    def chart_plan(bundle, view_input, use_llm=True):
        return {"chart_plan": {"query_id": bundle["query_id"], "charts": [{"chart_id": "c1"}]},
                "filtered_views": [], "errors": []}

    def run_trace(request, decision, chat):
        from backend.agent.chart_calculate.planner import Decision

        rid = request.records[0]["id"]
        denominator_id = request.records[-1]["id"]
        answer = {"op": "share", "operands": [{"record_id": rid}],
                  "denominator": {"scope": "question", "operand": {"record_id": denominator_id}}}
        selected = decision if decision is not None else Decision.model_validate({
            "charts": [{"chart_id": "c1", "record_id": rid, "operands": [{"record_id": rid}]}],
            "answers": [answer],
        })
        return SimpleNamespace(decide=SimpleNamespace(decision=selected), output={"query_id": request.query_id})

    def calculate_and_answer(vs, *, decision=None, mods=None, **kwargs):
        bundle = vs["view_bundle"]
        data.qa_calls.append((vs, decision))
        empty = {"qa": {"message": "", "stopped_at": None, "issues": [], "retries": []},
                 "notes": [], "chart_errors": [], "drawn": []}
        if data.qa_fail(vs):
            return {**empty, "qa": {**empty["qa"], "message": "계산 실패", "stopped_at": "M3-out"}, "answer": None}
        requested = "pie" if "원그래프" in bundle["original"] else "bar"
        empty["drawn"] = [{"chart_id": "c1", "status": "drawn", "chart_type": requested}]
        capture = (mods or {}).get("module3")
        request = SimpleNamespace(records=vs["records"], query_id=bundle["query_id"])
        output = capture(request, decision) if capture else run_trace(request, decision, None).output
        return {**empty, "module3": output, "answer": {"answer": "fixture result"},
                **chart_plan(bundle, {}), "records": vs["records"]}

    def unexpected_llm(*args, **kwargs):
        pytest.fail("The deterministic conversation fixture reached an external LLM")

    monkeypatch.setattr("backend.core.llm.chat", unexpected_llm)
    monkeypatch.setenv("VIEW_SELECTION_SECRET", "tests-only")
    monkeypatch.setattr(conn, "redis_client", lambda: memory)
    monkeypatch.setattr(lexicon, "get_lexicon", lambda *args, **kwargs: SimpleNamespace(
        idx=idx, scope="selected", resolve=resolve
    ))
    # 규칙 판별(rules.grounded_measure)은 사전보다 실제 CSV 색인을 먼저 읽는다. 색인이 없는 CI 에서는 그 예외로
    # 규칙이 빠지고 HCX 판별로 넘어가므로, load_index 도 픽스처의 스텁 색인(idx)을 반환하도록 패치한다 (환경 독립성)
    monkeypatch.setattr("backend.rag.csv_index.store.load_index", lambda *args, **kwargs: idx)
    monkeypatch.setattr(analyzer, "analyze", analyze_question)
    monkeypatch.setattr(search, "search_fn", lambda *args, **kwargs: candidates)
    monkeypatch.setattr(viewset, "build_viewset", build_views)
    monkeypatch.setattr(calculate, "run_module3_trace", run_trace)
    monkeypatch.setattr("backend.agent.chart_decision.run_chart_decision", chart_plan)
    monkeypatch.setattr(qa, "run_modules_with_qa", calculate_and_answer)
    monkeypatch.setattr(modules, "as_answer_result", lambda result: {
        "answer": result["answer"]["answer"], "caveats": []
    })
    monkeypatch.setattr("backend.agent.answer.answer_from_records", lambda *args, **kwargs: {
        "answer": "fixture result", "caveats": []
    })
    monkeypatch.setattr("backend.db.history.record", lambda *args, **kwargs: None)

    router = importlib.import_module("backend.api.conversation").router
    from fastapi import FastAPI

    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as client:
        yield Conversation(client, memory, data)


class Conversation:
    def __init__(self, client, memory, data):
        self.client, self.memory, self.data = client, memory, data
        self.cid = f"tests-{uuid4().hex}"
        self.headers = {"X-Session-Id": uuid4().hex}
        self.rev = 0

    def send_raw(self, question, **changes):
        body = {"question": question, "expected_rev": self.rev, "conversation_id": self.cid,
                "chat_id": uuid4().hex, "overrides": {"clarify_mode": "strict"}, **changes}
        return self.client.post(CHAT, json=body, headers=self.headers)

    def send(self, question, **changes):
        response = self.send_raw(question, **changes)
        assert response.status_code == 200, response.text
        body = response.json()
        info = body["conversation"]
        if info["commit_status"] == "committed":
            self.rev = info["rev"]
        return body

    def saved(self, field):
        value = self.memory.hget(store.PREFIX + self.cid, field)
        return json.loads(value) if value else None

    def saved_view_regions(self):
        rows = self.data.qa_calls[-1][0]["records"][0]["table"]["rows"]
        return {row[1].removesuffix("특별시").removesuffix("광역시") for row in rows}


def test_qa_error_does_not_replace_last_success(dialog):
    first = dialog.send(START)
    assert first["conversation"]["last_ok_advanced"]
    dialog.data.qa_fail = lambda vs: "대구" in vs["original"]
    failed = dialog.send("대구도 보여줘")
    assert failed["status"] == "ok"
    assert failed["modules"]["answer"] is None
    assert not failed["conversation"]["last_ok_advanced"]
    assert "대구" not in dialog.saved("last_ok")["completed_question"]
    later = dialog.send(PIE)
    assert later["conversation"]["action"] == "RECHART"
    assert dialog.saved_view_regions() == {"서울"}


def test_failed_commit_is_unconfirmed_and_next_revision_is_rejected(dialog, monkeypatch):
    dialog.send(START)
    pipeline = dialog.memory.pipeline

    def failing_commit_pipeline():
        pipe = pipeline()
        execute = pipe.execute

        def execute_or_fail():
            if any(operation == "hdel" for operation, _, _ in pipe.ops):
                raise redis.ConnectionError("fixture write failure")
            return execute()

        pipe.execute = execute_or_fail
        return pipe

    monkeypatch.setattr(dialog.memory, "pipeline", failing_commit_pipeline)
    reply = dialog.send("대구도 보여줘")
    info = reply["conversation"]
    assert reply["status"] == "ok"
    assert info["commit_status"] == "unconfirmed"
    assert "대구" not in dialog.saved("last_ok")["completed_question"]
    recovery = dialog.client.get(f"/api/v1/conversation/rooms/{dialog.cid}/chats/{info['chat_id']}",
                                 headers=dialog.headers)
    assert recovery.status_code == 200
    assert recovery.json()["state"] == "running"
    assert recovery.json().get("response") is None
    assert dialog.send_raw(PIE, expected_rev=dialog.rev + 1).status_code == 409


@pytest.mark.parametrize("failed,winner", [
    (set(), POPULATION_TABLE), ({POPULATION_TABLE}, SECOND_TABLE),
    ({POPULATION_TABLE, SECOND_TABLE}, None),
])
def test_compare_evaluates_both_from_one_pending(dialog, failed, winner):
    dialog.data.conflict = True
    ask = dialog.send(START)
    [pending_view] = ask["views"]["pending"]
    pending_id = ask["conversation"]["pending_id"]
    dialog.data.qa_fail = lambda vs: vs["records"][0]["source"]["tbl_id"] in failed
    options = [{"selection_token": pending_view["selection_token"], "option_id": option["option_id"]}
               for option in pending_view["options"]]
    result = dialog.send(START, pending_id=pending_id, compare=options,
                         previous={"views": {"records": [], "pending": []}})
    assert [vs["records"][0]["source"]["tbl_id"] for vs, _ in dialog.data.qa_calls] == [
        POPULATION_TABLE, SECOND_TABLE
    ]
    assert result["conversation"]["last_ok_advanced"] is bool(winner)
    assert result["conversation"]["rev"] == ask["conversation"]["rev"] + 1
    if winner:
        assert dialog.saved("pending") is None
        assert [r["tbl_ids"] for r in dialog.saved("last_ok")["selected"]] == [[winner]]
        assert result["conversation"]["turn_no"] == 1
    else:
        assert dialog.saved("last_ok") is None
        assert dialog.saved("pending")["pending_id"] == pending_id


def test_refilter_add_then_replace_changes_the_returned_rows(dialog):
    dialog.send(START)
    add = dialog.send("대구도 보여줘")
    assert add["conversation"]["action"] == "REFILTER"
    assert all(region in add["conversation"]["completed_question"] for region in ("서울", "대구"))
    assert dialog.saved_view_regions() == {"서울", "대구"}

    replace = dialog.send("부산만")
    assert replace["conversation"]["action"] == "REFILTER"
    assert "부산" in replace["conversation"]["completed_question"]
    assert dialog.saved_view_regions() == {"부산"}


def test_refilter_keeps_the_population_share_denominator_in_the_original(dialog):
    dialog.send("2015년 전국 일반가구 중 아파트 가구 비중")
    result = dialog.send("2020년은?")
    completed = result["conversation"]["completed_question"]
    assert "2020년" in completed
    assert "2015년" not in completed
    assert "일반가구 중 아파트 가구 비중" in completed
    assert result["analysis"]["view_bundle"]["original"] == completed


@pytest.mark.parametrize("fault", ["missing_period", "missing_unit"])
def test_refilter_falls_back_with_the_completed_question(dialog, fault):
    dialog.data.composite = fault == "missing_unit"
    dialog.send(START)
    setattr(dialog.data, fault, True)
    result = dialog.send("2023년은?")
    completed = result["conversation"]["completed_question"]
    assert "2023년" in completed and "서울" in completed and "인구" in completed
    assert dialog.data.calls[-1] == completed
    assert "search" not in result["conversation"]["skipped"]


def test_rechart_reuses_all_record_refs_and_keeps_chart_on_followup(dialog):
    dialog.data.composite = True
    first = dialog.send(START)
    original_id = first["records"][0]["id"]
    dialog.data.replace_rank = True
    rechart = dialog.send(PIE)
    vs, decision = dialog.data.qa_calls[-1]
    rid = vs["records"][0]["id"]
    assert rechart["conversation"]["action"] == "RECHART"
    assert len(vs["records"]) == 2
    assert vs["query_id"] == first["views"]["query_id"]
    assert rid != original_id
    assert decision is not None
    mapped = decision.model_dump() if hasattr(decision, "model_dump") else decision
    assert mapped["charts"][0]["record_id"] == rid
    assert mapped["charts"][0]["operands"][0]["record_id"] == rid
    assert mapped["answers"][0]["operands"][0]["record_id"] == rid
    assert vs["records"][-1]["id"] != first["records"][-1]["id"]
    assert mapped["answers"][0]["denominator"]["operand"]["record_id"] == vs["records"][-1]["id"]

    later = dialog.send("2023년은?")
    assert "원그래프" in later["conversation"]["completed_question"]
    assert "막대그래프" not in later["conversation"]["completed_question"]


def test_rechart_replans_when_a_denominator_reference_cannot_be_mapped(dialog):
    dialog.send(START)
    saved = dialog.saved("last_ok")
    saved["decision"]["answers"][0]["denominator"]["operand"]["record_id"] = "missing-denominator"
    dialog.memory.hset(store.PREFIX + dialog.cid, mapping={"last_ok": json.dumps(saved)})
    result = dialog.send(PIE)
    assert result["conversation"]["action"] == "RECHART"
    assert dialog.data.qa_calls[-1][1] is None
    assert "module3_llm" not in result["conversation"]["skipped"]


def test_free_input_completes_employment_pending_instead_of_population(dialog):
    dialog.send(START)
    clarify = dialog.send("고용률")  # Independent NEW, without an explicit continuation cue.
    assert clarify["status"] == "needs_clarification"
    assert dialog.saved("pending")["kind"] == "slot"
    result = dialog.send("서울 2024년")
    completed = result["conversation"]["completed_question"]
    assert all(word in completed for word in ("서울", "2024", "고용률"))
    assert "인구" not in completed
    assert dialog.saved("pending") is None


def test_recent_ten_years_refilters_without_losing_measure_or_region(dialog, monkeypatch):
    dialog.send("2025년 서울 출생아수")
    monkeypatch.setattr("backend.core.llm.chat", lambda *args, **kwargs: {"action": "REFILTER"})
    result = dialog.send("최근 10년", today="2026-12-02")
    assert result["status"] == "ok"
    assert result["conversation"]["action"] == "REFILTER"
    rows = result["records"][0]["table"]["rows"]
    assert {row[0] for row in rows} == {str(year) for year in range(2016, 2026)}
    assert {row[2] for row in rows} == {"출생아수"}
    assert dialog.saved_view_regions() == {"서울"}


def test_refilter_confirmation_executes_the_offered_choice(dialog, monkeypatch):
    dialog.send("2025년 서울 출생아수")
    monkeypatch.setattr("backend.core.llm.chat", lambda *args, **kwargs: {
        "action": "CLARIFY", "changed_slots": {"시점": {"op": "replace", "values": ["2020년"]}},
        "clarify": {"question": "이전 질문에서 조건만 바꿀까요?", "options": [
            {"id": "refilter", "label": "이전 질문에서 조건만 바꾸기"},
            {"id": "new", "label": "새 질문으로 보기"}]},
    })
    ask = dialog.send("2020년")
    assert ask["conversation"]["confirm"]["options"][0]["id"] == "refilter"
    result = dialog.send("2020년", confirm={"pending_id": ask["conversation"]["pending_id"], "choice": "refilter"})
    assert result["conversation"]["action"] == "REFILTER"
    assert result["conversation"]["last_ok_advanced"]
    assert result["analysis"]["view_bundle"]["filters"]["시점"] == [2020]
    assert dialog.saved_view_regions() == {"서울"}


@pytest.mark.parametrize("intervening_turns", [0, 3])
def test_measure_followup_inherits_successful_conditions_after_turns(dialog, intervening_turns):
    first = dialog.send("2025년 서울 부산 대구 출생아수")
    assert first["conversation"]["last_ok_advanced"]
    for question in ("원그래프로", "막대그래프로", "원그래프로")[:intervening_turns]:
        reply = dialog.send(question)
        assert reply["conversation"]["action"] == "RECHART"
        assert reply["conversation"]["last_ok_advanced"]
    before = dialog.saved("last_ok")
    assert before["analysis_state"]["raw_slots"]["시점"] == ["2025년"]
    searches = dialog.data.searches

    result = dialog.send("그럼 사망자수는?")

    assert result["status"] == "ok"
    assert result["conversation"]["action"] == "NEW"
    assert result["conversation"]["last_ok_advanced"]
    completed = result["conversation"]["completed_question"]
    assert all(word in completed for word in ("2025", "서울", "부산", "대구", "사망자수"))
    assert "출생아수" not in completed
    assert result["analysis"]["view_bundle"]["original"] == completed
    assert dialog.saved_view_regions() == {"서울", "부산", "대구"}
    assert dialog.saved("last_ok")["analysis_state"]["raw_slots"]["지표"] == ["사망자수"]
    assert dialog.saved("last_ok")["query_id"] != before["query_id"]
    assert dialog.data.searches > searches
    assert dialog.saved("pending") is None


@pytest.mark.parametrize("question,completed,region", [
    ("연령별 비율로 보면?", "2025년 서울 연령별 인구 비율", "서울"),
    ("2024년 부산 고용률 알려줘", "2024년 부산 고용률 알려줘", "부산"),
])
def test_contextual_new_uses_completed_question_from_classifier(dialog, monkeypatch, question, completed, region):
    first = dialog.send("작년 서울 남녀 인구 비율", today="2026-12-02")
    assert first["conversation"]["last_ok_advanced"]
    previous_id = dialog.saved("last_ok")["query_id"]
    if region == "부산":
        monkeypatch.setattr("backend.core.llm.chat", lambda *args, **kwargs: {
            "action": "NEW", "completed_question": completed, "reason": "질문 문맥 해석",
        })
    result = dialog.send(question, today="2026-12-02")
    assert result["status"] == "ok"
    assert result["conversation"]["completed_question"] == completed
    assert result["analysis"]["view_bundle"]["original"] == completed
    assert dialog.data.calls[-1] == completed
    assert dialog.saved_view_regions() == {region}
    assert dialog.saved("last_ok")["query_id"] != previous_id
    assert dialog.saved("pending") is None


def test_add_sex_breakdown_keeps_population_age_axis(dialog):
    today = "2026-12-02"
    assert dialog.send("작년 서울 남녀 인구 비율은?", today=today)["conversation"]["last_ok_advanced"]
    assert dialog.send("연령별 비율은?", today=today)["conversation"]["last_ok_advanced"]
    searches = dialog.data.searches

    result = dialog.send("성별도 나눠서 보여줘", today=today)

    assert result["conversation"]["last_ok_advanced"]
    assert "연령별·성별 인구 비율" in result["conversation"]["completed_question"]
    unit = result["views"]["units"][0]["filters"]
    assert unit["비교축"] == "연령"
    assert unit["보조축"] == ["성별"]
    assert set(unit["성별"]) == {"남자", "여자"}
    assert unit["시점"] == [2025]
    assert dialog.saved_view_regions() == {"서울"}
    assert dialog.data.searches > searches
