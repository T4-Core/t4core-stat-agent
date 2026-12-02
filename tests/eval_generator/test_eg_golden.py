"""[NEW KOS-61] 골든셋 → v2 변환 · 차트 이름표 확장 · 정답 차트 대조 (HCX 없음, 데이터셋 없이 fixtures/golden_cases.json)"""
import copy
import json
from pathlib import Path

import pytest

from backend.core.config import ROOT
from eval.generator import CHART_GOLD_RULES, v2
from eval.generator import golden as G
from eval.generator.checks import chart_gold as CG
from eval.generator.schema_v2 import Case, requested_charts, to_question

FX = json.loads((Path(__file__).parent / "fixtures" / "golden_cases.json").read_text(encoding="utf-8"))
SLOTS = json.loads((ROOT / "eval" / "generator" / "questions" / "golden32_slots.json").read_text(encoding="utf-8"))["slots"]


@pytest.fixture(scope="module")
def src(tmp_path_factory):
    d = tmp_path_factory.mktemp("golden_src")
    (d / "cases.json").write_text(json.dumps(FX["cases"], ensure_ascii=False), encoding="utf-8")
    (d / "evidence.json").write_text(json.dumps(FX["evidence"], ensure_ascii=False), encoding="utf-8")
    (d / "sources.json").write_text(json.dumps(FX["sources"], ensure_ascii=False), encoding="utf-8")
    return d


@pytest.fixture(scope="module")
def ds(src):
    return G.load(src)


@pytest.fixture(scope="module")
def conv(ds):
    return {c["id"]: G.convert_case(c, SLOTS[c["id"]], ds) for c in ds["cases"]}


def _q(conv, cid):
    return to_question(Case.model_validate(conv[cid][0]), version="t")


# ── 변환 ─────────────────────────────────────────────────────────
def test_convert_writes_loadable_dataset(src, tmp_path):
    slots = tmp_path / "slots.json"
    slots.write_text(json.dumps({"slots": {c["id"]: SLOTS[c["id"]] for c in FX["cases"]["cases"]}}, ensure_ascii=False), encoding="utf-8")
    r = G.convert(src, slots, tmp_path / "out")
    assert r["cases"] == r["inputs"] == len(FX["cases"]["cases"])
    d = v2.load(tmp_path / "out")                       # manifest 해시 · 스키마
    assert v2.chart_name_errors(d["cases"]) == []
    assert all(q.strict_final is False for q in v2.questions(d).values())


def test_restricted_case_hides_withheld_cells(conv):
    case, inp = conv["K020"]
    assert "DT_1B040A3:2751" not in case["evidence_aliases"]
    rows = [r for rec in inp["viewset"]["records"] for r in rec["table"]["rows"]]
    assert {r[1] for r in rows} == {"인천광역시", "경기도"}
    assert [s["expected_status"] for s in case["sub_questions"]] == ["hold"]
    assert case["required_chart"]["mode"] == "forbidden" and case["chart_spec"]["partial_allowed"] is True
    assert case["expected_answer"]["missing_target"] == "서울"


def test_denominator_table_becomes_role_unit_last(conv):
    case, inp = conv["K012"]
    sf = inp["query_bundle"]["sub_filters"]
    assert [f.get("역할") for f in sf] == [None, "분모"]
    assert len(case["sub_questions"]) == 1 and len(inp["viewset"]["units"]) == 2
    assert case["sub_questions"][0]["expected_operations"] == ["ratio"]


def test_two_charts_are_per_subquestion(conv):
    case, _ = conv["K013"]
    assert case["required_chart"]["mode"] == "per_subquestion"
    assert case["required_chart"]["subquestions"] == {"s1": ["line"], "s2": ["line"]}
    assert "chart_request" not in case["coverage"]          # '각각 보여줘': 유형을 지정하지 않았다


