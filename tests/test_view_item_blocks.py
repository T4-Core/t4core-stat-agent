"""항목이 순서로만 묶인 표 — '60세이상_계 > 주택_계 … 주택 이외의 거처_오피스텔' (상위 항목 정보 UP_ITM_ID 없음)
(DuckDB·HCX 없음)

'2024년 강원도 오피스텔에 사는 고령자' → 이름이 같은 '주택 이외의 거처_오피스텔' 4개(60세이상·60~64·65~69·70세이상)가
연령 칸 없이 View 에 함께 나와, 어느 행이 합계인지 알 수 없던 문제
  1) item_blocks       이름이 겹치는 항목 → 바로 앞의 겹치지 않는 이름 = 묶음 머리
  2) pick_block        연령을 묻지 않음 → 첫 묶음(합계) / 숫자 연령 → 그 범위의 묶음 (딱 맞는 묶음이 있으면 그것만)
  3) age_by_subject    연령을 말로만('고령자') 물었고 표 이름이 그 말의 표(고령자 표) → 연령 조건을 떼고 표의 합계
  4) block_labels      여러 묶음이 함께 남으면 행 이름에 묶음 머리를 붙임
  5) analyze           숫자 없이 말로만 연령을 물으면 filters.연령요청 = ['말']
"""
import json

import pandas as pd
import pytest

from backend.rag.view import build as B

AGES = [("T1", "60세이상_계", 628), ("T2", "60~64세_계", 224), ("T3", "65~69세_계", 185), ("T4", "70세이상_계", 219)]
SUB = [("10", "주택_계"), ("11", "주택_아파트"), ("21", "주택 이외의 거처_오피스텔")]
ITEMS = [it for a, n, _ in AGES for it in [{"itm_id": f"{a}00", "name": n, "kind": "ages", "is_total": False}]
         + [{"itm_id": f"{a}{s}", "name": m, "kind": "other", "is_total": False} for s, m in SUB]]
OFFICE = [i for i in ITEMS if i["name"] == "주택 이외의 거처_오피스텔"]


def ids(sel):
    return [i["itm_id"] for i in sel]


# ── 1) 묶음 ──
def test_item_blocks():
    bl = B.item_blocks(ITEMS)
    assert bl["T121"]["name"] == "60세이상_계" and bl["T421"]["name"] == "70세이상_계"
    assert "T100" not in bl                                   # 머리는 묶음에 들지 않음
    assert B.item_blocks([{"itm_id": "a", "name": "x"}, {"itm_id": "b", "name": "y"}]) == {}   # 겹치는 이름 없음


# ── 2) 묶음 고르기 ──
@pytest.mark.parametrize("age, want", [(None, ["T121"]),                                  # 묻지 않음 → 합계 묶음
                                       ({"from": 65, "to": None}, ["T321", "T421"]),      # 65세 이상
                                       ({"from": 60, "to": None}, ["T121"]),              # 딱 맞는 60세이상 하나만
                                       ({"from": 60, "to": 64}, ["T221"])])
def test_pick_block(age, want):
    f = {"지표": ["오피스텔"], **({"연령": age} if age else {})}
    notes = []
    assert ids(B.pick_block(OFFICE, ITEMS, f, B.term_stems(f["지표"]), notes)) == want
    assert notes                                              # 고른 묶음을 메모로 남김


def test_parallel_blocks_kept_with_labels():
    # 머리가 합계가 아닌 나란한 종류 (부엌·화장실 시설 수) → 첫 묶음으로 정하지 않고 모두 남겨 이름에 머리를 붙임
    items = [{"itm_id": "T31", "name": "부엌시설 1개"}, {"itm_id": "T35", "name": "5개이상"},
             {"itm_id": "T41", "name": "화장실시설1개"}, {"itm_id": "T45", "name": "5개이상"}]
    sel = [items[1], items[3]]
    assert ids(B.pick_block(sel, items, {"지표": ["5개이상"]}, B.term_stems(["5개이상"]), [])) == ["T35", "T45"]
    assert B.block_labels(sel, items) == {"T35": "부엌시설 1개 > 5개이상", "T45": "화장실시설1개 > 5개이상"}
    # 머리가 질문 말과 맞으면 그 묶음
    assert ids(B.pick_block(sel, items, {"지표": ["화장실시설"]}, B.term_stems(["화장실시설"]), [])) == ["T45"]


