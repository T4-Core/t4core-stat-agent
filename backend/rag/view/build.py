"""
View 카드 만들기 — 검색으로 찾은 표 + 슬롯 dict → Record (doc_type="view")

  1) 표 지연 정규화 (normalize.ensure_normalized): raw CSV → 정제 parquet + 실제 프로필
  2) 슬롯 → 그 표의 실제 코드 조건 (시점·지역·성별·연령·지표/대상)
  3) parquet 에서 조건대로 잘라 View 데이터 → VIEW_OUT_DIR/views/<id>.csv
  4) 카드: id · lexical_text · table{columns, rows} · doc_type=view · parent_id · metadata · source
           · notes(못 맞춘 조건 dict 목록) · match(검색 결과, run.py 에서 붙임)

원칙
  - 표에 없는 조건은 억지로 맞추지 않고 notes 에 남긴다 → 판단 모듈이 "조건을 못 맞춘 View" 를 알 수 있게
  - 지표를 나누는 분류('기본항목별: 출생아수(명)·사망자수(명)…')에 요청 지표가 없으면 첫 코드로 바꿔치기하지 않는다
    → notes 에 missing, metadata.indicator_missing 에 그 분류 이름. 이 View 는 답변으로 넘기지 않는다 (view/viewset.py)
  - 대상의 끝이 코드 이름이면('외국인 유학생' → 코드 '유학생') 그 코드를 고른다 — 일반 단어('인구')가 '총인구' 에
    걸려 다른 대상의 값을 메모 없이 내던 문제. 그래도 대상이 표 어디에도 없으면 notes 에 남긴다 (target_missing)
  - 숫자는 parquet 에서만 꺼낸다 (설명문·요약에 숫자를 지어 넣지 않음)
  - 슬롯 → 코드 매칭 규칙은 메타데이터 초안 기준이라 바뀔 수 있음 (규칙은 이 파일의 match_* 함수에만 둠)
"""
import re
from collections import Counter

import pandas as pd

from backend.core.config import VIEW_OUT_DIR
from backend.core.utils import sql_str
from backend.data_engine import stat_store
from backend.data_engine.duckdb_client import connect
from backend.rag.ingestion.normalize import ensure_normalized, parse_age
from backend.rag.view import text_match
from backend.rag.view.movement import move_items, od_codes, od_side

MAX_ROWS = 5000  # View 하나의 최대 행 수 (넘으면 잘라내고 notes)
SEX_ALIAS = {"남": "남자", "남성": "남자", "여": "여자", "여성": "여자"}
SE_PREF = ["Y", "F", "IR", "H", "Q", "M", "D"]


def squash(s):
    return re.sub(r"[\s_·\-()（）\[\]:,]", "", str(s or ""))


def sex_name(name):
    # '남자(A)' · '여성' → '남자' · '여자' (끝의 괄호 표기를 떼고 별칭을 표준으로)
    n = re.sub(r"\s*\(.*\)\s*$", "", str(name or "")).strip()
    return SEX_ALIAS.get(n, n)


def term_stems(terms):
    # '인구수' → {'인구수', '인구'}  ('수' 로 끝나는 지표는 앞부분으로도 찾음)
    out = set()
    for t in terms or []:
        t = squash(t)
        if t:
            out.add(t)
            if t.endswith("수") and len(t) > 2:
                out.add(t[:-1])
    return out


def match_name(name, stems):
    n = squash(name)
    return any(s in n for s in stems)


def specific_stems(names, stems):
    """이 값들 중 맞는 것이 있는 단어만, 그중 다른 맞는 단어에 포함되는 넓은 단어는 뺌
    예) 단어 {'가구', '1인가구'}, 값에 '1인가구' 가 있음 → {'1인가구'} ('가구' 는 더 구체적인 '1인가구' 에 포함)
        값에 '1인가구' 가 없으면 → {'가구'}"""
    hit = {s for s in stems if s and any(s in squash(n) for n in names)}
    return {s for s in hit if not any(s != t and s in t for t in hit)} or set(stems)


# 수를 세는 일반 단어 — 구체적인 단어가 같은 분류·항목에서 맞으면 이 단어들로는 고르지 않음
GENERIC_STEMS = {"인구", "인구수", "가구", "가구수", "건수", "명수", "호수", "주택", "주택수", "세대", "세대수", "인원", "인원수",
                 "외국인", "사람", "수"}


def narrow_stems(names, stems):
    """specific_stems + 일반 단어 거르기
    예) 단어 {'인구수','인구','내국인'}, 항목 ['총인구','내국인_계','외국인_계'] → {'내국인'}
        단어 {'인구','가구'} (둘 다 일반) → 그대로 (둘 다 고름)"""
    sp = specific_stems(names, stems)
    hit = {s for s in sp if any(s in squash(n) for n in names)}
    concrete = hit - GENERIC_STEMS
    return concrete if concrete else sp


def contained_names(names, stems):
    """요청 단어의 끝(중심 말)과 같은 코드 이름 ('외국인유학생' → '유학생', '이혼후재혼' → '재혼').
    끝만 봄: 가운데에 걸리는 것('고령자가구' 의 '자가', '불법체류외국인' 의 '체류')은 다른 뜻.
    일반 단어·성별·한 글자는 빼고, 더 긴 이름에 포함되는 짧은 이름도 뺌 (가장 구체적인 것만)"""
    words = {s for s in stems if s not in GENERIC_STEMS}
    hit = {squash(n) for n in names}
    hit = {n for n in hit if len(n) >= 2 and n not in GENERIC_STEMS and sex_name(n) not in ("남자", "여자")
           and any(n != w and w.endswith(n) for w in words)}
    return {n for n in hit if not any(n != h and n in h for h in hit)}


def extra_stems(f):
    """슬롯의 보조 단어: 조건 · 국적 · 원문표현 (지표·대상으로 못 고른 분류·항목에만 씀)"""
    return term_stems((f.get("조건") or []) + (f.get("국적") or []) + (f.get("원문표현") or []))


COHORT_NAME_RE = re.compile(r"생년|출생\s*연도|출생\s*년도|년생|코호트")
# 조건 끝의 수량 ('가구원 1인' 의 '1인' · '방 3개 이상' 의 '3개 이상')
COND_QTY_RE = re.compile(r"\d+(?:\.\d+)?\s*(?:개|인|명|대|실|칸|층|회|건|가구|호|채|동|곳)(?:\s*(?:이상|이하|미만|초과))?$")


def resolve_conds(prof, f):
    """여러 낱말 조건을 이 표의 값 이름에 맞춤. 글자 그대로 들어 있는 이름이 없을 때만:
    낱말이 이름에 차례로 모두 있으면 그 이름 ('화장실 2개' → '화장실시설_2개'), 그것도 없으면 끝의 수량만 ('가구원 1인' → '1인')"""
    conds = f.get("조건") or []
    if not any(len(str(c).split()) > 1 for c in conds):
        return f
    names = [i["name"] for i in prof.get("items") or []]
    names += [c["name"] for l in prof.get("levels") or [] if l.get("kind") not in ("regions", "sex", "ages", "scenario")
              for c in l.get("codes") or [] if not c.get("is_total")]
    sq = list(dict.fromkeys(n for n in names if squash(n)))
    out = []
    for c in conds:
        words = [squash(w) for w in str(c).split() if squash(w)]
        if len(words) < 2 or any(squash(c) in squash(n) for n in sq):
            out.append(c)
            continue
        pat = re.compile(".*".join(map(re.escape, words)))
        hit = [n for n in sq if pat.search(squash(n))]
        m = COND_QTY_RE.search(str(c))
        if hit:
            out += hit
        elif m and m.start() > 0:
            out.append(m.group(0).strip())
        else:
            out.append(c)
    return {**f, "조건": list(dict.fromkeys(out))}


# ── 지역 ────────────────────────────────────────────────────────
URBAN_NAMES = {"동부", "읍부", "면부", "시부", "군부", "읍면부"}
AXIS_GEO = {"시도": "시도", "시도별": "시도", "광역": "시도", "시군구": "시군구", "시군구별": "시군구", "구군": "시군구",
            "자치구": "시군구", "자치구별": "시군구", "구": "시군구", "구별": "시군구", "시군": "시군구",
            "읍면동": "읍면동", "읍면동별": "읍면동"}
