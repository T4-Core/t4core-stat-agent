"""행·열 정의 — 규칙이 약한 View 만 HCX 가 항목·분류 값을 번호로 고름 (가짜 HCX · DuckDB 없음)"""
import pytest

from backend.rag.view import llm_pick as P


def items_of(names, unit="가구"):
    return [{"itm_id": f"T{i}", "name": n, "unit": unit, "is_total": n in ("계", "일반가구")} for i, n in enumerate(names)]


def level(no, name, codes, kind="other"):
    return {"level": no, "kind": kind, "obj_nm": name,
            "codes": [{"code": f"L{no}C{i}", "name": c, "is_total": c.endswith("계")} for i, c in enumerate(codes)]}


# 거처의 종류 및 주거시설 형태별 가구(일반가구) - 시군구 (나주 목욕시설)
FACIL = items_of(["일반가구", "목욕시설_있음", "목욕시설_있음_단독사용", "목욕시설_있음_공동사용", "목욕시설_없음"])
KIND = level(1, "거처의 종류별", ["주택_계", "주택_단독주택", "주택_아파트"])
REGION = level(2, "행정구역별", ["나주시"], kind="regions")
PROF = {"tbl_id": "DT_1JC2024", "tbl_nm": "거처의 종류 및 주거시설 형태별 가구(일반가구) - 시군구", "survey_nm": "인구총조사",
        "items": FACIL, "levels": [KIND, REGION]}
Q = "2020년 나주시에서 목욕시설을 다른 가구와 함께 쓰는 일반가구는 몇 가구야?"
F = {"대상": ["일반가구"], "지표": ["가구수"], "조건": ["목욕시설 함께 사용"]}


def rule_state():
    """규칙이 고른 결과 — '일반가구'(전체) · 거처 '주택_계' · 지역 나주시, 조건 말은 못 맞춤"""
    dims = {1: (KIND, [KIND["codes"][0]]), 2: (REGION, REGION["codes"])}
    notes = [{"slot": "지표", "dim": None, "type": "default", "requested": None, "applied": None,
              "text": "항목: 지표·대상과 맞는 항목 없음 → '일반가구'"}]
    return dims, [FACIL[0]], notes


class Fake:
    def __init__(self, out):
        self.out, self.calls = out, []

    def __call__(self, messages, **kw):
        self.calls.append((messages, kw))
        if isinstance(self.out, Exception):
            raise self.out
        return self.out


def ctx(fake, tmp_path=None):
    return {"question": Q, "rewritten": "2020년 나주시 목욕시설 함께 사용 일반가구 가구수", "model": "HCX-007",
            "chat_fn": fake, "cache": str(tmp_path / "pick.jsonl") if tmp_path else None}


def test_gate_opens_on_weak_rules():
    dims, items, notes = rule_state()
    why = P.gate(PROF, F, dims, items, notes, loose=[], miss=[])
    assert why["항목 기본값"] and why["조건 말 버림"] == ["목욕시설함께사용"]


def test_gate_closed_on_exact_match():
    dims, _, _ = rule_state()
    f = {**F, "조건": ["목욕시설_있음_공동사용"]}
    assert P.gate(PROF, f, dims, [FACIL[3]], [], loose=[], miss=[]) == {}


def test_prompt_uses_short_ids():
    lists = P.candidates(PROF, rule_state()[0])
    text = P.user_text(ctx(None), PROF, F, lists)
    assert "i4 목욕시설_있음_공동사용" in text and "d1c1 주택_계" in text
    assert "나주시" not in text.split("[항목]")[1]          # 지역 분류는 보내지 않음 (규칙이 맡음)


