"""feature/rag-unified — feature/kos14/RAG-hybrid 에서 옮긴 기능이 지금 검색·View 구조에서 동작하는지 (HCX·저장소 파일 없음)

  기간 묶음 · 이어붙이기 계획   backend/rag/search/period_groups.py · engine.TableSearch._attach_periods
  View 1순위만 · 이어붙인 View  backend/rag/view/viewset.py first_only · merge_same_group · add_stitched · unit_records
  지표 핵심어 재확인            backend/rag/view/conflict.py core_hit · view_usage(core_check)
  설정 기본값 · 로컬 임베딩 등록
"""
from types import SimpleNamespace

import pytest

from backend.rag.search.facets import Facet
from backend.rag.search.period_groups import build_groups, load_links, stitch_plan, title_key, year_split


def F(tid, nm, survey, years, cycles=("Y",)):
    return Facet(tid, nm, survey, years=frozenset(years), spans=[(min(years), max(years))], cycles=set(cycles))


# ── 기간 묶음 ───────────────────────────────────────────────────
def test_title_key_ignores_year_marks_and_spelling():
    assert title_key("시도/직업별(~2007) 혼인") == title_key("시도/직업별(2008~) 혼인")
    assert title_key("성별 외국인-시군구 (2010)") == title_key("성별 외국인 - 시군구 (2015~2025)")
    assert title_key("연령/성별 인구-읍면동 (2005)") == title_key("연령 및 성별 인구 – 읍면동 (2015~2025)")
    assert title_key("외국인수-시도") == title_key("외국인-시도")
    assert title_key("유학생(계)") != title_key("유학생(남)")  # 성별판은 다른 통계 (이어붙이지 않음)


FACETS = {f.tbl_id: f for f in [
    F("OLD", "시도별 외국인주민 현황(2006)", "외국인주민현황", [2006]),
    F("MID", "시도별 외국인주민 현황(2007~2015)", "외국인주민현황", range(2007, 2016)),
    F("NEW", "시도별 외국인주민 현황 (2015~2024)", "외국인주민현황", range(2015, 2025)),
    F("OTHER_SURVEY", "시도별 외국인주민 현황(2006)", "다른조사", [2006]),
    F("RENAMED_A", "국제결혼 이주자-시군구", "외국인주민현황", range(2008, 2015)),
    F("RENAMED_B", "결혼이민자-시군구", "외국인주민현황", range(2015, 2025), cycles=("Y", "M")),
    F("ALONE", "행정구역별 인구", "인구총조사", [2020]),
]}


def test_build_groups_by_survey_title_and_links():
    g = build_groups(FACETS, links=[("RENAMED_A", "RENAMED_B")])
    assert [m["tbl_id"] for m in g["NEW"]["members"]] == ["OLD", "MID", "NEW"]  # 오래된 표부터
    assert "OTHER_SURVEY" not in g and "ALONE" not in g  # 조사가 다르면·혼자면 묶음 없음
    assert g["RENAMED_A"] is g["RENAMED_B"] and g["RENAMED_A"]["links"] == [["RENAMED_A", "RENAMED_B"]]
    assert "RENAMED_A" not in build_groups(FACETS, links=[])  # 연결이 없으면 이름이 다른 표는 따로


def test_repo_links_file_reads():
    links = load_links()
    assert len(links) >= 20 and all(a and b and a != b for a, b in links)


def test_stitch_plan_fills_missing_years():
    g = build_groups(FACETS, links=[("RENAMED_A", "RENAMED_B")])
    p = stitch_plan("NEW", [2006, 2010, 2020, 2030], g)
    assert [(t["tbl_id"], t["years"]) for t in p["tables"]] == [("OLD", [2006]), ("MID", [2010]), ("NEW", [2020])]
    assert p["years_have"] == [2006, 2010, 2020] and p["years_missing"] == [2030] and not p["mixed_cycle"]
    assert stitch_plan("NEW", [2020, 2024], g) is None  # 이 표 하나로 충분
    assert stitch_plan("ALONE", [2010], g) is None  # 묶음 없음
    assert stitch_plan("NEW", [], g) is None
    assert stitch_plan("RENAMED_B", [2010, 2020], g)["mixed_cycle"]  # 주기가 다른 표를 이음
    # 2015 는 MID·NEW 둘 다 담음 → 검색된 표(NEW)를 먼저
    assert stitch_plan("NEW", [2010, 2015], g)["tables"] == [{"tbl_id": "MID", "title": FACETS["MID"].tbl_nm, "years": [2010]},
                                                            {"tbl_id": "NEW", "title": FACETS["NEW"].tbl_nm, "years": [2015]}]


