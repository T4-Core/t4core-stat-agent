"""[NEW] 검색 기록 · 고정 표 · 복원 판정 · Decision 재매핑 (KOS-63)

  Recorder(search_fn)       실제 검색 콜백의 unit 키와 후보를 순서대로 기록 (run_query 는 unit="main" | 하위 id 로 부름)
  make_pinned(last_ok)      검색 대신 직전 턴의 확정 표만 후보로 (이전 순위 순서, 자동 선택에서 고르지 않은 표 제외)
  keep_choice(last_ok)      표 충돌이 다시 나면 직전에 고른 표가 든 선택지
  restore_match(last_ok, out) → ("ok", {이전 id: 새 id}) | ("changed", None) | ("failed", 사유)
  remap_decision(decision, id_map)   record_id 를 모두 새 id 로 (차트·답변 operands · 중첩 분모 포함, 특수 참조는 그대로)
"""
from __future__ import annotations

from backend.agent.conversation.state import fingerprint, identity

COMBO_TYPES = {"combo", "scatter", "bubble", "dumbbell"}


class Recorder:
    def __init__(self, inner=None):
        self.inner = inner
        self.calls: list[tuple[str, list[dict]]] = []

    def __call__(self, query, top_k=10, filters=None, question=None, unit="main"):
        if self.inner is None:
            from backend.rag.search import search_fn
            self.inner = search_fn()
        cands = self.inner(query, top_k, filters=filters, question=question, unit=unit)
        self.calls.append((unit, [dict(c) for c in cands]))
        return cands


def make_pinned(last_ok: dict, recorder: Recorder | None = None):
    key_of = {u["unit_id"]: u["search_unit_key"] for u in last_ok.get("units") or []}
    by_key: dict[str, list[dict]] = {}
    for s in last_ok.get("selected") or []:
        if s.get("selected", True):
            by_key.setdefault(key_of.get(s["unit_id"], s["unit_id"]), []).append(s)

    def pinned(query, top_k=10, filters=None, question=None, unit="main"):
        rows = sorted(by_key.get(unit, []), key=lambda s: (s.get("rank") or 99))
        out, seen = [], set()
        for s in rows:
            tbl = s["tbl_ids"][0]
            if tbl in seen:
                continue
            seen.add(tbl)
            out.append({**(s.get("candidate") or {}), "tbl_id": tbl, "rank": len(out) + 1, "pinned": True})
        if recorder is not None:
            recorder.calls.append((unit, [dict(c) for c in out]))
        return out
    return pinned


def keep_choice(last_ok: dict):
    chosen = {t for c in last_ok.get("choices") or [] for t in c.get("option_tbl_ids") or []}

    def on_ambiguous(conf):
        for o in conf.get("options") or []:
            if chosen & set(o.get("tbl_ids") or []):
                return o["option_id"]
        return None
    return on_ambiguous


def restore_match(last_ok: dict, out: dict) -> tuple[str, dict | str | None]:
    vs = out.get("views") or {}
    if out.get("status") not in ("ok",) or not vs.get("records"):
        return "failed", f"View 복원 실패 (status={out.get('status')})"
    if last_ok.get("stitched"):
        return "failed", "이어붙인 표는 복원하지 않음"
    by_rec = {v["record"]["id"]: u for u in vs.get("units") or [] for v in u.get("views") or []}
    new = {}
    for r in vs["records"]:
        u = by_rec.get(r["id"])
        if u is not None:
            new[identity(r, u)] = (r["id"], fingerprint(r))
    id_map, changed = {}, False
    for s in last_ok.get("selected") or []:
        if not s.get("selected", True):
            continue
        hit = new.get(s["identity"])
        if hit is None:
            return "failed", f"표 {s['tbl_ids'][0]} 의 View 를 다시 만들지 못함"
        if hit[1] != s["fingerprint"]:
            changed = True
        id_map[s["record_id"]] = hit[0]
    return ("changed", None) if changed else ("ok", id_map)


def remap_decision(decision, id_map: dict):
    if isinstance(decision, dict):
        out = {}
        for k, v in decision.items():
            if k == "record_id" and isinstance(v, str):
                out[k] = id_map.get(v, v)
            elif k == "chart_type" and v is not None and "chart_id" in decision:
                out[k] = None                           # 새 차트 요청을 적용 (사용자 지정이 우선)
            else:
                out[k] = remap_decision(v, id_map)
        return out
    if isinstance(decision, list):
        return [remap_decision(x, id_map) for x in decision]
    return decision


def _record_ids(d) -> set[str]:
    if isinstance(d, dict):
        return {v for k, v in d.items() if k == "record_id" and isinstance(v, str)} | \
            {x for v in d.values() for x in _record_ids(v)}
    if isinstance(d, list):
        return {x for v in d for x in _record_ids(v)}
    return set()


def decision_compatible(decision: dict | None, plan: dict | None, new_ids: set[str], target: str) -> tuple[bool, str]:
    from backend.agent.chart_calculate.planner import STAGE1_ID
    if not decision:
        return False, "Decision 없음"
    charts = {c.get("chart_id"): c for c in decision.get("charts") or []}
    plan_charts = (plan or {}).get("charts") or []
    if not plan_charts:
        return False, "새 차트 계획 없음"
    for c in plan_charts:
        if c.get("chart_id") not in charts:
            return False, f"차트 {c.get('chart_id')} 의 Decision 없음"
    unknown = _record_ids(decision) - new_ids - {STAGE1_ID}
    if unknown:
        return False, f"대응하지 못한 View: {sorted(unknown)[:3]}"
    if target in COMBO_TYPES and any(len(c.get("operands") or []) < 2 for c in charts.values()):
        return False, f"{target} 은 갈래가 2개 이상 필요"
    if target not in COMBO_TYPES and any(len(c.get("operands") or []) > 1 for c in charts.values()):
        return False, f"{target} 는 갈래 하나"
    return True, ""
