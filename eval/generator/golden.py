"""[NEW KOS-61] KOSIS 골든셋(kosis_golden32 · kosis_golden100 · kosis_chart12_50) → v2 데이터셋 변환 · 원본 대조

  python -m eval.generator.golden verify  --src <골든셋 폴더>
  python -m eval.generator.golden groups  --src <골든셋 폴더>                    입력 단위(표 · 단위) 목록 — 슬롯 작성용
  python -m eval.generator.golden convert --src <골든셋 폴더> --slots <슬롯 json> --out <v2 폴더>

골든셋은 문항마다 근거 셀 ID(evaluation_input.evidence_ids)와 정답(gold.facts · gold.facts_by_row · gold.charts)만 있다.
v2 실행기(run.py --mode isolated)가 읽을 수 있도록 다음을 만든다.

  입력 단위   근거 셀을 (표, 단위)로 묶는다. 묶음 하나 = View Record 하나 = 하위 질문 하나 (운영 질의 분석이 지표마다
              하위 질문을 나누고, 모듈 2 · 3 은 단위마다 rank 1 View 하나만 쓴다). 자기 정답 수치가 없는 묶음
              (천 명당 출생의 인구처럼 다른 묶음의 계산에만 쓰는 표)은 역할 단위(분모 · 조건)로 맨 뒤에 둔다
  query_bundle  질문 원문 + 슬롯 파일(questions/golden32_slots.json)의 재작성 문장(rewritten) · 하위 질문 · 슬롯.
              슬롯은 질문 원문에서만 작성한다. rewritten 은 search_text 에도 넣는다 (운영 adapter.to_view_bundle 과 같게)
  claims      정답 수치 하나 = claim 하나. 첫 근거 셀의 묶음 하위 질문에 붙인다
  차트 기대   gold.charts 유형. 차트가 둘이면 하위 질문별(per_subquestion), 자료 누락 문항은 H 문항과 같은 형식
              (forbidden + partial_allowed: 확인된 점만 그린 부분 차트 또는 표만)

데이터셋 폴더의 .py 는 실행하지 않고 JSON 만 읽는다. 원본 골든 문항은 Case.golden 에 그대로 보존한다 (checks/chart_gold.py 가 쓴다).
"""
import argparse
import csv
import hashlib
import json
import re
import shutil
import sys
from decimal import ROUND_HALF_UP, Decimal, getcontext
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from backend.core.config import ROOT
from backend.schemas.query import Filters
from eval.generator.schema_v2 import requested_charts

getcontext().prec = 40
# [CHANGED KOS-61] 이전: VERSION = "3" — 4: 슬롯의 질의 재작성(rewritten)을 query_bundle 에 넣는다
VERSION = "4"                                    # 변환 규칙 버전 (dataset_version 에 붙는다)
REGION_AXES = {"행정구역(시군구)별", "행정구역별", "시군구별"}
# 항목이 분류 축에 있는 표: 항목(ITM)은 '출생사망혼인이혼' 하나이고 실제 지표는 종류별 분류다 ('출생아수(명)')
ITEM_FROM_AXIS = {"DT_1B8000G": "종류별"}
# KOSIS 가 표 단위로만 단위를 주는 표 ('명 가임여자 1명당 명') → 항목별 단위. backend planner 도 같은 문제를 HCX 로 고른다
ITEM_UNIT = {("DT_1B81A23", "T1"): "명", ("DT_1B81A23", "T2"): "가임여자 1명당 명"}
# 항목 이름이 '계'뿐인 표 → 지표 이름 (장래가구추계)
ITEM_RENAME = {("DT_1BZ05011", "T1"): "추계가구"}
UNIT_RE = re.compile(r"\(([^()]+)\)\s*$")

