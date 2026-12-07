"""인구 이동 슬롯(전출지·전입지·이동)을 View 입력까지 넘김 (HCX·데이터 없음)

'2023년 서울에서 부산으로 이동한 인구수는 몇 명이야?' — HCX 는 전출지 서울 · 전입지 부산 · 이동 전출 을 주는데
adapter 가 안내문만 남기고 버려, 검색·View 가 출발지·도착지를 알 수 없었던 문제
"""
from backend.rag.query_analyzer.adapter import to_view_bundle, to_view_filters
from backend.schemas.query import QueryBundle

MOVE = {"시점": ["2023년"], "지역": ["서울특별시", "부산광역시"], "전출지": ["서울특별시"], "전입지": ["부산광역시"],
        "대상": ["인구"], "이동": ["전출"], "지표": ["이동자수"]}
BUNDLE = {"original": "2023년 서울에서 부산으로 이동한 인구수는 몇 명이야?",
          "rewritten": "2023년 서울특별시 부산광역시 서울특별시→부산광역시 인구 전출 이동자수",
          "intent": "값 조회", "filters": MOVE,
          "sub_questions": ["2023년 서울특별시→부산광역시 인구 전출 이동자수"], "sub_filters": [MOVE]}


def test_movement_slots_kept():
    out = to_view_filters(MOVE, "값 조회")
    assert out["전출지"] == ["서울특별시"] and out["전입지"] == ["부산광역시"] and out["이동"] == ["전출"]
    assert out["지역"] == ["서울특별시", "부산광역시"]          # 지역 칸은 그대로


def test_movement_regions_standardized():
    out = to_view_filters({"전출지": ["서울"], "전입지": ["부산", "부산"], "이동": ["전입"]})
    assert out["전출지"] == ["서울특별시"] and out["전입지"] == ["부산광역시"]


def test_movement_slots_survive_schema():
    # 답변 모듈은 QueryBundle 로 검증한 뒤 View 를 부름 — 스키마에 칸이 없으면 조용히 빠짐
    vb, _ = to_view_bundle(BUNDLE, "q1")
    got = QueryBundle.model_validate(vb).model_dump(mode="json", by_alias=True, exclude_none=True)
    for f in (got["filters"], got["sub_filters"][0]):
        assert f["전출지"] == ["서울특별시"] and f["전입지"] == ["부산광역시"] and f["이동"] == ["전출"]


def test_no_movement_no_keys():
    out = to_view_filters({"시점": ["2023년"], "지역": ["서울특별시"], "지표": ["인구수"]})
    assert not {"전출지", "전입지", "이동"} & set(out)


def test_no_unsupported_note():
    # View 가 이 칸을 쓰므로 '아직 없는 슬롯' 안내를 남기지 않음 (판정 모듈이 미지원 조건으로 읽음)
    _, notes = to_view_bundle(BUNDLE, "q1")
    assert not any("아직 없는 슬롯" in n for n in notes)
