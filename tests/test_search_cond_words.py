"""조건 누락 감점 — 조건 말을 낱말 단위로 가진 표도 '가진 표' (코퍼스·HCX 없음)

'화장실이 2개인 단독주택' 의 조건 '화장실 2개' 를 글자 그대로 가진 2005년 표(DT_1JU0507)만 가진 표로 보고,
'화장실시설_2개' 를 가진 정답 표(DT_1JU2025)를 같은 조사라는 이유로 깎던 문제
"""
from types import SimpleNamespace

import numpy as np

from backend.rag.search.engine import TableSearch


def engine(facets, table):
    e = object.__new__(TableSearch)
    e.s = {"feas": {"cond_miss": 0.8, "cond_df": 8, "cond_dims_only": True}}
    e.ch = SimpleNamespace(value=SimpleNamespace(table=table, link=lambda s: []), facets=facets, region_dict=set())
    return e


FACETS = [SimpleNamespace(tbl_nm="편익시설별 주택", survey_nm="주택총조사"),                  # DT_1JU0507 '화장실 2개'
          SimpleNamespace(tbl_nm="연면적 및 편익시설수별 단독주택", survey_nm="주택총조사"),    # DT_1JU2025 '화장실시설_2개'
          SimpleNamespace(tbl_nm="주택의 종류별 주택", survey_nm="주택총조사"),                 # 화장실 말 없음
          SimpleNamespace(tbl_nm="화장실 없는 다른 조사", survey_nm="인구총조사")]
TABLE = {"화장실2개": [0], "화장실시설2개": [1], "단독주택계": [0, 1, 2]}
F = {"조건": ["화장실 2개"], "대상": ["단독주택_계"]}


def test_word_holders_count():
    e = engine(FACETS, TABLE)
    assert e.specific_terms([], F) == {"화장실2개": {0, 1}}


def test_word_holder_not_penalized():
    e = engine(FACETS, TABLE)
    feas, why = e._conditions(np.ones(4), [None] * 4, [], F)
    assert feas[0] == feas[1] == 1.0                     # 글자 그대로 · 낱말 단위로 가진 표 모두 그대로
    assert feas[2] < 1.0 and "조건 없음" in why[2][0]   # 같은 조사인데 화장실 말이 없는 표만 뒤로
    assert feas[3] == 1.0                                # 다른 조사는 그대로
