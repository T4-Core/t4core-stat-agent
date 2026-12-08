"""조건을 낱말 단위로 이 표의 값 이름에 맞춤 (DuckDB·HCX 없음)

'화장실이 2개인 단독주택' — 조건 '화장실 2개' 는 항목 이름 '화장실시설_2개' 에 글자 그대로 들어 있지 않아
아무 항목도 못 고르고 조용히 버려졌던 문제 (낱말 '화장실'·'2개' 가 이름에 차례로 모두 있으면 그 항목)
"""
from backend.rag.view.build import match_items, resolve_conds, term_stems


def items_of(names, unit="호"):
    return [{"itm_id": f"T{i}", "name": n, "unit": unit, "is_total": False} for i, n in enumerate(names)]


def prof_of(items, levels=()):
    return {"items": items, "tbl_nm": "연면적 및 편익시설수별 단독주택 - 시군구",
            "levels": [{"kind": k, "codes": [{"name": n, "is_total": False} for n in names]} for k, names in levels]}


# 연면적 및 편익시설수별 단독주택 - 시군구 (DT_1JU2025)
FACIL = items_of(["화장실시설_1개", "화장실시설_2개", "화장실시설_3개", "부엌시설_1개", "부엌시설_2개", "출입구시설_2개"])
KIND = ("other", ["단독주택_계", "단독주택_일반", "단독주택_다가구"])


def pick(prof, f):
    f = resolve_conds(prof, f)
    stems = term_stems((f.get("지표") or []) + (f.get("대상") or []))
    return [i["name"] for i in match_items(prof, f, stems, False, [])]


def test_words_match_item():
    f = {"대상": ["단독주택_계"], "지표": ["호수"], "조건": ["화장실 2개"]}
    assert pick(prof_of(FACIL, [KIND]), f) == ["화장실시설_2개"]          # 부엌·출입구의 2개는 아님


def test_whole_match_unchanged():
    # 글자 그대로 맞는 이름이 있으면 그대로 (낱말 맞춤은 통째로 못 찾을 때만)
    items = items_of(["화장실 2개", "화장실시설_2개"])
    f = resolve_conds(prof_of(items), {"조건": ["화장실 2개"]})
    assert f["조건"] == ["화장실 2개"]


def test_fallback_to_quantity():
    # 축 낱말이 값 이름에 없으면 ('가구원수별' 표의 '1인') 수량 부분만으로 — 예전처럼
    hh = items_of(["일반가구_계", "1인", "2인", "3인"], unit="가구")
    f = resolve_conds(prof_of(hh), {"대상": ["가구"], "조건": ["가구원 1인"]})
    assert f["조건"] == ["1인"]


def test_dimension_codes_count():
    # 분류 값 이름에도 맞춤 (항목이 아니라 분류에 있는 표)
    prof = prof_of(items_of(["주택수"]), [("other", ["화장실시설_1개", "화장실시설_2개"])])
    assert resolve_conds(prof, {"조건": ["화장실 2개"]})["조건"] == ["화장실시설_2개"]


def test_no_match_left_alone():
    # 낱말이 모두 맞는 이름도, 수량도 없으면 손대지 않음
    f = {"조건": ["목욕시설 공동 사용"]}
    assert resolve_conds(prof_of(FACIL), f) == f