AXIS_AGE = {"연령", "연령별", "연령대", "연령대별", "나이", "나이대", "연령층", "연령구간"}


def axes_of(f):
    """비교축 + 보조축 → 축 목록 (앞이 비교축)"""
    out = [f.get("비교축")] + list(f.get("보조축") or [])
    return [a for a in dict.fromkeys(out) if a]


def age_axis_codes(codes):
    """연령을 축으로 나눠 볼 때 쓸 구간 — 5세 구간이 있으면 그것, 없으면 10세, 없으면 가장 잘게 나뉜 것 (+ 'N세 이상' 맨 끝 하나)"""
    ages = [c for c in codes if not c["is_total"] and c.get("age_from") is not None]
    if not ages:
        return []
    for width in (5, 10):
        sel = [c for c in ages if c.get("age_to") is not None and c["age_to"] - c["age_from"] + 1 == width]
        if len(sel) >= 3:
            top = max(c["age_to"] for c in sel)
            tail = [c for c in ages if c.get("age_to") is None and c["age_from"] == top + 1]
            return sorted(sel, key=lambda c: c["age_from"]) + tail[:1]
    return sorted(leaves(ages), key=lambda c: c["age_from"])
AXIS_ANY = {"지역", "지역별", "행정구역", "행정구역별", "지자체", "지자체별"}


def axis_geo(axis, codes):
    """비교축 → 지역 수준. '지역'·'행정구역' 처럼 수준을 말하지 않은 축은 표에 있는 수준 중 시도 → 시군구 → 읍면동 순"""
    a = squash(axis)
    if a in AXIS_GEO:
        return AXIS_GEO[a]
    if a in AXIS_ANY:
        have = {c.get("geo_type") for c in codes}
        return next((g for g in ("시도", "시군구", "읍면동") if g in have), None)
    return None


def _geo_key(name):
    from backend.rag.ingestion.normalize import std_geo_name
    return squash(std_geo_name(str(name)))


NATIONAL = {"전국", "전체", "전국계", "전국합계"}


def match_regions(codes, regions, axis_level=None):
    """슬롯 지역 → 이 표의 지역 코드. 반환 (고른 코드, 못 찾은 지역, 같은 이름이 여러 곳인 지역)
      · '수원시 권선구' — 끝 이름(권선구)으로 찾고 앞 이름(수원시)은 상위 지역으로 확인
      · ['서울특별시', '도봉구'] — 시도와 그 아래 지역을 같이 물으면 시도는 상위 지역 조건 (서울 합계 행은 넣지 않음)
      · 같은 이름이 여러 곳('고성군'·'중구')이고 상위 지역을 말하지 않았으면 모두 고르고 dup 에 적음
      · 같은 지역이 여러 깊이에 있으면(세종: 시도·시군구) 위쪽 하나
      · '동부'·'읍부'·'면부' 는 그 이름을 물었을 때만 고름
      · 시도만 물었고 비교축이 시군구(axis_level)면 그 시도 아래 시군구들
      · '전국' 은 전국 합계 행 ('전국과 서울 비교' → 전국 + 서울)"""
    by_code = {c["code"]: c for c in codes}
    nat = [r for r in regions if _geo_key(r) in NATIONAL]
    regions = [r for r in regions if _geo_key(r) not in NATIONAL]

    def ancestors(c):
        out, seen, p = set(), set(), c.get("parent")
        while p and p in by_code and p not in seen:
            seen.add(p)
            out |= {_geo_key(by_code[p]["std"]), _geo_key(by_code[p]["name"])}
            p = by_code[p].get("parent")
        return out

    def is_sido(r):
        return any(c["std"] == r and c.get("geo_type") == "시도" for c in codes)

    subs = [r for r in regions if not is_sido(r)]
    sidos = [r for r in regions if is_sido(r)]
    sel, miss, dup, used_sido = [], [], [], set()
    for r in subs:
        parts = str(r).split()
        last, quals = _geo_key(parts[-1]), [_geo_key(p) for p in parts[:-1]]
        cand = [c for c in codes if not c["is_total"] and last in (_geo_key(c["std"]), _geo_key(c["name"]))
                and ((c.get("geo_type") == "동읍면부") == (last in URBAN_NAMES))]
        if not cand:
            miss.append(r)
            continue
        for q in quals + [_geo_key(s) for s in sidos]:  # 상위 지역으로 좁히기 (좁혀서 남는 것이 있을 때만)
            narrowed = [c for c in cand if q in ancestors(c)]
            if narrowed:
                cand = narrowed
                if q in {_geo_key(s) for s in sidos}:
                    used_sido.add(q)
        top = min(c["depth"] for c in cand)
        cand = [c for c in cand if c["depth"] == top]
        if len(cand) > 1:
            dup.append(parts[-1])
        sel += cand
    for r in sidos:
        if _geo_key(r) in used_sido:  # 아래 지역의 상위 조건으로 쓰였으면 시도 합계 행은 넣지 않음
            continue
        cand = [c for c in codes if c["std"] == r and c.get("geo_type") != "동읍면부"]
        if not cand:
            miss.append(r)
            continue
        head = min(cand, key=lambda c: c["depth"])
        kids = [c for c in codes if axis_level in ("시군구", "읍면동") and c.get("geo_type") == axis_level
                and _geo_key(r) in ancestors(c)]
        sel += kids or [head]
    if nat:
        top = min((c["depth"] for c in codes), default=0)
        tot = ([c for c in codes if c.get("geo_type") == "전국"]
               or [c for c in codes if c["is_total"] and c["depth"] == top])
        if tot:
            sel = tot[:1] + sel
        else:
            miss.append(nat[0])
    uniq, seen = [], set()
    for c in sel:
        if c["code"] not in seen:
            seen.add(c["code"])
            uniq.append(c)
    return uniq, miss, dup


UNIT_TAIL_RE = re.compile(r"\((?:[^()]*?(?:명|건|가구|호|세대|세|%|‰|원|개|천|만|율|률|당|배|년|㎡|㎢))[^()]*\)\s*$")
MEASURE_END_RE = re.compile(r"(?:수|율|률|비|액|량|비율|구성비|지수|연령|기간)$")


def measure_like(names):
    """값들이 지표 이름인가 ('출생아수(명)'·'조출생률(천명당)'·'혼인건수(건)'·'생산연령인구(천명): 계(15~64세)') — 이 분류·항목이 지표를 나눈다.
    '미혼·유배우·사별'(혼인상태) · '1인·2인'(가구원수) · '단독주택·아파트' 는 지표가 아님"""
    names = [str(n or "").strip() for n in names if str(n or "").strip()]
    if len(names) < 2:
        return False

    def _is_measure(n):
        parts = (n, n.split(":", 1)[0].strip()) if ":" in n else (n,)
        return any(bool(UNIT_TAIL_RE.search(p)) or bool(MEASURE_END_RE.search(re.sub(r"\s*\(.*\)\s*$", "", p)))
                   for p in parts if p)

    return sum(_is_measure(n) for n in names) / len(names) >= 0.6


def match_name_ctx(name, stems, context=""):
    """분류 값 + 분류 이름으로 맞추기: 값이 질문 단어의 앞부분이고 나머지가 분류 이름에 있으면 같은 것
    예) 질문 '1인가구', 분류 '가구원수별' 의 값 '1인' → '1인' + '가구'(분류 이름에 있음) = '1인가구'
    값이 한 글자(남·여·1 …)면 쓰지 않음. 직접 일치(match_name)가 없을 때만 부른다"""
    n, ctx = squash(name), squash(context)
    if len(n) < 2 or not ctx:
        return False
    return any(s.startswith(n) and len(s) > len(n) and s[len(n):] in ctx for s in stems)


# ── notes (못 맞춘 조건) — 판단 모듈이 규칙으로 읽을 수 있게 dict 로 ──
# {slot, dim, type, requested, applied, text}
# slot : 시점 · 지역 · 성별 · 연령 · 지표 · 시나리오 · 행수
# type : missing(요청 값이 표에 없음) · default(못 맞춰 기본값 사용) · partial(일부만 맞춤)
# · latest_shift(최신 연도에 값이 없어 앞 연도) · truncated(행 잘라냄) · empty(빈 View)
SLOT_OF_KIND = {"regions": "지역", "sex": "성별", "ages": "연령", "scenario": "시나리오"}


