"""복합 비율·연도판 View 자르기 회귀 테스트 (DuckDB 인메모리·가짜 프로필, HCX/원본 CSV 없음)"""
import duckdb

from backend.rag.view import build as B
from backend.rag.view.viewset import merge_same_group


def _code(code, name, *, is_total=False, std=None):
    return {"code": code, "name": name, "std": std or name, "label": name, "is_total": is_total, "depth": 0}


DT_1BPB003_C3 = {
    "level": 3,
    "obj_nm": "인구종류별",
    "kind": "ages",
    "default_code": "01",
    "default_reason": "첫 코드",
    "codes": [
        _code("01", "생산연령인구(천명): 계(15~64세)"),
        _code("02", "생산연령인구(천명): 15~24세"),
        _code("05", "- 구성비(%): 15~24세"),
        _code("11", "고령인구(천명): 65세+"),
        _code("12", "고령인구(천명): 65-69세"),
        _code("13", "고령인구(천명): 70세+"),
        _code("17", "- 구성비(%): 65세+"),
        _code("18", "- 구성비(%): 65-69세"),
        _code("19", "- 구성비(%): 70세+"),
        _code("20", "- 구성비(%): 75세+"),
    ],
}

TX_A001_A_C2 = {
    "level": 2,
    "obj_nm": "거주외국인별",
    "kind": "other",
    "default_code": "15110AA000",
    "default_reason": "합계",
    "codes": [
        _code("15110AA0AA", "총인구"),
        _code("15110AA000", "합계", is_total=True),
        _code("15110AA0ADAA", "외국인근로자"),
        _code("15110AA0ADAK", "결혼이민자"),
        _code("15110AA0AM", "외국인주민자녀(출생)"),
        _code("15110AA0AN", "외국인주민세대수"),
    ],
}

TX_A001_OLD_C2 = {
    "level": 2,
    "obj_nm": "거주외국인별",
    "kind": "other",
    "default_code": "15110AA000",
    "default_reason": "합계",
    "codes": [
        _code("15110AA0AA", "주민등록인구"),
        _code("15110AA000", "합계", is_total=True),
        _code("15110AA0ADAA", "외국인근로자"),
        _code("15110AA0AM", "외국인주민자녀"),
    ],
}


def test_cx09_ratio_indicator_core_matches_broadest_65_plus_share():
    """고령인구비율 → 핵심어 '고령인구' + 비율 선호 + 가장 넓은 연령(65세+)으로 코드 17 선택"""
    f = {"지표": ["고령인구비율"], "의도": "비교"}
    stems = B.term_stems(f["지표"])
    notes, miss = [], []
    sel = B.match_level(DT_1BPB003_C3, f, stems, notes, miss=miss)
    assert [c["code"] for c in sel] == ["17"]
    assert miss == []
    assert notes == []


def test_cx09_measure_like_colon_unit_marks_missing_indicator():
    """콜론 앞 단위 표기('생산연령인구(천명): 계(15~64세)')도 지표 분류로 보고 없는 지표는 indicator_missing 기록"""
    full = B.full_names([c["name"] for c in DT_1BPB003_C3["codes"]])
    assert B.measure_like(full) is True
    f = {"지표": ["합계출산율"], "의도": "비교"}
    stems = B.term_stems(f["지표"])
    notes, miss = [], []
    B.match_level(DT_1BPB003_C3, f, stems, notes, miss=miss)
    assert miss == ["인구종류별"]
    assert any(n["type"] == "missing" and n["slot"] == "지표" for n in notes)


def test_cx10_title_subject_stem_falls_back_to_total_not_subcategories():
    """표 제목 자체의 주제어('외국인주민')가 하위 분류 접두사로만 걸리면 합계로 되돌림"""
    f = {"대상": ["외국인 주민"], "지표": ["외국인 주민 수"]}
    stems = B.term_stems(f["지표"] + f["대상"])
    sel = B.match_level(TX_A001_A_C2, f, stems, [], tbl_nm="시군구별 외국인주민 현황")
    assert [c["code"] for c in sel] == ["15110AA000"]


def test_title_subject_guard_keeps_explicit_subcategory():
    """질문이 하위 분류('외국인주민자녀' 또는 조건 '자녀')를 직접 말하면 그 하위 코드를 고름"""
    f1 = {"대상": ["외국인주민자녀"], "지표": ["인구수"]}
    sel1 = B.match_level(TX_A001_A_C2, f1, B.term_stems(f1["지표"] + f1["대상"]), [], tbl_nm="시군구별 외국인주민 현황")
    assert [c["code"] for c in sel1] == ["15110AA0AM"]

    f2 = {"대상": ["외국인 주민"], "지표": ["외국인 주민 수"], "조건": ["자녀"]}
    sel2 = B.match_level(TX_A001_A_C2, f2, B.term_stems(f2["지표"] + f2["대상"]), [], tbl_nm="시군구별 외국인주민 현황")
    assert [c["code"] for c in sel2] == ["15110AA0AM"]


