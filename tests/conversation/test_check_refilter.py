"""REFILTER 조건 반영 검사 — 최종 채택 Record 만 판정 대상 (선택에서 빠진 후보는 보지 않음)"""
import copy

import pytest

from backend.agent.conversation.actions import adopted_records, check_refilter
from backend.schemas.conversation import SlotChange

CHANGES = {"시점": SlotChange(op="replace", values=["2023년"])}


def _rec(rid, applied, selected=None):
    r = {"id": rid, "source": {"tbl_id": rid.upper()},
         "notes": [] if applied == "2023" else [{"slot": "시점", "type": "fallback", "requested": ["2023"],
                                                  "applied": [applied], "text": f"{applied}년으로 대체"}]}
    if selected is not None:
        r["match"] = {"rank": 1, "selected": selected}
    return r


def _out(adopted, dropped, records=None):
    """adopted 는 최종 채택, dropped 는 선택에서 빠진 후보 (unit.views 에만 있음)"""
    views = [{"record": r} for r in [*adopted, *dropped]]
    unit = {"unit_id": "main", "views": views,
            "selected": {"option_id": "opt-1", "dropped_ids": [r["id"] for r in dropped], "records": []}}
    return {"status": "ok", "views": {"units": [unit], "records": records if records is not None else list(adopted)}}


def test_adopted_2024_with_dropped_2023_candidate_falls_back():
    out = _out([_rec("a", "2024")], [_rec("b", "2023")])
    verdict, why = check_refilter(out, CHANGES)
    assert verdict == "fallback" and "a" in why


@pytest.mark.parametrize("dropped", [[], [_rec("b", "2023")], [_rec("b", "2023"), _rec("c", "2023")],
                                     [_rec("b", "2024")]])
def test_verdict_independent_of_dropped_candidates(dropped):
    bad = check_refilter(_out([_rec("a", "2024")], copy.deepcopy(dropped)), CHANGES)[0]
    good = check_refilter(_out([_rec("a", "2023")], copy.deepcopy(dropped)), CHANGES)[0]
    assert (bad, good) == ("fallback", "ok")


def test_unselected_group_passed_along_is_not_judged():
    """keep_others 로 뒤에 붙은 고르지 않은 무리(match.selected=False)는 채택 자료가 아님"""
    a, b = _rec("a", "2023"), _rec("b", "2024", selected=False)
    assert check_refilter(_out([a], [b], records=[a, b]), CHANGES)[0] == "ok"
    a2, b2 = _rec("a", "2024"), _rec("b", "2023", selected=False)
    assert check_refilter(_out([a2], [b2], records=[a2, b2]), CHANGES)[0] == "fallback"


def test_any_adopted_record_unmet_falls_back():
    a, b = _rec("a", "2023"), _rec("b", "2024")
    assert check_refilter(_out([a, b], []), CHANGES)[0] == "fallback"


def test_unit_without_adopted_record_falls_back():
    out = _out([_rec("a", "2023")], [])
    out["views"]["units"].append({"unit_id": "q1-2", "views": [{"record": _rec("x", "2023")}], "selected": None})
    verdict, why = check_refilter(out, CHANGES)
    assert verdict == "fallback" and "q1-2" in why


def test_selection_and_failure_statuses():
    assert check_refilter({"status": "needs_selection"}, CHANGES)[0] == "selection"
    assert check_refilter({"status": "ok", "views": {"units": [], "records": []}}, CHANGES)[0] == "fallback"


def test_rebuilt_selection_record_maps_to_unit():
    rebuilt = _rec("r", "2023")
    out = _out([], [_rec("b", "2024")], records=[rebuilt])
    out["views"]["units"][0]["selected"]["records"] = [rebuilt]
    assert adopted_records(out["views"]) == {"main": [rebuilt]}
    assert check_refilter(out, CHANGES)[0] == "ok"
