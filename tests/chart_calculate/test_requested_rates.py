import pytest

from backend.agent.answer_compose.caveats import build_caveats
from backend.agent.answer_compose.facts import Facts
from backend.agent.answer_compose.template import compose
from backend.agent.chart_calculate.calculate import run_answer_steps
from backend.agent.chart_calculate.display import format_value
from backend.agent.chart_calculate.planner import (
    AnswerDecision,
    Decision,
    Pick,
    make_plan,
)
from backend.schemas.answer import Module6Request
from backend.schemas.chart import ChartRequest
from backend.schemas.query import QueryBundle
from tests.chart_calculate._views import view


def _plan(question, records, filters, *, measure="raw", op="raw", picks=None, sub_questions=None, sub_filters=None,
          with_displays=False):
    chart = ChartRequest(chart_id="c1", sub_question_ids=["q-1"], chart_type="bar", measure=measure,
                         view_ids=[r.id for r in records])
    bundle = QueryBundle(query_id="q", original=question, filters=filters,
                         sub_questions=sub_questions or [], sub_filters=sub_filters or [])
    picks = [Pick(record_id=records[0].id)] if picks is None else picks
    decision = Decision(answers=[AnswerDecision(sub_question_id="q-1", op=op, operands=picks)] if picks else [])
    plan, displays = make_plan([chart], records, decision, bundle, trust_item=True)
    return (plan, displays) if with_displays else plan


@pytest.mark.parametrize("separate_total", [False, True])
def test_birth_share_and_year_change(separate_total):
    part = [["2021", "전국", "다문화 출생아수(명)", 14322], ["2024", "전국", "다문화 출생아수(명)", 13416]]
    total = [["2021", "전국", "전체 출생아수(명)", 260562], ["2024", "전국", "전체 출생아수(명)", 238317]]
    records = [view(part if separate_total else part + total, unit="명")]
    if separate_total:
        records.append(view(total, rid="total-births", unit="명"))
    plan = _plan("2024년 전국 출생아 중 다문화 출생아 비중은 얼마이고, 5년 전보다 얼마나 변했어?",
                 records, {"시점": [2021, 2024], "지표": ["출생아수"], "조건": ["다문화"]})
    share, change = run_answer_steps(plan.answer_steps, records)
    assert share.op == "share" and share.unit == "%"
    assert [p["value"] for p in share.value] == pytest.approx([5.4965805, 5.6294767])
    assert change.op == "change" and change.unit == "%p"
    assert change.value == pytest.approx(0.1328962)
    assert plan.plans[0].measure == "share"


def test_household_percentage_and_explicit_multiple():
    households = view([["2022", "서울특별시", "1인가구", 1564187], ["2022", "서울특별시", "일반가구", 4098818],
                       ["2022", "경기도", "1인가구", 1634147], ["2022", "경기도", "일반가구", 5406963]], unit="가구")
    picks = [Pick(record_id=households.id, item=name) for name in ("1인가구", "일반가구")]
    filters = {"시점": [2022], "지역": ["서울특별시", "경기도"], "지표": ["가구수"]}
    plan = _plan("2022년 서울과 경기의 1인가구 비율과 고령인구 비율을 함께 비교해줘", [households], filters,
                 op="ratio", picks=picks, sub_questions=["2022년 서울특별시 경기도 가구수 가구", "고령인구비율"],
                 sub_filters=[filters, {"지표": ["고령인구비율"]}])
    answer = run_answer_steps(plan.answer_steps, [households])[0]
    assert answer.op == "share" and answer.unit == "%"
    assert [p["value"] for p in answer.value] == pytest.approx([38.161904, 30.223011])
    plan = _plan("2022년 서울과 경기의 1인가구는 일반가구의 몇 배야?", [households], filters, op="ratio", picks=picks)
    assert plan.answer_steps[0].op == "ratio"


