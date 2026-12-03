"""질문 단어로 행·열 고르기 (text_match) — 슬롯으로 흔한 말만 맞았거나 못 골랐을 때 재작성 문장의 단어를 표의 값 이름과 맞춤
(DuckDB·HCX 없음)

  '귀화자' 를 물었는데 표의 항목은 '내국인(귀화·인지)' → 슬롯 단어가 이름에 그대로 없어 못 고르던 문제
  괄호 안 덧말('귀화·인지')·단위 괄호('총인구(명)')·아래아 표기('귀화ㆍ인지')를 나눠서 비교
"""
import pytest

from backend.rag.view import text_match as T
from backend.rag.view.build import match_items, match_level, term_stems


def names(sel):
    return [e["name"] for e in sel]


# ── 단어 자르기 ──
def test_tokens_drop_slot_words():
    toks = T.tokens("2022년 옥천군 4인 가구 가구수", {"시점": [2022], "지역": ["옥천군"]})
    assert "4인" in toks and "4인가구" in toks                 # 붙은 두 단어도 후보
    assert not {"2022년", "옥천군"} & set(toks)                 # 시점·지역은 슬롯이 맡음


def test_tokens_josa_and_question_words():
    toks = T.tokens("귀화나 인지로 국적을 얻은 인구는 몇 명인지", {})
    assert {"귀화", "인지", "국적"} <= set(toks)
    assert not {"몇", "얻은", "명인지"} & set(toks)
    assert T.tokens("인구 증가", {}) == ["인구", "증가", "인구증가"]   # '증가' 의 '가' 는 조사가 아님 (남는 말이 한 글자)


def test_tokens_age_sex_dropped():
    toks = T.tokens("2024년 강원특별자치도 65세 이상 남자 오피스텔 인구수", {"지역": ["강원특별자치도"], "성별": ["남자"]})
    assert not {"65세", "이상", "남자", "강원특별자치도"} & set(toks) and "오피스텔" in toks


# ── 이름 다듬기 (괄호) ──
def test_forms_parentheses():
    f = T.forms("내국인(귀화ㆍ인지)_계")
    assert f.quals == ("귀화", "인지") and f.head == "내국인" and f.tail == "계"   # 괄호가 중간 · 아래아
    f = T.forms("내국인(귀화ㆍ인지 등)-계")
    assert f.quals == ("귀화", "인지")                                            # '등' 떼기
    f = T.forms("총인구(명)")
    assert f.quals == () and f.unit == "명" and f.flat == "총인구"                # 단위 괄호는 단위로
    f = T.forms("4인", "가구")
    assert f.flat == "4인" and f.unit == "가구"


# ── 고르기 ──
MIG = [{"name": n} for n in ["이주배경인구_계", "내국인_계", "내국인(귀화·인지)", "내국인(이민자2세)", "내국인(기타)", "외국인_계"]]
SEXED = [{"name": n} for n in ["내국인(귀화ㆍ인지)_계", "내국인(귀화ㆍ인지)_남자", "내국인(귀화ㆍ인지)_여자"]]
HOUSE = [{"name": n, "unit": "호"} for n in ["주택_계", "단독주택_계", "단독주택_일반", "단독주택_다가구", "아파트"]]
HH = [{"name": n, "unit": "가구"} for n in ["일반가구_계", "1인", "2인", "3인", "4인", "5인"]]


@pytest.mark.parametrize("entries, text, want", [
    (MIG, "2024년 전국 귀화자 인구수", ["내국인(귀화·인지)"]),              # 덧말 조각 + '자'
    (MIG, "귀화나 인지로 국적을 얻은 인구수", ["내국인(귀화·인지)"]),         # 덧말 조각 둘
    (SEXED, "2024년 전국 귀화자 인구수", ["내국인(귀화ㆍ인지)_계"]),        # 성별로 나뉜 묶음은 계
    (HOUSE, "2024년 전국 단독주택 가구수", ["단독주택_계"]),                # '가구' 가 '단독주택_다가구' 에 걸리지 않음
    (HH, "2022년 옥천군 4인 가구 가구수", ["4인"]),                        # 이름 + 단위
])
def test_pick(entries, text, want):
    sel, why = T.pick(entries, T.tokens(text, {}))
    assert names(sel) == want and why


