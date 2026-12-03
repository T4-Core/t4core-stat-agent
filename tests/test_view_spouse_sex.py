"""View 항목: 성별을 물었으면 '남편'·'아내' 를 남자·여자로 읽음 (DuckDB·HCX 없음)

'2025년에 경기도에서 아내가 죽고 재혼한 남자 중 75세 이상의 비율은?' (DT_1B83A12, 항목 남편·아내)
  원문표현 '아내'(죽은 배우자)가 항목 '아내' 와 그대로 맞아 남자를 물었는데 아내 값을 고르던 문제
  → 성별을 물었으면 남편 = 남자 · 아내 = 여자. 고른 항목이 모두 다른 성별이면 요청 성별 항목으로
  성별을 묻지 않았으면 그대로 (남편·아내 항목을 성별로 나뉜 것으로 보고 빼지 않음)
"""
from backend.rag.search.resolve import unmet
from backend.rag.view.build import _match_items, pick_sex, term_stems


def prof(names):
    return {"items": [{"itm_id": f"T{i}", "name": n, "unit": "명", "is_total": False} for i, n in enumerate(names)],
            "levels": []}


SPOUSE = prof(["남편", "아내"])
BASE = {"시점": [2025], "지역": ["경기도"], "대상": ["재혼"], "지표": ["인구수"], "원문표현": ["아내"]}


def names(f, p=SPOUSE, notes=None):
    stems = term_stems((f.get("지표") or []) + (f.get("대상") or []))
    return [i["name"] for i in _match_items(p, f, stems, False, [] if notes is None else notes)]


def test_male_asked_picks_husband_over_text_word():
    notes = []
    assert names({**BASE, "성별": ["남자"]}, notes=notes) == ["남편"]
    assert [n["text"] for n in notes if n["slot"] == "성별"] == \
        ["질문의 성별(남자)에 맞춰 '아내' 대신 '남편' 값을 썼습니다"]       # 사용자에게 보이는 문장


def test_female_asked_keeps_wife():
    assert names({**BASE, "성별": ["여자"]}) == ["아내"]
    assert names({**BASE, "성별": ["여성"], "원문표현": []}) == ["아내"]


def test_no_sex_asked_unchanged():
    assert names(BASE) == ["아내"]                                               # 원문표현 그대로
    rows = SPOUSE["items"]
    assert [r["name"] for r in pick_sex(rows, None)] == ["남편", "아내"]          # 성별로 나뉜 것으로 보지 않음


def test_plain_sex_items_unchanged():
    rows = prof(["총인구수", "남자인구수", "여자인구수"])["items"]
    assert [r["name"] for r in pick_sex(rows, {"남자"})] == ["남자인구수"]
    # 고른 항목이 성별 없는 지표면 다른 성별 지표로 바꾸지 않음 (지금처럼 '성별 구분 없음' 메모)
    p = prof(["합계출산율", "남자 기대수명"])
    notes = []
    assert names({"지표": ["합계출산율"], "성별": ["남자"]}, p, notes) == ["합계출산율"]
    assert any(n["slot"] == "성별" and n["type"] == "missing" for n in notes)


# ── 검색 쪽 조건 확인 (record.match.unmet → 답변 주의사항): 남편·아내 표를 '성별 구분 없음' 으로 적던 문제 ──
def meta(items, levels=()):
    return {"periods": [{"year_from": 2000, "year_to": 2025}], "levels": list(levels),
            "items": [{"name": n} for n in items]}


def sex_unmet(p, sex):
    return [u["text"] for u in unmet(p, {"시점": [2025], "성별": [sex]}) if u["slot"] == "성별"]


def test_unmet_reads_spouse_items_as_sex():
    assert sex_unmet(meta(["남편", "아내"]), "남자") == []
    assert sex_unmet(meta(["남편", "아내"]), "여자") == []
    assert sex_unmet(meta(["혼인건수"]), "남자") == ["성별 ['남자'] 구분 없음"]                 # 성별이 정말 없는 표는 그대로
    assert sex_unmet(meta(["남자인구수", "여자인구수"]), "남자") == []