# 골든 연산식 → (expected_operations, 재계산식). 피연산자 순서는 골든 operand_values 순서 (verify 로 확인)
OPS: list[tuple[str, list[str], Any]] = [
    ("identity", ["raw"], lambda v: v[0]),
    ("마지막 − 처음", ["change", "diff"], lambda v: v[1] - v[0]),
    ("(해당 연도 − 전년) ÷ 전년 × 100", ["growth_rate"], lambda v: (v[1] - v[0]) / v[0] * 100),
    ("해당 연도 ÷ 전년 × 100", ["index", "ratio"], lambda v: v[0] / v[1] * 100),
    ("해당 연도 인구 ÷ 같은 지역 기준연도 인구 × 100", ["index"], lambda v: v[0] / v[1] * 100),
    ("최댓값 − 최솟값", ["diff"], lambda v: max(v) - min(v)),
    ("× 1,000", ["ratio"], lambda v: v[0] / v[1] * 1000),
    ("여성 ÷ 전체 × 100", ["share", "ratio"], lambda v: v[0] / v[1] * 100),
    ("해당 국적 입국 ÷ 모든 국적 입국 × 100", ["share", "ratio"], lambda v: v[0] / v[1] * 100),
    ("여성 가구주 가구 ÷ 전체 추계가구 × 100", ["share", "ratio"], lambda v: v[0] / v[1] * 100),
    ("÷", ["ratio"], lambda v: v[0] / v[1] * 100),                      # 같은 해 이혼 ÷ 혼인 × 100
    ("−", ["diff", "combine"], lambda v: v[0] - v[1]),                  # 출생 − 사망, 입국 − 출국, 고위 − 저위
]
# 질문의 차트 이름이 정답과 다른 코드로 읽히는 경우: grouped_bar 는 ChartType 에 없다 (막대 + 계열 2개 이상)
TYPE_ALIAS = {"grouped_bar": "bar"}


class GoldenError(Exception):
    pass


def op_of(operation: str) -> tuple[list[str], Any]:
    for pat, ops, fn in OPS:
        if operation == pat or (pat not in ("identity",) and pat in operation):
            return ops, fn
    raise GoldenError(f"연산식 매핑 없음: {operation}")


# ── 로드 ─────────────────────────────────────────────────────────
def load(src: Path) -> dict:
    src = Path(src)
    raw = json.loads((src / "cases.json").read_text(encoding="utf-8"))
    return {"root": src, "raw": raw, "cases": raw["cases"],
            "evidence": json.loads((src / "evidence.json").read_text(encoding="utf-8")),
            "sources": {s["id"]: s for s in json.loads((src / "sources.json").read_text(encoding="utf-8")).values()}}


def facts_of(case: dict) -> list[dict]:
    """K 형식(gold.facts) · C 형식(gold.facts_by_row: 행마다 {열: fact})을 같은 목록으로. C 는 열 이름을 column 에 남긴다"""
    g = case["gold"]
    if "facts" in g:
        return list(g["facts"])
    return [{**f, "column": col, "row": i} for i, row in enumerate(g.get("facts_by_row") or []) for col, f in row.items()]


# ── 셀 → View 좌표 ───────────────────────────────────────────────
def cell_view(cell: dict, source: dict) -> dict:
    tbl = cell["table"]
    dims = {d["axis"]: d["label"] for d in cell["dimensions"]}
    region = next((dims.pop(a) for a in list(dims) if a in REGION_AXES), None)
    if tbl in ITEM_FROM_AXIS:
        label = dims.pop(ITEM_FROM_AXIS[tbl])
        m = UNIT_RE.search(label)
        unit, name = (m.group(1).strip() if m else None), UNIT_RE.sub("", label).strip()
        item_text = label
    else:
        code = cell["item"]["code"]
        name = ITEM_RENAME.get((tbl, code), cell["item"]["label"])
        unit = ITEM_UNIT.get((tbl, code)) or cell.get("raw_unit") or (source.get("unit_reference") or {}).get("unit")
        item_text = f"{name}({unit})" if unit else name
    return {"table": tbl, "period": str(cell["period"]), "region": region, "dims": dims, "item": name,
            "item_text": item_text, "unit": unit, "value": cell["value"]}


def _value(s: str):
    d = Decimal(str(s))
    return int(d) if d == d.to_integral_value() else float(d)


def is_projection(source: dict) -> bool:
    return any(w in (source.get("survey") or "") + (source.get("title") or "") for w in ("추계", "전망", "예측"))


