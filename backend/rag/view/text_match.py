"""질문 문장의 단어로 표의 행·열 고르기 — 슬롯으로 흔한 말만 맞았거나 아무것도 못 골랐을 때 build.py 가 부른다

  재작성 문장('2024년 전국 귀화자 인구수') → 단어 → 찾은 표의 값 이름과 점수 → 칸마다 가장 잘 맞는 값
  슬롯 단어가 값 이름에 그대로 없는 경우를 살림: '귀화자' ↔ '내국인(귀화·인지)' · '단독주택' ↔ '단독주택_계'
  규칙만 씀 (임베딩·LLM 없음). 재작성 문장은 분석이 끝난 슬롯으로 만든 문장이라 동의어는 이미 정리돼 있음
  (analyze.refresh_rewritten) — 슬롯에서 빠진 말은 여기서도 살리지 못함

  점수 (단어 하나 × 값 하나, 가장 높은 것)
    1.0  이름 전체와 같음 · 이름 + 단위 ('4인' + 가구 = '4인가구')
    0.8  뒤 조각과 같음 ('주택_단독주택' 의 '단독주택') · 괄호 덧말 조각과 같음 ('내국인(귀화·인지)' 의 '귀화')
    0.7  덧말 조각 + '자' ('귀화자') · 앞 조각과 같고 뒤 조각이 계 ('단독주택_계')
    0.4  이름에 글자로 들어 있음 (두 글자 이상)
    같은 점수에 이름이 같은 값이 여럿이면 ("기타" 가 대륙마다) 고르지 않음
    × 0.3 흔한 말 (가구·인구 …) / × 0.6 질문에 없는 덧말이 붙은 값 (덧말로 맞춘 경우는 빼고 — '내국인' 은 '내국인_계' 가
          '내국인(귀화·인지)' 보다 앞)
"""
import re
import unicodedata
from dataclasses import dataclass
from itertools import pairwise

THRESHOLD = 0.6
TOTAL_TAILS = {"계", "합계", "소계", "총계", "전체"}
UNIT_WORDS = {"명", "천명", "만명", "가구", "천가구", "호", "천호", "건", "천건", "%", "개", "개소", "세", "원", "천원",
              "백만원", "십억원", "㎡", "년", "개월", "일", "인", "쌍"}
JOSA = sorted(["에서는", "에서", "으로는", "으로", "에게", "까지", "부터", "이나", "이며", "이고", "이야", "인가요",
               "은", "는", "이", "가", "을", "를", "의", "에", "로", "와", "과", "도", "만", "나", "야", "요"], key=len, reverse=True)
STOP = {"몇", "얼마", "얼마나", "어느", "어떤", "무엇", "사는", "있는", "되는", "얻은", "받은", "하는", "한", "된",
        "알려줘", "알려", "줘", "보여줘", "명", "수", "값", "조회", "추이", "비교", "순위", "구성비", "증감", "증감률",
        "이상", "이하", "미만", "초과", "기준", "전국", "전체", "대비"}
SEX_WORDS = {"남자", "여자", "남성", "여성", "남녀", "남", "여"}
DROP_RE = re.compile(r"^\d{4}년?$|^\d{1,2}월$|^\d+(\.\d+)?$|^\d+세(이상|이하|미만)?$|^\d+~\d+세$")
QEND_RE = re.compile(r"(인지|인가요|인가|일까요|일까|이에요|예요)$")  # 묻는 어미 ('몇 명인지' 의 '명인지' → '명')


def norm(s):
    """비교용: NFKC(전각 괄호 → 반각) · 아래아 'ㆍ' → '·' · 공백 제거"""
    s = unicodedata.normalize("NFKC", str(s or ""))
    return re.sub(r"\s+", "", re.sub("[ㆍᆞ‧]", "·", s))   # NFKC 는 'ㆍ'(U+318D) 를 'ᆞ'(U+119E) 로 바꿈 → 둘 다


def strip_josa(w):
    m = QEND_RE.search(w)
    if m and m.start() > 0:   # 말 자체가 '인지' 면 그대로 ('귀화나 인지로' 의 '인지')
        return w[:m.start()]
    for j in JOSA:
        if w.endswith(j) and len(w) - len(j) >= 2:
            return w[:-len(j)]
    return w