def note(notes, slot, type_, text, dim=None, requested=None, applied=None):
    notes.append({"slot": slot, "dim": dim, "type": type_, "requested": requested, "applied": applied, "text": text})


def requested_of(slot, f):
    # 슬롯 이름 → 슬롯 dict 에서 요청한 값 (notes.requested 용)
    if slot == "지표":
        return (f.get("지표") or []) + (f.get("대상") or []) or None
    if slot == "지역":
        return f.get("지역") or f.get("비교축")
    if slot == "시나리오":
        return "중위"
    return f.get(slot)


DASH_RE = re.compile(r"^\s*[-－–]\s*")


def full_names(names):
    # '-' 로 시작하는 줄은 바로 위 일반 줄의 하위 항목 (KOSIS 표기) → 윗줄 앞부분을 이어붙임
    # '고령인구(천명): 65세+', '- 구성비(%): 65세+' → …, '고령인구 구성비(%): 65세+'
    # '중국', '-조선족' → …, '중국 조선족'
    # 부모 코드(parent)가 비어 있는 표가 있어 줄 순서로 판단 (메타 코드 순서 = KOSIS 화면 순서)
    head, out = "", []
    for n in names:
        n = str(n or "")
        if DASH_RE.match(n) and head:
            out.append(f"{head} {DASH_RE.sub('', n)}")
        else:
            head = re.split(r"[(:（]", n)[0].strip() or head
            out.append(n)
    return out


# ── 시점 ────────────────────────────────────────────────────────
def years_text(ys):
    """[1980, 1981, …, 1999, 2005] → '1980~1999, 2005' (연속 구간으로 묶음)"""
    ys, out = sorted({int(y) for y in ys}), []
    for y in ys:
        if out and y == out[-1][1] + 1:
            out[-1][1] = y
        else:
            out.append([y, y])
    return ", ".join(f"{a}~{b}" if b > a else str(a) for a, b in out)


YEAR_AXES = {"연도", "연도별", "년도", "해", "시점", "기간", "연간"}  # 해끼리 비교하는 비교축 (configs/pipeline.yaml year_axes 와 같게)


def match_period(prof, f, notes, outside=None, unavailable=None):
    """outside: 요청 기간이 표 수록 기간과 하나도 겹치지 않으면 {requested, available, applied} 를 채움
    (build_view 가 metadata.period_outside 로 — 모듈 3·6 이 '그 기간 자료는 2000년부터' 로 안내)
    unavailable: '현재·지금'(시점요청=현재) 인데 그 해가 없으면 다른 해로 대신하지 않고 {requested, available} 를 채움
    (build_view 가 값 없는 View + metadata.period_unavailable 로)"""
    se = next((s for s in SE_PREF if s in prof["periods"]), next(iter(prof["periods"])))
    avail = sorted({p["year"] for p in prof["periods"][se]})
    want = f.get("시점")
    if want:
        use = [y for y in want if y in avail]
        miss = [y for y in want if y not in avail]
        span = f"{avail[0]}~{avail[-1]}"
        if miss and use:
            note(notes, "시점", "missing", f"시점 {years_text(miss)} 은(는) 이 표에 없음 (수록 {span})", requested=miss)
        if not use and "현재" in (f.get("시점요청") or []):
            note(notes, "시점", "missing", f"{years_text(want)}년 자료 없음 (이 표 수록 {span}) — 다른 해 값으로 대신하지 않음",
                 requested=list(want), applied=[])
            if unavailable is not None:
                unavailable.update(requested=f"{years_text(want)}년", available=span)
            return se, list(want)
        if not use:
            # 겹치는 해가 없음 → 가장 가까운 끝 해를 참고로 (요청이 모두 앞이면 첫 해, 그 밖에는 최신)
            near = avail[0] if max(want) < avail[0] else avail[-1]
            use = [near]
            note(notes, "시점", "missing", f"요청 기간({years_text(want)}) 이 표 수록 기간({span}) 밖",
                 requested=list(want), applied=[])
            note(notes, "시점", "default", f"요청 기간에 자료가 없어 가장 가까운 {near} 값만 참고로 넣음",
                 requested=list(want), applied=use)
            if outside is not None:
                outside.update(requested=years_text(want), available=span, applied=near)
    elif f.get("의도") == "추이" or f.get("비교축") in YEAR_AXES:
        # 추이, 또는 해끼리 비교('혼인건수가 가장 적은 해는?' = 비교축 연도 · 의도 순위) → 수록 기간 전체
        # (메모는 남기지 않음 — 요청한 값을 바꾼 것이 아니라서. 모듈 2 는 시점 default 메모를 '대체' 로 읽는다)
        use = avail
    else:
        use = [avail[-1]]
    return se, use


# ── 분류 ────────────────────────────────────────────────────────
def leaves(codes):
    # 범위가 겹치면 가장 잘게 나뉜 것만 (예: '20~29세' 와 '20~24세','25~29세' 가 같이 있으면 뒤의 둘)
    def inside(a, b):
        return a is not b and b["age_from"] <= a["age_from"] and (
            b["age_to"] is None or (a["age_to"] is not None and a["age_to"] <= b["age_to"]))
    return [c for c in codes if not any(inside(o, c) for o in codes)]


def age_codes(codes, rng, notes, what):
    lo, hi = rng.get("from"), rng.get("to")
    sel = [c for c in codes if c.get("age_from") is not None and c["age_from"] >= lo
           and (hi is None or (c.get("age_to") is not None and c["age_to"] <= hi))]
    sel = leaves(sel)
    covered = sorted((c["age_from"], c["age_to"]) for c in sel)
    ok, cur = bool(covered), lo
    for f, t in covered:
        if f > cur:
            ok = False
        cur = max(cur, (t if t is not None else 10**6) + 1)
    if hi is not None and cur <= hi:
        ok = False
    if not ok:
        note(notes, "연령", "partial" if sel else "missing",
             f"{what}: 연령 {lo}~{hi if hi is not None else ''} 을 정확히 덮는 코드 없음"
             + (f" (가까운 코드 {len(sel)}개 사용)" if sel else ""),
             dim=what, requested=rng, applied=[c.get("std") or c.get("name") for c in sel] or None)
    return sel


def text_pick(entries, names, toks, notes, dim, skip=()):
    """질문 단어(text_match.tokens)로 값 고르기 → 고른 값들. 고르면 notes 에 type='text' (requested = 쓴 단어)"""
    sel, why = text_match.pick(list(zip(entries, names)), toks, name_of=lambda e: e[1], unit_of=lambda e: e[0].get("unit"),
                               skip=skip)
    if sel:
        note(notes, "지표", "text", f"{dim}: 질문 단어로 고름 {', '.join(f'{w}→{n}' for w, n, _ in why)}",
             dim=dim, requested=sorted(text_match.used_tokens(why)), applied=[n for _, n, _ in why])
    return [e[0] for e in sel]


RATIO_REQ_RE = re.compile(r"비율|구성비|비중|%")
RATIO_LABEL_RE = re.compile(r"구성비|비율|비중|%")
AGE_SPAN_RE = re.compile(r"(\d+)\s*(?:[-~]\s*(\d+)\s*세|세\s*(?:이상|\+))")


def _age_span(name):
    """라벨 끝의 연령 구간 폭 ('65세+' → 10**6-65, '15~64세' → 49). 없으면 None"""
    tail = name.split(":", 1)[-1] if ":" in name else name
    m = AGE_SPAN_RE.search(tail)
    if not m:
        return None
    lo, hi = int(m.group(1)), m.group(2)
    return (10**6 if hi is None else int(hi)) - lo


