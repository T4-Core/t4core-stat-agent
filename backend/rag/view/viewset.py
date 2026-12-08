"""ViewSet — 검색 단위(본 질의 + 서브쿼리)마다 View 묶음 + Point 충돌 판정 + 선택

  vs = build_viewset(analysis)                         # analyze 결과 (status=ok) · view_bundle · 질문 문자열
  vs["status"]   ok | needs_selection | needs_clarification | out_of_scope
  vs["records"]  답변 모듈로 넘길 Record 목록 (선택이 필요한 단위는 고른 뒤에 들어감)
  vs["pending"]  [{unit_id, selection_token, options}]  ← 선택이 필요한 단위
  vs2 = apply_selections(vs, {"opt-1": token} 또는 [{selection_token, option_id}])

  CLI 에서는 build_viewset(…, on_ambiguous=lambda conflict: "opt-1") 로 바로 고를 수 있음
"""
from __future__ import annotations

import json
import re
import time
import uuid

from backend.core.tracking import maybe_step
from backend.rag.view import selection
from backend.rag.view.conflict import detect, indicator_missing


def _settings(overrides=None):
    from backend.core.settings import with_overrides
    return with_overrides(overrides)


# ── 1순위만 넘기기 · 기간 이어붙이기 (feature/kos14/RAG-hybrid 에서 옮김) ─────────────
def first_only(views, filters, conf):
    """1순위만 넘길까: View 가 2개이고, 겹치는 교차점 값이 모두 같고(status ok + 비교한 교차점 있음),
    2순위에만 있는 교차점이 없을 때. 비교 불가(겹치는 교차점 없음)·값 다름은 둘 다"""
    if len(views) != 2 or conf["status"] != "ok" or not conf["n_compared_keys"]:
        return False
    from backend.rag.view.points import record_points

    def keys(v):
        return {p.key_str() for p in record_points(v["record"], filters)[0] if p.value is not None}
    return not (keys(views[1]) - keys(views[0]))


def _stitch_of(candidates, tbl_id):
    """검색 결과에서 이 표의 이어붙이기 계획 (engine 의 stitch — 묶음이 있고 요청 연도가 모자랄 때만, 아니면 None)"""
    return next((c.get("stitch") for c in candidates if c["tbl_id"] == tbl_id), None)


def merge_same_group(u):
    """2순위 이하가 1순위와 같은 묶음(같은 통계의 다른 연도 표)이면 경쟁 표에서 뺌
    - 1순위가 이어붙일 조각으로 쓰는 표는 이어붙이기 후보로 뺌 (단, 그 표 하나로 요청 연도를 다 담으면 남김)
    - 1순위가 이미 요청 연도를 다 담는데(years_missing == []) 아래 순위가 같은 묶음의 연도 부족 표이면 뺌"""
    if len(u["views"]) < 2:
        return
    head = u["views"][0]["tbl_id"]
    st = _stitch_of(u["candidates"], head)
    parts = {t["tbl_id"] for t in (st or {}).get("tables") or []}
    full = {c["tbl_id"] for c in u["candidates"] if c.get("years_missing") == []}
    gone_stitch = [v for v in u["views"][1:] if v["tbl_id"] in parts and v["tbl_id"] not in full]
    gone_stale = []
    if head in full:
        for v in u["views"][1:]:
            if v in gone_stitch or v["tbl_id"] in full:
                continue
            vst = _stitch_of(u["candidates"], v["tbl_id"])
            if vst and any(t["tbl_id"] == head for t in vst.get("tables") or []):
                gone_stale.append(v)
    gone = gone_stitch + gone_stale
    if gone:
        u["views"] = [v for v in u["views"] if v not in gone]
        if gone_stitch:
            u["notes"].append(f"{', '.join(v['tbl_id'] for v in gone_stitch)} 는 1순위 {head} 와 같은 통계의 "
                              f"다른 연도 표 → 경쟁 표에서 빼고 이어붙이기 후보로")
        if gone_stale:
            u["notes"].append(f"{', '.join(v['tbl_id'] for v in gone_stale)} 는 1순위 {head} 와 같은 통계의 "
                              f"요청 연도가 빠진 옛 연도 표 → 경쟁 표에서 제외")