def test_unnamed_chart_is_not_a_chart_request(conv):
    assert "chart_request" not in conv["K011"][0]["coverage"]
    assert conv["K011"][0]["sub_questions"][0]["expected_operations"] == ["index"]
    k9 = conv["K009"][0]
    assert "chart_request" in k9["coverage"] and k9["required_chart"]["acceptable_types"] == ["bar"]   # grouped_bar → bar


def test_record_shape_and_units(conv):
    _, inp = conv["C001"]
    recs = inp["viewset"]["records"]
    assert [r["source"]["tbl_id"] for r in recs] == ["DT_1B040A3", "DT_1B81A23"]
    assert recs[0]["table"]["columns"] == ["시점", "지역", "항목", "값"]
    assert recs[0]["table"]["rows"][0] == ["2021", "서울특별시", "총인구수(명)", 9509458]
    assert recs[1]["metadata"]["unit"] == "명"
    _, k1 = conv["C002"]
    assert [r["metadata"]["unit"] for r in k1["viewset"]["records"]] == ["명", "가임여자 1명당 명"]


def test_rewrite_goes_to_bundle_and_search_text(conv, ds):
    """[KOS-61] 슬롯의 질의 재작성이 query_bundle.rewritten · search_text 로 들어간다. 없으면 원 질문 (이전 동작)"""
    from backend.agent.chart_decision.chart_decision_module.chart_type_measure import end_intent
    from backend.schemas.query import QueryBundle
    _, inp = conv["K012"]
    qb = inp["query_bundle"]
    assert qb["rewritten"] == SLOTS["K012"]["rewritten"] == qb["search_text"] and qb["original"] != qb["rewritten"]
    assert inp["viewset"]["view_bundle"]["rewritten"] == qb["rewritten"]
    QueryBundle.model_validate(qb)
    assert all(end_intent(SLOTS[k]["rewritten"]) for k in SLOTS)             # 32문항 모두 끝에 의도 9종 단어
    case = next(c for c in ds["cases"] if c["id"] == "K012")
    _, no_rw = G.convert_case(case, {k: v for k, v in SLOTS["K012"].items() if k != "rewritten"}, ds)
    assert no_rw["query_bundle"]["rewritten"] == no_rw["query_bundle"]["search_text"] == no_rw["question"]


def test_slot_count_mismatch_is_an_error(ds):
    case = next(c for c in ds["cases"] if c["id"] == "K013")
    with pytest.raises(G.GoldenError):
        G.convert_case(case, {**SLOTS["K013"], "sub_questions": SLOTS["K013"]["sub_questions"][:1]}, ds)


def test_unknown_operation_raises():
    with pytest.raises(G.GoldenError):
        G.op_of("세제곱근")
    assert G.op_of("identity")[0] == ["raw"]
    assert G.op_of("(해당 연도 − 전년) ÷ 전년 × 100")[0] == ["growth_rate"]
    assert G.op_of("연간 출생아 수 ÷ 연말 주민등록인구 × 1,000")[0] == ["ratio"]


# ── 차트 이름표 ──────────────────────────────────────────────────
def test_all_golden32_chart_names_resolve():
    for cid, (question, types) in FX["questions"].items():
        named, unknown = requested_charts(question)
        if cid in ("K008", "K011", "K013"):               # '각각 그래프로' · '함께 그려줘' · '각각 보여줘'
            assert not named, cid
            continue
        assert not unknown, (cid, unknown)
        assert {c for _, c in named} == {G.TYPE_ALIAS.get(t, t) for t in types}, cid


@pytest.mark.parametrize("text,codes", [
    ("누적 막대그래프로 보여줘", ["stacked_bar"]), ("남녀 누적 막대로 보여줘", ["stacked_bar"]), ("막대그래프로", ["bar"]),
    ("꺾은선그래프와 도넛 차트", ["line", "donut"]), ("시도 타일 지도로", ["map"]), ("산점도로", ["scatter"])])
