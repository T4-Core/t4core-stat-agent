"""재작성 문장의 시점 — 연도·월이 아닌 표기도 버리지 않음 (sentence.format_time)"""
from backend.rag.query_analyzer.sentence import format_time, slots_to_sentence


def test_years_and_months_unchanged():
    assert format_time(["2020년", "2021년", "2022년", "2024년"]) == "2020~2022년, 2024년"
    assert format_time(["2024년 7월", "2024년 8월"]) == "2024년 7~8월"


def test_other_time_forms_kept():
    assert format_time(["2024년 1분기"]) == "2024년 1분기"
    assert format_time(["2023년", "2023년 하반기", "2023년 하반기"]) == "2023년, 2023년 하반기"
    assert format_time(["", " "]) == ""
    assert slots_to_sentence({"시점": ["2024년 1분기"], "지역": ["서울"], "지표": ["출생아수"]}).startswith("2024년 1분기 서울")