def test_total_head_first():
    items = [{"itm_id": "T01", "name": "총인구"}, {"itm_id": "T02", "name": "남자"},
             {"itm_id": "T04", "name": "총내국인"}, {"itm_id": "T05", "name": "남자"}]
    assert ids(B.pick_block([items[1], items[3]], items, {"성별": ["남자"]}, set(), [])) == ["T02"]   # '총인구' 묶음


def test_pick_block_untouched_without_duplicates():
    sel = [i for i in ITEMS if i["itm_id"] in ("T100", "T200")]
    assert B.pick_block(sel, ITEMS, {}, set(), []) == sel


# ── 3) 표 자체가 고령자 표 ──
@pytest.mark.parametrize("tbl_nm, req, keep", [("성, 연령 및 거처의 종류별 고령자 - 시도", ["말"], False),   # 말로만 + 고령자 표
                                               ("성, 연령 및 거처의 종류별 고령자 - 시도", None, True),     # 숫자로 물음
                                               ("성 및 연령별 인구 - 시군구", ["말"], True)])               # 전체 연령대 표
def test_age_by_subject(tbl_nm, req, keep):
    f = {"연령": {"from": 65, "to": None}, **({"연령요청": req} if req else {})}
    notes = []
    out = B.age_by_subject({"tbl_nm": tbl_nm}, f, notes)
    assert ("연령" in out) is keep and bool(notes) is (not keep)


# ── 4) 이름 ──
def test_block_labels():
    two = [i for i in OFFICE if i["itm_id"] in ("T321", "T421")]
    assert B.block_labels(two, ITEMS) == {"T321": "65~69세_계 > 주택 이외의 거처_오피스텔",
                                          "T421": "70세이상_계 > 주택 이외의 거처_오피스텔"}
    assert B.block_labels(OFFICE[:1], ITEMS) == {}           # 하나만 남으면 원래 이름 그대로


# ── 5) analyze: 연령을 말로만 ──
SCANS = [{"tbl_id": "DT_OLD", "tbl_nm": "성, 연령 및 거처의 종류별 고령자 - 시도", "selected": True, "n_rows": 8, "years": [2024],
          "dims": [{"level": 1, "obj_nm": "행정구역별", "kind": "regions", "slot": "지역", "n_values": 2,
                    "values": [{"code": str(i), "name": n, "n": 4, "n_value": 4} for i, n in enumerate(["전국", "강원특별자치도"])]}],
          "items": [{"itm_id": "T121", "name": "주택 이외의 거처_오피스텔", "unit": "명", "n_value": 8}]}]


@pytest.fixture(scope="module")
def idx(tmp_path_factory):
    from backend.rag.csv_index.store import CsvIndex, postings_of
    d = tmp_path_factory.mktemp("csv_index")
    pd.DataFrame([r for s in SCANS for r in postings_of(s)]).to_parquet(d / "values.parquet")
    (d / "tables.jsonl").write_text("\n".join(json.dumps(s, ensure_ascii=False) for s in SCANS), encoding="utf-8")
    return CsvIndex(d)


@pytest.mark.parametrize("q, raw, marked", [
    ("2024년 강원도 오피스텔에 사는 고령자는 몇 명이야?", {"대상": ["고령자"]}, True),           # 고령자 → 연령 65세 이상 (말)
    ("2024년 강원도 오피스텔에 사는 노인은 몇 명이야?", {"연령": ["65세 이상"]}, True),          # 재작성이 넣은 연령 (말)
    ("2024년 강원도 오피스텔에 사는 65세 이상 인구는?", {"연령": ["65세 이상"]}, False)])       # 숫자로 물음
def test_age_word_marked(q, raw, marked, idx, tmp_path):
    from backend.rag.query_analyzer.analyze import analyze
    raw = {"시점": ["2024년"], "지역": ["강원특별자치도"], "지표": ["주택 이외의 거처_오피스텔"], **raw}
    st = {"bundle": {"original": q, "rewritten": q, "intent": "값 조회", "sub_questions": []}, "raw_slots": raw,
          "sub_slots": [], "intents": ["값 조회"], "sub_intents": [], "hcx_ok": True, "hcx_error": "", "thresholds": []}
    o = {"csv_scope": "all", "clarify_mode": "soft", "base_year_mode": "fixed", "base_year": 2024, "vocab_check": "off",
         "vocab_path": str(tmp_path / "no_vocab.json"), "vocab_suggest": "off"}
    f = analyze(q, previous={"state": st}, idx=idx, overrides=o)["view_bundle"]["filters"]
    assert f.get("연령") == {"from": 65, "to": None}
    assert (f.get("연령요청") == ["말"]) is marked
