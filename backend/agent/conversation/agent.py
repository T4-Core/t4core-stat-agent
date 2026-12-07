"""[NEW] 멀티턴 대화 Agent 조립 (KOS-63)

  handle(body, token) → ChatResponse 모양 dict + conversation(ConversationInfo)

  ⓪ 요청 등록 (Redis: 접근 토큰 · rev · pending_id · chat_id 재전송 판정 / 로컬: 서명 context 검증)
  ① 같은 턴 이어가기(confirm · compare · view_selections · selections) 또는 새 메시지 판별(규칙 → HCX → 검증)
  ② NEW | REFILTER | RECHART | CLARIFY 실행 (actions.py)
  ③ 성공이면 last_ok 승격 + pending 삭제, 확인 대기면 pending 교체, 실패면 둘 다 유지 → 요청 결과와 함께 한 번에 확정
"""
from __future__ import annotations

import time

from backend.agent.conversation import actions, progress, refs, rules
from backend.agent.conversation.plan_llm import Budget, classify_llm
from backend.agent.conversation.state import promotable, turn_state_from
from backend.agent.conversation.store import (ContextStore, RedisStore, Snapshot, StoreError, _size, body_hash, get_store,
                                              history_limit, history_max_bytes, reference_enabled, state_max)
from backend.agent.conversation.validate import (exclusion_not_applied, explain_codes, is_deterministic, unexplained,
                                                 validate)
from backend.schemas.chat import ChatResponse
from backend.schemas.conversation import (ChartRequestNorm, ClarifyInfo, ConversationChatRequest, ConversationInfo,
                                          RefSpec, SlotChange, TurnPlan)

_UNSET = object()


def _need_pending(ctx, kind):
    p = ctx.pending
    if not p or p.get("kind") != kind:
        raise StoreError(f"이어갈 확인 대기({kind})가 없습니다.", 409)
    return p


def _previous_views(ctx):
    prev = ctx.latest_response or ctx.body.previous
    if not prev or not prev.get("views"):
        raise StoreError("표 선택을 이어갈 직전 응답이 없습니다.", 409)
    return prev


def _cancel(ctx, question):
    out = {"question": question, "status": "ok", "analysis": None, "views": None, "records": [],
           "result": {"answer": "요청을 취소했어요. 이어서 질문해 주세요.", "summary": "", "key_points": [],
                      "insufficient": False, "unverified_numbers": [], "used_ids": [], "chart_id": None, "chart": None,
                      "sources": [], "caveats": [], "calculations": []},
           "notes": [], "timings": {}, "saved": None}
    r = actions.TurnResult(out, TurnPlan(action="CLARIFY", by="confirm", reason="취소"),
                           (ctx.last_ok or {}).get("completed_question") or question, skipped=["all"])
    r.clear_pending = True
    return r


def _run_reference(ctx: actions.Ctx, plan: TurnPlan, q: str):
    return actions.compute(ctx, plan, q) if plan.action == "COMPUTE" else actions.rephrase(ctx, plan, q)


