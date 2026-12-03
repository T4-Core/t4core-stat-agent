"""
조건 검증·되묻기 — 필수 슬롯 3개 (시점·지역·대상)

  시점 규칙 (configs/pipeline.yaml)
    - 질문에 '요즘·최근·근래·요새·최신' → 시점을 비우고 시점요청=최신 (표마다 가진 최신 연도, recent_min_year 전에 끝난 표는 '없음')
    - 질문에 '현재·지금' → current_year 한 해 + 시점요청=현재 (그 해가 없는 표는 다른 해로 대신하지 않고 '없음'). 요즘류보다 먼저
    - 시점이 비었는데 '추이·변화…' 또는 의도 '추이' → 최근 trend_years 년 (2022~2026년)   ('추이'가 '최근'보다 우선)
    - 시점이 비었는데 비교축이 연도(해끼리 비교: '혼인건수가 가장 적은 해는?') → year_compare_years
        0(기본) = 시점을 비워 둠 → View 가 표의 수록 기간 전체를 씀 (되묻기에서도 시점이 빠졌다고 보지 않음)
        N       = 최근 N년
    - 표에 그 해가 없으면 되묻지 않고 View 단계(resolve·build_view)의 '최신 자료 대체'와 메모로 처리
  대상 = 대상 또는 지표 중 하나라도 CSV 의 행(항목·분류 값)에 접지되면 충족
  지역 = 지역 슬롯 값이 있으면 충족 ('전국' 포함). 없으면 되묻기

  누락이 있으면 검색을 멈추고 Clarification 목록 반환. 후보는 CSV 값 사전에서:
    지역 : 접지된 대상의 표들이 가진 지역 (전국 → 시도 → 그 밖, 표 수 순)
    시점 : 그 표들에 실제로 있는 연도 모두 — 실측 연도(최신 순) 먼저, 장래추계 미래 연도는 뒤, 질문의 출생연도는 항상 + '최근 N년' 범위(실측)
    대상 : 질문 속 대상 표현과 비슷한 CSV 이름 (포함 → 유사도), 없으면 많이 쓰이는 항목
  사용자가 고른 값은 apply_selections 로 슬롯에 넣고 다시 접지 (HCX 다시 안 부름)
"""
import re

from backend.rag.ingestion.normalize import SIDO_CANON
from backend.rag.query_analyzer.grounding import target_tables, target_values

# 질문에 시점이 '명시'됐는가 — 연도·작년·N년 전·최근 N년·월·분기 등. 명시가 없으면 재작성 모듈의 시점 추정('요즘' → 최신 연도)을
# 설정 규칙('요즘' → 표마다 최신, '현재' → current_year, '추이' → 최근 N년)으로 바꿈. '최근 3년'처럼 기간이 명시된 표현은 그대로 둠
EXPLICIT_TIME_RE = re.compile(r"(?<!\d)(?:19|20)\d{2}(?!\d)|\d+\s*(?:년|개년)|작년|올해|금년|전년|내년|재작년|지난\s*해|\d+\s*월|분기|반기|"
                              r"(?:일|이|삼|사|오|육|칠|팔|구|십)\s*년\s*(?:간|전|동안)")


# 출생 사건을 묻는가 — 슬롯의 출생아수·출생건수, 또는 질문의 '태어났'·'태어난 아이'.
# '1983년에 태어난 사람' 의 '태어난' · '1983년생의 누적 출산 비율' 의 '출산'(그 무리가 낳음) 은 아님
COHORT_SLOT_RE = re.compile(r"^출생연도\s*=\s*((?:19|20)\d{2})(?:\s*~\s*((?:19|20)\d{2}))?")
BIRTH_SLOT_RE = re.compile(r"출생(?!\s*(?:연도|년도|년|지))")
BIRTH_TEXT_RE = re.compile(r"태어났|태어나요|태어나나|태어난\s*(?:아이|아기|애|신생아|수)|출생아|출생\s*(?:건수|수)")


def born_event(slots, question):
    """출생 사건(그 해에 태어난 수)을 묻는가 — 슬롯(지표·대상) 또는 질문 문장. 검색(search/query.py)도 같이 씀"""
    words = [str(v) for k in ("지표", "대상") for v in (slots or {}).get(k) or []]
    return any(BIRTH_SLOT_RE.search(w) for w in words) or bool(BIRTH_TEXT_RE.search(question or ""))