def test_pick_replaces_rule_choice():
    dims, items, notes = rule_state()
    fake = Fake({"항목": ["i4"], "분류값": ["d1c1"], "없는조건": [], "근거": "함께 쓰는 = 공동사용"})
    dims2, items2 = P.refine(PROF, F, dims, items, notes, [], [], ctx(fake))
    assert [i["name"] for i in items2] == ["목욕시설_있음_공동사용"]
    assert [c["name"] for c in dims2[1][1]] == ["주택_계"] and dims2[2] == dims[2]   # 지역은 그대로
    assert fake.calls[0][1]["model"] == "HCX-007"
    assert any(n["type"] == "llm_pick" for n in notes)


@pytest.mark.parametrize("out", [
    {"항목": ["i99"], "분류값": ["d9c9"], "없는조건": [], "근거": ""},     # 목록에 없는 번호
    {"항목": [], "분류값": [], "없는조건": [], "근거": ""},                 # 아무것도 안 고름
    "형식이 아닌 답",
    RuntimeError("429"),                                                  # 호출 실패
])
def test_bad_answer_keeps_rules(out):
    dims, items, notes = rule_state()
    dims2, items2 = P.refine(PROF, F, dims, items, notes, [], [], ctx(Fake(out)))
    assert items2 == items and dims2 == dims


def test_missing_condition_noted():
    dims, items, notes = rule_state()
    fake = Fake({"항목": [], "분류값": [], "없는조건": ["목욕시설 함께 사용"], "근거": "없음"})
    P.refine(PROF, F, dims, items, notes, [], [], ctx(fake))
    miss = [n for n in notes if n["type"] == "missing"]
    assert miss and miss[0]["slot"] == "조건" and miss[0]["requested"] == ["목욕시설 함께 사용"]


def test_missing_ignored_when_list_cut(monkeypatch):
    # 목록을 줄여 보냈으면 '없음' 을 믿지 않음 (빠진 값에 있었을 수 있음)
    monkeypatch.setattr(P, "MAX_VALUES", 3)
    monkeypatch.setattr(P, "CUT_KEEP", 1)
    dims, items, notes = rule_state()
    fake = Fake({"항목": [], "분류값": [], "없는조건": ["목욕시설 함께 사용"], "근거": ""})
    P.refine(PROF, F, dims, items, notes, [], [], ctx(fake))
    assert not any(n["type"] == "missing" for n in notes)


def test_closed_gate_no_call():
    dims, _, _ = rule_state()
    fake = Fake({})
    out = P.refine(PROF, {**F, "조건": ["목욕시설_있음_공동사용"]}, dims, [FACIL[3]], [], [], [], ctx(fake))
    assert fake.calls == [] and out == (dims, [FACIL[3]])


def test_cache_reuses_answer(tmp_path):
    P.clear_cache()
    ans = {"항목": ["i4"], "분류값": [], "없는조건": [], "근거": ""}
    first = Fake(ans)
    P.refine(PROF, F, *rule_state()[:2], rule_state()[2], [], [], ctx(first, tmp_path))
    P.clear_cache()                                       # 메모리를 비워도 파일에서 읽음
    again = Fake(RuntimeError("부르면 안 됨"))
    _, items2 = P.refine(PROF, F, *rule_state()[:2], rule_state()[2], [], [], ctx(again, tmp_path))
    assert len(first.calls) == 1 and again.calls == [] and items2[0]["name"] == "목욕시설_있음_공동사용"


def test_gate_counts_named_total():
    # '단독주택_계' 처럼 이름 있는 계 값을 규칙이 골랐으면 구체적인 말이 맞은 것 (태안 화장실 정답 표)
    kind = level(1, "단독주택의 종류별", ["단독주택_계", "단독주택_일반"])
    prof = {"tbl_nm": "연면적 및 편익시설수별 단독주택 - 시군구", "items": items_of(["화장실시설_2개"], unit="호"), "levels": [kind]}
    f = {"대상": ["단독주택_계"], "지표": ["호수"], "조건": ["화장실시설_2개"]}
    assert P.gate(prof, f, {1: (kind, [kind["codes"][0]])}, prof["items"], [], loose=[], miss=[]) == {}
