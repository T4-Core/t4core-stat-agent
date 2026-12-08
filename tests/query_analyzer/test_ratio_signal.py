import pytest

from backend.rag.query_analyzer.subcheck import prune_sub_slots, ratio_question


@pytest.mark.parametrize(
    "question",
    ["인구 대비 외국인 수", "전체 가구 대비 1인가구", "인구 대비 비율", "출생아 수 대비 사망자 수"],
)
def test_ratio_question_with_denominator_before_daebi(question):
    assert ratio_question(question)


@pytest.mark.parametrize(
    "question",
    [
        "전년 대비 증가율",
        "2020년 대비 2024년 인구",
        "작년 대비",
        "전월 대비 인구",
        "동기 대비 가구",
        "1분기 대비 2분기 인구",
    ],
)
def test_ratio_question_excludes_period_comparisons(question):
    assert not ratio_question(question)


def test_prune_sub_slots_keeps_generic_denominator_in_same_frame():
    frame = {"시점": ["2024년"], "지역": ["서울"]}
    numerator = {**frame, "지표": ["외국인 수"]}
    denominator = {**frame, "지표": ["인구"]}
    kept, _ = prune_sub_slots("2024년 서울 인구 대비 외국인 수", numerator, [numerator, denominator])
    assert kept == [numerator, denominator]


def test_ratio_question_without_space_before_daebi():
    assert ratio_question("인구대비 외국인 수")
    assert not ratio_question("전년대비 증가")