def _setup_fake_foreigner_view(monkeypatch, tmp_path, tbl_id, tbl_nm, item_nm, c2_level, rows):
    con = duckdb.connect()
    con.execute("""
        CREATE TABLE stat_rows (
            prd_se VARCHAR, year INTEGER, period_date VARCHAR, period_label VARCHAR,
            c1_code VARCHAR, c1_label VARCHAR, c1_ord INTEGER,
            c2_code VARCHAR, c2_label VARCHAR, c2_ord INTEGER,
            c3_code VARCHAR, c3_label VARCHAR, c3_ord INTEGER,
            itm_id VARCHAR, itm_nm VARCHAR, itm_ord INTEGER,
            value DOUBLE, unit VARCHAR, symbol VARCHAR
        )
    """)
    con.executemany("INSERT INTO stat_rows VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    prof = {
        "tbl_id": tbl_id,
        "org_id": "110",
        "table_key": f"110_{tbl_id}",
        "file": f"processed/110_{tbl_id}.parquet",
        "tbl_nm": tbl_nm,
        "survey_nm": "지방자치단체외국인주민현황",
        "periods": {"Y": [{"year": y} for y in sorted({r[1] for r in rows})]},
        "latest": {"Y": {"year": max(r[1] for r in rows)}},
        "items": [{"itm_id": "I1", "name": item_nm, "unit": "명", "is_total": False}],
        "levels": [
            {
                "level": 1,
                "obj_nm": "행정구역별",
                "kind": "regions",
                "default_code": "00",
                "default_reason": "합계",
                "codes": [
                    {"code": "00", "name": "합계", "std": "합계", "label": "합계", "is_total": True, "depth": 0, "geo_type": "전국"},
                    {"code": "11", "name": "서울특별시", "std": "서울특별시", "label": "서울특별시", "is_total": False, "depth": 1, "geo_type": "시도"},
                    {"code": "34010", "name": "천안시", "std": "천안시", "label": "천안시", "is_total": False, "depth": 2, "geo_type": "시군구", "parent": "34"},
                    {"code": "34", "name": "충청남도", "std": "충청남도", "label": "충청남도", "is_total": False, "depth": 1, "geo_type": "시도"},
                ],
            },
            c2_level,
            {
                "level": 3,
                "obj_nm": "성별",
                "kind": "sex",
                "default_code": "C001",
                "default_reason": "계",
                "codes": [_code("C001", "계", is_total=True)],
            },
        ],
    }
    monkeypatch.setattr(B, "VIEW_OUT_DIR", tmp_path)
    monkeypatch.setattr(B, "ensure_normalized", lambda c, tid: prof)
    monkeypatch.setattr(B.stat_store, "relation", lambda c, p, w, base=None: "stat_rows")
    monkeypatch.setattr(B, "meta_profile_of", lambda tid: {"category": "지방자치단체외국인주민현황", "survey_type": "구분없음"})
    return con


