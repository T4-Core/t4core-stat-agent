"""되묻기에서 고른 대상 → 검색의 원문 질문에도 (HCX·DuckDB·검색 없음)

'서울 통계 보여줘' 처럼 대상 없이 묻고 되묻기에서 대상을 고르면, 고른 대상은 검색 문장(재작성 채널)에만 들어가고
주 신호인 원문 채널·dense 에는 '통계 보여줘' 만 남아 엉뚱한 표가 1위로 오르던 문제
  1) analyze: 고른 대상을 view_bundle.selected_terms 로 남김 (되묻기가 없으면 남기지 않음)
  2) run_query: 검색에 넘기는 원문 질문 = original + selected_terms (질문에 이미 있는 말은 다시 붙이지 않음)
"""
import json

import pandas as pd
import pytest

from backend.rag.csv_index.store import CsvIndex, postings_of
from backend.rag.view import run as R

SCANS = [
    {"tbl_id": "DT_POP", "tbl_nm": "행정구역별 주민등록인구", "selected": True, "n_rows": 12, "years": [2023, 2024],
     "dims": [{"level": 1, "obj_nm": "행정구역별", "kind": "regions", "slot": "지역", "n_values": 3,
               "values": [{"code": str(i), "name": n, "n": 4, "n_value": 4}
                          for i, n in enumerate(["전국", "서울특별시", "부산광역시"])]}],
     "items": [{"itm_id": "T1", "name": "인구수", "unit": "명", "n_value": 12}]},
]


@pytest.fixture(scope="module")
def idx(tmp_path_factory):
    d = tmp_path_factory.mktemp("csv_index")
    pd.DataFrame([r for s in SCANS for r in postings_of(s)]).to_parquet(d / "values.parquet")
    (d / "tables.jsonl").write_text("\n".join(json.dumps(s, ensure_ascii=False) for s in SCANS), encoding="utf-8")
    return CsvIndex(d)


def _analyze(q, raw, idx, tmp_path, selections=None):
    from backend.rag.query_analyzer.analyze import analyze
    st = {"bundle": {"original": q, "rewritten": q, "intent": "값 조회", "sub_questions": []}, "raw_slots": raw,
          "sub_slots": [], "intents": ["값 조회"], "sub_intents": [], "hcx_ok": True, "hcx_error": "", "thresholds": []}
    o = {"csv_scope": "all", "clarify_mode": "strict", "base_year_mode": "fixed", "base_year": 2024,
         "vocab_path": str(tmp_path / "no_vocab.json"), "vocab_suggest": "off"}
    return analyze(q, previous={"state": st}, selections=selections, idx=idx, overrides=o)


# ── 1) analyze ──
def test_selected_target_kept_in_bundle(idx, tmp_path):
    a = _analyze("서울 통계 보여줘", {"지역": ["서울특별시"]}, idx, tmp_path,
                 selections={"시점": ["2024년"], "대상": ["인구수"]})
    assert a["status"] == "ok"
    assert a["view_bundle"]["selected_terms"] == ["인구수"]


def test_no_selection_no_terms(idx, tmp_path):
    a = _analyze("2024년 서울 인구수 보여줘", {"지역": ["서울특별시"], "시점": ["2024년"], "지표": ["인구수"]}, idx, tmp_path)
    assert a["status"] == "ok"
    assert not a["view_bundle"].get("selected_terms")      # 평소 검색은 그대로


def test_region_only_selection_no_terms(idx, tmp_path):
    a = _analyze("2024년 인구수 보여줘", {"시점": ["2024년"], "지표": ["인구수"]}, idx, tmp_path,
                 selections={"지역": ["서울특별시"]})
    assert a["status"] == "ok"
    assert not a["view_bundle"].get("selected_terms")      # 지역·시점은 조건(계수·View 자르기)으로만


# ── 2) run_query ──
class Con:
    def close(self):
        pass


@pytest.fixture
def seen(monkeypatch):
    got = []
    monkeypatch.setattr(R, "connect", lambda: Con())
    monkeypatch.setattr(R, "build_view", lambda tid, f, num, con=None: ({"id": tid, "table": {"rows": []}}, []))

    def search(q, k, filters=None, question=None, unit=None):
        got.append(question)
        return [{"tbl_id": "A", "rank": 1}]
    return got, search


@pytest.mark.parametrize("terms, want", [(["출생아수"], "서울 통계 보여줘 출생아수"),
                                         (None, "서울 통계 보여줘"),
                                         (["통계"], "서울 통계 보여줘")])   # 질문에 이미 있는 말은 다시 붙이지 않음
def test_search_question_gets_selected_terms(seen, terms, want):
    got, search = seen
    vb = {"query_id": "q", "original": "서울 통계 보여줘", "filters": {"지표": ["출생아수"]}, "search_text": "출생아수",
          **({"selected_terms": terms} if terms else {})}
    out = R.run_query(vb, 10, 1, search_fn=search)
    assert got == [want]
    assert out["original"] == "서울 통계 보여줘"            # 답변 모듈이 읽는 원문은 그대로
