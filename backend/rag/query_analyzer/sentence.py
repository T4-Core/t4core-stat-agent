"""슬롯 → 문장 (코드 템플릿, HCX 호출 없음)

검증된 슬롯 값을 정해진 순서로 이어 붙여 검색용 명사구를 만듦. 슬롯에 없는 말은 끼어들지 않음
순서: 시점 → 지역 → 전출지→전입지 → 국적 → 성별 → 연령 → 조건 → 대상 → 이동 → 지표 → 비교축 → 의도어
"""
import re

INTENT_WORD = {"값 조회": "", "구성비": "", "추이": "추이", "비교": "비교", "순위": "순위", "증감": "증감",
               "증감률": "증감률", "합계": "합계", "범위 밖": ""}
# 의도어를 붙이는 순서 — 계산 의도를 맨 끝에. 모듈 2 는 문장 끝 의도어로 measure 를 정하므로
# ['증감', '추이'] 가 '… 증감 추이' 가 되면 추이(raw)로 읽혀 증감 계산이 빠짐 → '… 추이 증감'
INTENT_ORDER = ["값 조회", "범위 밖", "추이", "비교", "합계", "순위", "구성비", "증감", "증감률"]
# 맨 수량 값 ('2개'·'1인'·'3개 이상') — 값만으로는 무엇의 수인지 모름
BARE_QTY_RE = re.compile(r"^\d+(?:\.\d+)?\s*(?:개|인|명|대|실|칸|층|회|건|가구|호|채|동|곳)(?:\s*(?:이상|이하|미만|초과))?$")


def cond_text(c):
    """조건 '축=값' → 검색·View 에 쓸 말. 보통은 값만 ('혼인상태=미혼' → '미혼'),
    값이 맨 수량이면 축을 살림 ('화장실 수=2개' → '화장실 2개' — '2개' 만으로는 화장실·부엌·출입구 중 무엇인지 모름)"""
    c = str(c)
    if "=" not in c:
        return c
    axis, val = (x.strip() for x in c.split("=", 1))
    if BARE_QTY_RE.match(val):
        axis = re.sub(r"\s*수$", "", axis)  # '화장실 수' · '가구원수' → '화장실' · '가구원'
        return f"{axis} {val}" if axis else val
    return val


def _ranges(nums):
    """정렬된 숫자 목록 → 연속 구간 [(시작, 끝), ...]"""
    out = []
    for n in sorted(set(nums)):
        if out and n == out[-1][1] + 1:
            out[-1][1] = n
        else:
            out.append([n, n])
    return [tuple(x) for x in out]


def format_time(values):
    """시점 목록 → 문장 조각. 연속 연도는 '2020~2024년', 떨어진 연도는 '2019년, 2023년'
    같은 해의 연속 월은 '2024년 7~9월'. 연도만 있는 값과 월 값이 섞이면 각각 만든 뒤 이어 붙임
    그 밖의 표기('2024년 1분기' 등)는 버리지 않고 그대로 뒤에 붙임 — 지금은 검증이 연도·월로만 남기지만, 다른 경로로
    들어온 시점이 문장에서 소리 없이 빠지지 않게"""
    years, months, other = [], {}, []
    for v in values:
        m = re.fullmatch(r"(\d{4})년(?: (\d{1,2})월)?", str(v).strip())
        if not m:
            if str(v).strip():
                other.append(str(v).strip())
            continue
        if m.group(2):
            months.setdefault(int(m.group(1)), []).append(int(m.group(2)))
        else:
            years.append(int(m.group(1)))
    parts = [f"{a}년" if a == b else f"{a}~{b}년" for a, b in _ranges(years)]
    for y in sorted(months):
        parts += [f"{y}년 {a}월" if a == b else f"{y}년 {a}~{b}월" for a, b in _ranges(months[y])]
    return ", ".join(parts + list(dict.fromkeys(other)))


def _ns(s):
    return re.sub(r"\s+", "", str(s))


def slots_to_sentence(slots, intent=None, extra=()):
    """검증된 슬롯 → 검색용 명사구. 슬롯이 모두 비면 빈 문자열
    의도: 원 질문은 목록(의도어를 INTENT_ORDER 순서로 붙임 — 계산 의도가 끝), 하위 질문은 하나
    extra: 조건 자리에 넣을 말 (숫자 기준 '가구원수 99,000명 이상' — validate.thresholds)"""
    s = slots or {}
    intent = intent if intent is not None else s.get("의도", "값 조회")
    intents = [intent] if isinstance(intent, str) else list(intent or [])
    parts = [format_time(s.get("시점", []))]
    parts += s.get("지역", [])

    frm, to = s.get("전출지", []), s.get("전입지", [])  # 전출지→전입지
    if frm and to:
        parts.append(f"{' '.join(frm)}→{' '.join(to)}")
    else:
        parts += frm + to

    parts += s.get("국적", []) + s.get("성별", []) + s.get("연령", [])
    parts += [cond_text(c) for c in s.get("조건", [])]  # '혼인상태=미혼' → '미혼' · '화장실 수=2개' → '화장실 2개'
    parts += [x for x in extra or [] if x]

    # 대상과 지표가 겹치면 한 번만 ('출생아' + '출생아수' → '출생아수', '인구' + '인구' → '인구')
    indicators = s.get("지표", [])
    targets = [t for t in s.get("대상", []) if not any(_ns(i).startswith(_ns(t)) for i in indicators)]
    parts += targets + s.get("이동", []) + indicators
    parts += [a if a.endswith("별") else f"{a}별" for a in s.get("비교축", [])]  # '시도' → '시도별', '성별'은 그대로

    words = [p for p in parts if p]
    order = sorted(intents, key=lambda i: INTENT_ORDER.index(i) if i in INTENT_ORDER else len(INTENT_ORDER))
    words += [w for w in (INTENT_WORD.get(i, "") for i in order) if w]  # 값 조회·구성비·범위 밖은 붙이지 않음
    return " ".join(dict.fromkeys(words))  # 같은 말이 두 번 나오지 않게


def threshold_text(thresholds):
    """validate.thresholds → 문장 조각 ['가구원수 99,000명 이상']"""
    return [f"{t['말']} {t['표기']}" for t in thresholds or []]


def build_sentences(v):
    """validate_slots() 결과 → {"rewritten", "sub_questions"}"""
    subs = [slots_to_sentence(x) for x in v.get("sub_slots", [])]
    return {"rewritten": slots_to_sentence(v["slots"], extra=threshold_text(v.get("thresholds"))),
            "sub_questions": [x for x in subs if x]}