def _yr(ys):
    """[2006, 2007, 2008, 2011] → '2006~2008, 2011'"""
    out, s = [], None
    for i, y in enumerate(ys):
        s = y if s is None else s
        if i + 1 == len(ys) or ys[i + 1] != y + 1:
            out.append(str(y) if s == y else f"{s}~{y}")
            s = None
    return ", ".join(out)


# 같은 계열 확인 — 두 표가 함께 가진 해의 값 차이 허용 폭
#   이름이 같은 행끼리: 2% (외국인주민현황 유학생 인천 2015: 옛 표 2,428 ↔ 새 표 2,423, 수정치 0.2%)
#   이름이 다른 한 행끼리: 0.1% (같은 묶음 총괄표의 '주민등록인구' 2,902,608 ↔ '총인구' 2,890,451 은 0.42% — 다른 항목)
STITCH_TOL = 0.02
STITCH_TOL_RENAMED = 0.001
_TOTAL = {"계", "합계", "총계", "전체", "소계", "총"}


def _norm_label(x):
    s = re.sub(r"\s+", "", str(x))
    return "계" if s in _TOTAL else s


def _time_col(rec):
    cols = (rec.get("table") or {}).get("columns") or []
    return cols.index("시점") if "시점" in cols else 0


def _rows_by_label(rec):
    """Record 행 → {시점을 뺀 라벨 묶음(표기 정규화): [행, …]} (행이 없으면 None)"""
    rows = (rec.get("table") or {}).get("rows") or []
    if not rows:
        return None
    ti, out = _time_col(rec), {}
    for r in rows:
        out.setdefault(frozenset(_norm_label(x) for i, x in enumerate(r[:-1]) if i != ti), []).append(r)
    return out


def _rel(a, b):
    try:
        a, b = float(a), float(b)
    except (TypeError, ValueError):
        return None
    return 0.0 if a == b else abs(a - b) / max(abs(a), abs(b))


def same_series(parent, part, overlap=None):
    """이어붙일 조각이 부모와 같은 계열인가 → (ok, 이유, 라벨 대응 {조각 라벨: 부모 라벨} | None)
    overlap = (부모 View, 조각 View, 해) — 두 표가 함께 가진 해로 만든 View (없으면 None)
    · 라벨(분류·항목 이름)이 같으면: 겹치는 해 값이 STITCH_TOL 안이면 같음 (겹치는 해가 없으면 라벨만으로)
    · 라벨이 다르면(이름이 바뀐 표): 양쪽 한 행이고 겹치는 해 값이 STITCH_TOL_RENAMED 안일 때만 같음"""
    pk, qk = _rows_by_label(parent), _rows_by_label(part)
    if not pk or not qk:
        return False, "값 행이 없어 같은 계열인지 확인 못 함", None
    if len((parent.get("table") or {}).get("columns") or []) != len((part.get("table") or {}).get("columns") or []):
        return False, "열 구성이 다름", None
    p, q = set(pk), set(qk)
    same = bool(p & q) and (q <= p or p <= q)
    if same:
        mapping = {k: k for k in p & q}
    elif len(p) == 1 and len(q) == 1:
        mapping = {next(iter(q)): next(iter(p))}
    else:
        return False, "분류·항목 이름이 다름", None
    if overlap is None:
        return (True, "", mapping) if same else (False, "분류·항목 이름이 다르고 겹치는 해가 없어 확인 못 함", None)
    po, qo, year = overlap
    po_rows, qo_rows = _rows_by_label(po) or {}, _rows_by_label(qo) or {}
    diffs = []
    for qkey, pkey in mapping.items():
        a, b = po_rows.get(pkey), qo_rows.get(qkey)
        if a and b and (d := _rel(a[0][-1], b[0][-1])) is not None:
            diffs.append((d, a[0][-1], b[0][-1]))
    if not diffs:
        return (True, "", mapping) if same else (False, f"겹치는 {year}년 값을 비교하지 못함", None)
    d, a, b = max(diffs)
    if d > (STITCH_TOL if same else STITCH_TOL_RENAMED):
        return False, f"겹치는 {year}년 값이 다름 ({b} ↔ {a})", None
    return True, "", mapping