def _route(ctx: actions.Ctx):
    b, q = ctx.body, ctx.body.question
    if b.confirm:
        p = _need_pending(ctx, "choice")
        spec = ((p.get("resume") or {}).get("choices") or {}).get(b.confirm.choice)
        if b.confirm.choice in {"cancel", "no"}:
            return _cancel(ctx, q), None
        if spec is None:
            raise StoreError("실행할 수 없는 확인 선택입니다. 질문을 다시 입력해 주세요.", 409)
        if spec["action"] == "REFILTER":
            plan = TurnPlan.model_validate(spec["plan"]).model_copy(update={"by": "confirm"})
            return actions.refilter(ctx, plan, p["question"]), None
        if spec["action"] == "COMPUTE":
            # 후보 선택으로 재개 — 서버가 pending 에 보관한 허용 목록의 fact ID 만, 지금도 이력에 있는 값만 쓴다
            plan = TurnPlan(action="COMPUTE", by="confirm", refs=RefSpec.model_validate(spec["refs"]))
            picked = refs.pick_from_history(spec.get("fact_ids") or [], ctx.history)
            if picked is None:       # 선택지를 만든 뒤 이력이 바뀌어 값이 사라짐
                return actions._ref_clarify(ctx, plan, p["question"], actions.RefError("STALE_FACT")), None
            return actions.compute(ctx, plan, p["question"], picked=picked), None
        if spec["action"] == "RECHART":
            from backend.agent.conversation.chart_norm import phrase_of
            plan = TurnPlan(action="RECHART", by="confirm", chart=ChartRequestNorm(
                target=spec["target"], phrase=phrase_of(spec["target"]) or spec["target"]))
            return actions.rechart(ctx, plan, p["question"]), None
        return actions.new(ctx, TurnPlan(action="NEW", by="confirm"), p["question"], spec["question"]), None
    if b.compare:
        _need_pending(ctx, "selection")
        prev = _previous_views(ctx)
        results = [actions.continue_selection(ctx, [s.model_dump()], prev) for s in b.compare]
        first = next((r for r in results if promotable(r.out)[0]), results[0])
        summary = [{"selection": s.model_dump(), "status": r.out.get("status"), "result": r.out.get("result"),
                    "records": [x.get("id") for x in r.out.get("records") or []], "base": r is first}
                   for s, r in zip(b.compare, results)]
        return first, summary
    if b.view_selections:
        _need_pending(ctx, "selection")
        return actions.continue_selection(ctx, [s.model_dump() for s in b.view_selections], _previous_views(ctx)), None
    if b.selections:
        _need_pending(ctx, "slot")
        return actions.continue_slot(ctx, b.selections), None

    if ctx.history and reference_enabled():
        # 직전 답변·수치를 가리키는 요청(R6·R7) — 일반 판별 전에 참조 문맥을 정한다. 새 조건이 필요한 요청은 아래 기존 판별로 간다
        rplan, rparsed = rules.classify_reference(q, True)
        if rplan is not None:
            errs = validate(rplan, rparsed.residual, ctx.last_ok, q, history=ctx.history)
            if errs:
                return actions._ref_clarify(ctx, rplan, q, actions.RefError(errs[0].split(":", 1)[0])), None
            return _run_reference(ctx, rplan, q), None

    plan, parsed = rules.classify(q, ctx.last_ok, ctx.pending, today=b.today)
    if plan is not None and plan.rule == "P0":
        surf = {s: [x.text for x in parsed.surfaces if x.slot == s] for s in plan.changed_slots}
        return actions.continue_slot(ctx, {k: v.values for k, v in plan.changed_slots.items()}, surf), None
    if plan is not None and plan.rule == "P1":          # 확인 대기 중 제외 표현 (KOS-65): 대기 질문의 상태에서만 뺀다
        if plan.action == "CLARIFY":                     # 연산을 정할 수 없으면 대기 상태를 그대로 두고 확인
            return actions.hold_pending(ctx, plan, plan.clarify.question), None
        return actions.continue_pending_removal(ctx, plan, parsed), None
    if plan is not None and plan.action == "CLARIFY" and plan.by == "rule":
        return actions.clarify(ctx, plan, q), None        # 제외 표현의 연산을 정할 수 없음 → 조회 없이 확인 질문
    if plan is not None:
        errs = validate(plan, parsed.residual, ctx.last_ok, q, exclusions=parsed.exclusions)
        if is_deterministic(errs):                       # 제거 대상 없음·빈 결과 등 — HCX 를 부르지 않고 이유를 알린다
            plan = plan.model_copy(update={"action": "CLARIFY", "clarify": ClarifyInfo(
                kind="choice", question=explain_codes(errs), reason=",".join(errs))})
            return actions.clarify(ctx, plan, q), None
        if errs:
            plan = None
    if plan is None:
        if (axis := actions.axis_addition(ctx.last_ok, parsed)) is not None:
            completed, state = axis
            plan = TurnPlan(action="NEW", by="rule", rule="R4", reason="분류 축 추가 (직전 비교축 유지)")
            return actions.new(ctx, plan, q, completed, analysis_state=state), None
        completed = actions.population_age_share_question(ctx.last_ok, parsed)
        if completed is not None:
            plan = TurnPlan(action="NEW", by="rule", reason="인구 구성비의 분류 축을 성별에서 연령으로 변경")
            return actions.new(ctx, plan, q, completed), None
        use_history = ctx.history if reference_enabled() else None
        plan, _ = classify_llm(q, ctx.last_ok, ctx.pending,
                               lambda pl: validate(pl, parsed.residual, ctx.last_ok, q, exclusions=parsed.exclusions,
                                                   history=use_history),
                               ctx.budget, ctx.chat_fn, history=use_history)
        if plan.answers_pending and ctx.pending and ctx.pending.get("kind") == "slot" and plan.changed_slots:
            if any(ch.op == "remove" for ch in plan.changed_slots.values()):
                # remove 의 values 는 채울 값이 아니라 뺄 값이다. 모델이 낸 제거도 규칙(P1)과 같은 서버 대조를 거친다
                return actions.continue_pending_removal(ctx, plan, parsed), None
            if not unexplained(plan, parsed.residual):
                return actions.continue_slot(ctx, {k: v.values for k, v in plan.changed_slots.items()}), None
            # 새 지표 등 설명되지 않은 표현이 남으면 보충 답변이 아니다 — 대기 상태를 바꾸지 않고 판별 결과(plan.action)대로.
            # 단, 확인된 제외 표현을 완성 질문에 반영하지 않은 NEW 는 제외를 잃으므로 실행하지 않고 확인한다
            if plan.action == "NEW" and parsed.exclusions and exclusion_not_applied(plan.completed_question, parsed.exclusions):
                return actions.hold_pending(ctx, plan, explain_codes(["UNEXPLAINED_TOKEN"])), None
    if plan.action in ("COMPUTE", "REPHRASE"):
        return _run_reference(ctx, plan, q), None
    if plan.action == "REFILTER":
        return actions.refilter(ctx, plan, q), None
    if plan.action == "RECHART":
        return actions.rechart(ctx, plan, q), None
    if plan.action == "CLARIFY":
        choices = {"new": {"action": "NEW", "question": q}}
        candidate = TurnPlan(action="REFILTER", changed_slots=plan.changed_slots or rules.changes_of(parsed))
        if not validate(candidate, parsed.residual, ctx.last_ok):
            choices["refilter"] = {"action": "REFILTER", "plan": candidate.model_dump(mode="json")}
        # Never offer a button without a corresponding executable action.
        info = plan.clarify
        options = [o for o in info.options if o.get("id") in choices]
        if options != info.options:
            plan = plan.model_copy(update={"clarify": info.model_copy(update={
                "options": options, "question": "새 질문으로 볼까요?" if "refilter" not in choices else info.question})})
        return actions.clarify(ctx, plan, q, choices), None
    completed = plan.completed_question
    if plan.rule == "R3" and parsed.lead:
        # A grounded measure-only continuation needs a fresh analysis/search,
        # but keeps the successful period/regions, not the old measure or chart.
        raw = (ctx.last_ok.get("analysis_state") or {}).get("raw_slots") or {}
        inherited = {k: SlotChange(op="replace", values=[str(v) for v in raw[k]])
                     for k in ("시점", "지역") if raw.get(k)}
        if inherited:
            completed = actions._with_slots(q, inherited)
    return actions.new(ctx, plan, q, completed), None


