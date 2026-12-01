"""재정렬 (선택 단계) — 검색이 합친 순위의 상위 후보를 다시 줄 세운다

끼우고 빼기  search.yaml 의 llm_rerank.enabled · ce_rerank.enabled 가 모두 꺼져 있으면(기본) 엔진은 이 모듈을 불러오지도 않음
            → 결과가 재정렬 없는 검색과 같다. 켜도 실패(오류·빈 답)하면 원래 순서를 그대로 돌려줌
재정렬기   llm.py   LLM (HCX·GPT) — 표 구조 카드를 읽고 번호 순서를 받음
           ce.py    교차 인코더 (로컬 모델, 비용 0)
순서       교차 인코더 → LLM → 형제 무리 안의 선택은 형제 규칙으로 한 번 더 (search/siblings.py)

엔진(search/engine.py TableSearch.search)이 부르는 차례
  use_llm, use_ce = active(s, llm_on, role)                    무엇을 켤지 (분모 단위 등 skip_roles 는 건너뜀)
  n_head = head_size(s, use_llm, use_ce, top_k)                재정렬에 넘길 후보 수
  use_llm, gate_note = gate(engine, ids, final, use_llm)       (선택) 1·2위가 경합할 때만 LLM
  ids, n_head, n_add = widen(engine, ids, final, use_llm, use_ce, n_head, top_k)   형제·같은 값 표를 뒤에 붙임
  hits, note = apply(engine, hits, …)                          재정렬 실행
"""
from __future__ import annotations


def active(s, llm_on, role):
    """→ (LLM 재정렬을 쓸까, 교차 인코더를 쓸까)"""
    lr, ce = s["llm_rerank"], s.get("ce_rerank") or {}
    use_llm = bool(llm_on) and role not in set(lr.get("skip_roles") or [])
    use_ce = bool(ce.get("enabled")) and role not in set(ce.get("skip_roles") or [])
    return use_llm, use_ce


def head_size(s, use_llm, use_ce, top_k):
    """재정렬할 상위 후보 수 (형제 해소 전)"""
    lr, ce = s["llm_rerank"], s.get("ce_rerank") or {}
    n = max(top_k, int(lr.get("top_n", 12)) + int(lr.get("add_siblings", 0))) if use_llm else top_k
    if use_ce:
        n = max(n, int(ce.get("top_n", 20)))
    return n


def gate_check(engine, ids, final, gate):
    """LLM 재정렬을 부를까 — 1·2위가 경합할 때만: 점수 비 ≥ ratio, 또는 (same_group) 같은 형제 무리·같은 값 묶음
    → (부를까, 안 부를 때 메모)"""
    if len(ids) < 2:
        return False, "건너뜀 (후보 하나)"
    a, b = (float(final[engine._pos[t]]) for t in ids[:2])
    hi, lo = max(a, b), min(a, b)               # 형제 해소로 순서가 바뀌었을 수 있음 — 비는 늘 ≤ 1
    ratio = lo / hi if hi > 0 else 1.0
    if ratio >= float(gate.get("ratio", 1.01)):
        return True, None
    if gate.get("same_group"):
        g = getattr(engine.sib, "of", {}) or {}
        if g.get(ids[0]) and g.get(ids[0]) == g.get(ids[1]):
            return True, None
        k = (engine.concept_of or {}).get(ids[0])
        if k is not None and k == (engine.concept_of or {}).get(ids[1]):
            return True, None
    return False, f"건너뜀 (1·2위 점수 비 {ratio:.2f} — 경합 아님)"


def gate(engine, ids, final, use_llm):
    """llm_rerank.gate 가 있으면 경합할 때만 LLM → (use_llm, 메모)"""
    g = engine.s["llm_rerank"].get("gate")
    if use_llm and g:
        return engine._rerank_gate(ids, final, g)
    return use_llm, None


def with_extras(engine, ids, top_n, extra, final, extra_concept=0):
    """상위 5개 안의 무리마다 빠진 형제(모두 extra 개까지), 다음 같은 개념(같은 값을 주는 표, extra_concept 개까지)을
    상위 top_n '뒤' 에 붙임 — 앞 순위는 그대로 두고 LLM 이 나란히 보고 고르게. 계수가 0 인 표는 빼고"""
    head, extras = list(ids[:top_n]), []

    def take(t):
        if t not in head and t not in extras and final[engine._pos[t]] > 0:
            extras.append(t)
            return True
        return False
    added = 0
    for tid in head[:5]:
        for t in engine.sib.siblings(tid):
            if added >= extra:
                break
            added += take(t)
    added = 0
    for tid in head[:5]:
        k = engine.concept_of.get(tid)
        if k is None:
            continue
        for t in sorted(engine.concepts[k], key=lambda x: -final[engine._pos[x]]):
            if added >= extra_concept:
                break
            added += take(t)
    return head + extras + [t for t in ids[top_n:] if t not in extras]