def _match_indicator_core(codes, full, f, title=""):
    """직접 일치가 없을 때 지표 핵심어('고령인구비율' → '고령인구')로 분류 코드 매칭.
    비율 요청('비율'·'구성비'·'비중'·'%')이면 '구성비'/'비율'/'%' 코드와 가장 넓은 연령 구간(65세+)을 우선"""
    from backend.rag.search.resolve import indicator_core
    cores, want_ratio = set(), False
    for t in f.get("지표") or []:
        c = indicator_core(t)
        if c and len(c) >= 2 and c not in GENERIC_STEMS and c != squash(t):
            cores.add(c)
            if RATIO_REQ_RE.search(str(t)):
                want_ratio = True
    if not cores:
        return []
    pairs = [(c, n) for c, n in zip(codes, full) if not c["is_total"] and match_name(n, cores)]
    if not pairs:
        return []
    if title and all(c in title for c in cores) and all(squash(n) not in cores for _, n in pairs) and any(c["is_total"] for c in codes):
        return []
    if want_ratio:
        ratio_pairs = [(c, n) for c, n in pairs if RATIO_LABEL_RE.search(n)]
        if ratio_pairs:
            pairs = ratio_pairs
    else:
        non_ratio = [(c, n) for c, n in pairs if not RATIO_LABEL_RE.search(n)]
        if non_ratio:
            pairs = non_ratio
    if len(pairs) > 1 and not f.get("연령"):
        spans = [(c, n, _age_span(n)) for c, n in pairs]
        with_span = [x for x in spans if x[2] is not None]
        if len(with_span) >= 2:
            top = max(x[2] for x in with_span)
            pairs = [(c, n) for c, n, sp in with_span if sp == top]
    return [c for c, _ in pairs]


def match_level(l, f, stems, notes, miss=None, toks=(), loose=None, tbl_nm=""):
    """miss: 요청 지표가 없는 '지표 분류' 이름을 담을 목록 (build_view 가 metadata.indicator_missing 으로)
    toks: 재작성 문장의 단어 — 슬롯으로 흔한 말만 맞았거나 못 골랐을 때 값 이름과 직접 맞춤 (text_match)
    loose: 구체적인 지표·대상 단어가 아니라 일반 단어로만 코드를 고른 분류('인구' → '총인구') 이름을 담을 목록
           (합계로 빠진 분류·질문 단어로 고른 분류는 담지 않음)"""
    kind, codes = l["kind"], l["codes"]
    if kind == "ages" and not any(c.get("age_from") is not None for c in codes):
        kind = "other"
    default = [c for c in codes if c["code"] == l["default_code"]]
    name = l["obj_nm"]

    def fallback(why):
        if default:
            slot = SLOT_OF_KIND.get(kind, "지표")
            note(notes, slot, "default", f"{name}: {why} → 기본값 '{default[0]['std']}'({l['default_reason']})",
                 dim=name, requested=requested_of(slot, f), applied=[default[0]["std"]])
        return default

    if kind == "regions":
        regions = f.get("지역")
        gt = next((g for g in (axis_geo(a, codes) for a in axes_of(f)) if g), None)  # 축 중 지역 수준을 말하는 것
        if regions:
            sel, miss, dup = match_regions(codes, regions, gt)
            if miss:
                note(notes, "지역", "missing", f"{name}: 지역 {miss} 없음", dim=name, requested=miss)
            if dup:
                note(notes, "지역", "partial", f"{name}: 같은 이름의 지역이 여러 곳 {dup} → 모두 포함 (시도를 함께 물으면 하나로)",
                     dim=name, requested=dup, applied=[c["label"] for c in sel if c["name"] in dup or c["std"] in dup])
            return sel or fallback("요청 지역 없음")
        if gt:
            sel = {}
            for c in codes:
                if c.get("geo_type") == gt and (c["std"], c.get("parent")) not in sel:
                    sel[(c["std"], c.get("parent"))] = c
            return list(sel.values()) or fallback(f"{gt} 코드 없음")
        return [c for c in codes if c["is_total"]] or fallback("전국 합계 없음")
    if kind == "sex":
        want = {SEX_ALIAS.get(s, s) for s in (f.get("성별") or [])}
        if want:
            sel = [c for c in codes if sex_name(c["name"]) in want]
            return sel or fallback(f"성별 {sorted(want)} 코드 없음")
        return [c for c in codes if c["is_total"]] or fallback("합계 코드 없음")
    if kind == "ages":
        if f.get("연령"):
            return age_codes(codes, f["연령"], notes, name) or fallback("연령 범위 코드 없음")
        if any(squash(a) in AXIS_AGE for a in axes_of(f)):  # '연령대별' — 연령 구간을 펼침
            sel = age_axis_codes(codes)
            if sel:
                note(notes, "연령", "axis", f"{name}: 연령으로 나눠 봄 → 구간 {len(sel)}개", dim=name,
                     applied=[c.get("std") or c.get("name") for c in sel])
                return sel
        return [c for c in codes if c["is_total"]] or fallback("합계 코드 없음")
    if kind == "scenario":
        # 시나리오는 지표 단어로 고르지 않는다: 이름이 '높은 출산율 추계(… 기대수명-중위 …)' 처럼 길어서
        # 지표 '기대수명' 이 모든 시나리오에 걸림. 슬롯에 시나리오가 없으므로 기본값(중위) 하나
        if default and l["default_reason"] != "기본 추계(중위)":
            note(notes, "시나리오", "default",
                 f"{name}: 중위(기본) 시나리오가 없어 '{default[0]['std']}'({l['default_reason']}) 사용",
                 dim=name, requested="중위", applied=[default[0]["std"]])
        return default
    # '1983년생' → 출생연도 분류의 그 코드. 실제 표의 분류 이름은 '생년별' 이라 종류가 cohort 로 잡히지 않는
    # 경우가 있어(normalize.COHORT_RE 는 '년생'·'코호트') 이름으로도 확인
    if f.get("출생연도") and (kind == "cohort" or (kind == "other" and COHORT_NAME_RE.search(str(name)))):
        ys = set(f["출생연도"])
        sel = [c for c in codes if not c["is_total"] and (
            (c.get("cohort_from") is not None and any(c["cohort_from"] <= y <= (c.get("cohort_to") or c["cohort_from"]) for y in ys))
            or any(str(y) in str(c["name"]) for y in ys))]
        if sel:
            return sel
        note(notes, "지표", "missing", f"{name}: 출생연도 {sorted(ys)} 코드 없음", dim=name, requested=sorted(ys))
    full = full_names([c["name"] for c in codes])  # '-' 줄은 윗줄 이름 이어받기
    direct = narrow_stems(full, stems)
    generic = not ({s for s in direct if any(s in squash(n) for n in full)} - GENERIC_STEMS)
    if generic:
        # 일반 단어로만 맞음 ('인구' → '총인구') → 요청 단어의 끝과 같은 코드 이름이 있으면 그쪽 ('외국인유학생' → '유학생')
        inside = contained_names([n for c, n in zip(codes, full) if not c["is_total"]], stems)
        sel = [c for c, n in zip(codes, full) if not c["is_total"] and squash(n) in inside]
        if sel:
            return sel
    total = [c for c in codes if c["is_total"]]
    title = squash(tbl_nm)
    sel_pairs = [(c, n) for c, n in zip(codes, full) if not c["is_total"] and match_name(n, direct)]
    title_guarded = False
    if sel_pairs and total and title:
        # 맞은 말이 모두 표 제목의 주제어('외국인주민')이고, 더 긴 하위 분류('외국인주민자녀' 등)만 걸리면 합계로
        hit_stems = {s for s in direct if any(s in squash(n) for _, n in sel_pairs)}
        if hit_stems and all(s in title for s in hit_stems) and all(squash(n) not in hit_stems for _, n in sel_pairs):
            sel_pairs = []
            title_guarded = True
    sel = [c for c, _ in sel_pairs]
    plain = [(c, n) for c, n in zip(codes, full) if not c["is_total"]]
    by_text = []
    if sel and toks and generic:
        # 흔한 말('인구')만 걸렸으면 질문 단어로 맞는 값이 있을 때 그쪽
        by_text = text_pick([c for c, _ in plain], [n for _, n in plain], toks, notes, name)
        sel = by_text or sel
    if sel:
        if loose is not None and generic and not by_text:
            loose.append(name)
        return sel
    # 값 + 분류 이름 ('가구원수별' 의 '1인' = '1인가구')
    sel = [c for c, n in zip(codes, full) if not c["is_total"] and match_name_ctx(n, stems, name)]
    if sel:
        return sel
    # 직접 일치가 없으면 지표 핵심어('고령인구비율' → '고령인구')로 다시 찾음 (비율이면 구성비/%·가장 넓은 연령 우선)
    if not title_guarded:
        sel = _match_indicator_core(codes, full, f, title)
        if sel:
            return sel
    # 지표·대상으로 못 고르면 보조 단어(조건·국적·원문표현)로 — '보증부월세'·'재판이혼'·'슬레이트'·'베트남'
    extra = extra_stems(f) - set(stems)
    if extra:
        sel = [c for c, n in zip(codes, full) if not c["is_total"] and match_name(n, specific_stems(full, extra))] \
            if any(match_name(n, extra) for n in full) else []
        if sel:
            return sel
    if toks:  # 슬롯 단어로 못 고름 → 질문 단어 ('귀화자' ↔ '내국인(귀화·인지)')
        sel = text_pick([c for c, _ in plain], [n for _, n in plain], toks, notes, name)
        if sel:
            return sel
    if not total and stems and l["default_reason"] == "첫 코드" and measure_like(full):
        # 이 분류가 지표를 나누는데 요청 지표가 없음 → 첫 코드(다른 지표)는 답이 아니다
        if miss is not None:
            miss.append(name)
        note(notes, "지표", "missing", f"{name}: 요청 지표 {requested_of('지표', f)} 가 이 표에 없음 "
                                       f"(있는 지표: {', '.join(full[:4])}{' …' if len(full) > 4 else ''} — 대신 쓰지 않음)",
             dim=name, requested=requested_of("지표", f), applied=[])
        return default
    return total or fallback("지표·대상과 맞는 코드 없음")