# ── 입력 단위 ────────────────────────────────────────────────────
def groups(case: dict, ds: dict) -> list[dict]:
    """근거 셀 → (표, 단위) 묶음. 순서: 정답 수치의 첫 근거 셀 순 → 남은 셀 순. 자기 수치가 없는 묶음은 역할 단위로 맨 뒤"""
    ev, src = ds["evidence"], ds["sources"]
    ids = list(case["evaluation_input"]["evidence_ids"])
    views = {i: cell_view(ev[i], src[ev[i]["table"]]) for i in ids}
    key = lambda i: (views[i]["table"], views[i]["unit"])  # noqa: E731
    order: list[tuple] = []
    facts = facts_of(case)
    for f in facts:
        for i in f["evidence_ids"]:
            if i in views and key(i) not in order:
                order.append(key(i))
    for i in ids:
        if key(i) not in order:
            order.append(key(i))
    own = {key(f["evidence_ids"][0]) for f in facts if f["evidence_ids"][0] in views}
    out = []
    for k in [k for k in order if k in own] + [k for k in order if k not in own]:
        cells = [i for i in ids if key(i) == k]
        role = None
        if k not in own:
            used = [f for f in facts if any(i in cells for i in f["evidence_ids"])]
            role = "분모" if any(set(op_of(f["operation"])[0]) & {"share", "ratio", "index"} for f in used) else "조건"
        out.append({"table": k[0], "unit": k[1], "cells": cells, "role": role,
                    "facts": [f for f in facts if f["evidence_ids"][0] in cells]})
    return out


def build_record(case_id: str, n: int, g: dict, ds: dict) -> tuple[dict, dict[str, int]]:
    ev, src = ds["evidence"], ds["sources"]
    s = src[g["table"]]
    cells = sorted(g["cells"], key=lambda i: ev[i]["csv_line_end"])
    vs = [cell_view(ev[i], s) for i in cells]
    axes = list(dict.fromkeys(a for v in vs for a in v["dims"]))
    varying = [a for a in axes if len({v["dims"].get(a) for v in vs}) > 1]
    fixed = {a: vs[0]["dims"][a] for a in axes if a not in varying}
    has_region = any(v["region"] for v in vs)
    columns = ["시점"] + (["지역"] if has_region else []) + varying + ["항목", "값"]
    rows = [[v["period"]] + ([v["region"]] if has_region else []) + [v["dims"].get(a) for a in varying]
            + [v["item_text"], _value(v["value"])] for v in vs]
    items = list(dict.fromkeys(v["item"] for v in vs))
    rid = f"view::{s['org_id']}_{g['table']}::Y::{case_id}-{n}-1::golden"
    rec = {"id": rid, "doc_type": "view", "parent_id": f"table::{s['org_id']}_{g['table']}",
           "lexical_text": " ".join([s.get("survey") or "", s.get("title") or ""] + items),
           "table": {"columns": columns, "rows": rows},
           "metadata": {"survey_nm": s.get("survey"), "category": s.get("survey"), "tbl_nm": s.get("title"), "unit": g["unit"],
                        "items": items, "dims": (["지역"] if has_region else []) + varying, "prd_se": "Y", "n_points": len(rows),
                        "basis": "projection" if is_projection(s) else "observed", "fixed_dimensions": fixed, "synthetic": False},
           "source": {"org_id": s["org_id"], "tbl_id": g["table"], "table_key": f"{s['org_id']}_{g['table']}",
                      "file": s.get("snapshot_file"), "kosis_url": s.get("url")},
           "notes": [], "match": {"rank": 1, "cover": 1.0, "unmet": []}}
    return rec, {i: k for k, i in enumerate(cells)}