def _classify_summary(res, ctx, body) -> dict:
    plan = res.plan
    if body.confirm or body.selections or body.view_selections or body.compare:
        how = "확인 응답" if body.confirm else "표 비교" if body.compare else "표 선택" if body.view_selections else "되묻기 응답"
        return {"판별": f"같은 턴 이어가기 ({how})", "action": plan.action}
    out = {"action": plan.action, "판별 주체": plan.by, "규칙": plan.rule, "HCX 호출": ctx.budget.used,
           "이유": plan.reason or None}
    if plan.changed_slots:
        out["바뀐 조건"] = {k: f"{v.op} {v.values}" for k, v in plan.changed_slots.items()}
    if plan.chart:
        out["차트 요청"] = f"{plan.chart.phrase} ({plan.chart.target})"
    return {k: v for k, v in out.items() if v not in (None, "", [])}


def handle(body: ConversationChatRequest, session: str, *, store=_UNSET, chat_fn=None) -> dict:
    from backend.db import history
    store = get_store() if store is _UNSET else store
    req = body.model_dump(mode="json")
    rh = body_hash(req)
    cid, chat_id = body.conversation_id, body.chat_id
    pending_id = body.pending_id or (body.confirm.pending_id if body.confirm else None)
    if isinstance(store, RedisStore):
        snap = store.begin(cid, session, chat_id, rh, body.expected_rev, pending_id)
        if snap.replay is not None:
            return snap.replay.get("response") or {}
        if snap.running:
            raise StoreError("같은 요청을 처리하고 있습니다. 잠시 뒤 요청 상태를 조회해 주세요.", 202)
    elif isinstance(store, ContextStore):
        snap = store.open(body.context, cid, session, body.expected_rev, pending_id)
    else:
        snap = Snapshot(mode="single")
    ctx = actions.Ctx(body, snap.last_ok, snap.pending, Budget(), chat_fn, snap.extra.get("latest_response"),
                      history=snap.history if reference_enabled() else [])
    t0 = time.time()
    prog = progress.Progress(chat_id, session, progress.sink_for(store))   # §16 진행 표시 (GET /progress/{chat_id})
    prog.start("classify")
    try:
        with progress.use(prog):
            res, compare = _route(ctx)
    except Exception as e:
        prog.finish("error")
        if isinstance(store, RedisStore):
            store.release(cid, chat_id)
        history.record(chat_id, {k: v for k, v in req.items() if k != "context"}, None,
                       f"{e.__class__.__name__}: {str(e)[:300]}", int((time.time() - t0) * 1000))
        raise

    prog.end("classify", _classify_summary(res, ctx, body))
    prog.start("commit", auto_close=False)
    advance, why = promotable(res.out)
    derived = res.derived if (res.derived and not advance) else None
    last_ok, pending = snap.last_ok, snap.pending
    turn_no = snap.turn_no
    hist = list(snap.history or [])
    if derived:
        # COMPUTE·REPHRASE — 후속 질문 기준(last_ok)은 그대로 두고 이력에만 남긴다
        turn_no += 1
        pending = None
        if reference_enabled():
            hist = refs.push_history(hist, refs.digest_of(
                res.out, turn_no=turn_no, kind="derived", question=body.question,
                completed_question=res.completed_question, action=res.plan.action, analysis_state=None,
                tbl_ids=[], facts=[refs.FactRef.model_validate(f) for f in derived["facts"]],
                results=[refs.ResultRef.model_validate(r) for r in derived["results"]], answer=derived["answer"]),
                history_limit())
    if advance:
        turn_no += 1
        last_ok = turn_state_from(res.out, conversation_id=cid, turn_no=turn_no, question=body.question,
                                  completed_question=res.completed_question, plan=res.plan.model_dump(mode="json"),
                                  recorder_calls=res.recorder_calls, decision=res.decision,
                                  chart_request=res.chart_request)
        if res.analysis_state and not last_ok["analysis_state"]:
            last_ok["analysis_state"] = res.analysis_state
        if res.query_id and not last_ok.get("query_id"):
            last_ok["query_id"] = res.query_id
        pending = None
        if reference_enabled():
            tbls = [t for s_ in last_ok.get("selected") or [] for t in s_.get("tbl_ids") or [] if t]
            hist = refs.push_history(hist, refs.digest_of(
                res.out, turn_no=turn_no, kind="data", question=body.question, completed_question=res.completed_question,
                action=res.plan.action, analysis_state=last_ok.get("analysis_state"), tbl_ids=tbls),
                history_limit())
    elif res.pending is not None:
        pending = res.pending
    elif getattr(res, "clear_pending", False):
        pending = None
    hist = refs.fit_history(hist, _size(last_ok, pending), state_max(), history_max_bytes())
    notes = list(res.notes)
    if not advance and not derived and not res.pending and res.out.get("status") == "ok":
        notes.append(f"후속 질문 기준은 바뀌지 않음: {why}")

    out = ChatResponse.model_validate(res.out).model_dump(mode="json")
    out["notes"] = list(out.get("notes") or []) + [f"[대화] {n}" for n in notes if n]
    info = ConversationInfo(conversation_id=cid, chat_id=chat_id, rev=snap.rev + 1, turn_no=turn_no,
                            action=res.plan.action, by=res.plan.by, rerun=res.rerun, skipped=res.skipped,
                            llm_calls=ctx.budget.used, completed_question=res.completed_question,
                            last_ok_advanced=advance, pending_id=(pending or {}).get("pending_id"),
                            confirm=(pending or {}).get("confirm") if res.pending else None,
                            mode=snap.mode if store is not None else "single", compare=compare, notes=notes,
                            refs=(derived or {}).get("refs") or [], history_turns=len(hist))
    out["conversation"] = info.model_dump(mode="json")
    prog.end("commit", {"후속 질문 기준 갱신": advance, "저장": "확정 중"})
    out["conversation"]["progress"] = prog.view()      # 보관 응답(재전송·다시 열기)에도 단계 기록이 남게 확정 전에 넣음
    if isinstance(store, RedisStore):
        rev, status = store.commit(cid, snap, chat_id, rh, last_ok, pending, out, advance or bool(derived),
                                  question=body.question, history=hist)
    elif isinstance(store, ContextStore):
        signed = store.sign(cid, session, snap.rev + 1, turn_no, last_ok, pending, history=hist)
        rev, status = (snap.rev + 1, "committed") if signed else (snap.rev, "unconfirmed")
        out["conversation"]["context"] = signed
    else:
        rev, status = 0, "unconfirmed"
    out["conversation"].update(rev=rev, commit_status=status)
    prog.end("commit", {"후속 질문 기준 갱신": advance, "확인 대기": (pending or {}).get("kind"), "저장": status,
                        "모드": out["conversation"]["mode"]})
    prog.finish("done")
    out["conversation"]["progress"] = prog.view()
    # 이력 테이블 chat_id 칸 = 질문·답변 하나 (D26). 채팅방은 요청 JSON 의 conversation_id 로 묶어 본다
    history.record(chat_id, {k: v for k, v in req.items() if k != "context"}, out, None, int((time.time() - t0) * 1000))
    return out