def has_sex(name, sex):
    # '남자인구수' 처럼 성별 단어가 들어 있거나, '기대수명 - 남' 처럼 이름 끝이 '남'/'여'
    n = squash(name)
    return sex in n or n.endswith(sex[0])


def is_sexed(name):
    return has_sex(name, "남자") or has_sex(name, "여자")


SPOUSE_SEX = {"남편": "남자", "아내": "여자"}  # 성별을 물었을 때만 성별로 읽음 (묻지 않으면 보통 항목)


def asked_sex(name, sex):
    # 성별을 물었을 때의 성별 판정: '남자인구수' · '기대수명 - 남' + '남편'(남자) · '아내'(여자)
    n = squash(name)
    return has_sex(name, sex) or any(n.startswith(w) and s == sex for w, s in SPOUSE_SEX.items())


def pick_sex(rows, sexes):
    # 성별을 물었으면 그 성별 이름이 붙은 것만, 묻지 않았으면 성별로 나뉜 것을 빼고 (남아 있으면) 합계 쪽만
    if sexes:
        return [r for r in rows if any(asked_sex(r["name"], s) for s in sexes)]
    plain = [r for r in rows if not is_sexed(r["name"])]
    return plain or rows


def unit_ctx_match(item, stems):
    """항목 이름 + 항목 단위 = 질문 단어: '1인'(단위 가구) ↔ '1인가구' · '1인가구수' (분류 값의 match_name_ctx 와 같은 생각).
    가구원 수가 분류가 아니라 항목인 표(가구원수별 가구 - 읍면동)에서 쓴다. 이름이 한 글자거나 일반 단어면 쓰지 않음"""
    n, u = squash(item.get("name")), squash(item.get("unit"))
    if len(n) < 2 or not u:
        return False
    return any(s.startswith(n) and s[len(n):] in (u, u + "수") for s in stems if s not in GENERIC_STEMS)


# ── 순서로만 묶인 항목 ('60세이상_계' 아래 '주택_계 … 주택 이외의 거처_오피스텔', 다음 '60~64세_계' 아래 같은 이름들) ──
# 메타에 상위 항목(UP_ITM_ID)이 없어 같은 이름의 항목이 묶음마다 되풀이됨 → 연령 칸 없이 같은 이름의 행이 여럿 나와
# 어느 행이 합계인지 알 수 없던 문제 (성, 연령 및 거처의 종류별 고령자 등 19개 표)
AGE_SUBJECT_WORDS = ("고령자", "고령", "노인", "영유아", "유소년", "생산연령")  # 표 이름에 있으면 그 연령대만 담은 표
TOTAL_HEAD_RE = re.compile(r"(^|_)(합계|총계|계)$|^총|합계|전체")  # 합계 묶음의 머리 ('60세이상_계' · '총인구')


def item_blocks(items):
    """이름이 겹치는 항목 → 묶음 머리 항목 (바로 앞의 겹치지 않는 이름). 겹치는 이름이 없으면 {}"""
    cnt = Counter(squash(i["name"]) for i in items)
    out, head = {}, None
    for i in items:
        if cnt[squash(i["name"])] == 1:
            head = i
        elif head is not None:
            out[i["itm_id"]] = head
    return out


def block_age(head):
    """묶음 머리의 연령 ('65~69세_계' → (65, 69), '70세이상_계' → (70, None)). 연령 묶음이 아니면 (None, None)"""
    return parse_age(str(head["name"]).split("_")[0])


def pick_block(sel, items, f, stems, notes):
    """고른 항목에 같은 이름이 여러 묶음에 걸쳐 있으면 묶음을 고름
      숫자 연령을 물었으면 그 범위 안의 묶음 (딱 맞는 묶음이 있으면 그것만, 다른 묶음 안에 든 작은 묶음은 뺌 → 두 번 세지 않게)
      아니면 머리가 질문 말(지표·대상·조건 …)과 맞는 묶음, 그것도 없으면 첫 묶음이 합계 묶음일 때만 그것
      (머리가 '부엌시설 1개'·'화장실시설1개' 처럼 나란한 종류면 고르지 않고 모두 남김 → block_labels 가 이름에 머리를 붙임)"""
    names = [squash(i["name"]) for i in sel]
    if len(set(names)) == len(names):
        return sel
    blocks = item_blocks(items)
    heads = list(dict.fromkeys(blocks[i["itm_id"]]["itm_id"] for i in sel if i["itm_id"] in blocks))
    if len(heads) < 2:
        return sel
    head_of = {h["itm_id"]: h for h in blocks.values()}
    keep, how = [], "첫 묶음(합계)"
    want = f.get("연령")
    if isinstance(want, dict):
        lo, hi = want.get("from"), want.get("to")
        rng = {h: block_age(head_of[h]) for h in heads}
        inside = [h for h, (a, b) in rng.items() if a is not None and (lo is None or a >= lo)
                  and (hi is None or (b is not None and b <= hi))]
        exact = [h for h in inside if rng[h] == (lo, hi)]

        def within(x, y):  # x 의 범위가 y 안 (y 가 더 넓음)
            (a, b), (c, d) = rng[x], rng[y]
            return x != y and a >= c and (d is None or (b is not None and b <= d))
        keep = exact or [h for h in inside if not any(within(h, o) for o in inside)]
        how = "연령 범위"
    if not keep:
        words = (set(stems) | extra_stems(f)) - GENERIC_STEMS
        keep, how = [h for h in heads if match_name(head_of[h]["name"], words)], "질문 말"
    if not keep and TOTAL_HEAD_RE.search(re.sub(r"\s+", "", str(head_of[heads[0]]["name"]))):
        keep, how = heads[:1], "첫 묶음(합계)"
    if not keep:
        keep, how = heads, "구분할 말이 없어 모든"
    note(notes, "지표", "block", f"항목: 같은 이름이 묶음마다 있음 → {how} 묶음 {[head_of[h]['name'] for h in keep]}",
         dim="항목", applied=[head_of[h]["name"] for h in keep])
    return [i for i in sel if i["itm_id"] not in blocks or blocks[i["itm_id"]]["itm_id"] in keep]


def block_labels(sel, items):
    """고른 항목 중 같은 이름이 여럿 남으면 {itm_id: '묶음 머리 > 이름'} (하나뿐이면 원래 이름 그대로 → {})"""
    cnt = Counter(squash(i["name"]) for i in sel)
    blocks = item_blocks(items)
    return {i["itm_id"]: f"{blocks[i['itm_id']]['name']} > {i['name']}" for i in sel
            if cnt[squash(i["name"])] > 1 and i["itm_id"] in blocks}