def _merge_into(parent, parts):
    """같은 계열로 확인된 조각의 행을 부모 Record 에 합침 — 라벨은 부모 표기로 (조각의 '계' → 부모의 '합계')
    parts: [{record, tbl_id, years, map}] → 시점 순으로 정렬, 기간·점 수·출처 메타 갱신"""
    t = parent["table"]
    ti = _time_col(parent)
    label_of = {k: rows[0] for k, rows in (_rows_by_label(parent) or {}).items()}
    rows = list(t["rows"])
    for p in parts:
        pti = _time_col(p["record"])
        for qkey, qrows in (_rows_by_label(p["record"]) or {}).items():
            base = label_of.get(p["map"].get(qkey))
            if base is None:
                continue
            for r in qrows:
                new = list(base[:-1]) + [r[-1]]
                new[ti] = r[pti]
                rows.append(new)
    rows.sort(key=lambda r: str(r[ti]))          # 안정 정렬 — 같은 시점 안의 분류 순서는 그대로
    t["rows"] = rows
    md = parent.setdefault("metadata", {})
    times = [str(r[ti]) for r in rows]
    md["prd_from"], md["prd_to"], md["n_points"] = min(times), max(times), len(rows)
    md["stitched_from"] = [{"tbl_id": p["tbl_id"], "years": p["years"],
                            "kosis_url": (p["record"].get("source") or {}).get("kosis_url")} for p in parts]


def _drop_covered(v, covered):
    """이어붙여 채운 연도의 '이 표에 없음' 메모를 Record 메모 · match.unmet · View 메모에서 지움 (남는 연도는 남김)
    covered: 채운 연도 집합. View 메모(문장)는 답변 모듈이 '못 맞춘 조건' 으로 읽는다 (agent/answer.py record_context)"""
    rec, texts = v["record"], {}
    for holder in (rec.get("notes") or [], (rec.get("match") or {}).get("unmet") or []):
        keep = []
        for n in holder:
            if not (isinstance(n, dict) and n.get("slot") == "시점" and n.get("type") in ("missing", "default")):
                keep.append(n)
                continue
            req = n.get("requested") if isinstance(n.get("requested"), (list, tuple)) else [n.get("requested")]
            rest = [y for y in req if y is not None and int(y) not in covered]
            if rest == req:
                keep.append(n)
                continue
            if n.get("type") == "missing" and rest:
                new = {**n, "requested": rest, "text": f"시점 {_yr(sorted(int(y) for y in rest))} 은(는) 이어붙인 표에도 없음"}
                texts[n.get("text")] = new["text"]
                keep.append(new)
            else:
                texts[n.get("text")] = None
        holder[:] = keep
    v["notes"] = [texts.get(s, s) for s in v["notes"] if texts.get(s, s) is not None]


def _drop_substituted_rows(parent, want):
    """부모 View 에 요청하지 않은 '가장 가까운 해' 참고 행이 들어 있으면(요청 기간이 수록 기간 밖) 이어붙인 뒤에는 뺌"""
    t, ti = parent["table"], _time_col(parent)
    keep = [r for r in t["rows"] if any(str(r[ti]).startswith(str(y)) for y in want)]
    if keep:
        t["rows"] = keep
        (parent.get("metadata") or {}).pop("period_outside", None)