def test_foreign_resident_share_uses_dimension_codes():
    rec = view([["2020", "서울특별시", "합계", "합계", "외국인", 444443],
                ["2020", "서울특별시", "총인구", "합계", "외국인", 9586195],
                ["2024", "서울특별시", "합계", "합계", "외국인", 450888],
                ["2024", "서울특별시", "총인구", "합계", "외국인", 9335444]],
               ["시점", "행정구역별", "거주외국인별", "성별", "항목", "값"], unit="명")
    plan, displays = _plan("2024년 서울의 외국인 주민 수는 전체 인구 대비 몇 %이고, 2020년보다 몇 %p 늘었나요?", [rec],
                           {"시점": [2020, 2024], "지역": ["서울특별시"], "지표": ["인구수"], "조건": ["외국인"]},
                           with_displays=True)
    share, change = run_answer_steps(plan.answer_steps, [rec])
    assert [p["value"] for p in share.value] == pytest.approx([4.63628165, 4.82985062])
    assert change.unit == "%p" and change.value == pytest.approx(0.19356897)
    assert format_value(share.value[-1]["value"], displays[share.display_ref]) == "4.8%"
    assert format_value(change.value, displays[change.display_ref]) == "0.19%p"


def test_share_difference_keeps_national_and_local_rows():
    rec = view([["2024", area, item, value] for area, part, total in
                [("합계", 2583626, 51805547), ("인천광역시", 169219, 3058033)]
                for item, value in [("외국인주민수(명)", part), ("총인구(명)", total)]], unit="명")
    plan = _plan("2024년 인천의 인구 대비 외국인 비율과 전국 비율의 차이는 몇 %p인가요?", [rec],
                 {"시점": [2024], "지역": ["인천광역시", "전국"], "지표": ["인구수"]})
    share, diff = run_answer_steps(plan.answer_steps, [rec])
    assert {p["key"]["행정구역별"] for p in share.value} == {"인천광역시", "전국"}
    assert diff.unit == "%p" and diff.value == pytest.approx(0.54642880)


def test_source_item_label_alone_does_not_identify_a_numerator():
    rec = view([["2024", "합계", "총인구", "계", "외국인", 51805547],
                ["2024", "인천광역시", "총인구", "계", "외국인", 3058033]],
               ["시점", "행정구역별", "거주외국인별", "성별", "항목", "값"], unit="명")
    plan = _plan("2024년 인천의 인구 대비 외국인 비율과 전국 비율의 차이는 몇 %p인가요?", [rec],
                 {"시점": [2024], "지역": ["인천광역시", "전국"], "지표": ["인구수"]})
    assert all(s.op not in {"share", "diff"} for s in plan.answer_steps)
    assert any(w.text == "요청한 비율을 계산하지 못했습니다." for w in plan.withheld)


def test_explicit_percent_syntax_selects_the_two_counts():
    rec = view([["2024", "전국", "다문화 출생아수(명)", 13416], ["2024", "전국", "전체 출생아수(명)", 238317]], unit="명")
    plan = _plan("2024년 다문화 출생아는 전체 출생아의 몇 %인가요?", [rec], {"시점": [2024]})
    result, = run_answer_steps(plan.answer_steps, [rec])
    assert result.unit == "%" and result.value == pytest.approx(5.6294767)


def test_marriage_share_uses_one_display_decimal():
    rec = view([["2023", "전국", "다문화 혼인 건수(건)", 20431], ["2023", "전국", "전체 혼인 건수(건)", 193657]], unit="건")
    plan, displays = _plan("2023년 다문화 혼인 건수는 전체 혼인 건수의 몇 %인가요?", [rec], {"시점": [2023]},
                           with_displays=True)
    result, = run_answer_steps(plan.answer_steps, [rec])
    assert result.value == pytest.approx(10.5501, abs=0.0001)
    assert format_value(result.value, displays[result.display_ref]) == "10.6%"