def age_by_subject(prof, f, notes):
    """연령을 숫자 없이 말로만('고령자'·'노인' → 65세 이상, filters.연령요청=['말']) 물었는데 표 이름이 그 연령대의 표
    ('…별 고령자 - 시도') → 연령 조건을 떼고 표의 합계 (표가 정한 고령자 = 60세 이상). 전체 연령대 표는 그대로 65세 이상"""
    if "말" not in (f.get("연령요청") or []) or not f.get("연령"):
        return f
    w = next((w for w in AGE_SUBJECT_WORDS if w in squash(prof.get("tbl_nm"))), None)
    if not w:
        return f
    note(notes, "연령", "default", f"연령을 말로만 물었고 표 자체가 '{w}' 표 → 연령 조건 없이 표의 합계",
         requested=f.get("연령"), applied=[])
    return {k: v for k, v in f.items() if k not in ("연령", "연령요청")}


def match_items(prof, f, stems, sex_done, notes, miss=None, level_hit=False, used_extra=(), toks=()):
    """항목 고르기 + 순서로만 묶인 항목이면 묶음 하나로 (pick_block)"""
    return pick_block(_match_items(prof, f, stems, sex_done, notes, miss, level_hit, used_extra, toks),
                      prof["items"], f, stems, notes)


def group_total(sel, words):
    """말이 이름 앞부분(묶음 머리)에 있고 그 묶음의 '계' 가 있으면 계 하나만
    예) '단독주택' → ['단독주택_계', '단독주택_일반', '단독주택_다가구'] → ['단독주택_계'] · '주택_단독주택' 은 그대로"""
    def split(i):
        head, _, tail = str(i["name"]).partition("_")
        return squash(head), squash(tail)
    heads = {h for h, t in map(split, sel) if t in ("계", "합계", "소계") and any(w in h for w in words)}
    return [i for i in sel if split(i)[0] not in heads or split(i)[1] in ("계", "합계", "소계")]


def _match_items(prof, f, stems, sex_done, notes, miss=None, level_hit=False, used_extra=(), toks=()):
    """level_hit: 다른 분류에서 지표·대상을 이미 맞춤 (그러면 항목은 단위·종류만 나누는 것)
    used_extra: 분류에서 이미 쓴 보조 단어 (항목에서 다시 쓰지 않음)
    toks: 재작성 문장의 단어 (분류에서 쓴 단어는 뺀 것) — 슬롯으로 흔한 말만 맞았거나 못 골랐을 때 (text_match)"""
    items = prof["items"]
    names = [i["name"] for i in items]
    plain = [i for i in items if not i.get("is_total")]
    direct = narrow_stems(names, stems)
    sel = [i for i in items if match_name(i["name"], direct)]
    hit = {s for s in direct if any(s in squash(n) for n in names)} - GENERIC_STEMS
    title = squash(prof.get("tbl_nm"))
    if hit and title and all(s in title for s in hit):
        # 맞은 말이 모두 표 이름의 말 ('…가구(일반가구)' 의 '일반가구' = 표 전체) → 조건 말이 항목을 고르면 그 항목
        # ('목욕시설을 함께 쓰는 일반가구' 의 조건 '목욕시설_있음_공동사용' 대신 '일반가구' 전체 값이 나오던 문제)
        ex = extra_stems(f) - set(stems) - set(used_extra) - GENERIC_STEMS
        if ex and any(match_name(n, ex) for n in names):
            sel = group_total([i for i in items if match_name(i["name"], specific_stems(names, ex))], ex)
    elif not hit:
        # 구체적인 단어가 이름에 직접 맞지 않았음 ('가구' 만 '일반가구_계' 에 걸림) → 이름 + 단위로 맞는 항목이 있으면 그쪽
        ctx = [i for i in items if unit_ctx_match(i, stems)]
        # 그것도 없으면 조건·원문표현의 구체적인 말 ('4인 가구' 의 '4인' · '단독주택') — 일반 단어가 먼저 골라 보조 단어를 보지 않던 문제
        ex = extra_stems(f) - set(stems) - set(used_extra) - GENERIC_STEMS
        if not ctx and ex and any(match_name(n, ex) for n in names):
            ctx = group_total([i for i in items if match_name(i["name"], specific_stems(names, ex))], ex)
        if not ctx and toks:  # 그래도 없으면 질문 단어 ('귀화자' ↔ '내국인(귀화·인지)')
            ctx = text_pick(plain, [i["name"] for i in plain], toks, notes, "항목")
        if ctx:
            sel = ctx
    if not sel:  # 보조 단어(조건·국적·원문표현)
        extra = extra_stems(f) - set(stems)
        sel = [i for i in items if extra and match_name(i["name"], specific_stems(names, extra))] \
            if any(match_name(n, extra) for n in names) else []
    if not sel and toks:
        sel = text_pick(plain, [i["name"] for i in plain], toks, notes, "항목")
    sexes = {SEX_ALIAS.get(s, s) for s in (f.get("성별") or [])}
    if sexes and not sex_done:  # 성별이 항목 이름에 있는 표 (남자인구수 …)
        by_sex = pick_sex(sel or items, sexes)
        other = {"남자", "여자"} - sexes
        if not by_sex and sel and other and all(any(asked_sex(i["name"], o) for o in other) for i in sel) \
                and (by_sex := pick_sex(items, sexes)):
            # 원문표현 등으로 고른 항목이 모두 다른 성별 → 요청 성별 항목으로 ('아내가 죽고 재혼한 남자' 의 '아내' → 남편)
            old, new = "·".join(f"'{i['name']}'" for i in sel), "·".join(f"'{i['name']}'" for i in by_sex)
            note(notes, "성별", "sex", f"질문의 성별({', '.join(sorted(sexes))})에 맞춰 {old} 대신 {new} 값을 썼습니다",
                 dim="항목", requested=sorted(sexes), applied=[i["name"] for i in by_sex])
        if by_sex:
            sel = by_sex
        else:
            note(notes, "성별", "missing", f"성별 {sorted(sexes)}: 이 표에 성별 구분 없음",
                 dim="항목", requested=sorted(sexes))
    elif not sexes and sel:
        sel = pick_sex(sel, None)
    if f.get("연령") and any(i.get("kind") == "ages" for i in items):
        ages = age_codes([i for i in items if i.get("kind") == "ages"], f["연령"], notes, "항목")
        if ages:
            sel = ages
    if sel:
        return sel
    if len(items) == 1:  # 고를 것이 없음 (notes 를 남기면 잡음)
        return items
    if len(items) <= 12:
        note(notes, "지표", "default", "항목: 지표·대상과 맞는 항목 없음 → 항목 전체",
             dim="항목", requested=requested_of("지표", f), applied=[i["name"] for i in items])
        return items
    tot = [i for i in items if i["is_total"]]
    if not tot and stems and not level_hit and measure_like(names):
        if miss is not None:
            miss.append("항목")
        note(notes, "지표", "missing", f"항목: 요청 지표 {requested_of('지표', f)} 가 이 표에 없음 "
                                       f"(있는 지표: {', '.join(names[:4])} … — 대신 쓰지 않음)",
             dim="항목", requested=requested_of("지표", f), applied=[])
        return items[:1]
    tot = tot or items[:1]
    note(notes, "지표", "default", f"항목: 지표·대상과 맞는 항목 없음 → '{tot[0]['name']}'",
         dim="항목", requested=requested_of("지표", f), applied=[tot[0]["name"]])
    return tot


def target_missing(prof, f, notes, loose):
    """분류의 코드를 일반 단어로만 골랐는데(loose) 요청 대상(일반 단어 제외)이 표 이름·분류·코드·항목 어디에도 없으면
    notes 에 남김 → 다른 대상('총인구')의 값을 그 대상의 값처럼 답하지 않게.
    loose 가 없으면 보지 않음: 대상 슬롯에는 '일반가구'·'혼인' 처럼 표 전체를 말하는 단어가 많아 메모가 잡음이 됨"""
    if not loose:
        return
    from backend.rag.search.resolve import indicator_core, indicator_stems
    names = [prof.get("tbl_nm") or ""] + [i["name"] for i in prof["items"]]
    for l in prof["levels"]:
        names += [l["obj_nm"]] + [c["name"] for c in l["codes"]]
    sq = [squash(n) for n in names]
    for t in f.get("대상") or []:
        w = squash(t)
        if len(w) < 2 or w in GENERIC_STEMS:
            continue
        core = indicator_core(w)
        stems = term_stems([w]) | (indicator_stems(core) if core else set())
        if any(s in n for s in stems for n in sq) or contained_names(names, {w}):
            continue
        note(notes, "지표", "default", f"대상 '{t}' 에 맞는 분류·항목이 이 표에 없음 → 이 표의 값은 '{t}' 의 값이 아님",
             requested=[t], applied=[])


