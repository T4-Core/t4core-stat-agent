"""
②의 ViewSet → 모듈 2 → 3 → 5 → 6 연결

  ViewSet (POST /api/v1/rag/views 응답 · /chat 의 views)
    ─▶ 모듈 2  chart_decision   하위 질문마다 차트 유형·measure (규칙 + 선택적 HCX)
    ─▶ 모듈 3  chart_calculate  계산 계획(HCX) → 계산 → 차트 내용 구성·검증
    ─▶ 모듈 5  draw_chart       차트 그림 (plotly, 선택)
    ─▶ 모듈 6  answer_compose   답변 문장(HCX) · 근거 표 · 주의사항

검색·View 쪽과 모듈 2·3 의 약속을 여기서 맞춘다 (모듈 코드는 건드리지 않음)
  · View 입력: 충돌 선택이 끝난 카드(ViewSet.records)만 남긴다. 모듈 2·3 은 단위마다 순위가 가장 높은 View 를 쓰므로,
    선택에서 빠진 표가 다시 쓰이지 않게 하고, 선택으로 다시 만든 카드는 그 단위의 View 로 넣는다.
  · 역할 단위(분모·조건, query_analyzer/roles.py): 검색을 위한 단위이지 따로 답할 질문이 아니다.
    모듈 2·3 에 넘기는 질문에서는 빼고, 그 단위의 View 는 다른 모든 세트(view_ids)에 붙인다.
    모듈 3 은 세트 밖 View 를 분모로 쓰면 비중 계산을 보류하므로, 붙이지 않으면 분모 표를 찾아 놓고도 쓰지 못한다.
  · [NEW 12-04] 같은 차트 합치기 (merge_same_charts): 결과 판정 뒤 · 모듈 5 앞에서, 그려질 내용이 똑같은 차트는 하나만 남긴다.
"""
import copy
import json
from typing import Any, Callable

from backend.schemas.chart import ChartContent, ChartRequest, Module3Output, Module3Request
from backend.schemas.query import QueryBundle, RoleLink
from backend.schemas.record import Record

ROLE_KEY = "역할"


def _role(f):
    return (f or {}).get(ROLE_KEY) if isinstance(f, dict) else None


def view_input_of(vs: dict[str, Any]) -> dict[str, Any]:
    """ViewSet → 모듈 2 입력 {query_id, original, units[].views[]}. records 가 있으면 선택된 카드만 남긴다"""
    keep = {r["id"]: r for r in vs.get("records") or []} if vs.get("records") is not None else None
    units = []
    for u in vs.get("units") or []:
        views = [dict(v) for v in u.get("views") or []]
        if keep is not None and "conflict" in u:            # ViewSet(충돌 판정 결과)일 때만 거른다
            have = {v["record"]["id"] for v in views}
            views = [v for v in views if v["record"]["id"] in keep]
            for rec in (u.get("selected") or {}).get("records") or []:   # 선택으로 다시 만든 카드
                if rec["id"] not in have and rec["id"] in keep:
                    rank = ((rec.get("match") or {}).get("rank")) or 99
                    views.append({"record": rec, "notes": [], "rank": rank,
                                  "tbl_id": (rec.get("source") or {}).get("tbl_id", "")})
        units.append({**{k: u.get(k) for k in ("unit_id", "query", "filters", "candidates", "notes")},
                      "candidates": u.get("candidates") or [], "notes": u.get("notes") or [], "views": views})
    return {"query_id": vs.get("query_id"), "original": vs.get("original"), "filters": vs.get("filters"), "units": units}