@pytest.mark.parametrize("by_item", [True, False])
def test_raw_percent_unit_before_age_detail(by_item):
    label = "- 구성비(%): 65세+"
    rec = view([["2022", "서울특별시", label, "인구항목", 17.1], ["2022", "경기도", label, "인구항목", 14.2]],
               ["시점", "시도별", "인구종류별", "항목", "값"], unit="")
    pick = Pick(record_id=rec.id, item=label) if by_item else Pick(record_id=rec.id, select={"인구종류별": [label]})
    plan, displays = _plan("2022년 서울과 경기의 고령인구 비율을 비교해줘", [rec],
                           {"시점": [2022], "지역": ["서울특별시", "경기도"], "지표": ["고령인구비율"]},
                           picks=[pick], with_displays=True)
    result, = run_answer_steps(plan.answer_steps, [rec])
    assert result.unit == "%"
    assert format_value(result.value[0]["value"], displays[result.display_ref]) == "17.1%"


def test_percentage_point_change_uses_the_rates_to_determine_direction():
    rec = view([["2020", "전국", "다문화 출생아수(명)", 10], ["2020", "전국", "전체 출생아수(명)", 100],
                ["2024", "전국", "다문화 출생아수(명)", 12], ["2024", "전국", "전체 출생아수(명)", 200]], unit="명")
    question = "2024년 전국 출생아 중 다문화 출생아 비중은 2020년보다 얼마나 변했어?"
    plan = _plan(question, [rec], {"시점": [2020, 2024]})
    results = run_answer_steps(plan.answer_steps, [rec])
    facts = Facts(Module6Request(query_bundle=QueryBundle(original=question), records=[rec], calc_results=results))
    assert facts.direction(results[-1]) == pytest.approx(-4)


def test_fix_region_recognizes_national_total_in_region_column():
    rec = view([["2024", "계", "인구수(명)", 51805547], ["2024", "인천광역시", "인구수(명)", 3058033]], unit="명")
    picks = [Pick(record_id=rec.id, item="인구수(명)", select={"행정구역별": ["계", "인천광역시"]})]
    plan = _plan("2024년 인천과 전국 인구수를 비교해줘", [rec],
                 {"시점": [2024], "지역": ["인천광역시", "전국"], "지표": ["인구수"]}, picks=picks)
    assert set(plan.answer_steps[0].operands[0].select["행정구역별"]) == {"계", "인천광역시"}


@pytest.mark.parametrize("scale, wording", [(1000, "천 명당"), (1, "1인당")])
def test_rate_is_scaled_and_joined_before_ranking(scale, wording):
    rec = view([["2023", "인천광역시", "결혼이민자", 13334], ["2023", "세종특별자치시", "결혼이민자", 918],
                ["2023", "경기도", "결혼이민자", 57537]], unit="명")
    total = view([["2023", "인천광역시", "총인구(명)", 3025950], ["2023", "세종시", "총인구(명)", 386261],
                  ["2023", "세종특별자치시", "총인구(명)", 386261], ["2023", "경기도", "총인구(명)", 13815367]],
                 ["시점", "행정구역별(읍면동)", "항목", "값"], rid="population", unit="명")
    plan, displays = _plan(f"2023년 시도별 결혼이민자 수를 인구 {wording}으로 나타내면 가장 높은 곳은 어디인가요?",
                           [rec, total], {"시점": [2023], "비교축": "시도"}, measure="rank", picks=[],
                           sub_questions=[f"결혼이민자 인구 {wording} 수"], sub_filters=[{"시점": [2023], "비교축": "시도"}],
                           with_displays=True)
    rate, rank = run_answer_steps(plan.answer_steps, [rec, total])
    values = {point["key"]["행정구역별"]: point["value"] for point in rate.value}
    assert values["세종특별자치시"] == pytest.approx(918 * scale / 386261)
    assert rank.value[0]["key"]["행정구역별"] == "인천광역시"
    assert rank.value[0]["value"] == pytest.approx(13334 * scale / 3025950)
    assert rank.unit.endswith("명당)")
    if scale == 1000:
        assert format_value(rank.value[0]["value"], displays[rank.display_ref]) == "4.4명(인구 1,000명당)"