def tokens(text, f=None):
    """문장 → 단어 (조사 뗌 · 시점·지역·연령·성별·묻는 말 뺌) + 붙어 있는 두 단어를 이은 것 ('4인' '가구' → '4인가구')"""
    f = f or {}
    places = {norm(p) for k in ("지역", "전출지", "전입지") for v in (f.get(k) or []) for p in [v, *str(v).split()]}
    words = [strip_josa(norm(w)) for w in re.split(r"[\s,.?!·/()\[\]\"']+", unicodedata.normalize("NFKC", str(text or "")))]
    kept, out = [], []
    for w in words:
        if not w or w in STOP or w in SEX_WORDS or w in places or DROP_RE.match(w) or len(w) < 2 and not w.isdigit():
            kept.append(None)
            continue
        kept.append(w)
        out.append(w)
    out += [a + b for a, b in pairwise(kept) if a and b]
    return list(dict.fromkeys(out))


@dataclass(frozen=True)
class Forms:
    flat: str          # 괄호 뺀 이름 (조각 이음)
    head: str          # 앞 조각 ('주택_단독주택' → '주택')
    tail: str          # 뒤 조각 ('단독주택')
    quals: tuple = ()  # 괄호 덧말 조각 ('귀화', '인지')
    unit: str = ""     # 단위 (괄호 단위 '총인구(명)' 포함)


def forms(name, unit=None):
    raw, u = norm(name), norm(unit)
    quals = []
    for p in re.findall(r"\(([^)]*)\)", raw):
        if p in UNIT_WORDS or (u and p == u):
            u = u or p
            continue
        quals += [x for x in re.split(r"[·,/+]", re.sub(r"등$", "", p)) if x]
    segs = [x for x in re.split(r"[_\-]", re.sub(r"\([^)]*\)", "", raw)) if x] or [raw]
    return Forms("".join(segs), segs[0], segs[-1], tuple(dict.fromkeys(quals)), u)


def score(tok, fm, toks=(), generic=frozenset()):
    """(점수, 덧말로 맞췄나)"""
    via_qual = False
    names = {fm.flat, fm.tail}
    if tok == fm.flat or (fm.unit and tok in {n + fm.unit for n in names} | {n + fm.unit + "수" for n in names}):
        s = 1.0
    elif tok == fm.tail and fm.tail != fm.flat and fm.tail not in TOTAL_TAILS:
        s = 0.8
    elif tok in fm.quals:
        s, via_qual = 0.8, True
    elif tok.endswith("자") and tok[:-1] in fm.quals:
        s, via_qual = 0.7, True
    elif tok == fm.head and fm.tail in TOTAL_TAILS:
        s = 0.7
    elif len(tok) >= 2 and tok in fm.flat:
        s = 0.4
    else:
        return 0.0, False
    if tok in generic:
        s *= 0.3
    if fm.quals and not via_qual and not any(q in t for q in fm.quals for t in toks):
        s *= 0.6
    return s, via_qual


def pick(entries, toks, name_of=lambda e: e["name"], unit_of=lambda e: e.get("unit"), threshold=THRESHOLD, skip=()):
    """entries(값 목록) 중 단어와 가장 잘 맞는 것들 → (고른 값들, 근거 [(단어, 값 이름, 점수)]). 문턱 미만이면 ([], [])
    skip: 이미 다른 칸에서 쓴 단어"""
    from backend.rag.view.build import GENERIC_STEMS
    toks = [t for t in toks if t not in set(skip)]
    if not toks or not entries:
        return [], []
    best = []
    for e in entries:
        fm = forms(name_of(e), unit_of(e))
        s, tok = max(((score(t, fm, toks, GENERIC_STEMS)[0], t) for t in toks), default=(0.0, None))
        best.append((round(s, 6), tok, e, fm))
    top = max(b[0] for b in best)
    if top < threshold:
        return [], []
    sel = [b for b in best if b[0] == top]
    if len(sel) > 1:  # 같은 점수가 여럿이면 묶음의 계 ('내국인(귀화·인지)_계' · '_남자' · '_여자' → '_계')
        totals = [b for b in sel if b[3].tail in TOTAL_TAILS]
        sel = totals or sel
    picked = [norm(name_of(b[2])) for b in sel]
    if len(set(picked)) < len(picked):  # 이름이 같은 값이 여럿 ('기타' 가 대륙마다) → 어느 것인지 몰라 고르지 않음
        return [], []
    return [b[2] for b in sel], [(b[1], name_of(b[2]), b[0]) for b in sel]


def used_tokens(why):
    return {w for w, _, _ in why}