def test_year_split():
    assert year_split([2015, 2020], [2010, 2020]) == ([2020], [2010])
    assert year_split(None, [2010]) == (None, None) and year_split([2020], []) == (None, None)


# ── 검색 엔진에 붙임 ─────────────────────────────────────────────
@pytest.fixture(scope="module")
def s():
    from backend.rag.search.engine import TableSearch
    from tests.test_search import Corpus
    return TableSearch(Corpus(), facets_source="meta", llm_rerank=False)


def test_engine_attaches_stitch_without_changing_rank(s):
    from backend.rag.search.engine import TableSearch
    from tests.test_search import Corpus
    q = "1985년과 1995년 행정구역별 인구 및 가구"
    r = s.search(q, {"시점": [1985, 1995]}, 5, question=q, today="2026-11-12")
    top = r["hits"][0]
    assert top["tbl_id"] in {"DT_1IN8501", "DT_1IN9501"}
    assert top["years_missing"] and top["years_have"]
    assert {t["tbl_id"] for t in top["stitch"]["tables"]} == {"DT_1IN8501", "DT_1IN9501"}
    assert top["stitch"]["years_missing"] == []
    # 끄면 계획이 없고, 순위는 같음 (표시용 정보만 붙임)
    off = TableSearch(Corpus(), facets_source="meta", llm_rerank=False, settings={"stitch": {"enabled": False}})
    r2 = off.search(q, {"시점": [1985, 1995]}, 5, question=q, today="2026-11-12")
    assert [h["tbl_id"] for h in r2["hits"]] == [h["tbl_id"] for h in r["hits"]]
    assert all(h.get("stitch") is None for h in r2["hits"])
    # View 단계가 읽는 모양(search_compat)에도 남음
    c = s.search_compat(q, 5, filters={"시점": [1985, 1995]}, question=q)
    assert "stitch" in c[0] and "years_missing" in c[0]


def test_engine_no_years_no_period_fields(s):
    r = s.search("행정구역별 인구 및 가구", None, 3, question="행정구역별 인구 및 가구", today="2026-11-12")
    assert all("stitch" not in h and "years_have" not in h for h in r["hits"])


# ── View: 1순위만 · 이어붙이기 ──────────────────────────────────
def _view(tid, rank):
    return {"record": {"id": f"view::{tid}::Y::q-{rank}::value", "source": {"tbl_id": tid}, "notes": []},
            "notes": [], "rank": rank, "tbl_id": tid}


def test_first_only(monkeypatch):
    from backend.rag.view import points
    from backend.rag.view.viewset import first_only
    keys = {"A": {"k1", "k2"}, "B": {"k1"}, "C": {"k1", "k3"}}
    monkeypatch.setattr(points, "record_points", lambda rec, f=None: (
        [SimpleNamespace(value=1, key_str=lambda k=k: k) for k in keys[rec["source"]["tbl_id"]]], []))
    ok = {"status": "ok", "n_compared_keys": 1}
    assert first_only([_view("A", 1), _view("B", 2)], {}, ok)  # 2순위가 더 주는 교차점 없음
    assert not first_only([_view("A", 1), _view("C", 2)], {}, ok)  # 2순위에만 k3
    assert not first_only([_view("A", 1), _view("B", 2)], {}, {"status": "ambiguous", "n_compared_keys": 1})
    assert not first_only([_view("A", 1), _view("B", 2)], {}, {"status": "ok", "n_compared_keys": 0})  # 비교 불가
    assert not first_only([_view("A", 1)], {}, ok)


def _unit():
    plan = {"group": "G001", "tables": [{"tbl_id": "OLD", "title": "", "years": [2006]},
                                        {"tbl_id": "MID", "title": "", "years": [2010]},
                                        {"tbl_id": "NEW", "title": "", "years": [2020]}],
            "years_have": [2006, 2010, 2020], "years_missing": [2030], "mixed_cycle": False}
    return {"filters": {"시점": [2006, 2010, 2020, 2030]}, "notes": [],
            "candidates": [{"tbl_id": "NEW", "stitch": plan}, {"tbl_id": "MID", "stitch": None}, {"tbl_id": "X"}],
            "views": [_view("NEW", 1), _view("MID", 2), _view("X", 3)]}


COLS = ["시점", "행정구역별", "국적별", "항목", "값"]


