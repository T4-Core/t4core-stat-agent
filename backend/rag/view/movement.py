"""인구 이동 View — 전출지 × 전입지 행렬의 칸 · 이동 종류(전입·전출·순이동) 항목 (쿼리 모듈 슬롯 전출지·전입지·이동)

  행렬 칸   '전출지별'·'전입지별' 분류 (종류 other — 지역 분류로 잡히지 않음) 는 슬롯 전출지·전입지의 지역 값으로
            '서울에서 부산으로'      → 전출지 서울특별시 × 전입지 부산광역시
            '부산으로 전입한'        → 전출지 전국(어디서 왔든) × 전입지 부산광역시
            출발지·도착지 슬롯이 없으면 고르지 않음 (예전처럼 지표·대상 말로 → 보통 전국 합계)
  이동 항목 이동 '전입' → '전입' 이 든 항목, 그중 '총전입' 처럼 '총' 으로 시작하는 것 (질문이 '시도간 전입' 처럼 더 구체적인
            말을 했으면 그 항목). 순이동을 묻지 않았으면 순이동 항목은 뺌 (행렬 표의 이동자수·순이동자수).
            맞는 항목이 없으면 규칙 결과 그대로
"""
import re

from backend.rag.ingestion.normalize import std_geo_name

MOVE_WORDS = ("전입", "전출", "순이동", "입국", "출국", "국제순이동")


def _sq(v):
    return re.sub(r"[\s()（）\[\]_·]", "", str(v or ""))


def od_side(l):
    """분류 → '전출지' / '전입지' / None"""
    name = _sq(l.get("obj_nm"))
    return "전출지" if "전출지" in name else "전입지" if "전입지" in name else None


def od_codes(l, f, notes):
    """행렬 분류의 고를 코드 → 목록. 행렬 분류가 아니거나 출발지·도착지 슬롯이 없으면 None (규칙에 맡김)"""
    from backend.rag.view.build import note
    side = od_side(l)
    if side is None or not (f.get("전출지") or f.get("전입지")):
        return None
    codes = l["codes"]
    total = [c for c in codes if c["is_total"]]
    want = list(dict.fromkeys(std_geo_name(x) for x in f.get(side) or []))
    if not want:                       # 묻지 않은 쪽 = 전국 (어디서 왔든 · 어디로 갔든)
        return total or None
    key = lambda c: {std_geo_name(c["name"]), c.get("std") or c["name"]}
    sel = [c for c in codes if not c["is_total"] and key(c) & set(want)]
    miss = [w for w in want if not any(w in key(c) for c in sel)]
    if miss:
        note(notes, "지역", "missing", f"{l['obj_nm']}: {side} {miss} 없음" + (" → 전국" if not sel and total else ""),
             dim=l["obj_nm"], requested=miss, applied=[c["name"] for c in sel or total])
    return sel or total or None


def move_items(items, f, notes):
    """이동 종류(슬롯 이동)로 항목을 좁힘 → 항목 목록 (못 좁히면 받은 그대로)"""
    from backend.rag.view.build import note
    mv = [m for m in f.get("이동") or [] if m in MOVE_WORDS]
    if not mv or len(items or []) < 2:
        return items
    name = lambda i: _sq(i["name"])
    cand = [i for i in items if any(m in name(i) for m in mv)]
    if cand:
        asked = [_sq(v) for k in ("지표", "대상", "조건") for v in f.get(k) or []]
        specific = [i for i in cand if any(a and a not in MOVE_WORDS and a in name(i) for a in asked)]
        out = specific or [i for i in cand if name(i).startswith("총")] or cand
    elif "순이동" not in mv:           # 이동 말이 든 항목이 없음 (행렬 표 '이동자수'·'순이동자수') → 순이동만 뺌
        out = [i for i in items if "순이동" not in name(i)] or items
    else:
        out = items
    if len(out) < len(items):
        note(notes, None, "move", f"이동 {mv} → 항목 {[i['name'] for i in out]}", applied=[i["name"] for i in out])
    return out