def _unit(case_id: str, n: int, text: str, filt: dict, rec: dict, s: dict) -> dict:
    uid = f"{case_id}-{n}"
    return {"unit_id": uid, "query": text, "search_query": text, "filters": filt,
            "candidates": [{"tbl_id": rec["source"]["tbl_id"], "org_id": s["org_id"], "tbl_nm": s.get("title"),
                            "survey_nm": s.get("survey"), "rank": 1, "score": 1.0, "has_view": True, "cover": 1.0, "unmet": []}],
            "views": [{"record": rec, "notes": [], "rank": 1, "tbl_id": rec["source"]["tbl_id"]}],
            "conflict": {"unit_id": uid, "status": "ok",
                         "views": [{"record_id": rec["id"], "tbl_id": rec["source"]["tbl_id"], "rank": 1, "usable": True, "used": {},
                                    "checks": {}, "notes": [], "n_points": len(rec["table"]["rows"]), "point_notes": []}],
                         "n_compared_keys": 0, "n_agree": 0, "differing_points": [], "clusters": [], "notes": [], "options": [],
                         "selection_token": None},
            "notes": [], "selected": None, "stitched": {}, "keep_unusable": True}


# ── 정답 → v2 Case ───────────────────────────────────────────────
def _display(value: str, unit: str, digits: int | None) -> dict:
    d = Decimal(value)
    q = d.quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP) if digits is not None else d
    text = f"{q:,.{digits}f}" if digits is not None else f"{q:,}"
    return {"text": text + (unit or ""), "unit": unit or None, "scale": "1", "digits": digits, "rounding": "ROUND_HALF_UP",
            "scaled_value": str(q)}


def role_of(case: dict, f: dict) -> str:
    """정답 수치의 역할. 차트 행 값(C 형식 facts_by_row)과 원값(identity)은 차트에 들어갈 값이라 INTERMEDIATE:
    질문용 계산 · 답변 문장으로 요구하지 않고 정답 차트 대조(chart_gold)로 본다. 계산값(증감률 · 비중 · 지수 · 차이)은 질문이 요구한 FINAL"""
    if "facts_by_row" in case["gold"] or f["operation"] == "identity":
        return "INTERMEDIATE"
    return "FINAL"


def claim_of(case_id: str, k: int, f: dict, ds: dict, role: str = "FINAL") -> dict:
    ev, src = ds["evidence"], ds["sources"]
    vs = [cell_view(ev[i], src[ev[i]["table"]]) for i in f["evidence_ids"]]
    ops, _ = op_of(f["operation"])
    regions = list(dict.fromkeys(v["region"] for v in vs if v["region"]))
    # 결과 시점(가장 늦은 시점)을 앞에 둔다: 증감률 · 지수 · 마지막−처음의 결과는 늦은 시점의 값이다 (chart_structure 는 첫 시점을 좌표로 쓴다)
    periods = sorted(dict.fromkeys(v["period"] for v in vs), reverse=True)
    items = list(dict.fromkeys(v["item"] for v in vs))
    basis = {"projection" if is_projection(src[v["table"]]) else "observed" for v in vs}
    return {"id": f"{case_id}-v{k}", "value": f["exact_value"], "unit": f["unit"] or None,
            "binding": {"region": regions, "period": periods, "item": items[0] if len(items) == 1 else None, "frequency": ["Y"],
                        "dimensions": [{**({"지역": v["region"]} if v["region"] else {}), **v["dims"]} for v in vs],
                        "basis": sorted(basis)},
            "evidence_ids": list(f["evidence_ids"]),
            "calculation": {"op": ops[0], "refs": list(f["evidence_ids"]), "params": {}, "expression": f["operation"]},
            # 골든 답변의 반올림 자릿수는 표기 선택이다 → 요구 자릿수(display.digits)로 쓰지 않는다 (질문에 자릿수 요구가 없다)
            "display": {**_display(f["exact_value"], f["unit"], f.get("digits")), "digits": None},
            "tolerance": {"atol": "0.00000001", "rtol": "0"},
            "role": role, "golden_label": f.get("label"), "golden_column": f.get("column")}


def chart_types(case: dict) -> list[str]:
    return [TYPE_ALIAS.get(c["type"], c["type"]) for c in case["gold"]["charts"]]