def test_chart_names(text, codes):
    assert [c for _, c in requested_charts(text)[0]] == codes


# ── 정답 차트 대조 ───────────────────────────────────────────────
def _gold_content(chart: dict, cid: str, i: int) -> tuple[dict, dict]:
    """정답 차트를 출력 ChartContent 형식으로 (정답 그대로인 출력)"""
    if "chart_content" in chart:
        return copy.deepcopy(chart["chart_content"]), copy.deepcopy(chart["displays"])
    series = chart["series"]
    t = G.TYPE_ALIAS.get(chart["type"], chart["type"])
    rows = [[lab, s["name"], float(v)] for s in series for lab, v in zip(chart["labels"], s["raw_values"])]
    enc = {"label": "지역", "value": "값"} if t in ("donut", "pie") else {"x": "지역", "y": "값", "series": "계열"}
    axis = {} if t in ("donut", "pie") else {"y": {"type": "numeric", "min": 0, "display_ref": f"d{i}"}}
    scale = (chart.get("y_axis") or {}).get("scale_divisor") or 1
    return ({"chart_id": f"c{i}", "chart_type": t, "measure": "raw", "title": "", "encoding": enc, "axis": axis,
             "options": {"display_ref": f"d{i}"} if not axis else {}, "columns": ["지역", "계열", "값"], "rows": rows},
            {f"d{i}": {"source_unit": "", "display_unit": "", "unit_scale": scale, "digits": None}})


def _run(contents, displays=None, rules=CHART_GOLD_RULES):
    return {"judge_rules": rules, "modules": {"module3": {"chart_contents": contents, "displays": displays or {}}}}


def _gold_run(conv, cid):
    contents, displays = [], {}
    for i, ch in enumerate(conv[cid][0]["golden"]["gold"]["charts"], 1):
        c, d = _gold_content(ch, cid, i)
        c["chart_id"] = f"c{i}"
        contents.append(c)
        displays.update(d)
    return contents, displays


def _bad(fs):
    return [(f.code, f.ok, f.message) for f in fs if f.stage in ("stage1", "stage2") and f.ok is not True]


@pytest.mark.parametrize("cid", ["K001", "K009", "K011", "K012", "K013", "K020", "C001", "C002", "C011"])
def test_gold_chart_passes_on_itself(conv, cid):
    fs = CG.check(_q(conv, cid), _run(*_gold_run(conv, cid)))
    assert fs and not _bad(fs), _bad(fs)
    assert all(f.ok for f in fs if f.code in ("gold_chart_type", "gold_chart_unit"))


def test_not_applied_before_rule_4(conv):
    assert CG.check(_q(conv, "K001"), _run(*_gold_run(conv, "K001"), rules=3)) == []


def test_wrong_value_fails_stage1(conv):
    contents, d = _gold_run(conv, "K001")
    contents[0]["rows"][0][-1] += 1000
    fs = CG.check(_q(conv, "K001"), _run(contents, d))
    assert [f.ok for f in fs if f.code == "gold_chart_values"] == [False]


def test_missing_point_fails_stage2(conv):
    contents, d = _gold_run(conv, "K009")
    contents[0]["rows"] = contents[0]["rows"][:-1]
    f = next(f for f in CG.check(_q(conv, "K009"), _run(contents, d)) if f.code == "gold_chart_points")
    assert f.stage == "stage2" and f.ok is False and f.code in CG.STAGE2


def test_extra_point_is_unresolved(conv):
    contents, d = _gold_run(conv, "K001")
    contents[0]["rows"].append(["전국", "출생아 수", 272337.0])
    f = next(f for f in CG.check(_q(conv, "K001"), _run(contents, d)) if f.code == "gold_chart_points")
    assert f.ok is None


def test_swapped_axis_roles_fail(conv):
    contents, d = _gold_run(conv, "C001")
    enc = contents[0]["encoding"]
    enc["x"], enc["y"] = enc["y"], enc["x"]
    fs = CG.check(_q(conv, "C001"), _run(contents, d))
    assert [f.ok for f in fs if f.code == "gold_chart_roles"] == [False]