def _rec(tid, rows, num="q-1", cols=COLS):
    return {"id": f"view::{tid}::Y::{num}::value", "source": {"tbl_id": tid}, "notes": [], "metadata": {},
            "table": {"columns": cols, "rows": rows}}


def _missing(years, span):
    text = f"시점 {years} 은(는) 이 표에 없음 (수록 {span})"
    return {"slot": "시점", "dim": None, "type": "missing", "requested": [int(y) for y in str(years).split(",")],
            "applied": None, "text": text}


def _stitch_unit(parent_rows, part_rows_by_year, want, plan_tables, span="2015~2024"):
    """부모(NEW, 2015~2024) + 옛 표(OLD) — 실제 View 와 같은 모양의 Record 로"""
    miss = [y for y in want if y < 2015]
    n = _missing(",".join(map(str, miss)), span)
    rec = _rec("NEW", parent_rows)
    rec["notes"] = [dict(n)]
    rec["match"] = {"rank": 1, "unmet": [dict(n, text=f"시점 {miss[0]} 없음 (수록 {span})")]}
    plan = {"group": "G1", "tables": plan_tables, "years_have": sorted({y for t in plan_tables for y in t["years"]}),
            "years_missing": [], "mixed_cycle": False}
    view = {"record": rec, "notes": [n["text"]], "rank": 1, "tbl_id": "NEW"}

    def build(tid, f, num, con=None):
        if tid == "NEW":                          # 부모 표를 겹치는 해로 다시 만들 때만 불림
            return _rec("NEW", part_rows_by_year["NEW"](f["시점"]), num), []
        return _rec(tid, part_rows_by_year[tid](f["시점"]), num), []
    u = {"filters": {"시점": want, "지역": ["인천"]}, "notes": [], "views": [view],
         "candidates": [{"tbl_id": "NEW", "stitch": plan}]}
    return u, build


def test_add_stitched_merges_same_series_into_one_record():
    """인천 외국인 유학생 2010 · 2024 — 옛 표(~2015) 2010 행을 새 표 Record 에 합치고 '2010 없음' 메모를 지움"""
    from backend.rag.view.viewset import add_stitched, unit_records
    rows = {"NEW": lambda ys: [[str(y), "인천광역시", "합계", "유학생", {2015: 2423.0}[y]] for y in ys],
            "OLD": lambda ys: [[str(y), "인천광역시", "계", "유학생", {2010: 1954.0, 2015: 2428.0}[y]] for y in ys]}
    u, build = _stitch_unit([["2024", "인천광역시", "합계", "유학생", 7397.0]], rows, [2010, 2024],
                            [{"tbl_id": "OLD", "title": "", "years": [2010]}, {"tbl_id": "NEW", "title": "", "years": [2024]}])
    years = {"NEW": range(2015, 2025), "OLD": range(2008, 2016)}
    add_stitched(u, "q", build=build, years_of=lambda t: list(years[t]))
    v = u["views"][0]
    rec = v["record"]
    assert rec["table"]["rows"] == [["2010", "인천광역시", "합계", "유학생", 1954.0],   # 부모 표기('합계')로
                                    ["2024", "인천광역시", "합계", "유학생", 7397.0]]
    assert v["notes"] == []                                            # 답변 모듈이 '답하지 말 것' 으로 읽던 메모
    assert not [n for n in rec["notes"] if n["type"] == "missing"] and rec["match"]["unmet"] == []
    assert rec["notes"][-1]["type"] == "stitched" and rec["notes"][-1]["applied"] == [2010, 2024]
    assert rec["metadata"]["stitched_from"][0]["tbl_id"] == "OLD" and rec["metadata"]["prd_from"] == "2010"
    assert v["stitch"]["years_missing"] == [] and any("이어붙임" in n for n in u["notes"])
    import json
    json.dumps(u, ensure_ascii=False)                                  # 응답(JSON)으로 나가는 모양 그대로
    unit = {"conflict": {"status": "ok", "views": []}, "views": u["views"], "stitched": u["stitched"], "selected": None}
    assert [r["source"]["tbl_id"] for r in unit_records(unit)] == ["NEW"]   # 조각을 따로 붙이지 않음


