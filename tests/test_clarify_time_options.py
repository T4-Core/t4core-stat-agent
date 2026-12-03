"""시점 되묻기 선택지 — 표에 있는 연도 모두 (개수 제한 없음, 화면은 스크롤) · 실측 연도 먼저, 장래추계 연도는 뒤 · 질문의 해 맨 앞 (HCX·DuckDB·검색 없음)

출생아수 표에 장래인구추계(2022~2072) 표가 섞여 선택지 20개가 2054~2072년으로 채워지고
'최근 5개 연도' 도 2068~2072년이 되던 문제. 화면(되묻기)은 이 선택지로 연도 버튼을 그림
"""
import json

import pandas as pd
import pytest

from backend.rag.csv_index.store import CsvIndex, postings_of


def scan(tid, name, years):
    return {"tbl_id": tid, "tbl_nm": name, "selected": True, "n_rows": len(years), "years": years,
            "dims": [{"level": 1, "obj_nm": "행정구역별", "kind": "regions", "slot": "지역", "n_values": 1,
                      "values": [{"code": "0", "name": "전국", "n": len(years), "n_value": len(years)}]}],
            "items": [{"itm_id": f"T{i}", "name": n, "unit": "명", "n_value": len(years)} for i, n in enumerate(["출생아수", "인구수"])]}


SCANS = [scan("DT_BIRTH", "시도별 출생아수", list(range(1980, 2025))),
         scan("DT_PROJ", "장래인구추계 출생아수", list(range(2022, 2073)))]


@pytest.fixture(scope="module")
def idx(tmp_path_factory):
    d = tmp_path_factory.mktemp("csv_index")
    pd.DataFrame([r for s in SCANS for r in postings_of(s)]).to_parquet(d / "values.parquet")
    (d / "tables.jsonl").write_text("\n".join(json.dumps(s, ensure_ascii=False) for s in SCANS), encoding="utf-8")
    return CsvIndex(d)


def time_options(q, raw, idx, tmp_path):
    from backend.rag.query_analyzer.analyze import analyze
    st = {"bundle": {"original": q, "rewritten": q, "intent": "값 조회", "sub_questions": []}, "raw_slots": raw,
          "sub_slots": [], "intents": ["값 조회"], "sub_intents": [], "hcx_ok": True, "hcx_error": "", "thresholds": []}
    o = {"csv_scope": "all", "clarify_mode": "strict", "base_year_mode": "fixed", "base_year": 2024,
         "vocab_path": str(tmp_path / "no_vocab.json"), "vocab_suggest": "off"}
    out = analyze(q, previous={"state": st}, idx=idx, overrides=o)
    return next(c["options"] for c in out["clarifications"] if c["slot"] == "시점")


def test_real_years_before_projection(idx, tmp_path):
    opts = time_options("전국 출생아수 알려줘", {"지역": ["전국"], "지표": ["출생아수"]}, idx, tmp_path)
    assert opts[0]["option_id"] == "시점-range" and opts[0]["value"] == "2020~2024년"      # 최근 5개 실측 연도
    years = [int(o["value"][:4]) for o in opts[1:]]
    assert years[:3] == [2024, 2023, 2022]                                              # 실측 최신 먼저
    assert years == list(range(2024, 1979, -1)) + list(range(2025, 2073))               # 개수 제한 없이 모두, 미래 연도는 뒤


def test_question_year_kept(idx, tmp_path):
    raw = {"지역": ["전국"], "지표": ["인구수"], "성별": ["여자"], "조건": ["출생연도=1985년생"]}   # 출생 사건 아님 → 시점 되묻기
    opts = time_options("1985년생 여성 인구는?", raw, idx, tmp_path)
    assert opts[1]["value"] == "1985년"                                                  # 질문의 해가 맨 앞