def test_combo_series_axis_swap_fails(conv):
    contents, d = _gold_run(conv, "C002")
    sa = contents[0]["options"]["series_axis"]
    contents[0]["options"]["series_axis"] = {k: ("y2" if v == "y" else "y") for k, v in sa.items()}
    fs = CG.check(_q(conv, "C002"), _run(contents, d))
    assert [f.ok for f in fs if f.code == "gold_chart_roles"] == [False]


def test_treemap_wrong_parent_fails(conv):
    contents, d = _gold_run(conv, "C011")
    contents[0]["rows"][0][0] = "충청권"
    fs = CG.check(_q(conv, "C011"), _run(contents, d))
    assert False in [f.ok for f in fs if f.code == "gold_chart_roles"]


def test_bar_must_start_at_zero(conv):
    contents, d = _gold_run(conv, "K009")
    contents[0]["axis"]["y"]["min"] = 1_000_000
    fs = CG.check(_q(conv, "K009"), _run(contents, d))
    assert [f.ok for f in fs if f.code == "gold_chart_zero"] == [False]


def test_unit_scale_is_metric_only(conv):
    contents, d = _gold_run(conv, "K009")
    d["d1"]["unit_scale"] = 1                              # 정답은 천 명(1000)
    fs = CG.check(_q(conv, "K009"), _run(contents, d))
    f = next(f for f in fs if f.code == "gold_chart_unit")
    assert f.ok is False and f.stage == "metric" and not _bad(fs)


def test_withheld_target_drawn_fails(conv):
    contents, d = _gold_run(conv, "K020")
    contents[0]["rows"].append(["서울", "인구", 9668465.0])
    fs = CG.check(_q(conv, "K020"), _run(contents, d))
    assert [f.ok for f in fs if f.code == "gold_chart_partial"] == [False]


def test_no_chart_is_metric_only(conv):
    fs = CG.check(_q(conv, "K001"), _run([]))
    assert [(f.code, f.stage, f.ok) for f in fs] == [("gold_chart_type", "metric", False)]


def test_chart_values_are_intermediate(conv):
    k12 = conv["K012"][0]["sub_questions"][0]["claims"]
    assert {c["role"] for c in k12} == {"FINAL"}                       # 천 명당 출생: 질문이 요구한 계산값
    k1 = conv["K001"][0]["sub_questions"][0]
    assert {c["role"] for c in k1["claims"]} == {"INTERMEDIATE"} and k1["expected_operations"] == []
    c9 = [c for s in conv["C001"][0]["sub_questions"] for c in s["claims"]]
    assert c9 and {c["role"] for c in c9} == {"INTERMEDIATE"}
    q = _q(conv, "K001")
    assert {v.role for s in q.sub_questions for v in s.values} == {"INTERMEDIATE"} and q.sub_questions[0].m3.op is None


def test_type_mismatch_checks_values_only(conv):
    """산점도 대신 막대 둘: 값은 두 차트를 합쳐 대조하고, 정답 유형의 축 역할 · 0 기준은 보지 않는다"""
    contents, d = _gold_run(conv, "C001")
    rows = contents[0]["rows"]
    bars = [{"chart_id": f"c{i}", "chart_type": "bar", "encoding": {"x": "지역", "y": "값"}, "axis": {"y": {"min": 0}},
             "columns": ["지역", "값"], "rows": [[r[0], r[i]] for r in rows]} for i in (1, 2)]
    fs = CG.check(_q(conv, "C001"), _run(bars, d))
    codes = {f.code: f.ok for f in fs}
    assert codes["gold_chart_type"] is False and codes["gold_chart_points"] is True and codes["gold_chart_values"] is True
    assert "gold_chart_roles" not in codes and "gold_chart_zero" not in codes