NAT = [{"name": n} for n in ["합계", "중국", "베트남", "기타", "네팔", "기타", "러시아", "기타"]]   # '기타' 가 대륙마다


def test_pick_same_name_ambiguous():
    sel, why = T.pick(NAT, T.tokens("기타 외국인 인구수", {}))   # 어느 대륙의 '기타' 인지 모름 → 고르지 않음
    assert sel == [] and why == []


@pytest.mark.parametrize("entries, text", [
    (HH, "2022년 옥천군 가구 가구수"),                 # 흔한 말만 → 고르지 않음
    (MIG, "몇 명인지 알려줘"),                        # '명인지' 는 '인지' 가 아님
    (MIG, "2024년 전국 내국인 인구수"),               # '내국인' 은 슬롯 단어가 바로 맞춤 — 여기선 덧말 붙은 값으로 가지 않음
])
def test_pick_nothing_or_plain(entries, text):
    sel, _ = T.pick(entries, T.tokens(text, {}))
    assert "내국인(귀화·인지)" not in names(sel) and not (entries is HH and sel)


# ── build 에 연결 ──
def test_items_use_text_when_slot_weak():
    items = [{"itm_id": f"T{i}", "is_total": False, "unit": "명", **e} for i, e in enumerate(MIG)]
    f = {"대상": ["귀화자"], "지표": ["인구수"]}
    stems = term_stems(f["대상"] + f["지표"])
    toks = T.tokens("2024년 전국 귀화자 인구수", f)
    assert names(match_items({"items": items}, f, stems, False, [], toks=toks)) == ["내국인(귀화·인지)"]
    assert names(match_items({"items": items}, f, stems, False, [])) != ["내국인(귀화·인지)"]   # 문장 없으면 예전 그대로


def test_items_slot_concrete_wins():
    items = [{"itm_id": f"T{i}", "is_total": False, "unit": "가구", **e} for i, e in enumerate(HH)]
    f = {"대상": ["1인가구"]}
    toks = T.tokens("2024년 전국 1인가구 4인 가구수", f)
    assert names(match_items({"items": items}, f, term_stems(["1인가구"]), False, [], toks=toks)) == ["1인"]


def test_level_uses_text_when_slot_weak():
    codes = [{"code": str(i), "name": n, "std": n, "is_total": i == 0, "depth": 1}
             for i, n in enumerate(["계", "내국인", "내국인(귀화·인지)", "외국인"])]
    l = {"kind": "other", "codes": codes, "default_code": "0", "obj_nm": "국적별", "default_reason": "합계", "level": 1}
    f = {"대상": ["귀화자"], "지표": ["인구수"]}
    notes = []
    sel = match_level(l, f, term_stems(f["대상"] + f["지표"]), notes, toks=T.tokens("귀화자 인구수", f))
    assert names(sel) == ["내국인(귀화·인지)"] and any(n["type"] == "text" for n in notes)
    assert names(match_level(l, f, term_stems(f["대상"] + f["지표"]), [])) == ["계"]   # 문장 없으면 합계


def test_run_query_passes_rewritten_only_when_on(monkeypatch):
    import backend.rag.view.run as R
    seen = []

    def fake_build(tbl, f, num, con=None, text=None):
        seen.append(text)
        return {"id": num, "table": {"rows": []}}, []

    class Con:
        def close(self):
            pass
    monkeypatch.setattr(R, "build_view", fake_build)
    monkeypatch.setattr(R, "connect", lambda: Con())
    b = {"original": "옥천군 4인 가구 몇 가구야", "rewritten": "2022년 옥천군 4인 가구 가구수", "search_text": "4인 가구수",
         "filters": {"지역": ["옥천군"]}}
    def fn(q, k, filters=None, question=None, unit=None):
        return [{"tbl_id": "T", "rank": 1}]
    R.run_query(b, n_views=1, search_fn=fn)
    R.run_query(b, n_views=1, search_fn=fn, text_match=True)
    assert seen == [None, "2022년 옥천군 4인 가구 가구수"]