def add_stitched(u, label, build=None, years_of=None):
    """남은 View 마다 stitch 를 읽어 묶음의 다른 표로 '그 표가 맡은 연도' 의 View 를 만들고,
    부모와 같은 계열(same_series)이면 그 행을 부모 Record 에 합침 → 답변 모듈은 연도를 다 가진 Record 하나를 받음
    · 채운 연도의 '이 표에 없음' 메모는 지움 (남으면 답변 모듈이 '이 값으로 답하지 말 것' 으로 읽어 답을 막음)
    · 이어붙였다는 사실은 Record 메모(type stitched)와 단위 메모로만 — View 메모(못 맞춘 조건)에는 넣지 않음
    · 같은 계열이 아니면(겹치는 해 값·항목 이름이 다름) 합치지 않고 단위 메모로 이유를 남김
    u["stitched"][부모 tbl_id] = 합친 조각 목록 (기록용. 부모 Record 가 다시 만들어지면 unit_records 가 조각을 따로 붙임)
    build = build_view 와 같은 모양, years_of = 표 → 수록 연도 (테스트에서 바꿔 끼움)"""
    from backend.rag.view.build import note
    if build is None:
        from backend.rag.view.build import build_view as build
    if years_of is None:
        def years_of(tid):
            return (_csv_table(tid) or {}).get("years") or []
    u.setdefault("stitched", {})
    have = {v["tbl_id"] for v in u["views"]}
    for v in u["views"]:
        st = _stitch_of(u["candidates"], v["tbl_id"])
        if not st:
            continue
        parts = []
        for j, t in enumerate(st["tables"], 1):
            if t["tbl_id"] == v["tbl_id"] or t["tbl_id"] in have:
                continue
            num = f"{label}-{v['rank']}s{j}"
            try:
                rec, vnotes = build(t["tbl_id"], {**u["filters"], "시점": t["years"]}, num)
                both = sorted(set(map(int, years_of(v["tbl_id"]))) & set(map(int, years_of(t["tbl_id"]))))
                overlap = None
                if both:
                    y = both[-1]
                    overlap = (build(v["tbl_id"], {**u["filters"], "시점": [y]}, f"{num}o")[0],
                               build(t["tbl_id"], {**u["filters"], "시점": [y]}, f"{num}p")[0], y)
            except Exception as e:  # noqa: BLE001  (이어붙일 표 하나 실패해도 계속)
                u["notes"].append(f"이어붙일 표 {t['tbl_id']} View 생성 실패: {e.__class__.__name__}: {str(e)[:150]}")
                continue
            ok, why, mapping = same_series(v["record"], rec, overlap)
            if not ok:
                u["notes"].append(f"{t['tbl_id']} 는 {v['tbl_id']} 와 같은 묶음이지만 이어붙이지 않음: {why}")
                continue
            rec["stitch"] = {"of": v["tbl_id"], "group": st["group"], "years": t["years"]}
            parts.append({"record": rec, "tbl_id": t["tbl_id"], "years": t["years"], "map": mapping,
                          "notes": [n["text"] for n in vnotes]})
            have.add(t["tbl_id"])
        if not parts:
            continue
        _merge_into(v["record"], parts)
        for p in parts:
            p.pop("map", None)                   # 라벨 대응(frozenset 키)은 합칠 때만 — 응답은 JSON 으로 나감
        u["stitched"][v["tbl_id"]] = parts
        covered = {int(y) for p in parts for y in p["years"]}
        _drop_covered(v, covered)
        _drop_substituted_rows(v["record"], st["years_have"] + st["years_missing"])
        filled = sorted({*covered, *(int(y) for t in st["tables"] if t["tbl_id"] == v["tbl_id"] for y in t["years"])})
        missing = sorted({int(y) for y in st["years_have"] + st["years_missing"]} - set(filled))  # 실패·거절한 조각의 해 포함
        text = (f"같은 통계를 연도별로 나눈 표를 이어붙임: {v['tbl_id']}"
                f"({_yr([int(y) for t in st['tables'] if t['tbl_id'] == v['tbl_id'] for y in t['years']])}) + "
                + " + ".join(f"{p['tbl_id']}({_yr(sorted(int(y) for y in p['years']))})" for p in parts))
        if missing:
            text += f". 이어붙여도 없는 연도: {_yr(sorted(int(y) for y in missing))}"
        if st.get("mixed_cycle"):
            text += ". 표마다 주기(년·월 등)가 다름"
        note(v["record"].setdefault("notes", []), "시점", "stitched", text,
             requested=st["years_have"] + st["years_missing"], applied=filled)
        u["notes"].append(text)
        v["stitch"] = {"group": st["group"], "tables": [v["tbl_id"]] + [p["tbl_id"] for p in parts],
                       "years_have": filled, "years_missing": missing}


# ── 선택지 설명 ─────────────────────────────────────────────────
_SUBSTITUTED = {"missing", "default", "latest_shift", "empty"}


def _years_in(rec):
    ti = _time_col(rec)
    return {str(r[ti])[:4] for r in (rec.get("table") or {}).get("rows") or [] if r and r[ti] is not None}