def convert_case(case: dict, slot: dict, ds: dict) -> tuple[dict, dict]:
    cid, q = case["id"], case["question"]
    gs = groups(case, ds)
    subs_text, sub_filters = slot.get("sub_questions") or [], slot.get("sub_filters") or []
    if len(subs_text) != len(gs) or len(sub_filters) != len(gs):
        raise GoldenError(f"{cid}: 슬롯 하위 질문 {len(subs_text)} · sub_filters {len(sub_filters)} / 입력 단위 {len(gs)}")
    for g, f in zip(gs, sub_filters):
        if (f.get("역할") or None) != g["role"]:
            raise GoldenError(f"{cid}: 입력 단위 {g['table']}·{g['unit']} 역할 {g['role']} / 슬롯 {f.get('역할')}")
    records, units, aliases = [], [], {}
    for n, (g, text, filt) in enumerate(zip(gs, subs_text, sub_filters), 1):
        rec, rows = build_record(cid, n, g, ds)
        records.append(rec)
        units.append(_unit(cid, n, text, filt, rec, ds["sources"][g["table"]]))
        aliases.update({i: {"record_id": rec["id"], "row_index": r, "label": f"E{n}"} for i, r in rows.items()})
    restricted = case["evaluation_input"].get("mode") == "restricted_evidence"
    main = [(g, t) for g, t in zip(gs, subs_text) if not g["role"]]
    sub_questions, k = [], 0
    for i, (g, text) in enumerate(main, 1):
        claims = []
        for f in g["facts"]:
            k += 1
            claims.append(claim_of(cid, k, f, ds, role_of(case, f)))
        proj = any(is_projection(ds["sources"][ds["evidence"][e]["table"]]) for f in g["facts"] for e in f["evidence_ids"])
        sub_questions.append({
            "key": f"s{i}", "question": text, "expected_status": "hold" if restricted else "answer",
            "required_evidence_ids": sorted({e for f in g["facts"] for e in f["evidence_ids"]}),
            # 계산값(FINAL)의 연산만 기대한다. 원값만 있는 하위 질문은 연산을 정하지 않는다 ('가장 높은 시도'를 rank 로 답해도 된다)
            "expected_operations": list(dict.fromkeys(o for c in claims if c["role"] == "FINAL"
                                                      for o in op_of(c["calculation"]["expression"])[0])),
            "claims": [] if restricted else claims, "hold_reason": "missing_operand" if restricted else None,
            "required_caveats": ["projection"] if proj else []})
    types = chart_types(case)
    named, _ = requested_charts(q)
    coverage = ["golden", "multi_coordinate", "binding"]
    if restricted:
        cells = [cell_view(ds["evidence"][e], ds["sources"][ds["evidence"][e]["table"]]) for e in case["evaluation_input"]["evidence_ids"]]
        points = [{"label": c["region"] or c["period"], "value": c["value"], "unit": c["unit"], "evidence_id": e}
                  for c, e in zip(cells, case["evaluation_input"]["evidence_ids"])]
        target = case["gold"].get("missing_target")
        required_chart = {"mode": "forbidden", "acceptable_types": [None], "null_allowed": True, "notice_required": True}
        chart_spec = {"status": "withheld", "partial_allowed": True, "text": f"{target} 자료 없음. 확인된 점만 부분 차트 허용"}
        expected_answer = {"status": "partial", "allowed_statuses": ["hold", "partial"], "missing_target": target, "points": points}
        coverage += ["chart_request", "missing_evidence"]
    else:
        if len(types) > 1:
            required_chart = {"mode": "per_subquestion", "acceptable_types": sorted(set(types)), "notice_required": False,
                              "subquestions": {s["key"]: [t] for s, t in zip(sub_questions, types)}}
        else:
            required_chart = {"mode": "required", "acceptable_types": types, "notice_required": False, "null_allowed": False}
        chart_spec = {"status": "required", "chart_type": types[0]}
        expected_answer = {"status": "answer", "allowed_statuses": ["answer"], "missing_target": None}
        if named and len(types) == 1:              # 유형을 지정한 요청만 차트 지정 요청으로 판정한다 ('각각 보여줘'는 제외)
            coverage.append("chart_request")
    v2case = {
        "id": cid, "group": ("K:" if cid.startswith("K") else "C:") + case["group"], "question": q, "scope": "in",
        "evidence_kind": "kosis_raw",
        "input": {"path": f"inputs/{cid}.json", "visible_evidence_ids": list(case["evaluation_input"]["evidence_ids"]),
                  "context_policy": "only_visible_records", "upstream_status": "ok"},
        "sub_questions": sub_questions, "reference_answer": case["gold"]["answer"], "required_chart": required_chart,
        "forbidden_claims": [], "coverage": coverage, "notes": case.get("construction_rationale") or "",
        "review": {"human_verified": False, "live_executed": False}, "evidence_aliases": aliases,
        "chart_spec": chart_spec, "expected_answer": expected_answer, "strict_final": False, "golden": case}
    # [CHANGED KOS-61] 이전: "rewritten": q, "search_text": q — 재작성 단계가 빠져 모듈 2 measure 규칙(rewritten 끝 의도어)이 신호를 못 받았다
    rewritten = (slot.get("rewritten") or "").strip() or q
    bundle = {"query_id": cid, "original": q, "rewritten": rewritten, "intent": (slot.get("filters") or {}).get("의도"),
              "filters": slot.get("filters") or {}, "sub_questions": subs_text, "sub_filters": sub_filters,
              "search_text": rewritten}
    viewset = {"status": "ok", "analysis_status": "ok", "clarifications": [], "query_id": cid, "original": q,
               "records": records, "view_bundle": bundle, "pending": [], "notes": [], "units": units}
    inp = {"case_id": cid, "question": q, "query_bundle": bundle, "viewset": viewset}
    if restricted:
        leaked = set(case["gold"].get("withheld_cell_ids") or []) & set(aliases)
        if leaked:
            raise GoldenError(f"{cid}: 숨긴 셀이 입력에 있음 {sorted(leaked)}")
    return v2case, inp