def cohort_as_time(raw_slots, question):
    """'2005년생인데 몇 명 태어났어' → 출생 사건을 묻는데 시점이 없으면 출생연도 = 시점 (그 해에 태어난 수)
    → (raw_slots, 적용한 규칙). 출생 사건이 아니거나 시점이 따로 있으면 그대로 (출생연도는 분류 조건)"""
    if raw_slots.get("시점"):
        return raw_slots, []
    conds = raw_slots.get("조건") or []
    hits = [(c, m) for c in conds if (m := COHORT_SLOT_RE.match(str(c).strip()))]
    if not hits:
        return raw_slots, []
    if not born_event(raw_slots, question):
        return raw_slots, []
    years = []
    for _, m in hits:
        a = int(m.group(1))
        years += range(a, int(m.group(2) or a) + 1)
    years = sorted(set(years))
    rest = [c for c in conds if c not in {c for c, _ in hits}]
    out = {**raw_slots, "시점": [f"{y}년" for y in years], "조건": rest}
    span = f"{years[0]}년" if len(years) == 1 else f"{years[0]}~{years[-1]}년"
    return out, [f"출생 수를 묻는 출생연도 {[c for c, _ in hits]} → 시점 {span} (그 해에 태어난 수)"]


def _current_word(q, s):
    """'현재·지금' (띄어쓰기 뺀 질문). '지금까지' 는 기간이라 아님"""
    return next((w for w in s.current_words if re.search(re.escape(w) + r"(?!까지)", q)), None)


def apply_time_rules(raw_slots, question, intents, s):
    """시점 규칙 → (raw_slots, 적용한 규칙 목록). 질문에 시점이 명시돼 있으면 그대로"""
    raw_slots, born = cohort_as_time(raw_slots, question)   # '2005년생 … 몇 명 태어났어' → 시점 2005년
    if born:
        return raw_slots, born
    if EXPLICIT_TIME_RE.search(question or ""):
        return raw_slots, []
    q = re.sub(r"\s+", "", question or "")
    trend = any(w in q for w in s.trend_words) or any(i in s.trend_intents for i in intents or [])
    current = _current_word(q, s)
    recent = next((w for w in s.recent_words if w in q and w not in s.current_words), None)
    prev = raw_slots.get("시점")
    tag = f" (재작성 모듈 추정 {prev} 대신)" if prev else ""
    axis = year_axis(raw_slots, s)
    if axis and not trend:
        if s.year_compare_years > 0:
            yrs = list(range(s.base_year - s.year_compare_years + 1, s.base_year + 1))
            return ({**raw_slots, "시점": [f"{y}년" for y in yrs]},
                    [f"비교축 '{axis}'(해끼리 비교) → 최근 {s.year_compare_years}년 ({yrs[0]}~{yrs[-1]}년){tag}"])
        return ({**raw_slots, "시점": []}, [f"비교축 '{axis}'(해끼리 비교) → 시점 없이 표의 수록 기간 전체{tag}"])
    if trend:
        yrs = s.trend_range()
        why = next((w for w in s.trend_words if w in q), None) or "의도 추이"
        return ({**raw_slots, "시점": [f"{y}년" for y in yrs]},
                [f"'{why}' → 최근 {s.trend_years}년 ({yrs[0]}~{yrs[-1]}년){tag}"])
    if current:  # 그 해 자료만 (없으면 View 가 '없음')
        return ({**raw_slots, "시점": [f"{s.current_year}년"], "시점요청": ["현재"]},
                [f"'{current}' → {s.current_year}년만 (없으면 없음){tag}"])
    if recent:  # 연도를 정하지 않고 표마다 가진 최신 연도 (공표가 늦은 표도 후보로)
        return ({**raw_slots, "시점": [], "시점요청": ["최신"]},
                [f"'{recent}' → 시점 없이 가진 표 중 최신 ({s.recent_min_year}년 전에 끝난 표는 없음){tag}"])
    return raw_slots, []


def apply_time_rules_subs(sub_slots, question, intents, s):
    """재작성 모듈이 나눈 하위 질문 슬롯에도 같은 시점 규칙 (하위 단위에 HCX 추정 연도가 남지 않게)"""
    return [apply_time_rules(ss, question, intents, s)[0] for ss in sub_slots or []] if sub_slots else sub_slots


def year_axis(raw_slots, s):
    """비교축이 연도(해끼리 비교)면 그 축 이름, 아니면 None"""
    return next((a for a in (raw_slots or {}).get("비교축") or [] if a in s.year_axes), None)


def missing_required(grounded, raw_slots, s):
    """→ [(슬롯, 이유)]"""
    out = []
    whole_period = year_axis(raw_slots, s) and s.year_compare_years <= 0   # 수록 기간 전체를 쓰므로 시점이 없어도 됨
    latest = "최신" in (raw_slots.get("시점요청") or [])                      # '요즘' 을 일부러 비운 시점 — 되묻지 않음
    if "시점" in s.required_slots and not grounded.get("시점") and not whole_period and not latest:
        out.append(("시점", "시점이 없음 (연도·'최근'·'추이' 같은 표현이 없음)"))
    if "지역" in s.required_slots and not grounded.get("지역"):
        out.append(("지역", "지역이 없음"))
    if "대상" in s.required_slots and not target_values(grounded):
        raw = [v for k in ("지표", "대상") for v in raw_slots.get(k) or []]
        out.append(("대상", f"대상·지표 {raw} 를 CSV 의 항목·분류에서 찾지 못함" if raw else "무엇의 통계인지(대상·지표)가 없음"))
    return out