def split_roles_linked(bundle: dict[str, Any], view_input: dict[str, Any]):
    """역할 단위를 질문에서 뺀다 → (모듈용 bundle, 모듈용 view_input, 역할 단위의 View 들, RoleLink 목록)
    [NEW 11-20] RoleLink: 뺀 단위가 어느 본 질문을 지원하는지. 뺀 뒤에는 모듈 6 이 보조 결과를 가려낼 방법이 없어 여기서 남긴다"""
    subs, sfs = list(bundle.get("sub_questions") or []), list(bundle.get("sub_filters") or [])
    roles = [i for i in range(len(subs)) if i < len(sfs) and _role(sfs[i])]
    if not roles:
        return bundle, view_input, [], []
    qid = bundle.get("query_id")
    role_units = {f"{qid}-{i + 1}" for i in roles}
    keep = [i for i in range(len(subs)) if i not in roles]
    if keep != list(range(len(keep))):      # 역할 단위는 add_role_units 가 맨 뒤에 붙인다 — 아니면 ID 가 어긋나므로 그대로 둔다
        return bundle, view_input, [], []
    b = {**bundle, "sub_questions": [subs[i] for i in keep], "sub_filters": [sfs[i] for i in keep] if sfs else sfs}
    units = [u for u in view_input["units"] if u.get("unit_id") not in role_units]
    by_unit = {u.get("unit_id"): u for u in view_input["units"]}
    extra = [min(u["views"], key=lambda v: v["rank"]) for u in view_input["units"]
             if u.get("unit_id") in role_units and u.get("views")]
    if not b["sub_questions"]:              # 역할 단위뿐이면 (그럴 일은 없지만) 손대지 않는다
        return bundle, view_input, [], []
    main_ids = [f"{qid}-{i + 1}" for i in keep]
    links = []
    for i in roles:
        u = by_unit.get(f"{qid}-{i + 1}") or {}
        best = min(u["views"], key=lambda v: v["rank"]) if u.get("views") else None
        links.append(RoleLink(unit_id=f"{qid}-{i + 1}", role=_role(sfs[i]), term=str(subs[i]), supports=list(main_ids),
                              record_ids=[best["record"]["id"]] if best else []))
    return b, {**view_input, "units": units}, extra, links


def split_roles(bundle: dict[str, Any], view_input: dict[str, Any]):
    """역할 단위를 질문에서 뺀다 → (모듈용 bundle, 모듈용 view_input, 역할 단위의 View 들). RoleLink 가 필요하면 split_roles_linked"""
    return split_roles_linked(bundle, view_input)[:3]


def decide_charts(bundle: QueryBundle, view_input: dict[str, Any], use_llm: bool = True) -> dict[str, Any]:
    """모듈 2 실행 + 모듈 3 입력으로 바꾸기 → {charts, errors, records, chart_plan} (POST /api/v1/chart/decide 와 같음)"""
    from backend.agent.chart_calculate.from_module2 import records_of, skipped_sets, to_chart_requests, unknown_view_ids
    from backend.agent.chart_decision import run_chart_decision
    out = run_chart_decision(bundle.model_dump(mode="json", by_alias=True), view_input, use_llm=use_llm)
    plan, errors = out["chart_plan"], list(out["errors"])
    if view_input.get("query_id") and bundle.query_id != view_input.get("query_id"):
        # 모듈 3 은 '{QueryBundle.query_id}-{순번}' 으로 하위 질문을 찾는다 → 다르면 시점·지역 같은 고정 조건이 적용되지 않는다
        errors.append({"reason": f"QueryBundle.query_id({bundle.query_id}) 와 View 의 query_id"
                                 f"({view_input.get('query_id')}) 가 달라 모듈 3 이 하위 질문을 찾지 못할 수 있음"})
    charts = to_chart_requests(plan or {}, bundle)
    records = records_of(view_input)
    errors += unknown_view_ids(charts, records)
    charts += skipped_sets(out["errors"], bundle, charts, view_input)
    # [NEW 12-01] filtered_views: 모듈 3 은 쓰지 않는다 (확인용 · run_modules 가 filtered_views_summary 로 줄여 응답에 넣는다)
    return {"charts": charts, "errors": errors, "records": records, "chart_plan": plan,
            "filtered_views": out.get("filtered_views")}


FILTERED_MAX_ROWS = 200      # [NEW 12-01] 응답에 넣는 하위 질문별 남은 행 수 상한 (거르기 전 원본 행은 records 에 있다)