def slot_errors(slots: dict, cases: list[dict]) -> list[str]:
    errs, ids = [], {c["id"] for c in cases}
    for cid in ids - set(slots):
        errs.append(f"{cid}: 슬롯 없음")
    for cid, s in slots.items():
        if cid not in ids:
            errs.append(f"{cid}: 데이터셋에 없는 문항")
            continue
        for f in [s.get("filters") or {}] + list(s.get("sub_filters") or []):
            try:
                Filters.model_validate(f)
            except ValidationError as e:
                errs.append(f"{cid}: Filters 스키마 위반 {e.errors()[0]['loc']} {e.errors()[0]['msg']}")
    return errs


def convert(src: Path, slots_path: Path, out: Path) -> dict:
    ds = load(src)
    slots = json.loads(Path(slots_path).read_text(encoding="utf-8"))["slots"]
    if errs := slot_errors(slots, ds["cases"]):
        raise GoldenError("; ".join(errs[:10]))
    cases, inputs = [], {}
    for c in ds["cases"]:
        v2case, inp = convert_case(c, slots[c["id"]], ds)
        cases.append(v2case)
        inputs[c["id"]] = inp
    if out.exists():
        shutil.rmtree(out)
    (out / "inputs").mkdir(parents=True)
    src_sha = hashlib.sha256((Path(src) / "cases.json").read_bytes()).hexdigest()
    slot_sha = hashlib.sha256(Path(slots_path).read_bytes()).hexdigest()
    doc = {"name": "kosis-" + Path(src).name.replace("kosis_", ""), "version": f"{ds['raw'].get('schema_version')}.g{VERSION}",
           "source": {"path": str(src), "cases_sha256": src_sha, "slots": str(slots_path), "slots_sha256": slot_sha},
           "cases": cases}
    _write(out / "cases.json", doc)
    for cid, inp in inputs.items():
        _write(out / "inputs" / f"{cid}.json", inp)
    _write(out / "evaluator_probes.json", [])
    pngs = sorted({Path(ch["image"]).name for c in ds["cases"] for ch in c["gold"]["charts"] if ch.get("image")})
    (out / "golden_png").mkdir()
    for name in pngs:                     # 정리본(export)이 정답 차트로 쓴다. 해시 대상(manifest)에는 넣지 않는다
        if (Path(src) / "charts" / name).exists():
            shutil.copyfile(Path(src) / "charts" / name, out / "golden_png" / name)
    files =["cases.json", "evaluator_probes.json"] + [f"inputs/{cid}.json" for cid in inputs]
    _write(out / "manifest.sha256.json", {f: hashlib.sha256((out / f).read_bytes()).hexdigest() for f in files})
    return {"cases": len(cases), "inputs": len(inputs), "version": doc["version"], "out": str(out)}