def widen(engine, ids, final, use_llm, use_ce, n_head, top_k):
    """gate 뒤 후보 수를 다시 정하고, LLM 이면 형제·같은 개념 표를 뒤에 붙임 → (ids, n_head, n_add)"""
    s = engine.s
    lr, ce = s["llm_rerank"], s.get("ce_rerank") or {}
    n_add = int(lr.get("add_siblings", 0)) + (int(s["concepts"].get("add", 0)) if engine.concepts else 0)
    if not use_llm:
        n_head = top_k if not use_ce else max(top_k, int(ce.get("top_n", 20)))
    if use_llm and n_add:  # LLM 이 형제·같은 개념 표를 나란히 보게 상위 top_n 뒤에 붙임
        ids = engine._with_siblings(ids, int(lr.get("top_n", 12)), int(lr.get("add_siblings", 0)), final,
                                    int(s["concepts"].get("add", 0)))
        n_head = max(top_k, int(lr.get("top_n", 12)) + n_add)
    return ids, n_head, n_add


def _resolve_again(engine, hits, qv, sex_text, filters, stage):
    """재정렬 뒤 형제 무리 안의 선택은 좌표 규칙이 마지막으로 (재정렬기는 무리 사이 순서)"""
    by = {h["tbl_id"]: h for h in hits}
    again, more = engine.sib.resolve([h["tbl_id"] for h in hits], qv, sex_text, filters, len(hits), set())
    hits = [dict(by[t], rank=r) for r, t in enumerate(again, 1)]
    for h in hits:
        if h["tbl_id"] in more:
            h["stages"] = {**h.get("stages", {}), stage: more[h["tbl_id"]]}
    return hits


def apply(engine, hits, *, question, query, qv, main_like, role, sex_text, filters, use_llm, use_ce, n_add,
          gate_note=None):
    """재정렬 실행 → (hits, 메모). 교차 인코더 → LLM 순서, 각각 뒤에 형제 규칙"""
    s = engine.s
    lr, sb, ce = s["llm_rerank"], s["siblings"], s.get("ce_rerank") or {}
    note = None
    if use_ce and hits:
        from backend.rag.rerank.ce import rerank as ce_rerank
        hits, note = ce_rerank(question if main_like else query, hits, engine.facets, ce, engine._ce_cards(ce),
                               getattr(engine, "ce_score_fn", None))
        if sb.get("enabled", True):
            hits = _resolve_again(engine, hits, qv, sex_text, filters, "sibling_after_ce")
    if engine.llm and not use_llm:
        note = gate_note or f"건너뜀 (역할 {role})"
    if use_llm and hits:  # 상위 top_n 을 표 구조 요약으로 다시 줄 세움
        from backend.rag.rerank.llm import UNSURE, rerank
        target, context = (question, None) if main_like else (query, question)
        n_rr = len(hits) if n_add else lr.get("top_n", 12)
        okf_notes = None
        if lr.get("okf"):
            from backend.rag.search.okf_terms import rerank_notes
            okf_notes = rerank_notes([h["tbl_id"] for h in hits[:n_rr]], question, query)
        hits, note = rerank(target, qv, hits, engine.facets, n_rr, engine.chat_fn, sib=engine.sib,
                            concept_of=engine.concept_of, context=context, role=role, okf_notes=okf_notes,
                            keep_if_unsure=bool(lr.get("keep_if_unsure")), traits=bool(lr.get("traits")),
                            traits_own_defs=not lr.get("okf"), thinking=lr.get("thinking"),
                            think_tokens=lr.get("think_tokens"), model=lr.get("model") or None,
                            mode=lr.get("mode") or "replace", blend_k=lr.get("blend_k", 5),
                            blend_weight=lr.get("blend_weight", 1.0), base_weight=lr.get("base_weight", 1.0))
        kept = bool(note) and note.endswith(UNSURE)
        # 불확실 → 원래 순서 그대로 (형제 규칙을 다시 돌리면 top_n 뒤에 끼운 형제가 정답 자리를 차지 — 11/24 keep 버그)
        if sb.get("enabled", True) and not kept:
            hits = _resolve_again(engine, hits, qv, sex_text, filters, "sibling_after_llm")
    return hits, note
