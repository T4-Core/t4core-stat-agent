"""Verify the existing QA hooks used by the conversation pipeline."""

import json
from pathlib import Path

from backend.agent.chart_calculate.pipeline import run_module3_trace
from backend.agent.chart_calculate.planner import Decision
from backend.agent.chart_decision import run_chart_decision
from backend.agent.qa import run_modules_with_qa
from backend.schemas.answer import Module6Output

CHART_FIXTURES = Path(__file__).resolve().parents[1] / "chart"


def load_chart_fixture(relative_path):
    return json.loads((CHART_FIXTURES / relative_path).read_text(encoding="utf-8"))


def test_qa_accepts_chart_decision_hook_and_reused_calculation_decision():
    baseline = load_chart_fixture("baseline/request.json")
    bundle = baseline["query_bundle"]
    viewset = load_chart_fixture("module2_sample/view_input.json")
    viewset.update(
        status="ok", original=bundle["original"], view_bundle=bundle, records=baseline["records"]
    )
    for unit in viewset["units"]:
        unit["conflict"] = {"unit_id": unit["unit_id"], "status": "ok"}
        for view in unit["views"]:
            view["tbl_id"] = view["record"]["source"]["tbl_id"]

    decision = Decision.model_validate(load_chart_fixture("baseline/decision.json"))
    chart_inputs = []
    calculation_traces = []
    llm_calls = []

    def decide_charts(query_bundle, view_input, *, use_llm):
        chart_inputs.append((query_bundle["query_id"], view_input["query_id"], use_llm))
        return run_chart_decision(query_bundle, view_input, use_llm=use_llm)

    def calculate(request, *, decision, chat):
        trace = run_module3_trace(request, decision=decision, chat=chat)
        calculation_traces.append(trace)
        return trace.output

    def unexpected_llm_call(*args, **kwargs):
        llm_calls.append((args, kwargs))
        raise AssertionError("Reusing a calculation decision should not call the LLM")

    def compose_answer(request, *, chat):
        return Module6Output(answer="Verified fixture answer.", method="template")

    result = run_modules_with_qa(
        viewset,
        use_llm_chart=False,
        draw=False,
        decision=decision,
        chat=unexpected_llm_call,
        mods={"chart_decision": decide_charts, "module3": calculate, "module6": compose_answer},
    )

    assert result["qa"]["stopped_at"] is None, result["qa"]["issues"]
    assert chart_inputs == [(bundle["query_id"], bundle["query_id"], False)]
    assert len(calculation_traces) == 1
    assert calculation_traces[0].decide.decision == decision
    assert result["module3"]["query_id"] == bundle["query_id"]
    assert not llm_calls
