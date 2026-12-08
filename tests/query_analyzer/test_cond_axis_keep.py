"""조건 '축=값' 에서 값이 맨 수량('2개'·'1인')이면 축 이름을 살림 (HCX 없음)

'2020년 태안군에서 화장실이 2개인 단독주택(단독주택_계)은 몇 호야?'
  재작성 조건 '화장실 수=2개' 가 '=' 앞을 버려 '2개' 만 남아, 검색·View 가 화장실·부엌·출입구 중 무엇의 2개인지 몰랐던 문제
"""
import pytest

from backend.rag.query_analyzer.adapter import to_view_filters
from backend.rag.query_analyzer.sentence import cond_text, slots_to_sentence


@pytest.mark.parametrize("cond, want", [
    ("화장실 수=2개", "화장실 2개"),      # 맨 수량 → 축 + 값 (축 끝의 '수' 는 뗌)
    ("가구원수=1인", "가구원 1인"),
    ("방 수=3개 이상", "방 3개 이상"),
    ("혼인상태=미혼", "미혼"),            # 값만으로 뜻이 서는 말은 예전처럼 값만
    ("주거 형태=목욕시설 공동 사용", "목욕시설 공동 사용"),
    ("단독주택", "단독주택"),              # '=' 없으면 그대로
])
def test_cond_text(cond, want):
    assert cond_text(cond) == want


def test_sentence_keeps_axis():
    s = {"시점": ["2020년"], "지역": ["태안군"], "대상": ["단독주택_계"], "조건": ["화장실 수=2개"], "지표": ["호수"]}
    assert "화장실 2개" in slots_to_sentence(s)
    assert "미혼" in slots_to_sentence({"조건": ["혼인상태=미혼"]}) and "혼인상태" not in slots_to_sentence({"조건": ["혼인상태=미혼"]})


def test_view_filters_keep_axis():
    out = to_view_filters({"대상": ["단독주택_계"], "조건": ["화장실 수=2개", "혼인상태=미혼"]})
    assert out["조건"] == ["화장실 2개", "미혼"]