def _write(path: Path, obj) -> None:
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")


# ── 원본 대조 ────────────────────────────────────────────────────
def verify(src: Path) -> dict:
    """① 근거 셀 ↔ raw CSV 해당 줄 (값 · 시점 · 항목) ② 정답 수치의 피연산자 = 근거 셀 값, 연산식 재계산 = exact_value
    ③ 연산식 매핑 ④ 자료 누락 문항의 숨긴 셀이 입력 셀 목록에 없음"""
    ds = load(src)
    ev, problems = ds["evidence"], []
    by_file: dict[str, dict[int, dict]] = {}
    for cell in ev.values():
        f = ds["sources"][cell["table"]]["snapshot_file"]
        by_file.setdefault(f, {})
    for f in by_file:
        path = ROOT / f
        if not path.exists():
            problems.append(f"raw 없음: {f}")
            continue
        with path.open(encoding="utf-8-sig", newline="") as fh:
            rd = csv.DictReader(fh)
            for row in rd:
                by_file[f][rd.line_num] = row
    for cid, cell in ev.items():
        f = ds["sources"][cell["table"]]["snapshot_file"]
        row = by_file.get(f, {}).get(cell["csv_line_end"])
        if row is None:
            problems.append(f"{cid}: CSV {cell['csv_line_end']}줄 없음")
            continue
        if Decimal(row["DT"]) != Decimal(cell["value"]) or row["PRD_DE"] != str(cell["period"]) or row["ITM_ID"] != cell["item"]["code"]:
            problems.append(f"{cid}: raw {row['PRD_DE']}/{row['ITM_ID']}/{row['DT']} ≠ 골든 {cell['period']}/{cell['item']['code']}/{cell['value']}")
    n_facts = 0
    for c in ds["cases"]:
        for f in facts_of(c):
            n_facts += 1
            try:
                _, fn = op_of(f["operation"])
            except GoldenError as e:
                problems.append(f"{c['id']}: {e}")
                continue
            vals = [Decimal(ev[i]["value"]) for i in f["evidence_ids"]]
            if [str(v) for v in vals] != [str(Decimal(x)) for x in f["operand_values"]]:
                problems.append(f"{c['id']} {f.get('label')}: 피연산자 {f['operand_values']} ≠ 근거 셀 {vals}")
            got, want = fn(vals), Decimal(f["exact_value"])
            if abs(got - want) > abs(want) * Decimal("1e-20") + Decimal("1e-20"):
                problems.append(f"{c['id']} {f.get('label')}: 재계산 {got} ≠ exact_value {want} ({f['operation']})")
        hidden = set(c["gold"].get("withheld_cell_ids") or []) & set(c["evaluation_input"]["evidence_ids"])
        if hidden:
            problems.append(f"{c['id']}: 숨긴 셀이 입력 목록에 있음 {sorted(hidden)}")
    return {"cells": len(ev), "facts": n_facts, "cases": len(ds["cases"]), "problems": problems}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("verify", "groups", "convert"):
        p = sub.add_parser(name)
        p.add_argument("--src", type=Path, required=True)
        if name == "convert":
            p.add_argument("--slots", type=Path, required=True)
            p.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    try:
        if a.cmd == "verify":
            r = verify(a.src)
            print(f"셀 {r['cells']} · 정답 수치 {r['facts']} · 문항 {r['cases']} · 불일치 {len(r['problems'])}")
            for p in r["problems"]:
                print("  -", p)
            return 1 if r["problems"] else 0
        if a.cmd == "groups":
            ds = load(a.src)
            for c in ds["cases"]:
                gs = groups(c, ds)
                print(c["id"], " | ".join(f"{g['table']}·{g['unit']}·셀{len(g['cells'])}·수치{len(g['facts'])}" + (f"·{g['role']}" if g["role"] else "")
                                          for g in gs), "::", c["question"])
            return 0
        print(json.dumps(convert(a.src, a.slots, a.out), ensure_ascii=False))
        return 0
    except GoldenError as e:
        print(f"[golden] {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