def test_review_sheet_has_scoring_checks(conv, tmp_path):
    from eval.generator.report import _review_sheet
    from eval.generator.verdict import judge
    q = _q(conv, "K001")
    run = {"id": "K001", "run": 1, "ok": True, "judge_rules": CHART_GOLD_RULES, "dataset": "v2", "modules": {}}
    _review_sheet([judge(q, run)], tmp_path / "r.csv", {"K001": q})
    head, row = (tmp_path / "r.csv").read_text(encoding="utf-8-sig").splitlines()[:2]
    assert head.endswith("scoring_checks,scoring_result") and "도넛 구멍 유지" in row


def test_export_uses_golden_png(src, tmp_path):
    from eval.generator import export as E
    slots = tmp_path / "slots.json"
    slots.write_text(json.dumps({"slots": {c["id"]: SLOTS[c["id"]] for c in FX["cases"]["cases"]}}, ensure_ascii=False), encoding="utf-8")
    out = tmp_path / "ds"
    G.convert(src, slots, out)
    E._golden_index.cache_clear()
    cs = E.golden_charts(out, "K013")
    assert [c.source for c in cs] == ["golden", "golden"] and all(c.src_png.endswith(".png") for c in cs)


def test_report_keeps_human_columns(tmp_path):
    """[KOS-61] report --review 가 판정 시트를 다시 써도 사람이 적은 열은 남는다 (같은 경로)"""
    from eval.generator.report import _review_sheet
    from eval.generator.verdict import RunVerdict, load_review
    v = RunVerdict(id="K001", run=1, seconds=None, source="full", method=None, hcx_calls=0, hcx_failed=0, dataset="v2",
                   dataset_version="t", condition="isolated", verdict="통과", expected="answer", observed="answer",
                   a0_expected="n/a", a0_observed="n/a")
    p = tmp_path / "review.csv"
    _review_sheet([v], p)
    rows = p.read_text(encoding="utf-8-sig").splitlines()
    head = rows[0].split(",")
    cells = rows[1].split(",")
    cells[head.index("verdict")], cells[head.index("note")] = "보류", "사람 메모"
    p.write_text("\n".join([rows[0], ",".join(cells)]) + "\n", encoding="utf-8-sig")
    _review_sheet([v], p)
    rv = load_review(p)[("K001", 1)]
    assert rv["verdict"] == "보류" and rv["note"] == "사람 메모" and rv["auto_verdict"] == "통과"


def test_report_review_keeps_auto_columns(tmp_path, monkeypatch):
    """[KOS-61] report --review 후에도 시트의 auto_verdict 는 사람 판정이 아니라 자동 판정이다"""
    import eval.generator.report as R
    from eval.generator.verdict import RunVerdict, load_review

    def rv(verdict):
        return RunVerdict(id="K001", run=1, seconds=None, source="full", method=None, hcx_calls=0, hcx_failed=0, dataset="v2",
                          dataset_version="t", condition="isolated", verdict=verdict, expected="answer", observed="answer",
                          a0_expected="n/a", a0_observed="n/a")
    monkeypatch.setattr(R, "judge_file", lambda runs, s, review, v2_path=None: [rv("미달" if review else "통과")])
    monkeypatch.setattr(R, "load_questions_for", lambda *a: {})
    monkeypatch.setattr(R.trace, "load", lambda p: [{"id": "K001", "run": 1, "condition": "isolated"}])
    monkeypatch.setattr(R, "summarize", lambda vs, runs: {})
    monkeypatch.setattr(R, "pair_table", lambda s, qs: [])
    monkeypatch.setattr(R, "markdown", lambda s, t: "")
    out = tmp_path / "rep"
    R.main([str(tmp_path / "runs.jsonl.gz"), "--v2", "x", "--review", str(tmp_path / "none.csv"), "--out", str(out)])
    assert load_review(out / "review.csv")[("K001", 1)]["auto_verdict"] == "통과"