def prefer_full_period(u, conf):
    """1순위 View 가 요청 연도 일부를 못 담고, 아래 View 가 요청 연도를 다 담으면(이어붙인 View 포함) 그 View 를 앞으로.
    답변 모듈은 단위의 rank 가 가장 작은 View 로 계산함 → 2010 이 없는 총괄표가 1순위면 2010·2024 를 다 가진 유학생 표가
    뒤에 있어도 '2010년 자료 없음' 으로 답함. 두 View 의 겹치는 값이 다르면(충돌) 순서를 바꾸지 않음 (선택·비교의 몫).
    앞으로 올 View 는 대신 채운 조건(missing·default 메모)이 없어야 함. 순서와 함께 rank 도 다시 매김
    (검색 순위는 record.match.rank 에 그대로 남음)"""
    want = {str(y)[:4] for y in (u["filters"].get("시점") or [])}
    if len(u["views"]) < 2 or not want or conf.get("differing_points"):
        return
    if want <= _years_in(u["views"][0]["record"]):
        return
    clean = lambda v: not any(n.get("type") in _SUBSTITUTED for n in v["record"].get("notes") or [])
    best = next((v for v in u["views"][1:] if want <= _years_in(v["record"]) and clean(v)
                 and not indicator_missing(v["record"])), None)
    if best is None:
        return
    ranks = sorted((v.get("rank") for v in u["views"]), key=lambda r: (r is None, r))
    u["views"] = [best] + [v for v in u["views"] if v is not best]
    for v, r in zip(u["views"], ranks):  # 답변 쪽은 순서가 아니라 rank 가 가장 작은 View 를 고름
        v["rank"] = r
    u["notes"].append(f"{best['tbl_id']} 가 요청 연도 {_yr(sorted(int(y) for y in want))} 를 모두 담아 앞으로 "
                      f"(1순위 {u['views'][1]['tbl_id']} 는 일부 연도 없음, 겹치는 값은 같음)")


def _csv_table(tbl_id):
    try:
        from backend.rag.csv_index import load_index
        return load_index().table(tbl_id)
    except FileNotFoundError:
        return None


def _meta_footnotes(record):
    from backend.core.config import KOSIS_DATA_DIR
    from backend.rag.csv_index.scanner import footnotes_of
    src = record.get("source") or {}
    for p in [KOSIS_DATA_DIR / "meta" / f"{src.get('org_id')}_{src.get('tbl_id')}.json"]:
        if p.exists():
            try:
                return footnotes_of(json.loads(p.read_text(encoding="utf-8")))
            except (ValueError, OSError):
                return []
    return []


def footnotes_for(record, limit=8):
    """표 주석 중 이 View 에 해당하는 것: 통계표 주석 + View 의 항목·분류 값을 가리키는 주석"""
    t = _csv_table((record.get("source") or {}).get("tbl_id"))
    notes = (t or {}).get("footnotes") if t else None
    if notes is None:
        notes = _meta_footnotes(record)
    rows = (record.get("table") or {}).get("rows") or []
    labels = {str(x) for r in rows for x in r[:-1] if x is not None} | set((record.get("metadata") or {}).get("items") or [])
    labels |= set(((record.get("metadata") or {}).get("dims")) or [])
    keep = [n for n in notes if n.get("type") == "통계표" or not n.get("target") or n.get("target") in labels]
    keep.sort(key=lambda n: (n.get("type") != "통계표", n.get("type") or ""))
    return keep[:limit]


def describe(record):
    """표 설명: CSV 값 사전 설명문 → 표 색인 설명문 → Record lexical_text"""
    tid = (record.get("source") or {}).get("tbl_id")
    t = _csv_table(tid)
    if t:
        from backend.rag.search.index import csv_table_text
        return csv_table_text({**t, "footnotes": []})
    try:
        from backend.rag.ingestion.table_text import INDEX
        for line in (INDEX / "texts.jsonl").read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            if r["tbl_id"] == tid:
                return r["text"]
    except (FileNotFoundError, ValueError):
        pass
    return record.get("lexical_text") or ""


def _tbl_nm(record):
    t = _csv_table((record.get("source") or {}).get("tbl_id"))
    return (t or {}).get("tbl_nm") or (record.get("lexical_text") or "").split(" ")[0]