@pytest.mark.parametrize("city_present", [True, False])
def test_municipality_rank_drops_only_districts_with_a_city_row(monkeypatch, city_present):
    col = "행정구역(시군구)별"
    entries = [("34", "충청남도", None, "시도"), ("1", "천안시", "34", "시군구"),
               ("11", "동남구", "1", "시군구"), ("12", "서북구", "1", "시군구"), ("2", "아산시", "34", "시군구")]
    profile = {"levels": [{"level": 1, "obj_nm": col, "kind": "regions", "codes": [
        {"code": code, "name": name, "label": name, "std": name, "parent": parent, "geo_type": geo_type}
        for code, name, parent, geo_type in entries
    ]}]}
    monkeypatch.setattr("backend.agent.chart_calculate.region_scope.load_profile", lambda _: profile)
    counts = {"11": 20, "12": 15, "2": 12}
    if city_present:
        counts["1"] = 10
    rows = [["2024", name, label, "외국인", value] for code, name, _, _ in entries if code in counts
            for label, value in [("합계", counts[code]), ("총인구", 100)]]
    rec = view(rows, ["시점", col, "거주외국인별", "항목", "값"], unit="명").model_copy(update={
        "source": {"table_key": "region-fixture", "dims": {"c1": {"codes": list(counts)}}},
    })
    plan = _plan("2024년 충청남도 시군구 중 인구 대비 외국인 주민 비율이 가장 높은 곳은?", [rec],
                 {"시점": [2024], "지역": ["충청남도"], "비교축": "시군구"}, measure="rank", picks=[])
    share, rank = run_answer_steps(plan.answer_steps, [rec])
    expected = {"천안시", "아산시"} if city_present else {"동남구", "서북구", "아산시"}
    assert {p["key"][col] for p in share.value} == expected
    assert rank.value[0]["key"][col] == ("아산시" if city_present else "동남구")
    assert set(plan.answer_steps[0].denominator.operand.select.get(col, expected)) == expected


def test_rate_cannot_rank_with_a_zero_denominator():
    rec = view([["2023", "세종특별자치시", "결혼이민자", 918], ["2023", "인천광역시", "결혼이민자", 13334]], unit="명")
    total = view([["2023", "세종시", "총인구(명)", 0], ["2023", "인천광역시", "총인구(명)", 3025950]], rid="population", unit="명")
    plan = _plan("2023년 시도별 결혼이민자 수를 인구 천 명당으로 나타낸 순위", [rec, total],
                 {"시점": [2023], "비교축": "시도"}, measure="rank", picks=[])
    assert not any(s.op == "rank" for s in plan.answer_steps)
    assert any(w.text == "요청한 비율을 계산하지 못했습니다." for w in plan.withheld)


def test_unbound_ratio_uses_neutral_fallback(monkeypatch):
    monkeypatch.setattr("backend.agent.switches.TRUST_VIEW_INDICATOR", True)
    rec = view([["2024", "전국", "전체 출생아수(명)", 238317], ["2024", "전국", "다문화 출생아수(명)", 13416]], unit="명")
    question = "2019년과 2024년 전국 출생아 중 다문화 출생아 비중은 얼마나 변했어?"
    plan = _plan(question, [rec], {"시점": [2019, 2024], "지표": ["출생아수"]})
    assert [w.text for w in plan.withheld if w.sub_question_id == "q-1" and not w.chart_id] == [
        "요청한 비율을 계산하지 못했습니다.",
    ]
    facts = Facts(Module6Request(query_bundle=QueryBundle(original=question), records=[rec],
                                 calc_results=run_answer_steps(plan.answer_steps, [rec]), withheld=plan.withheld))
    answer = compose(facts, build_caveats(facts))
    assert "요청한 비율을 계산하지 못했습니다." in answer
    assert "자료가 없어" not in answer
