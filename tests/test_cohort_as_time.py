"""출생 수를 묻는 'YYYY년생' → 시점 (HCX·DuckDB·검색 없음)

'내 동생이 2005년생인데 같은 해에 몇 명이나 태어났어?' 의 '2005년생' 이 출생연도 조건으로만 잡혀 시점이 비고,
시점 되묻기가 뜨던 문제. 출생 사건(출생아수·태어났)을 물으면 그 해에 태어난 수 = 시점 2005년
  '1985년생 여성 중 결혼한 사람 비율' (출생 사건 아님) · '1983년생 … 2016년과 2018년' (시점 있음) 은 그대로
"""
import json

import pandas as pd
import pytest

from backend.core.settings import Settings
from backend.rag.csv_index.store import CsvIndex, postings_of
from backend.rag.query_analyzer.clarify import apply_time_rules, cohort_as_time

Q = "내 동생이 2005년생인데 같은 해에 몇 명이나 태어났어?"


@pytest.mark.parametrize("q, raw, want", [
    (Q, {"지표": ["출생아수"], "조건": ["출생연도=2005년생"]}, ["2005년"]),
    (Q, {"조건": ["출생연도=2005년생"]}, ["2005년"]),                                    # 지표가 없어도 '태어났'
    ("2000~2002년생은 몇 명 태어났나요", {"지표": ["출생아수"], "조건": ["출생연도=2000~2002년생"]},
     ["2000년", "2001년", "2002년"]),
])
def test_birth_count_cohort_becomes_time(q, raw, want):
    out, rules = cohort_as_time(raw, q)
    assert out["시점"] == want and rules
    assert not any(str(c).startswith("출생연도") for c in out.get("조건") or [])          # 출생연도 조건은 지움


@pytest.mark.parametrize("q, raw", [
    ("1985년생 여성 중 결혼한 사람 비율은?", {"성별": ["여자"], "지표": ["유배우율"], "조건": ["출생연도=1985년생"]}),
    ("1983년에 태어난 사람들의 결혼 비율", {"지표": ["혼인율"], "조건": ["출생연도=1983년생"]}),   # '태어난 사람' = 무리
    ("1983년생 결혼 비율이 2016년과 비교해 2018년에는?", {"시점": ["2016년", "2018년"], "지표": ["혼인율"],
                                                       "조건": ["출생연도=1983년생"]}),         # 시점이 따로 있음
    ("2005년 출생아수", {"시점": ["2005년"], "지표": ["출생아수"]}),
    ("1983년생 남성들의 누적 출산 비율은?", {"성별": ["남자"], "지표": ["누적출산비율"], "조건": ["출생연도=1983년생"]}),  # 그 무리가 낳은 것                              # 출생연도 없음
])
def test_cohort_kept(q, raw):
    assert cohort_as_time(raw, q) == (raw, [])


def test_time_rules_apply_it():
    s = Settings(base_year=2024)
    out, rules = apply_time_rules({"지표": ["출생아수"], "조건": ["출생연도=2005년생"]}, Q, ["값 조회"], s)
    assert out["시점"] == ["2005년"] and any("2005" in r for r in rules)


# ── 분석 전체 (strict 되묻기): 시점은 되묻지 않고 지역만 ──
SCANS = [
    {"tbl_id": "DT_BIRTH", "tbl_nm": "시도별 출생아수", "selected": True, "n_rows": 6, "years": [2005, 2023, 2024],
     "dims": [{"level": 1, "obj_nm": "행정구역별", "kind": "regions", "slot": "지역", "n_values": 2,
               "values": [{"code": str(i), "name": n, "n": 3, "n_value": 3} for i, n in enumerate(["전국", "서울특별시"])]}],
     "items": [{"itm_id": "T1", "name": "출생아수", "unit": "명", "n_value": 6}]},
]


@pytest.fixture(scope="module")
def idx(tmp_path_factory):
    d = tmp_path_factory.mktemp("csv_index")
    pd.DataFrame([r for s in SCANS for r in postings_of(s)]).to_parquet(d / "values.parquet")
    (d / "tables.jsonl").write_text("\n".join(json.dumps(s, ensure_ascii=False) for s in SCANS), encoding="utf-8")
    return CsvIndex(d)


def test_analyze_asks_region_only(idx, tmp_path):
    from backend.rag.query_analyzer.analyze import analyze
    raw = {"대상": ["출생아"], "지표": ["출생아수"], "조건": ["출생연도=2005년생"]}
    st = {"bundle": {"original": Q, "rewritten": Q, "intent": "값 조회", "sub_questions": []}, "raw_slots": raw,
          "sub_slots": [], "intents": ["값 조회"], "sub_intents": [], "hcx_ok": True, "hcx_error": "", "thresholds": []}
    o = {"csv_scope": "all", "clarify_mode": "strict", "base_year_mode": "fixed", "base_year": 2024,
         "vocab_path": str(tmp_path / "no_vocab.json"), "vocab_suggest": "off"}
    out = analyze(Q, previous={"state": st}, idx=idx, overrides=o)
    assert out["status"] == "needs_clarification"
    assert [c["slot"] for c in out["clarifications"]] == ["지역"]
    assert [v["value"] for v in out["slots"]["시점"]] == [2005]


# ── 검색: 분석기가 시점으로 넘긴 해는 출생연도로 다시 읽지 않음 ──
def test_search_follows_analyzer_time():
    from backend.rag.search.query import parse_question
    v = parse_question(Q, {"시점": [2005]})
    assert v.years == [2005] and v.cohort == []
    assert parse_question(Q).cohort == [2005]                                            # 분석 결과 없으면 예전 그대로
    v = parse_question("1983년생 결혼 비율이 2016년과 비교해 2018년에는?", {"시점": [2016, 2018], "출생연도": [1983]})
    assert v.cohort == [1983] and v.years == [2016, 2018]