def _region_order(v):
    n = v["value"]
    return (0 if n == "전국" else 1 if n in SIDO_CANON else 2, -v["n_tables"], n)


def asked_years(raw_slots):
    """질문에 나온 해 중 시점이 아닌 것 — 출생연도 조건 ('출생연도=1985년생' → [1985])"""
    out = []
    for c in (raw_slots or {}).get("조건") or []:
        if m := COHORT_SLOT_RE.match(str(c).strip()):
            out += range(int(m.group(1)), int(m.group(2) or m.group(1)) + 1)
    return list(dict.fromkeys(out))


def options_for(slot, grounded, raw_slots, lex, s):
    tbls = target_tables(grounded)
    tbl_ids = sorted(tbls) if tbls else None
    if slot == "지역":
        vals = sorted(lex.idx.values("지역", tbl_ids=tbl_ids, scope=lex.scope), key=_region_order)
        return [{"option_id": f"지역-{i}", "value": v["value"], "label": v["value"], "n_tables": v["n_tables"],
                 "example_tables": v["example_tables"]} for i, v in enumerate(vals[:s.n_options], 1)], True
    if slot == "시점":
        # 표에 있는 연도 모두 (n_options 제한 없음 — 화면이 스크롤로 보여 줌). 실측 연도(기준 연도까지) 먼저,
        # 장래추계의 미래 연도는 뒤 (추계 표가 섞이면 앞 20개가 2054~2072년으로 차던 문제). 질문의 해('1985년생') 맨 앞
        yc = lex.idx.years(set(tbl_ids) if tbl_ids else None, scope=lex.scope)
        real = sorted((y for y in yc if y <= s.base_year), reverse=True)
        future = sorted(y for y in yc if y > s.base_year)
        asked = [y for y in asked_years(raw_slots) if y in yc]
        span = (real if len(real) >= 2 else sorted(yc, reverse=True))[:s.trend_years]
        opts = []
        if len(span) >= 2:
            opts.append({"option_id": "시점-range", "value": f"{span[-1]}~{span[0]}년",
                         "label": f"최근 {len(span)}개 연도 ({span[-1]}~{span[0]}년)", "n_tables": min(yc[y] for y in span),
                         "example_tables": []})
        opts += [{"option_id": f"시점-{y}", "value": f"{y}년", "label": f"{y}년", "n_tables": yc[y], "example_tables": []}
                 for y in dict.fromkeys(asked + real + future)]
        return opts, True
    if slot == "대상":
        raw = [v for k in ("지표", "대상") for v in raw_slots.get(k) or []]
        names = []
        for r in raw:
            names += lex.suggest(r, "대상", k=s.n_options)
        if not names:
            names = lex.suggest("", "대상", k=s.n_options)
        out = []
        for i, n in enumerate(dict.fromkeys(names), 1):
            h = lex.best(n, "지표")
            out.append({"option_id": f"대상-{i}", "value": n, "label": n, "n_tables": h.n_tables if h else 0,
                        "example_tables": (h.tables if h else [])[:3]})
        return out[:s.n_options], True
    return [], False


def check(grounded, raw_slots, lex, s):
    """→ Clarification 목록 (빈 목록 = 필수 슬롯 충족)"""
    out = []
    for slot, reason in missing_required(grounded, raw_slots, s):
        opts, multi = options_for(slot, grounded, raw_slots, lex, s)
        out.append({"slot": slot, "reason": reason, "options": opts, "multi": multi,
                    "answer_hint": f"POST /api/v1/rag/clarify  selections={{\"{slot}\": [<option.value>, …]}}"})
    return out


def apply_selections(raw_slots, selections):
    """사용자가 고른 값 → 슬롯 (문자열 목록, 재작성 모듈 슬롯과 같은 모양). 대상 선택은 지표 슬롯으로 (CSV 이름이므로)"""
    out = {k: list(v) for k, v in (raw_slots or {}).items()}
    for slot, vals in (selections or {}).items():
        vals = [vals] if isinstance(vals, str) else list(vals or [])
        if not vals:
            continue
        if slot == "대상":
            out["지표"] = vals
        elif slot == "시점":
            out["시점"] = vals
        else:
            out[slot] = vals
    return out