def test_add_stitched_rejects_different_series():
    """같은 묶음 총괄표: 새 표는 '총인구', 옛 표는 '주민등록인구' 가 골림 — 겹치는 2015 값이 0.42% 달라 합치지 않음"""
    from backend.rag.view.viewset import add_stitched, unit_records
    rows = {"NEW": lambda ys: [[str(y), "인천광역시", "총인구", "합계", 2890451.0] for y in ys],
            "OLD": lambda ys: [[str(y), "인천광역시", "주민등록인구", "합계", {2010: 2710579.0, 2015: 2902608.0}[y]]
                               for y in ys]}
    u, build = _stitch_unit([["2024", "인천광역시", "총인구", "합계", 3058033.0]], rows, [2010, 2024],
                            [{"tbl_id": "OLD", "title": "", "years": [2010]}, {"tbl_id": "NEW", "title": "", "years": [2024]}])
    years = {"NEW": range(2015, 2025), "OLD": range(2007, 2016)}
    add_stitched(u, "q", build=build, years_of=lambda t: list(years[t]))
    v = u["views"][0]
    assert len(v["record"]["table"]["rows"]) == 1 and "stitched_from" not in v["record"]["metadata"]
    assert v["notes"] and "2010" in v["notes"][0]                       # 2010 이 없다는 사실은 그대로
    assert any("이어붙이지 않음" in n and "2015" in n for n in u["notes"])
    assert "stitch" not in v and u["stitched"] == {}
    unit = {"conflict": {"status": "ok", "views": []}, "views": u["views"], "stitched": u["stitched"], "selected": None}
    assert [r["source"]["tbl_id"] for r in unit_records(unit)] == ["NEW"]


def test_add_stitched_partial_keeps_unfilled_years():
    """2006·2010·2024 요청: 2006 을 맡은 표는 실패, 2010 만 채움 → 2006 메모는 남기고 2010 메모만 지움"""
    from backend.rag.view.viewset import add_stitched
    rows = {"NEW": lambda ys: [[str(y), "인천광역시", "합계", "유학생", 2423.0] for y in ys],
            "MID": lambda ys: [[str(y), "인천광역시", "계", "유학생", {2010: 1954.0, 2015: 2428.0}[y]] for y in ys]}

    def years_of(t):
        return list({"NEW": range(2015, 2025), "MID": range(2008, 2016), "OLD": [2006]}[t])
    u, build = _stitch_unit([["2024", "인천광역시", "합계", "유학생", 7397.0]], rows, [2006, 2010, 2024],
                            [{"tbl_id": "OLD", "title": "", "years": [2006]}, {"tbl_id": "MID", "title": "", "years": [2010]},
                             {"tbl_id": "NEW", "title": "", "years": [2024]}])

    def build2(tid, f, num, con=None):
        if tid == "OLD":
            raise FileNotFoundError("원본 CSV 없음")
        return build(tid, f, num)
    add_stitched(u, "q", build=build2, years_of=years_of)
    v = u["views"][0]
    assert any("OLD View 생성 실패" in n for n in u["notes"])           # 하나 실패해도 계속
    assert [r[0] for r in v["record"]["table"]["rows"]] == ["2010", "2024"]
    assert v["stitch"]["years_missing"] == [2006]
    assert v["notes"] == ["시점 2006 은(는) 이어붙인 표에도 없음"]
    assert [n["requested"] for n in v["record"]["notes"] if n["type"] == "missing"] == [[2006]]


def test_merge_same_group_and_unit_records_fallback():
    from backend.rag.view.viewset import merge_same_group, unit_records
    u = _unit()
    merge_same_group(u)
    assert [v["tbl_id"] for v in u["views"]] == ["NEW", "X"]  # 같은 묶음의 2순위는 경쟁 표가 아님
    u2 = _unit()
    u2["candidates"][1]["years_missing"] = []                # MID 하나로 요청 연도를 다 담음 → 경쟁 표로 남김
    merge_same_group(u2)
    assert [v["tbl_id"] for v in u2["views"]] == ["NEW", "MID", "X"]
    # 선택으로 부모 Record 가 다시 만들어져 합친 행이 없으면: 조각을 부모 바로 뒤에 따로
    part = {"record": {"id": "view::MID::Y::q-1s2::value", "source": {"tbl_id": "MID"}}, "tbl_id": "MID", "years": [2010]}
    unit = {"conflict": {"status": "ok", "views": []}, "views": u["views"], "stitched": {"NEW": [part]}, "selected": None}
    assert [r["source"]["tbl_id"] for r in unit_records(unit)] == ["NEW", "MID", "X"]


def test_unit_records_unchanged_without_stitch():
    from backend.rag.view.viewset import unit_records
    vs = [_view("A", 1), _view("B", 2)]
    unit = {"conflict": {"status": "ok", "views": []}, "views": vs, "selected": None}
    assert [r["source"]["tbl_id"] for r in unit_records(unit)] == ["A", "B"]