def recent_cutoff(last, f, min_year, notes, unavailable):
    """'요즘·최근'(시점요청=최신) 인데 값이 있는 최신 연도가 min_year 전 → 오래된 값으로 대신하지 않고 '없음' (True)"""
    if "최신" not in (f.get("시점요청") or []) or last is None or int(last) >= min_year:
        return False
    want = f"최근({min_year}년 이후)"
    note(notes, "시점", "missing", f"{want} 자료 없음 (이 표는 {last}년까지) — 오래된 값으로 대신하지 않음",
         requested=want, applied=[])
    unavailable.update(requested=want, available=f"~{last}")
    return True


# ── View 만들기 ─────────────────────────────────────────────────
SHARE_KINDS = {"연령": "ages", "성별": "sex", "국적": "nationality", "조건": "other"}


def share_totals(dims, share):
    """비율 질문('X 중 Y 의 비율')의 부분 Y 슬롯으로 좁힌 칸 → 그 칸의 계도 함께 (분모가 같은 표 안에 있게).
    share = 부분 슬롯 이름 ({'연령'}). 지역 칸은 건드리지 않음 (경기도 질문에 전국이 끼지 않게)"""
    kinds = {SHARE_KINDS[s] for s in share or () if s in SHARE_KINDS}
    for i, (l, sel) in dims.items():
        if l["kind"] not in kinds or not sel or any(c["is_total"] for c in sel):
            continue
        totals = [c for c in l["codes"] if c["is_total"]]
        total = next((c for c in totals if c["code"] == l.get("default_code")), None) or min(
            totals, key=lambda c: c.get("depth") or 0, default=None)
        if total is None:
            continue
        dims[i] = (l, [total, *sel])  # 사용자 주의사항이 아니라 메모는 남기지 않음


POP_DENOM_NAMES = {"총인구", "주민등록인구"}
POP_RATIO_RE = re.compile(r"인구\s*대비|비율|비중|구성비|%")
NON_POP_DENOM_RE = re.compile(r"(?:가구|혼인|출생|주택|세대|건수)\s*대비")


def _wants_pop_ratio(f, text=None):
    """인구 대비 비율·비중·구성비 요청인가 (가구·혼인 대비 등 비인구 분모는 제외)"""
    texts = [str(x) for k in ("지표", "대상", "조건", "원문표현") for x in (f.get(k) or [])]
    if text:
        texts.append(str(text))
    joined = " ".join(texts)
    if NON_POP_DENOM_RE.search(joined):
        return False
    return f.get("의도") == "구성비" or bool(POP_RATIO_RE.search(joined))


def pop_ratio_slices(dims, f, text=None, tbl_nm=""):
    """인구 대비 비율 요청(또는 '인구'로 총인구만 걸리고 조건에 표 주제어가 있는 경우)에
    같은 분류의 총인구('총인구'·'주민등록인구')와 분자('합계' 등)를 함께 남김"""
    want_ratio = _wants_pop_ratio(f, text)
    title = squash(tbl_nm)
    extra = extra_stems(f)
    for i, (l, sel) in dims.items():
        if l["kind"] != "other" or not sel:
            continue
        codes = l["codes"]
        pop_codes = [c for c in codes if not c["is_total"] and squash(c["name"]) in POP_DENOM_NAMES]
        if not pop_codes:
            continue
        sel_ids = {c["code"] for c in sel}
        pop_ids = {c["code"] for c in pop_codes}
        totals = [c for c in codes if c["is_total"]]
        keep = set(sel_ids)
        if want_ratio and not (sel_ids & pop_ids):
            keep.add(pop_codes[0]["code"])
        elif sel_ids <= pop_ids and totals and (want_ratio or (title and any(s in title for s in extra))):
            keep.add(totals[0]["code"])
        if keep != sel_ids:
            dims[i] = (l, [c for c in codes if c["code"] in keep])


