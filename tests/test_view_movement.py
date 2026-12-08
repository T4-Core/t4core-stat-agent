"""인구 이동 View — 전출지 × 전입지 행렬의 칸 · 이동 종류(전입·전출·순이동) 항목 (DuckDB·HCX 없음)

'2023년 서울에서 부산으로 이동한 인구수' → 행렬 표에서 전국 → 전국 합계(6,128,738명)를 답하던 문제
'2024년 부산으로 전입한 인구' → 총전입·총전출·순이동·시도간전입을 모두 보여 주던 문제
"""
from backend.rag.view import movement as M

PLACES = ["전국", "서울특별시", "부산광역시", "대구광역시"]


def level(no, name, names=PLACES, kind="other"):
    return {"level": no, "kind": kind, "obj_nm": name, "default_code": "00", "default_reason": "합계",
            "codes": [{"code": f"{no}{i:02d}", "name": n, "std": n, "is_total": n in ("전국", "계")} for i, n in enumerate(names)]}


OUT, IN = level(1, "전출지별"), level(2, "전입지별")
F = {"지역": ["서울특별시", "부산광역시"], "전출지": ["서울특별시"], "전입지": ["부산광역시"], "이동": ["전출"], "지표": ["이동자수"]}


def names(sel):
    return [c["name"] for c in sel]


def items_of(*ns):
    return [{"itm_id": f"T{i}", "name": n, "is_total": False} for i, n in enumerate(ns)]


def test_od_cells():
    notes = []
    assert names(M.od_codes(OUT, F, notes)) == ["서울특별시"]
    assert names(M.od_codes(IN, F, notes)) == ["부산광역시"]
    assert notes == []


def test_od_one_side_total():
    f = {"지역": ["부산광역시"], "전입지": ["부산광역시"], "이동": ["전입"]}
    assert names(M.od_codes(OUT, f, [])) == ["전국"]                        # 묻지 않은 쪽 = 전국 (어디서 왔든)
    assert names(M.od_codes(IN, f, [])) == ["부산광역시"]


def test_od_short_name_and_missing():
    notes = []
    assert names(M.od_codes(OUT, {"전출지": ["서울"], "전입지": ["부산"]}, notes)) == ["서울특별시"]
    assert names(M.od_codes(OUT, {"전출지": ["세종특별자치시"], "전입지": ["부산광역시"]}, notes)) == ["전국"]
    assert notes and notes[-1]["type"] == "missing" and notes[-1]["requested"] == ["세종특별자치시"]


def test_not_od_untouched():
    # 행렬 분류가 아니거나 출발지·도착지 슬롯이 없으면 None (규칙 그대로)
    assert M.od_codes(level(1, "전입사유별", ["계", "직업", "가족"]), F, []) is None
    assert M.od_codes(OUT, {"지역": ["서울특별시"], "지표": ["이동자수"]}, []) is None


def test_move_items_pick_total_in():
    its = items_of("총전입", "총전출", "순이동", "시도간전입", "시도간전출")
    assert names(M.move_items(its, {"이동": ["전입"], "지표": ["인구수"]}, [])) == ["총전입"]
    assert names(M.move_items(its, {"이동": ["전출"]}, [])) == ["총전출"]
    assert names(M.move_items(its, {"이동": ["순이동"]}, [])) == ["순이동"]


def test_move_items_specific_scope():
    its = items_of("총전입", "총전출", "순이동", "시도간전입", "시도간전출")
    f = {"이동": ["전입"], "지표": ["시도간 전입"]}
    assert names(M.move_items(its, f, [])) == ["시도간전입"]


def test_move_items_drop_net_on_od():
    # 행렬 표 항목 (이동자수·순이동자수) — 이동 말이 든 항목이 없으면 순이동만 뺌
    assert names(M.move_items(items_of("이동자수", "순이동자수"), F, [])) == ["이동자수"]


def test_move_items_no_change():
    its = items_of("이동자수")
    assert M.move_items(its, F, []) == its
    two = items_of("총전입", "총전출")
    assert M.move_items(two, {"지표": ["이동자수"]}, []) == two                # 이동 칸이 없으면 그대로
