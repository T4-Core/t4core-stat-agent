"""항목 고르기 — 일반 단어('가구')만 맞았으면 조건·원문표현 말로 먼저 고름 (DuckDB·HCX 없음)

'2022년 옥천군 4인 가구'(조건 '4인') → '일반가구_계'(전체 가구) 21,462 가 나오던 문제
'2024년 전국 단독주택 가구'(조건 '단독주택') → '일반가구'(전체) · '단독주택_다가구'(이름에 '가구') 가 나오던 문제
  보조 단어는 아무 항목도 못 골랐을 때만 썼는데, 일반 단어 '가구' 가 이미 무언가를 골라 조건 말을 보지 않았음
"""
import pytest

from backend.rag.view.build import match_items, term_stems


def items_of(names, unit="가구"):
    return [{"itm_id": f"T{i}", "name": n, "unit": unit, "is_total": False} for i, n in enumerate(names)]


def pick(items, f, used_extra=()):
    stems = term_stems((f.get("지표") or []) + (f.get("대상") or []))
    return [i["name"] for i in match_items({"items": items}, f, stems, False, [], used_extra=used_extra)]


HH = items_of(["일반가구_계", "1인", "2인", "3인", "4인", "5인", "6인", "7인이상"])                  # 가구원수별 가구 - 읍면동
DWELL = items_of(["일반가구", "주택_계", "주택_단독주택", "주택_아파트", "주택 이외의 거처_계", "주택 이외의 거처_오피스텔"])
HOUSE = items_of(["주택_계", "단독주택_계", "단독주택_일반", "단독주택_다가구", "단독주택_영업겸용", "아파트"], unit="호")
BASE = {"대상": ["가구"], "지표": ["가구수"]}


@pytest.mark.parametrize("items, extra, want", [
    (HH, {"조건": ["4인"]}, ["4인"]),                                        # 4인 가구
    (DWELL, {"조건": ["단독주택"]}, ["주택_단독주택"]),                        # 거처 종류별 가구
    (DWELL, {"원문표현": ["오피스텔"]}, ["주택 이외의 거처_오피스텔"]),         # 원문표현도 같게
    (HOUSE, {"조건": ["단독주택"]}, ["단독주택_계"]),                          # 말이 묶음 머리면 그 묶음의 계 ('_다가구' 아님)
])
def test_condition_word_first(items, extra, want):
    assert pick(items, {**BASE, **extra}) == want


def test_unchanged_without_condition():
    assert pick(HH, BASE) == ["일반가구_계"]                                  # 일반 단어만 → 예전 그대로
    assert pick(HH, {**BASE, "대상": ["4인가구"]}) == ["4인"]                  # 대상에 들어오면 예전처럼 이름 + 단위


def test_condition_used_by_dimension():
    # 같은 말을 분류(거처의 종류별 …)에서 이미 골랐으면 항목에서 다시 쓰지 않음
    assert pick(DWELL, {**BASE, "조건": ["단독주택"]}, used_extra={"단독주택"}) == ["일반가구"]


def test_concrete_word_wins():
    # 지표·대상의 구체적인 말이 이미 맞았으면 조건 말은 보지 않음
    items = items_of(["일반가구_계", "1인가구", "단독주택"])
    assert pick(items, {"대상": ["1인가구"], "조건": ["단독주택"]}) == ["1인가구"]
