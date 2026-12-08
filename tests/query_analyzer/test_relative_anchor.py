"""'N년 전' · '전년' 을 질문 속 연도 기준으로 (extract.resolve_relative_time · validate.add_relative_years)"""
from datetime import date

from backend.rag.query_analyzer.extract import relative_pairs, rule_extract
from backend.rag.query_analyzer.validate import add_relative_years

T = date(2026, 12, 8)


def _years(q):
    return rule_extract(q, T)[1].get("시점")


def test_years_ago_uses_year_in_question():
    assert _years("2024년 전국 출생아 중 다문화 출생아 비중은 얼마이고, 5년 전보다 얼마나 변했어?") == ["2024년", "2019년"]
    assert set(_years("10년 전과 비교해 2024년 서울 인구는?")) == {"2014년", "2024년"}


def test_years_ago_without_year_uses_today():
    assert _years("5년 전 서울 인구") == ["2021년"]


def test_previous_year_uses_year_in_question():
    assert _years("부산의 2024년 외국인 주민 수와 전입자 수를 비교하고, 각각 전년 대비 증감률을 알려줘") == ["2024년", "2023년"]
    assert _years("2023년 서울 출생아수 전년도보다 몇 명 늘었어?") == ["2023년", "2022년"]
    assert relative_pairs("2023년 서울 출생아수 전년도보다 몇 명 늘었어?", T) == [(2023, 2022)]


def test_previous_year_without_year_left_alone():
    assert _years("전년 대비 서울 인구 증감률") is None
    assert _years("2025년 전국 인구") == ["2025년"]


def test_sub_question_gets_derived_year():
    ss = {"시점": ["2024년"], "지역": ["부산"], "지표": ["전입자수"]}
    out, log = add_relative_years(ss, [(2024, 2023)])
    assert out["시점"] == ["2023년", "2024년"] and log
    assert add_relative_years({"시점": ["2020년"]}, [(2024, 2023)])[0] == {"시점": ["2020년"]}
