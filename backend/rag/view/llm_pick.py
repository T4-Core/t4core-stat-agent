"""행·열 정의 — 규칙이 약하게 고른 View 만 HCX 가 그 표의 항목·분류 값을 고름

규칙(build.match_level · match_items)이 먼저 고르고, 아래 신호가 하나라도 있을 때만 부름 (gate):
  항목 기본값  맞는 항목이 없어 기본값('일반가구' 전체 등)으로 빠짐
  조건 말 버림  조건·국적·원문표현 말이 고른 칸·표 이름 어디에도 없음 ('함께 쓰는' ↔ '공동사용')
  흔한 말로만  구체적인 대상·지표 말은 안 맞고 '가구'·'인구' 같은 말로만 고름
  지표 없음 · 대상 없음  요청 지표·대상이 이 표에 없다고 본 경우
HCX 는 목록의 짧은 번호(i3 · d1c2)로만 답함 → 목록에 없는 번호·형식 오류·호출 실패면 규칙 결과 그대로.
지역·시점·성별·연령 분류는 보내지 않음 (규칙이 코드로 정확히 맞춤)
"""
import hashlib
import json
import threading
from pathlib import Path

from backend.rag.view.build import GENERIC_STEMS, extra_stems, note, squash, term_stems

VERSION = "v1"                         # 보낼 글·답 형식이 바뀌면 올림 (캐시 키)
OTHER = ("other", "nationality", "cohort")
MAX_VALUES = 100                       # 보낼 값이 이보다 많으면 분류마다 줄여 보냄 (그때는 '없는 조건' 을 믿지 않음)
CUT_KEEP = 40

SYSTEM = """너는 통계표에서 질문에 맞는 칸을 고르는 도우미다.
[항목] 과 [분류] 목록에서 질문이 묻는 값을 앞의 번호로만 고른다.
- 항목: 질문이 묻는 값. 여러 개를 비교·나열하라고 하면 그만큼 고른다.
- 분류: 분류마다 질문이 말한 값. 질문이 그 분류를 말하지 않으면 '계'·'합계' 같은 전체 값.
- 뜻이 같으면 글자가 달라도 같은 값이다 (예: '함께 쓰는' = '공동사용', '화장실 2개' = '화장실시설_2개').
- 질문의 조건에 맞는 값이 목록 어디에도 없으면 비슷한 다른 값으로 대신하지 말고, 그 조건을 '없는조건' 에 적는다.
JSON 으로만 답한다: {"항목": ["i2"], "분류값": ["d1c1"], "없는조건": [], "근거": "짧게"}"""
SCHEMA = {"type": "object", "properties": {
    "항목": {"type": "array", "items": {"type": "string"}},
    "분류값": {"type": "array", "items": {"type": "string"}},
    "없는조건": {"type": "array", "items": {"type": "string"}},
    "근거": {"type": "string"}}, "required": ["항목", "분류값", "없는조건"]}

_cache, _lock, _loaded = {}, threading.Lock(), set()


def clear_cache():
    with _lock:
        _cache.clear()
        _loaded.clear()


def _cache_path(ctx):
    if "cache" in ctx:
        return Path(ctx["cache"]) if ctx["cache"] else None
    from backend.core.config import STORAGE_DIR
    return STORAGE_DIR / "cache" / "view_llm_pick.jsonl"


def _cache_get(path, key):
    """path None = 캐시 안 씀 (메모리도)"""
    if path is None:
        return None
    with _lock:
        if str(path) not in _loaded:
            _loaded.add(str(path))
            if path.exists():
                for line in path.read_text(encoding="utf-8").splitlines():
                    try:
                        r = json.loads(line)
                        _cache.setdefault(r["key"], r["out"])
                    except (ValueError, KeyError):
                        continue
        return _cache.get(key)


def _cache_put(path, key, out):
    if path is None:
        return
    with _lock:
        _cache[key] = out
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fp:
            fp.write(json.dumps({"key": key, "out": out}, ensure_ascii=False) + "\n")


def gate(prof, f, dims, items, notes, loose=(), miss=()):
    """규칙이 약한 신호 {신호: 값} (빈 dict = 문 닫힘 — 부르지 않음)"""
    title = squash(prof.get("tbl_nm"))
    names = [i["name"] for i in items or []]
    names += [c["name"] for l, sel in dims.values() if l["kind"] in OTHER for c in sel]  # '단독주택_계' 같은 이름 있는 계도
    sq = [squash(n) for n in names] + [title]
    why = {}
    if any(n["type"] == "default" and str(n["text"]).startswith("항목:") for n in notes):
        why["항목 기본값"] = True
    drop = sorted(w for w in extra_stems(f) - GENERIC_STEMS if not any(w in n for n in sq))
    if drop:
        why["조건 말 버림"] = drop
    concrete = term_stems((f.get("지표") or []) + (f.get("대상") or [])) - GENERIC_STEMS
    if loose or (concrete and not any(w in n for w in concrete for n in sq)):
        why["흔한 말로만"] = True
    if miss:
        why["지표 없음"] = True
    if any(n["type"] == "default" and str(n["text"]).startswith("대상 ") for n in notes):
        why["대상 없음"] = True
    return why