def build_options(conf, views_by_id, settings):
    opts = []
    diffs = conf["differing_points"]
    for i, group in enumerate(conf["clusters"], 1):
        v = views_by_id[group[0]]
        rec, meta = v["record"], v["record"].get("metadata") or {}
        preview = []
        for d in diffs[: settings.conflict_preview_points]:
            hit = next((x for x in d["values"] if x["record_id"] in group), None)
            others = [{"tbl_id": x["tbl_id"], "value": x["value"], "unit": x["unit"]} for x in d["values"]
                      if x["record_id"] not in group]
            if hit:
                preview.append({"key": d["key"], "key_str": d["key_str"], "value": hit["value"], "unit": hit["unit"],
                                "others": others})
        basis = {"조사": meta.get("survey_nm"), "주기": meta.get("prd_se"),
                 "기간": f"{meta.get('prd_from')}~{meta.get('prd_to')}", "단위": meta.get("unit"),
                 "항목": meta.get("items"), "검색 순위": v.get("rank"),
                 "View 메모": [n.get("text") if isinstance(n, dict) else str(n) for n in rec.get("notes") or []]}
        opts.append({"option_id": f"opt-{i}", "record_ids": group, "tbl_ids": [views_by_id[r]["tbl_id"] for r in group],
                     "tbl_nm": _tbl_nm(rec), "survey_nm": meta.get("survey_nm"), "value_preview": preview,
                     "footnotes": footnotes_for(rec, settings.conflict_max_footnotes), "description": describe(rec),
                     "basis": basis, "kosis_url": (rec.get("source") or {}).get("kosis_url"),
                     "same_value_tables": [views_by_id[r]["tbl_id"] for r in group[1:]]})
    return opts


def keep_unavailable_only(u):
    """1위 Record 가 '요청 시점 자료 없음'(현재=그 해 없음 · 요즘=오래전에 끝남, metadata.period_unavailable) 이면
    그 단위는 그 Record 하나만 — 아래 순위의 다른 주제 표 값으로 답하지 않게 (검색이 주제가 같은 표를 먼저 올리므로
    1위에 그 시점이 없으면 주제가 같은 표에도 없다고 봄)"""
    views = u.get("views") or []
    if len(views) > 1 and ((views[0].get("record") or {}).get("metadata") or {}).get("period_unavailable"):
        u["views"] = views[:1]
        u.setdefault("notes", []).append("1위 표에 요청 시점 자료가 없어 그 표만 넘김 (다른 표 값으로 대신하지 않음)")


# ── 묶음 만들기 ─────────────────────────────────────────────────
def _view_bundle(source, today=None, overrides=None, tracer=None):
    """질문 문자열 | QueryAnalysis(dict) | view_bundle(dict) → (view_bundle | None, analysis | None)"""
    if isinstance(source, str):
        from backend.rag.query_analyzer.analyze import analyze
        source = analyze(source, today, overrides=overrides, tracer=tracer)
    if isinstance(source, dict) and "status" in source and ("bundle" in source or "state" in source):
        vb = source.get("view_bundle") if source["status"] == "ok" else None
        return (dict(vb, query_id=vb.get("query_id") or source.get("query_id")) if vb else None), source
    return dict(source), None