def test_ratio_keeps_total_population_denominator_cx01_and_cx10(monkeypatch, tmp_path):
    """CX-01·CX-10 비율 질문에서 분자(합계)와 분모(총인구)를 같은 View 에 함께 남기고 분류 라벨로 구분"""
    rows = [
        ("Y", 2020, "2020-01-01", "2020", "11", "서울특별시", 1, "15110AA0AA", "총인구", 1, "C001", "계", 1, "I1", "시도별 외국인주민 현황", 1, 9586195.0, "명", ""),
        ("Y", 2020, "2020-01-01", "2020", "11", "서울특별시", 1, "15110AA000", "합계", 2, "C001", "계", 1, "I1", "시도별 외국인주민 현황", 1, 444443.0, "명", ""),
        ("Y", 2020, "2020-01-01", "2020", "11", "서울특별시", 1, "15110AA0AM", "외국인주민자녀(출생)", 3, "C001", "계", 1, "I1", "시도별 외국인주민 현황", 1, 50000.0, "명", ""),
        ("Y", 2024, "2024-01-01", "2024", "34010", "천안시", 1, "15110AA0AA", "총인구", 1, "C001", "계", 1, "I1", "외국인", 1, 694765.0, "명", ""),
        ("Y", 2024, "2024-01-01", "2024", "34010", "천안시", 1, "15110AA000", "합계", 2, "C001", "계", 1, "I1", "외국인", 1, 45829.0, "명", ""),
        ("Y", 2024, "2024-01-01", "2024", "34010", "천안시", 1, "15110AA0AM", "외국인주민자녀(출생)", 3, "C001", "계", 1, "I1", "외국인", 1, 4160.0, "명", ""),
    ]
    con = _setup_fake_foreigner_view(monkeypatch, tmp_path, "TX_11025_A000_A", "시도별 외국인주민 현황",
                                     "시도별 외국인주민 현황", TX_A001_A_C2, rows)
    try:
        # CX-01 형태: 대상 '인구' + 지표 '인구수' + 조건 '외국인'
        f_cx01 = {"시점": [2020], "지역": ["서울특별시"], "대상": ["인구"], "지표": ["인구수"], "조건": ["외국인"], "의도": "추이"}
        rec1, _ = B.build_view("TX_11025_A000_A", f_cx01, "cx01-1", con)
        assert set(rec1["source"]["dims"]["c2"]["codes"]) == {"15110AA0AA", "15110AA000"}
        by_c2 = {r[2]: (r[4], r[5]) for r in rec1["table"]["rows"]}
        assert by_c2 == {"총인구": ("시도별 외국인주민 현황", 9586195.0), "합계": ("시도별 외국인주민 현황", 444443.0)}
        assert "거주외국인별" in rec1["metadata"]["dims"]

        # CX-10 형태: 대상 '외국인 주민' + 지표 '외국인 주민 비율' + 비교축 '시군구'
        f_cx10 = {"시점": [2024], "지역": ["충청남도"], "대상": ["외국인 주민"], "지표": ["외국인 주민 비율"], "비교축": "시군구", "의도": "순위"}
        rec10, _ = B.build_view("TX_11025_A000_A", f_cx10, "cx10-1", con)
        assert set(rec10["source"]["dims"]["c2"]["codes"]) == {"15110AA0AA", "15110AA000"}
        by_c2_10 = {r[2]: (r[4], r[5]) for r in rec10["table"]["rows"]}
        assert by_c2_10 == {"총인구": ("외국인", 694765.0), "합계": ("외국인", 45829.0)}

        # 일반 수 조회(비율 아님)에서는 총인구 분모를 끼워 넣지 않고 합계만 유지
        f_count = {"시점": [2020], "지역": ["서울특별시"], "대상": ["외국인 주민"], "지표": ["외국인 주민 수"], "의도": "값 조회"}
        rec_cnt, _ = B.build_view("TX_11025_A000_A", f_count, "cnt-1", con)
        assert rec_cnt["source"]["dims"]["c2"]["codes"] == ["15110AA000"]
    finally:
        con.close()


def test_ratio_keeps_jumin_population_denominator(monkeypatch, tmp_path):
    """구 판의 '주민등록인구' 코드도 인구 대비 비율 질문에서 분자(합계)와 함께 유지"""
    rows = [
        ("Y", 2015, "2015-01-01", "2015", "11", "서울특별시", 1, "15110AA0AA", "주민등록인구", 1, "C001", "계", 1, "I1", "외국인", 1, 10022181.0, "명", ""),
        ("Y", 2015, "2015-01-01", "2015", "11", "서울특별시", 1, "15110AA000", "합계", 2, "C001", "계", 1, "I1", "외국인", 1, 457806.0, "명", ""),
    ]
    con = _setup_fake_foreigner_view(monkeypatch, tmp_path, "TX_11025_A001", "시군구별 외국인주민 현황(2007~2015)",
                                     "외국인", TX_A001_OLD_C2, rows)
    try:
        f = {"시점": [2015], "지역": ["서울특별시"], "대상": ["외국인 주민"], "지표": ["인구 대비 외국인 주민 비율"], "의도": "구성비"}
        rec, _ = B.build_view("TX_11025_A001", f, "old-1", con)
        assert set(rec["source"]["dims"]["c2"]["codes"]) == {"15110AA0AA", "15110AA000"}
    finally:
        con.close()


def test_cx10_merge_same_group_drops_stale_year_editions_when_rank1_full():
    """1순위가 요청 연도를 모두 담으면 같은 기간 묶음의 연도 부족 옛 표(2~3순위)를 경쟁 표에서 제외"""
    u = {
        "candidates": [
            {"tbl_id": "TX_11025_A001_A", "rank": 1, "years_have": [2024], "years_missing": [], "stitch": None},
            {"tbl_id": "TX_11025_A001", "rank": 2, "years_have": [], "years_missing": [2024],
             "stitch": {"group": "G095", "tables": [{"tbl_id": "TX_11025_A001_A", "years": [2024]}]}},
            {"tbl_id": "TX_11025_A001A", "rank": 3, "years_have": [], "years_missing": [2024],
             "stitch": {"group": "G095", "tables": [{"tbl_id": "TX_11025_A001_A", "years": [2024]}]}},
            {"tbl_id": "DT_OTHER", "rank": 4, "years_have": [], "years_missing": [2024], "stitch": None},
        ],
        "views": [
            {"tbl_id": "TX_11025_A001_A", "rank": 1},
            {"tbl_id": "TX_11025_A001", "rank": 2},
            {"tbl_id": "TX_11025_A001A", "rank": 3},
            {"tbl_id": "DT_OTHER", "rank": 4},
        ],
        "notes": [],
    }
    merge_same_group(u)
    assert [v["tbl_id"] for v in u["views"]] == ["TX_11025_A001_A", "DT_OTHER"]
    assert any("TX_11025_A001" in n and "TX_11025_A001A" in n for n in u["notes"])