def filtered_views_summary(bundle, view_input: dict[str, Any], filtered_views=None) -> list[dict[str, Any]]:
    """[NEW 12-01] 모듈 2 가 하위 질문마다 View 를 거른 결과 → 관리자 화면 '모듈 2 중간 결과' 용 (모듈 3 은 쓰지 않는다)
    하위 질문마다 {chart_id · sub_question_id · 하위 질문 · View · 거르기 전 → 후 행 수 · filter_info · 남은 행(앞 FILTERED_MAX_ROWS 행)}.
    모듈 2 의 filtered_views 를 그대로 쓴다. 0행이라 모듈 2 가 출력에서 뺀 하위 질문은 같은 함수(filter_view)로 다시 걸러
    어느 슬롯에서 0행이 됐는지 보여준다 (규칙만 · HCX 없음). 짝 · View 가 없는 하위 질문은 note 만 남긴다"""
    import copy

    from backend.agent.chart_decision.chart_decision_module.chart_type_loader import slim_query_bundle, slim_view_input
    from backend.agent.chart_decision.chart_decision_module.chart_type_matcher import match_units
    from backend.agent.chart_decision.chart_decision_module.chart_type_view_filter import filter_view
    try:
        qb = slim_query_bundle(bundle.model_dump(mode="json", by_alias=True) if hasattr(bundle, "model_dump") else dict(bundle))
        matches, missing = match_units(qb, slim_view_input(copy.deepcopy(view_input)))   # 모듈 2 와 같은 순서로 짝짓기
        done = {}
        for fv in filtered_views or []:
            fv = fv.model_dump(mode="json", by_alias=True) if hasattr(fv, "model_dump") else fv
            if rid := ((fv or {}).get("record") or {}).get("id"):
                done[rid] = fv
        out = []
        for m in matches:
            view, rid = m["view"], m["view"]["record"]["id"]
            fv = done.get(rid) or filter_view(view, m["sub_filter"], qb["filters"])
            table = fv["record"]["table"]
            rows = list(table.get("rows") or [])
            note = None
            if not rows:
                note = "필터 결과 0행 → 모듈 2 가 이 하위 질문을 건너뜀 (차트 없음)"
            elif rid not in done:
                note = "모듈 2 출력에 없는 View (QA 가 뺐을 수 있음) — 같은 규칙으로 다시 거른 결과"
            out.append({"chart_id": m["chart_id"], "sub_question_id": m["sub_question_id"], "sub_question": m["sub_question"],
                        "record_id": rid, "tbl_id": view.get("tbl_id"),
                        "rows_before": len(view["record"]["table"].get("rows") or []), "rows_after": len(rows),
                        "filter_info": fv.get("filter_info") or {}, "columns": list(table.get("columns") or []),
                        "rows": rows[:FILTERED_MAX_ROWS], "truncated": len(rows) > FILTERED_MAX_ROWS, "note": note})
        return out + [{"sub_question": e.get("sub_question"), "note": e.get("reason")} for e in missing]
    except Exception as e:  # noqa: BLE001  (확인용 값이라 실패해도 답변은 낸다)
        return [{"note": f"필터링 결과를 만들지 못함: {e.__class__.__name__}: {str(e)[:150]}"}]


# ── [NEW 12-04] 같은 차트 합치기 (결과 판정 뒤 · 모듈 5 앞) ──────────────────
MERGE_TAG = "[같은 차트 합침]"


def _cell_key(v):
    """값 비교용 칸 값. 숫자는 정수 · 실수 구분 없이 (46 = 46.0), 목록 · dict 칸은 글자로 바꿔 비교한다"""
    if v is None or isinstance(v, (bool, str)):
        return v
    if isinstance(v, (int, float)):
        return round(float(v), 9)
    return json.dumps(v, ensure_ascii=False, sort_keys=True, default=str)