def build_view(tbl_id, f, num, con=None, text=None, share=(), pick=None):
    # text = 재작성 문장 (주면 슬롯이 약할 때 그 단어로 값을 고름 — text_match. run.py 가 설정 view_text_match 일 때만 넘김)
    # share = 비율 질문의 부분 슬롯 ({'연령'}) — 그 칸의 계도 함께 (share_totals. run.py 가 비율 질문일 때만 넘김)
    # pick = 행·열 정의 문맥 {question, rewritten, model} — 규칙이 약하면 HCX 가 항목·분류 값을 다시 고름
    #        (llm_pick.py. run.py 가 설정 view_llm_pick 일 때 단위의 첫 View 에만 넘김)
    # f = 슬롯 dict (연령은 {"from","to"}), num = id 번호 자리 ('질문ID-순위', 예: '12-1')
    # 반환: (record dict = 카드, notes = 못 맞춘 조건 메모 dict 목록 — record["notes"] 와 같은 것)
    # id = view::표key::주기::번호::종류 (예: view::101_DT_1B040A3::Y::12-1::trend)
    own = con is None
    con = con or connect()
    notes = []
    try:
        prof = ensure_normalized(con, tbl_id)
        if prof is None:
            raise FileNotFoundError(f"원본 CSV 없음: {tbl_id}")
        f = age_by_subject(prof, f, notes)  # '고령자'(말로만) × 고령자 표 → 연령 조건 없이 표의 합계
        f = resolve_conds(prof, f)  # '화장실 2개' → 이 표의 '화장실시설_2개'
        stems = term_stems((f.get("지표") or []) + (f.get("대상") or []))
        toks = text_match.tokens(text, f) if text else []
        outside, unavailable = {}, {}
        se, years = match_period(prof, f, notes, outside, unavailable)
        dims, miss, loose = {}, [], []
        for l in prof["levels"]:
            used = {w for n in notes if n["type"] == "text" for w in n["requested"] or []}  # 한 단어는 한 칸에서만
            sel = od_codes(l, f, notes)  # 전출지 × 전입지 행렬의 칸 (출발지·도착지 슬롯이 있을 때만)
            if sel is None:
                sel = match_level(l, f, stems, notes, miss, [t for t in toks if t not in used],
                                  loose if l["kind"] == "other" else None, tbl_nm=prof.get("tbl_nm") or "")
            dims[l["level"]] = (l, sel)
        share_totals(dims, share)  # 'X 중 75세 이상의 비율' → 연령 칸에 계도
        pop_ratio_slices(dims, f, text, prof.get("tbl_nm") or "")  # 인구 대비 비율 → 분자 + 총인구/주민등록인구 함께
        # 지역을 물었는데 이 표에 지역 분류가 없으면 메모 (
        # → 답변이 전국 값을 요청 지역 값처럼 말함). 메모가 있으면 답변 문맥 정렬에서 뒤로 가고, LLM 에도 경고로 전달됨
        want_geo = [r for r in (f.get("지역") or []) if r not in ("전국", "전체")]
        od_geo = any(od_side(l) and any(not c["is_total"] for c in sel) for l, sel in dims.values())
        if want_geo and not od_geo and not any(l["kind"] == "regions" for l in prof["levels"]):
            note(notes, "지역", "default", f"지역 {want_geo}: 이 표에는 지역 구분이 없음 → 전국 값",
                 requested=want_geo, applied=["전국"])
        # 성별 분류가 없는 표: 성별이 다른 분류의 코드 이름 끝에 있을 수 있음 ('기대수명 - 남')
        sexes = {SEX_ALIAS.get(s, s) for s in (f.get("성별") or [])}
        sex_done = any(l["kind"] == "sex" for l in prof["levels"])
        for i, (l, sel) in dims.items():
            if sex_done or l["kind"] in ("regions", "ages") or len(sel) < 2:
                continue
            picked = pick_sex(sel, sexes or None)
            if picked and len(picked) < len(sel):
                dims[i] = (l, picked)
                sex_done = sex_done or bool(sexes)
        level_hit = bool(stems) and any(l["kind"] in ("other", "nationality") and l["obj_nm"] not in miss
                                        and any(not c["is_total"] and match_name(c["name"], stems) for c in sel)
                                        for l, sel in dims.values())
        # 분류에서 이미 고른 보조 단어 (조건 '단독주택' 을 거처 분류에서 썼으면 항목에서 다시 쓰지 않음)
        used_extra = {s for s in extra_stems(f) for l, sel in dims.values()
                      if l["kind"] in ("other", "nationality") and any(not c["is_total"] and s in squash(c["name"]) for c in sel)}
        used = {w for n in notes if n["type"] == "text" for w in n["requested"] or []}
        items = match_items(prof, f, stems, sex_done, notes, miss, level_hit, used_extra, [t for t in toks if t not in used])
        items = move_items(items, f, notes)  # 이동 '전입' → '총전입' (순이동을 묻지 않았으면 순이동 항목 뺌)
        target_missing(prof, f, notes, loose)
        if pick:
            from backend.rag.view.llm_pick import refine
            dims, items = refine(prof, f, dims, items, notes, loose, miss, pick)
        labels = block_labels(items, prof["items"])  # 같은 이름이 여러 묶음에서 남으면 '65~69세_계 > …'
        itm_label = ("CASE itm_id " + " ".join(f"WHEN {sql_str(k)} THEN {sql_str(v)}" for k, v in labels.items())
                     + " ELSE itm_nm END") if labels else "itm_nm"

        where = [f"prd_se = {sql_str(se)}", f"itm_id IN ({', '.join(sql_str(i['itm_id']) for i in items)})"]
        for i, (l, sel) in dims.items():
            if sel:
                where.append(f"c{i}_code IN ({', '.join(sql_str(c['code']) for c in sel)})")
        latest_check = not f.get("시점") and f.get("의도") != "추이"
        # 값 읽을 곳 (parquet 또는 PostgreSQL — data_engine/stat_store.py). PostgreSQL 이면 아래 조건으로 먼저 거른 행만 가져옴
        rel = stat_store.relation(con, prof, where if latest_check else where + [f"year IN ({', '.join(map(str, years))})"],
                                 base=VIEW_OUT_DIR)
        if latest_check:
            # "최신" = 이 조건에 실제 값이 있는 가장 최근 연도 (최신 연도가 '-' 로만 채워진 표가 있음)
            y = con.execute(f"SELECT max(year) FROM {rel} "
                            f"WHERE {' AND '.join(where)} AND value IS NOT NULL").fetchone()[0]
            if y is not None and y != years[-1]:
                note(notes, "시점", "latest_shift", f"최신 {years[-1]} 은 값이 없어 값이 있는 최신 {y} 사용",
                     requested=[years[-1]], applied=[int(y)])
                years = [int(y)]
            from backend.core.settings import get_settings
            recent_cutoff(int(y) if y is not None else years[-1], f, get_settings().recent_min_year, notes, unavailable)
        where.append(f"year IN ({', '.join(map(str, years))})")
        if unavailable:  # 요청한 시점의 자료 없음 → 값 없는 View (답변이 다른 해 값을 그 시점 값처럼 말하지 않게)
            where.append("FALSE")
        label_cols = [f"c{i}_label AS \"{l['obj_nm']}\"" for i, (l, _) in dims.items()]
        order = ["period_date"] + [f"c{i}_ord" for i in dims] + ["itm_ord"]
        df = con.execute(f'''
            SELECT period_label AS 시점, {', '.join(label_cols) + ',' if label_cols else ''}
                   {itm_label} AS 항목, value AS 값, unit AS 단위, symbol AS 부호
            FROM {rel} WHERE {' AND '.join(where)}
            ORDER BY {', '.join(order)} LIMIT {MAX_ROWS + 1}''').df()
    finally:
        if own:
            con.close()
    if len(df) > MAX_ROWS:
        df = df.head(MAX_ROWS)
        note(notes, "행수", "truncated", f"행이 {MAX_ROWS}개를 넘어 앞부분만 사용", applied=MAX_ROWS)
    if df.empty:
        note(notes, "행수", "empty", "조건에 맞는 값이 없음 (빈 View)", applied=0)

    view_id = f"view::{prof['table_key']}::{se}::{num}::{view_type_of(f)}"
    vdir = VIEW_OUT_DIR / "views"
    vdir.mkdir(parents=True, exist_ok=True)
    df.to_csv(vdir / (re.sub(r"[^\w\-]+", "_", view_id) + ".csv"), index=False, encoding="utf-8-sig")

    applied = {"시점": f"{years[0]}~{years[-1]}" if len(years) > 1 else str(years[0])}
    for i, (l, sel) in dims.items():
        applied[l["obj_nm"]] = [c["std"] for c in sel][:30]
    item_names = [labels.get(i["itm_id"], i["name"]) for i in items]
    units = sorted({u for u in df["단위"].dropna().unique() if u}) if not df.empty else []
    cond_txt = " ".join(f"{k} {' '.join(v[:5]) if isinstance(v, list) else v}" for k, v in applied.items() if v)
    meta = meta_profile_of(prof["tbl_id"])
    geo = sorted({c.get("geo_type") for l, sel in dims.values() if l["kind"] == "regions" for c in sel if c.get("geo_type")})
    latest = (prof.get("latest") or {}).get(se, {}).get("year")
    table = df.drop(columns=["단위", "부호"])
    record = {
        "id": view_id,
        "lexical_text": " ".join([prof["tbl_nm"], prof["survey_nm"], cond_txt, " ".join(item_names), " ".join(units)]),
        "table": {"columns": list(table.columns),
                  "rows": table.astype(object).where(pd.notna(table), None).values.tolist()},
        "doc_type": "view",
        "parent_id": f"table::{prof['table_key']}",
        "metadata": {"survey_nm": prof["survey_nm"], "category": meta.get("category"),
                     "survey_type": meta.get("survey_type"), "view_type": view_type_of(f),
                     "prd_se": se, "prd_from": str(years[0]), "prd_to": str(years[-1]),
                     "is_latest": latest is not None and years[-1] == latest,
                     "unit": " ".join(units), "geo_level": geo[0] if len(geo) == 1 else (geo or None),
                     "n_points": int(df["값"].notna().sum()) if not df.empty else 0,
                     "items": item_names,
                     "dims": [l["obj_nm"] for l, sel in dims.values() if len(sel) > 1],
                     **({"indicator_missing": miss} if miss else {}),
                     **({"period_outside": outside} if outside else {}),
                     **({"period_unavailable": unavailable} if unavailable else {})},
        "source": {"table_key": prof["table_key"], "file": prof["file"], "org_id": prof["org_id"],
                   "tbl_id": prof["tbl_id"], "prd_se": se, "itm_id": [i["itm_id"] for i in items],
                   "dims": {f"c{i}": {"codes": [c["code"] for c in sel]} for i, (l, sel) in dims.items()},
                   "period": {} if f.get("의도") == "추이" and not f.get("시점") else {"in": [str(y) for y in years]},
                   "kosis_url": KOSIS_URL.format(org=prof["org_id"], tbl=prof["tbl_id"])},
        "notes": notes,  # 못 맞춘 조건 (dict 목록, 위 note() 형식)
    }
    return record, notes


VIEW_TYPE = {"추이": "trend", "비교": "breakdown", "순위": "breakdown", "값 조회": "value"}
KOSIS_URL = "https://kosis.kr/statHtml/statHtml.do?orgId={org}&tblId={tbl}"
_meta = {}


def view_type_of(f):
    # 의도 슬롯 → View 종류 (id 끝자리와 metadata.view_type)
    return VIEW_TYPE.get((f or {}).get("의도"), "value")


def meta_profile_of(tbl_id):
    # 카탈로그 정보(category, survey_type)는 메타 프로필에서
    if not _meta:
        from backend.rag.ingestion.meta_profile import load_meta_profiles
        _meta.update({p["tbl_id"]: p for p in load_meta_profiles()})
    return _meta.get(tbl_id, {})
