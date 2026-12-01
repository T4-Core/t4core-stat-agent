"""
표 설명 (x-t4-summary) — KOSIS 주석에 정의가 없는 표에 '이 표의 한 칸이 무엇인가' 를 글로 적어 둔다

왜     재정렬 카드의 '정의:' 줄은 KOSIS 주석에서만 뽑아서(assist.table_definitions) 주석이 없는 표(1092 중 722)에는 아무것도 없다.
       카드의 구조 줄(항목 · 분류 · 지역 · 연도)만으로는 '무엇을 세는가 · 누구를 대상으로 · 건수인가 비율인가 · 사람들이 뭐라고
       부르는가' 가 안 보여서, 이름이 비슷한 표(가구 ↔ 주택, 건수 ↔ 비율, 총괄표 ↔ 상세표) 사이를 가르기 어렵다.
무엇   표 파일 프론트매터 x-t4-summary: {text, terms, by, at, review}
         text   한두 문장. 한 칸이 무엇을 세는지(단위) · 대상 범위 · 나누는 분류 · 건수/비율/평균 · 비슷한 표와 다른 점
         terms  같은 것을 가리키는 일상어 (넓은 말은 넣지 않음) — 재정렬 카드에만 씀 (검색 별칭이 아님)
       표 생성기(tables.py)가 책임지는 키가 아니라서 표 파일을 다시 만들어도 남는다 (doc.write_if_changed).
       build 가 catalog.json 의 summary 로 옮기고, 재정렬 카드(okf_terms.rerank_notes)는 정의가 없는 표에 '설명:' 줄로 붙인다.
근거   설명은 표 사실(export 가 내는 표 파일의 분류 · 항목 · 단위 · 기간 · 주석)만으로 쓴다. apply 가 검사:
       길이 · 일상어 수 · 사실에 없는 숫자 (지어낸 통계값을 막음)

  python -m backend.rag.okf describe export [--out 파일] [--all]      정의도 설명도 없는 표의 사실 → jsonl (쓰는 쪽 입력)
  python -m backend.rag.okf describe apply <jsonl …> [--by 이름]       검사 통과한 설명을 표 파일에 씀
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from backend.rag.okf.doc import Doc, iter_docs, now

KEY = "x-t4-summary"
MIN_LEN, MAX_LEN, MAX_TERMS, MAX_TERM_LEN = 30, 260, 6, 20
_NUM = re.compile(r"\d+(?:[.,]\d+)*")


def _years(periods):
    out = []
    for cyc, v in (periods or {}).items():
        if isinstance(v, dict):
            out.append(f"{cyc} {v.get('from')}~{v.get('to')} ({v.get('n')}개)")
        elif v:
            out.append(f"{cyc} {v[0]}~{v[-1]} ({len(v)}개)")
    return " · ".join(out)


def facts(doc: Doc, max_codes=10, max_items=15, max_notes=4) -> dict:
    """표 파일 → 설명을 쓸 사실 (분류 · 항목 · 단위 · 기간 · 주석 · 형제)"""
    from backend.rag.okf.assist import _ADMIN, table_notes
    xt = doc.meta.get("x-t4-table") or {}
    dims = []
    for d in xt.get("dims") or []:
        names = [c.get("name") for c in d.get("codes") or []] or list(d.get("examples") or [])
        dims.append({"name": d.get("name"), "kind": d.get("kind"), "n": d.get("n_codes"),
                     "codes": [str(x) for x in names[:max_codes]]})
    items = [[i.get("name"), i.get("unit") or ""] for i in xt.get("items") or []]
    notes = [ln[:140] for ln in table_notes(doc) if not _ADMIN.search(ln) and "5미만" not in ln][:max_notes]
    out = {"tbl_id": str(xt.get("tbl_id") or (doc.path.stem if doc.path else "")), "title": doc.meta.get("title"),
           "survey": xt.get("survey"), "periods": _years(xt.get("periods")), "dims": dims,
           "items": items[:max_items] + ([[f"외 {len(items) - max_items}개", ""]] if len(items) > max_items else []),
           "notes": notes, "siblings": [s.get("rel") + " " + str(s.get("path", "")).rsplit("/", 1)[-1].removesuffix(".md")
                                        for s in xt.get("siblings") or []][:3]}
    return out


def export(bundle, out_path, all_tables=False) -> int:
    """정의(KOSIS 주석)도 설명도 없는 표의 사실 → jsonl (all_tables: 설명이 없는 표 모두)"""
    from backend.rag.okf.assist import table_definitions
    n = 0
    with Path(out_path).open("w", encoding="utf-8") as f:
        for p in iter_docs(Path(bundle), ("tables",)):
            d = Doc.read(p)
            if d.error or d.type != "Stat Table" or d.meta.get(KEY) or d.meta.get("status") == "deprecated":
                continue
            if not all_tables and table_definitions(d):
                continue
            f.write(json.dumps(facts(d), ensure_ascii=False) + "\n")
            n += 1
    return n


def check(entry: dict, fact: dict) -> list:
    """설명 하나 검사 → 문제 목록 (빈 목록 = 통과)"""
    bad = []
    text = str(entry.get("summary") or entry.get("text") or "").strip()
    terms = entry.get("terms") or []
    if not MIN_LEN <= len(text) <= MAX_LEN:
        bad.append(f"길이 {len(text)} (허용 {MIN_LEN}~{MAX_LEN})")
    if not isinstance(terms, list) or len(terms) > MAX_TERMS or any(len(str(t)) > MAX_TERM_LEN for t in terms):
        bad.append(f"일상어는 {MAX_TERMS}개 · {MAX_TERM_LEN}자 이하")
    known = json.dumps(fact, ensure_ascii=False)
    extra = [x for x in _NUM.findall(text + " " + " ".join(map(str, terms))) if x not in known]
    if extra:
        bad.append(f"표 사실에 없는 숫자 {extra[:5]}")
    return bad


def apply(bundle, entries, by="draft:describe/1", review=None) -> dict:
    """설명 [{tbl_id, summary, terms}] → 표 파일 x-t4-summary. 검사에 걸린 것은 쓰지 않음
    review: {tbl_id: {verdict, by, …}} — verdict 가 ok 가 아니면 쓰지 않음 (검수 결과를 함께 남김)"""
    bundle = Path(bundle)
    paths = {p.stem: p for p in iter_docs(bundle, ("tables",))}
    done, rejected = [], []
    for e in entries:
        tid = str(e.get("tbl_id") or "")
        p = paths.get(tid)
        if p is None:
            rejected.append({"tbl_id": tid, "why": ["표 파일 없음"]})
            continue
        d = Doc.read(p)
        rv = (review or {}).get(tid)
        if review is not None and (not rv or rv.get("verdict") != "ok"):
            rejected.append({"tbl_id": tid, "why": [f"검수 {rv.get('verdict') if rv else '없음'}"]})
            continue
        bad = check(e, facts(d))
        if bad:
            rejected.append({"tbl_id": tid, "why": bad})
            continue
        rec = {"text": str(e.get("summary") or e.get("text")).strip(),
               "terms": [str(t).strip() for t in e.get("terms") or [] if str(t).strip()], "by": by, "at": now()}
        if rv:
            rec["review"] = {k: v for k, v in rv.items() if k in ("verdict", "by", "at", "note")}
        d.meta[KEY] = rec
        p.write_text(d.text(), encoding="utf-8", newline="\n")
        done.append(tid)
    return {"applied": len(done), "rejected": rejected}


def summary_of(meta: dict) -> dict | None:
    """표 파일 프론트매터 → {text, terms} | None (build 가 catalog.json 에)"""
    s = meta.get(KEY)
    if not isinstance(s, dict) or not str(s.get("text") or "").strip():
        return None
    return {"text": str(s["text"]).strip(), "terms": [str(t) for t in s.get("terms") or []]}


def card_line(summary: dict | None, max_chars=260) -> str:
    """재정렬 카드 줄: '설명: … · 일상어: a, b'"""
    if not summary:
        return ""
    line = "설명: " + summary["text"] + (f" · 일상어: {', '.join(summary['terms'])}" if summary.get("terms") else "")
    return line if len(line) <= max_chars else line[:max_chars - 1] + "…"
