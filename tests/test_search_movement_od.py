"""출발지 → 도착지 이동 질문은 전출지 × 전입지 행렬 표를 앞으로 (HCX·저장소 파일 없음)

'2023년 서울에서 부산으로 이동한 인구수는 몇 명이야?' — 방향 말(전입·전출)이 없어 이동 질문으로 잡히지 않았고,
'시도별 이동자수' 같은 일반 이동 표(서울의 총전출만 있음)가 행렬 표보다 앞이던 문제
"""
from backend.rag.search.movement import move_factor, question_move, table_move
from backend.rag.search.query import parse_question
from tests.test_front_fixes import feas_off, hits, ids, s  # noqa: F401  (s = 작은 코퍼스 fixture)

Q = "2023년 서울에서 부산으로 이동한 인구수는 몇 명이야?"
F = {"시점": [2023], "지역": ["서울특별시", "부산광역시"], "전출지": ["서울특별시"], "전입지": ["부산광역시"],
     "이동": ["전출"], "대상": ["인구"], "지표": ["이동자수"]}
FZ = {"move_miss": 0.6, "move_derived": 0.9}


def test_od_from_slots():
    assert question_move(Q, F)["od"]
    assert question_move(Q, {"전입지": ["부산광역시"]}) is None            # 한쪽만이면 아님 (방향 말도 없어 전처럼)


def test_od_from_text_needs_two_places():
    # 분석 슬롯이 없을 때 (평가 캐시): 'A에서 B로 이동' + 질문에서 지역 둘
    assert question_move(Q, places=2)["od"]
    assert question_move(Q) is None                                        # 지역을 못 찾으면 전처럼
    assert question_move("단독주택에서 아파트로 이사한 가구 수") is None


def test_od_in_parse_question():
    assert parse_question(Q).move["od"]                                    # 원문의 시도 이름 둘
    assert parse_question(Q, F).move["od"]
    assert not parse_question("2023년 부산으로 전입한 인구는 몇 명이야?").move["od"]


def test_od_factor(s):  # noqa: F811
    f = s.ch.facets
    by = {x.tbl_id: x for x in f}
    qm = question_move(Q, F)
    assert move_factor(qm, table_move(by["MV_SGG"]), FZ) == (0.6, "이동 출발지·도착지 없음")
    assert move_factor(qm, table_move(by["MV_OD"]), FZ) == (1.0, None)
    assert move_factor(qm, table_move(by["DT_1B81A23"]), FZ) == (1.0, None)   # 이동 표가 아니면 그대로


def test_od_table_first(s):  # noqa: F811
    new = ids(s, Q, "인구 전출 이동자수", F, k=12)
    old = ids(feas_off(s, move_miss=1.0, move_derived=1.0), Q, "인구 전출 이동자수", F, k=12)
    assert new.index("MV_OD") < new.index("MV_SGG")
    assert new.index("MV_SGG") > old.index("MV_SGG")
    h = {x["tbl_id"]: x for x in hits(s, Q, "인구 전출 이동자수", F, k=12)}
    assert "이동 출발지·도착지 없음" in h["MV_SGG"]["feas_notes"]