def _drawn_key(c: ChartContent) -> tuple:
    """차트에 그려지는 것: 차트 종류 · 계산 종류 · 열 · 축 역할(encoding) · 모든 줄의 값 (줄 순서 포함).
    제목 · 출처 번호(record_ids) · 경고 · 표시 옵션은 보지 않는다 — 두 하위 질문이 같은 표의 같은 줄을 각자 가져오면 출처 번호만 다르다"""
    return (c.chart_type, c.measure, tuple(c.columns), tuple(sorted(c.encoding.items())),
            tuple(tuple(_cell_key(v) for v in row) for row in c.rows))


def _union(lists) -> list:
    return list(dict.fromkeys(x for xs in lists for x in xs or []))


def merge_same_charts(charts: list[ChartRequest], m3: Module3Output, plan: dict | None = None):
    """[NEW 12-04] 그려질 내용이 똑같은 차트는 하나만 남긴다 → (charts, m3, 모듈 5 에 넘길 plan, 메모)
    왜: 질의 분석이 한 질문을 하위 질문 둘로 나눴는데 두 하위 질문이 같은 표의 같은 줄을 가져오면
        (예: '2025년에 경기도에서 아내가 죽고 재혼한 남자 중 75세 이상의 비율은?' → '…혼인건수' · '…재혼'),
        모듈 2 가 하위 질문마다 차트를 만들어 똑같은 그래프가 두 번 나왔다.
    합치는 조건: 모듈 2 가 계획한 차트끼리, 차트 종류 · 계산 종류 · 열 · 축 역할 · 모든 줄의 값이 같다 (제목 · 출처 번호는 보지 않는다).
        비중 차트에 딸린 원래 수치 차트(options.source_of)가 있으면 그것까지 같아야 한다 (뺄 때 함께 뺀다).
    합치지 않는 차트: 사용자가 차트를 지정한 요청(request) · 겹쳐 그리기(overlays)에 든 차트 · 2차 결과 차트(stage2)
    남는 차트(앞의 것)가 뺀 차트의 하위 질문 · View · 모듈 2 경고를 함께 맡는다.
    계산 결과(calc_results) · 보류 기록은 그대로 둔다 (답변 · 근거 표의 같은 줄은 모듈 6 tables.py 가 정리한다).
    plan(모듈 2 출력)은 사본을 고쳐 모듈 5 에 넘긴다 — 응답의 chart_plan 은 모듈 2 가 낸 그대로 둔다 (관리자 화면 '모듈 2').
    합칠 것이 없으면 받은 값을 그대로 돌려준다"""
    asked = {c.chart_id: c for c in charts}
    overlaid = {cid for o in (plan or {}).get("overlays") or [] for cid in o.get("charts") or []}
    sources = {(c.options or {}).get("source_of"): c for c in m3.chart_contents if (c.options or {}).get("source_of")}
    first: dict[tuple, str] = {}
    into: dict[str, str] = {}                       # 뺄 차트 → 남길 차트
    for c in m3.chart_contents:
        cid, opts = c.chart_id, c.options or {}
        req = asked.get(cid)
        if req is None or req.request is not None or cid in overlaid or opts.get("stage2") or opts.get("source_of"):
            continue
        key = (_drawn_key(c), _drawn_key(sources[cid]) if cid in sources else None)
        if key in first:
            into[cid] = first[key]
        else:
            first[key] = cid
    if not into:
        return charts, m3, plan, []
    group = {k: [k, *(d for d, kk in into.items() if kk == k)] for k in dict.fromkeys(into.values())}

    def merged(k: str, attr: str) -> list:
        return _union(getattr(asked[cid], attr) for cid in group[k])

    new_charts = [c.model_copy(update={"sub_question_ids": merged(c.chart_id, "sub_question_ids"),
                                       "view_ids": merged(c.chart_id, "view_ids"),
                                       "m2_warnings": merged(c.chart_id, "m2_warnings")}) if c.chart_id in group else c
                  for c in charts if c.chart_id not in into]
    subs = {k: merged(k, "sub_question_ids") for k in group}
    notes = [f"{MERGE_TAG} {d} → {k}: 차트 종류 · 값이 같아 하나만 그림 ({k} 가 하위 질문 {' · '.join(subs[k])} 를 함께 맡음)"
             for d, k in into.items()]
    out = m3.model_copy(deep=True)
    out.chart_contents = [c for c in out.chart_contents
                          if c.chart_id not in into and (c.options or {}).get("source_of") not in into]
    out.chart_plan.plans = [p for p in out.chart_plan.plans if p.chart_id not in into]
    for p in out.chart_plan.plans:
        if p.chart_id in group:
            p.sub_question_ids = list(subs[p.chart_id])
    out.validation = {k: v for k, v in out.validation.items() if k not in into}
    out.chart_plan.notes = [*out.chart_plan.notes, *notes]
    draw_plan = plan
    if plan is not None:
        draw_plan = copy.deepcopy(plan)
        by_id = {c.get("chart_id"): c for c in (plan.get("charts") or [])}
        kept = []
        for c in draw_plan.get("charts") or []:
            cid = c.get("chart_id")
            if cid in into:
                continue
            if cid in group:
                members = [by_id[x] for x in group[cid] if x in by_id]
                c["sub_question_ids"] = _union(m.get("sub_question_ids") for m in members)
                c["view_ids"] = _union(m.get("view_ids") for m in members)
                if any(m.get("warnings") for m in members):
                    c["warnings"] = _union(m.get("warnings") for m in members)
            kept.append(c)
        draw_plan["charts"] = kept
    return new_charts, out, draw_plan, notes