def build_viewset(source, *, today=None, top_k=None, n_views=None, overrides=None, on_ambiguous=None, tracer=None,
                  progress=None, search_fn=None):
    s = _settings(overrides)
    t0 = time.time()
    vb, analysis = _view_bundle(source, today, overrides, tracer)
    base = {"query_id": None, "status": None, "units": [], "records": [], "pending": [], "notes": [],
            "analysis_status": analysis.get("status") if analysis else None,
            "clarifications": (analysis or {}).get("clarifications") or []}
    if vb is None:
        return {**base, "status": analysis["status"], "query_id": analysis.get("query_id"),
                "notes": ["질의 분석이 끝나지 않아 검색하지 않음 (되묻기 또는 범위 밖)"], "seconds": round(time.time() - t0, 3)}
    vb = {**vb, "query_id": vb.get("query_id") or uuid.uuid4().hex[:8]}
    if vb.get("filters") is None:
        return {**base, "status": "out_of_scope", "query_id": vb["query_id"], "notes": ["슬롯 없음 (범위 밖)"],
                "seconds": round(time.time() - t0, 3)}
    from backend.rag.view.run import run_query
    per_unit = int(getattr(s, "view_records_per_unit", 0) or 0)  # >0 = 단위마다 넘길 Record 수를 채움
    n_views = n_views or per_unit or s.view_n_views
    with maybe_step(tracer, "검색 + View", top_k=top_k or s.view_top_k, n_views=n_views, fill=bool(per_unit)) as st:
        res = run_query(vb, top_k or s.view_top_k, n_views, progress=progress, search_fn=search_fn,
                        skip_main=not s.view_main_with_subs, fill=bool(per_unit),
                        text_match=bool(getattr(s, "view_text_match", False)),
                        llm_pick={"model": s.view_llm_pick_model} if getattr(s, "view_llm_pick", False) else None)
        st.output = {u["unit_id"]: [v["tbl_id"] for v in u["views"]] for u in res["units"]}
    units, records, pending = [], [], []
    for u in res["units"]:
        uid = u["unit_id"]
        keep_unavailable_only(u)
        with maybe_step(tracer, f"Point 비교:{uid}", rel_tol=s.conflict_rel_tol, abs_tol=s.conflict_abs_tol,
                        allow_partial=s.conflict_allow_partial) as st:
            if s.view_stitch:
                merge_same_group(u)
            conf = detect(u["views"], u["filters"], s, uid)
            if s.view_first_only_when_same and first_only(u["views"], u["filters"], conf):
                u["views"] = u["views"][:1]
                conf["first_only"] = True
                conf["notes"].append(f"2순위 표 {conf['views'][1]['tbl_id']} 와 겹치는 교차점 값이 모두 같아 1순위만 넘김")
            if s.view_stitch:  # 비교가 끝난 뒤 → 이어붙인 View 는 선택 대상이 아님
                add_stitched(u, vb["query_id"] if uid == "main" else uid)
            prefer_full_period(u, conf)
            views_by_id = {v["record"]["id"]: v for v in u["views"]}
            if conf["status"] == "ambiguous":
                conf["options"] = build_options(conf, views_by_id, s)
                involved = {r for o in conf["options"] for r in o["record_ids"]}
                keep = [rid for rid in views_by_id if rid not in involved]
                conf["selection_token"] = selection.issue(uid, vb["query_id"], u["filters"], conf["options"], keep,
                                                          s.selection_ttl_hours)
            else:
                conf["options"], conf["selection_token"] = [], None
            st.output = {"status": conf["status"], "n_compared_keys": conf["n_compared_keys"],
                         "n_differ": len(conf["differing_points"]), "clusters": conf["clusters"]}
        unit = {"unit_id": uid, "query": u["query"], "search_query": u["search_query"], "filters": u["filters"],
                "candidates": u["candidates"], "views": u["views"], "notes": u["notes"], "conflict": conf,
                "selected": None, "keep_unusable": s.view_keep_unusable, "stitched": u.get("stitched") or {},
                "keep_others": bool(per_unit),
                "survey_options": u.get("survey_options") or []}  # 여러 조사로 갈리면 조사별 대표 표 (run.py) — 고르면 filters['조사']
        if conf["status"] == "ambiguous":
            choice = on_ambiguous(conf) if on_ambiguous else None
            if choice:
                _apply(unit, selection.resolve(conf["selection_token"], choice, [v["record"] for v in u["views"]]))
                unit["selected"]["auto"] = True  # 사람이 고른 것이 아님 → keep_others 면 나머지 무리도 넘김
            else:
                pending.append({"unit_id": uid, "selection_token": conf["selection_token"], "options": conf["options"]})
        units.append(unit)
    for unit in units:
        records += unit_records(unit)
        if (msg := missing_indicator_note(unit)) and msg not in unit["notes"]:
            unit["notes"].append(msg)
    status = "needs_selection" if pending else "ok"
    return {**base, "status": status, "query_id": vb["query_id"], "original": vb.get("original"), "units": units,
            "records": records, "pending": pending, "view_bundle": vb,
            "seconds": round(time.time() - t0, 3)}