# ── 지표 핵심어 재확인 ───────────────────────────────────────────
def test_core_hit():
    from backend.rag.view.conflict import core_hit
    contents = SimpleNamespace(items=["혼인"], dims=[SimpleNamespace(labels=["계", "인천광역시"])])
    assert core_hit(["혼인건수"], contents) == ("혼인건수", "혼인", "혼인")
    assert core_hit(["이혼건수"], contents) is None
    assert core_hit([], contents) is None


def test_view_usage_core_check(monkeypatch):
    from backend.rag.view import conflict
    contents = SimpleNamespace(items=["혼인"], dims=[])
    monkeypatch.setattr(conflict, "extract_contents", lambda rec: contents)
    monkeypatch.setattr(conflict, "check_slots", lambda f, c: {"지표": {"status": "partial", "evidence": "표 이름에만"}})
    rec = {"metadata": {"n_points": 1}, "table": {"rows": [["2020", "혼인", 1]]}}
    on = conflict.view_usage(rec, {"지표": ["혼인건수"]})
    off = conflict.view_usage(rec, {"지표": ["혼인건수"]}, core_check=False)
    assert on["usable"] and on["checks"]["지표"]["status"] == "match"
    assert not off["usable"] and off["checks"]["지표"]["status"] == "partial"


# ── 설정 · 등록 ─────────────────────────────────────────────────
def test_defaults_keep_develop_behaviour():
    from backend.core.settings import Settings, get_settings
    # 연도 이어붙이기: 코드 기본값은 끔, 설정 파일(configs/pipeline.yaml)에서 켬
    assert Settings().view_stitch is False and get_settings().view_stitch is True
    for st in (Settings(), get_settings()):
        assert st.view_first_only_when_same is False  # Record 수가 바뀌는 기능은 켜야 동작
        assert st.conflict_indicator_core is True
        assert st.view_n_views == 3


def test_kure_registered():
    from backend.rag.search.embedders import DEFAULT_WARM, LOCAL_MODELS
    from backend.rag.search.index import dense_names
    assert LOCAL_MODELS["kure"]["model"] == "nlpai-lab/KURE-v1" and "kure" in dense_names()
    assert "kure" not in DEFAULT_WARM


def test_prefer_full_period_moves_complete_view_first():
    """1순위가 요청 연도 일부를 못 담고 아래 View 가 다 담으면 그 View 를 앞으로 (답변 모듈은 첫 Record 로 계산).
    겹치는 값이 다르거나(충돌) 아래 View 에 대신 채운 조건 메모가 있으면 그대로"""
    from backend.rag.view.viewset import prefer_full_period

    def view(tid, years, notes=(), rank=1):
        rec = {"id": f"view::{tid}", "notes": list(notes),
               "table": {"columns": ["시점", "행정구역별", "값"], "rows": [[str(y), "인천광역시", 1.0] for y in years]}}
        return {"tbl_id": tid, "record": rec, "rank": rank}

    def unit(*views):
        return {"filters": {"시점": [2010, 2024]}, "views": list(views), "notes": []}

    u = unit(view("TOTAL", [2024], [{"type": "missing", "slot": "시점"}]), view("STUDENT", [2010, 2024], rank=3))
    prefer_full_period(u, {"differing_points": []})
    assert [v["tbl_id"] for v in u["views"]] == ["STUDENT", "TOTAL"] and "앞으로" in u["notes"][0]
    assert [v["rank"] for v in u["views"]] == [1, 3]                                  # 답변 쪽은 rank 1 을 고름
    u = unit(view("TOTAL", [2024]), view("STUDENT", [2010, 2024]))
    prefer_full_period(u, {"differing_points": [{"key": "x"}]})                       # 값이 다름 → 비교·선택의 몫
    assert [v["tbl_id"] for v in u["views"]] == ["TOTAL", "STUDENT"]
    u = unit(view("TOTAL", [2024]), view("OTHER", [2010, 2024], [{"type": "default", "slot": "지표"}]))
    prefer_full_period(u, {"differing_points": []})                                   # 대신 채운 조건이 있는 View
    assert [v["tbl_id"] for v in u["views"]] == ["TOTAL", "OTHER"]
    u = unit(view("A", [2010, 2024]), view("B", [2010, 2024]))
    prefer_full_period(u, {"differing_points": []})                                   # 1순위가 다 담음
    assert [v["tbl_id"] for v in u["views"]] == ["A", "B"] and u["notes"] == []