def candidates(prof, dims, words=""):
    """보낼 목록 → {"items": [(번호, 항목)], "dims": [(번호, 분류 번호, level, [(번호, 코드)])], "cut": bool}
    값이 MAX_VALUES 보다 많으면 긴 분류만 줄임: 규칙이 고른 값 · 계 · 질문과 두 글자가 겹치는 값 (CUT_KEEP 개까지)"""
    items = [(f"i{n}", it) for n, it in enumerate(prof.get("items") or [], 1)]
    out, cut = [], False
    for k, (no, (l, sel)) in enumerate(((no, d) for no, d in dims.items() if d[0]["kind"] in OTHER), 1):
        out.append((f"d{k}", no, l, [(f"d{k}c{n}", c) for n, c in enumerate(l["codes"], 1)]))
    if len(items) + sum(len(c) for *_, c in out) > MAX_VALUES:
        grams = {words[i:i + 2] for i in range(len(words) - 1)}
        for j, (did, no, l, codes) in enumerate(out):
            if len(codes) <= CUT_KEEP:
                continue
            chosen = {id(c) for c in dims[no][1]}
            keep = [x for x in codes if id(x[1]) in chosen or x[1].get("is_total")
                    or any(g in squash(x[1]["name"]) for g in grams)]
            out[j] = (did, no, l, keep[:CUT_KEEP])
            cut = True
    return {"items": items, "dims": out, "cut": cut}


def user_text(ctx, prof, f, lists):
    slots = " · ".join(f"{k}: {', '.join(map(str, f[k]))}" for k in ("대상", "지표", "조건", "원문표현", "국적") if f.get(k))
    lines = [f"[질문] {ctx.get('question') or ''}", f"[재작성] {ctx.get('rewritten') or ''}", f"[슬롯] {slots or '없음'}",
             f"[표] {prof.get('tbl_nm') or ''} (조사: {prof.get('survey_nm') or ''})", "[항목]"]
    lines += [f"{i} {it['name']}" + (f" ({it['unit']})" if it.get("unit") else "") for i, it in lists["items"]]
    for did, _, l, codes in lists["dims"]:
        lines.append(f"[분류 {did}: {l['obj_nm']}]")
        lines += [f"{i} {c['name']}" for i, c in codes]
    return "\n".join(lines)


def _ask(ctx, text):
    """HCX 답 (캐시 → 호출). 실패·형식 오류면 None"""
    model = ctx.get("model") or "HCX-007"
    key = hashlib.sha1(f"{VERSION}|{model}|{text}".encode()).hexdigest()
    path = _cache_path(ctx)
    got = _cache_get(path, key)
    if got is not None:
        return got
    chat = ctx.get("chat_fn")
    if chat is None:
        from backend.core.llm import chat
    try:
        out = chat([{"role": "system", "content": SYSTEM}, {"role": "user", "content": text}],
                   schema=SCHEMA, model=model, max_tokens=600)
    except Exception:  # noqa: BLE001 (호출 실패 → 규칙 결과 그대로, 캐시에 남기지 않음)
        return None
    if not isinstance(out, dict):
        return None
    out = {k: out.get(k) for k in ("항목", "분류값", "없는조건", "근거")}
    _cache_put(path, key, out)
    return out


def _ids(out, k):
    v = out.get(k)
    return [str(x).strip() for x in v] if isinstance(v, list) else []


def refine(prof, f, dims, items, notes, loose, miss, ctx):
    """문이 열리면 HCX 로 다시 고름 → (dims, items). 문이 닫혔거나 쓸 답이 없으면 받은 그대로"""
    why = gate(prof, f, dims, items, notes, loose, miss)
    if not why:
        return dims, items
    lists = candidates(prof, dims, squash(f"{ctx.get('question') or ''}{ctx.get('rewritten') or ''}"))
    out = _ask(ctx, user_text(ctx, prof, f, lists))
    if not out:
        return dims, items
    imap = dict(lists["items"])
    new_items = [imap[i] for i in dict.fromkeys(_ids(out, "항목")) if i in imap]
    if len({i.get("unit") for i in new_items}) > 1 and len({i.get("unit") for i in items or []}) <= 1:
        new_items = []                                      # 단위가 섞이면 쓰지 않음 (규칙은 한 단위)
    cmap = {cid: (no, c) for _, no, _, codes in lists["dims"] for cid, c in codes}
    by_dim = {}
    for cid in dict.fromkeys(_ids(out, "분류값")):
        if cid in cmap:
            no, c = cmap[cid]
            by_dim.setdefault(no, []).append(c)
    new_dims = {no: ((d[0], by_dim[no]) if no in by_dim else d) for no, d in dims.items()}
    # 없는 조건: 규칙도 못 맞춘 말만 (목록을 줄여 보냈으면 빠진 값에 있었을 수 있어 믿지 않음)
    drop = why.get("조건 말 버림") or []
    missing = [] if lists["cut"] else [x for x in _ids(out, "없는조건")
                                       if any(d in squash(x) or squash(x) in d for d in drop)]
    for x in missing:
        note(notes, "조건", "missing", f"조건 '{x}': 이 표에 맞는 값이 없음 (행·열 정의 확인)", requested=[x], applied=[])
    if new_items or by_dim:
        picked = [i["name"] for i in new_items] + [c["name"] for cs in by_dim.values() for c in cs]
        note(notes, None, "llm_pick", f"행·열 정의: 규칙 신호 {sorted(why)} → {picked} ({str(out.get('근거') or '')[:80]})",
             applied=picked)
    return new_dims, (new_items or items)
