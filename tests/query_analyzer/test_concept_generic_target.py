"""개념 묶기 — 지표 없이 남은 일반 대상('인구')은 구체 지표가 세는 대상으로 (HCX 없음)

'2023년 서울에서 부산으로 이동한 인구수는 몇 명이야?'
  HCX 슬롯 대상 '인구' · 지표 '이동자수' 가 서로 글자가 겹치지 않아 개념 2개로 나뉘고 (분리 정책 always),
  '서울 부산 인구' 하위 질의가 두 지역의 총인구를 답하던 문제
"""
from backend.rag.query_analyzer.measures import concept_groups


def shape(t, i):
    return [(c["대상"], c["지표"]) for c in concept_groups(t, i)]


def test_generic_target_joins_specific_indicator():
    assert shape(["인구"], ["이동자수"]) == [(["인구"], ["이동자수"])]
    assert shape(["가구"], ["이동건수"]) == [(["가구"], ["이동건수"])]


def test_generic_target_with_own_indicator_stays():
    # 일반 지표가 붙은 대상은 따로 물은 것 ('인구수와 순이동자수')
    assert shape(["인구"], ["인구수", "순이동자수"]) == [([], ["순이동자수"]), (["인구"], ["인구수"])]
    assert shape(["주택", "인구"], ["가구수", "인구수"]) == [(["주택"], ["가구수"]), (["인구"], ["인구수"])]


def test_specific_target_stays():
    # 구체적인 대상은 그대로 따로 ('외국인근로자' + '혼인건수')
    assert len(shape(["외국인근로자"], ["혼인건수"])) == 2