def _figure_json(fig):
    try:
        return json.loads(fig.to_json()) if fig is not None else None
    except Exception:  # noqa: BLE001
        return None


def _draw(plan, m3: Module3Output, notes: list[str], errors: list[str] | None = None):
    """errors: [NEW 11-20 KOS-41] 모듈 5 예외 요약을 담는다. drawn=[] 만으로는 '그림을 안 그림'과 '그리다 실패'를 구분할 수 없다"""
    try:
        from backend.agent.draw_chart import run_module5
        out = run_module5(chart_plan=plan or {"query_id": m3.query_id, "charts": []}, module3_output=m3, save=False)
    except Exception as e:  # noqa: BLE001  (그림이 실패해도 답변은 낸다)
        notes.append(f"모듈 5 실패: {e.__class__.__name__}: {str(e)[:200]}")
        if errors is not None:
            errors.append(f"{e.__class__.__name__}: {str(e)[:200]}")
        return []
    return [{"chart_id": r.chart_id, "chart_type": r.chart_type, "status": r.status, "title": r.title,
             "reason": r.reason, "warnings": list(r.warnings), "merged_from": list(r.merged_from),
             "figure": _figure_json(r.figure)} for r in out.get("results") or []]


def run_modules(vs: dict[str, Any], use_llm_chart: bool = True, draw: bool = True, max_rows: int = 50,
                decision=None, chat: Callable[..., Any] | None = None) -> dict[str, Any]:
    """ViewSet(status=ok) → {charts, chart_errors, chart_plan, module3, drawn, answer, notes, …, filtered_views}
    chat = core.llm.chat 과 같은 모양 (모듈 3·6). decision 을 주면 모듈 3 은 HCX 를 부르지 않는다"""
    from backend.agent import switches
    from backend.agent.answer_compose.pipeline import run_module6
    from backend.agent.chart_calculate.pipeline import run_module3
    from backend.schemas.answer import Module6Request
    notes: list[str] = [switches.summary()]       # [NEW 12-01] 어느 분기(모델 · 프롬프트 · View 신뢰)로 돌린 결과인지
    vb = dict(vs.get("view_bundle") or {})
    vb.setdefault("query_id", vs.get("query_id"))
    vb.setdefault("original", vs.get("original") or "")
    vb, view_input, role_views, role_links = split_roles_linked(vb, view_input_of(vs))
    bundle = QueryBundle.model_validate(vb)
    d = decide_charts(bundle, view_input, use_llm=use_llm_chart)
    charts: list[ChartRequest] = d["charts"]
    records: list[Record] = list(d["records"])
    if role_views:
        have = {r.id for r in records}
        extra_ids = [v["record"]["id"] for v in role_views]
        records += [Record.model_validate(v["record"]) for v in role_views if v["record"]["id"] not in have]
        for c in charts:
            if c.view_ids:
                c.view_ids = list(dict.fromkeys([*c.view_ids, *extra_ids]))
        notes.append(f"역할 단위(분모·조건)의 View 를 세트에 붙임: {extra_ids}")
    m3 = run_module3(Module3Request(records=records, query_bundle=bundle, charts=charts, role_links=role_links), decision=decision, chat=chat)
    # [NEW 12-03] 결과 판정 (answer_compose/review.py): 같은 자료인데 '찾지 못했어요' 로 표시된 참고 표시를 풀고,
    #   질문과 무관한 결과는 답변에서 뺀다. 차트 제목 '(참고)' 도 고쳐야 해서 모듈 5 앞에서 한다
    from backend.agent.answer_compose.review import answer_results, run_review
    m3, review = run_review(bundle, m3, charts=charts, chat=chat, records=records)
    notes += review.notes
    # [NEW 12-04] 그려질 내용이 똑같은 차트는 하나만 (QA 경로 qa_nodes.review 와 같은 자리 · 같은 함수).
    #   응답의 charts 는 합친 것, chart_plan 은 모듈 2 가 낸 그대로 (모듈 5 에는 합친 사본을 넘긴다)
    charts, m3, draw_plan, merged = merge_same_charts(charts, m3, d["chart_plan"])
    notes += merged
    draw_errors: list[str] = []
    drawn = _draw(draw_plan, m3, notes, draw_errors) if draw and m3.chart_contents else []
    # [NEW 11-20 KOS-41] 차트 지정 요청의 최종 결과와 안내 (QA 경로와 같은 함수). 모듈 6 은 차트 상태를 말하지 않는다
    from backend.agent.chart_notice import finalize_chart_request
    chart_status = finalize_chart_request(charts, m3, drawn, draw=draw, error=draw_errors[0] if draw_errors else None)
    m6 = run_module6(Module6Request(query_bundle=bundle, records=records, calc_results=answer_results(m3.calc_results, review),
                                    displays=m3.displays, answer_steps=m3.chart_plan.answer_steps,
                                    plan_warnings=m3.chart_plan.warnings, withheld=m3.chart_plan.withheld, role_links=role_links,
                                    max_rows=max_rows), chat=chat)
    return {"charts": [c.model_dump(mode="json") for c in charts], "chart_errors": d["errors"],
            "chart_plan": d["chart_plan"], "records": [r.model_dump(mode="json") for r in records],
            "module3": m3.model_dump(mode="json"), "drawn": drawn, "answer": m6.model_dump(mode="json"), "notes": notes,
            **chart_status,
            "filtered_views": filtered_views_summary(bundle, view_input, d.get("filtered_views"))}   # [NEW 12-01] 관리자 화면용


def as_answer_result(mods: dict[str, Any]) -> dict[str, Any]:
    """모듈 6 출력 → 예전 /chat result 모양 (AnswerResult). 화면이 바뀌지 않게 같은 칸에 넣는다"""
    a = mods["answer"]
    by_id = {r["id"]: r for r in mods["records"]}
    used = list(dict.fromkeys(rid for t in a["tables"] for rid in t.get("record_ids") or []))
    urls = [u for rid in used if (u := (by_id.get(rid, {}).get("source") or {}).get("kosis_url"))]
    return {"answer": a["answer"], "summary": "", "key_points": [], "insufficient": a["insufficient"],
            "unverified_numbers": [], "used_ids": used, "chart_id": None, "chart": None,
            "sources": list(dict.fromkeys(urls)), "caveats": [c["text"] for c in a["caveats"]],
            "calculations": mods["module3"]["calc_results"]}