def unit_records(unit):
    """단위 하나가 답변 모듈로 넘길 Record: 선택이 끝났거나 충돌이 없으면 View 전부 (선택된 무리 + 충돌과 무관한 View)
    요청 지표가 없는 표의 View(첫 코드 = 다른 지표)는 keep_unusable 과 관계없이 넘기지 않는다
    keep_others (view_records_per_unit) 이고 선택이 자동이면 고르지 않은 무리의 Record 도 뒤에 (match.selected=False)"""
    c = unit["conflict"]
    if c["status"] == "ambiguous" and not unit.get("selected"):
        return []
    drop = set(unit["selected"]["dropped_ids"]) if unit.get("selected") else set()
    drop |= {v["record"]["id"] for v in unit["views"] if indicator_missing(v["record"])}
    if not unit.get("keep_unusable", True) and any(v["usable"] for v in c["views"]):
        drop |= {v["record_id"] for v in c["views"] if not v["usable"]}  # 다 맞은 View 가 있을 때만 못 쓴 View 를 뺌
    recs = [v["record"] for v in unit["views"] if v["record"]["id"] not in drop]
    if unit.get("selected"):
        have = {r["id"] for r in recs}
        recs += [r for r in unit["selected"]["records"] if r["id"] not in have and not indicator_missing(r)]
        if unit.get("keep_others") and unit["selected"].get("auto"):
            # 자동 선택(auto_select)이면 고르지 않은 무리도 뒤에 — 답변 쪽이 단위마다 여러 표를 보고 판단 (match.selected=False)
            have |= {r["id"] for r in recs}
            others = [v["record"] for v in unit["views"] if v["record"]["id"] in set(unit["selected"]["dropped_ids"])
                      and v["record"]["id"] not in have and not indicator_missing(v["record"])]
            for r in others:
                r["match"] = {**(r.get("match") or {}), "selected": False}
            recs += others
    # 이어붙인 조각은 add_stitched 가 부모 Record 에 합쳐 둠 (metadata.stitched_from).
    # 선택으로 부모 Record 가 다시 만들어져 합친 행이 없으면 조각을 바로 뒤에 따로 (부모 표가 빠지면 같이 빠짐)
    stitched = unit.get("stitched") or {}
    if not stitched:
        return recs
    out = []
    for r in recs:
        out.append(r)
        if not (r.get("metadata") or {}).get("stitched_from"):
            out += [p["record"] for p in stitched.get((r.get("source") or {}).get("tbl_id"), [])]
    return out


def missing_indicator_note(unit):
    """단위의 View 가 모두 '요청 지표 없음' 이면 그 사실을 한 줄로 (없으면 None)"""
    views = unit.get("views") or []
    if not views or not all(indicator_missing(v["record"]) for v in views):
        return None
    f = unit.get("filters") or {}
    want = ", ".join(f"'{w}'" for w in (f.get("지표") or f.get("대상") or [])) or "요청한 값"
    name = {c["tbl_id"]: c.get("tbl_nm") or c["tbl_id"] for c in unit.get("candidates") or []}
    tables = ", ".join(dict.fromkeys(f"「{name.get(v['tbl_id'], v['tbl_id'])}」" for v in views))
    return f"요청한 지표 {want} 를 담은 통계표를 찾지 못함 (검색 상위 표 {tables} 에는 다른 지표만 있음)"


def _apply(unit, sel):
    unit["selected"] = {k: sel[k] for k in ("option_id", "dropped_ids", "rebuilt", "records")}
    unit["conflict"]["selected_option"] = sel["option_id"]


def apply_selections(viewset, selections, con=None):
    """viewset(직전 응답) + 선택들 → 새 viewset. selections: [{selection_token, option_id}] 또는 {token: option_id}"""
    if isinstance(selections, dict):
        selections = [{"selection_token": k, "option_id": v} for k, v in selections.items()]
    vs = json.loads(json.dumps(viewset, default=str))  # 원본은 그대로 두기
    by_unit = {u["unit_id"]: u for u in vs.get("units") or []}
    applied = []
    for sel in selections:
        prev = None
        p = selection.verify(sel["selection_token"])
        unit = by_unit.get(p["u"])
        if unit is not None:
            if unit["conflict"].get("selection_token") != sel["selection_token"]:
                raise ValueError(f"단위 {p['u']} 의 선택 토큰이 이 응답의 것과 다름")
            prev = [v["record"] for v in unit["views"]]
        r = selection.resolve(sel["selection_token"], sel["option_id"], prev, con)
        if unit is not None:
            _apply(unit, r)
        applied.append(r)
    vs["records"] = [rec for u in vs.get("units") or [] for rec in unit_records(u)]
    vs["pending"] = [p for p in vs.get("pending") or [] if not by_unit.get(p["unit_id"], {}).get("selected")]
    if vs.get("units"):
        vs["status"] = "needs_selection" if vs["pending"] else "ok"
    return vs, applied
