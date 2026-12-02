"""'요즘·현재' 의 '자료 없음' — View (build.match_period · recent_cutoff) 와 viewset (keep_unavailable_only)

  현재·지금 (시점요청=현재, 시점=2025): 표에 2025년이 없으면 다른 해 값을 참고로도 넣지 않고 '없음'
  요즘·최근 (시점요청=최신): 값이 있는 최신 연도가 recent_min_year(2020) 전이면 '없음'
  1위 Record 가 '없음'이면 그 단위는 그 Record 하나만 (아래 순위의 다른 주제 표 값으로 답하지 않게)
"""
from backend.rag.view.build import match_period, recent_cutoff
from backend.rag.view.viewset import keep_unavailable_only


def prof(a, b):
    return {"periods": {"Y": [{"year": y} for y in range(a, b + 1)]}}


def test_current_year_missing_is_unavailable_not_substituted():
    notes, outside, un = [], {}, {}
    _, years = match_period(prof(2015, 2024), {"시점": [2025], "시점요청": ["현재"]}, notes, outside, un)
    assert years == [2025] and un["requested"] == "2025년" and un["available"] == "2015~2024"
    assert not [n for n in notes if n["type"] == "default"]           # 2024 값을 참고로 넣지 않음
    assert any(n["type"] == "missing" and "2025년 자료 없음" in n["text"] for n in notes)
    assert not outside


def test_current_year_present_and_explicit_year_unchanged():
    notes, un = [], {}
    assert match_period(prof(2015, 2025), {"시점": [2025], "시점요청": ["현재"]}, notes, {}, un)[1] == [2025]
    assert not un and not notes
    notes, outside, un = [], {}, {}                                    # '2025년 …' (현재 표시 없음) 은 기존대로 가장 가까운 해를 참고로
    assert match_period(prof(2015, 2024), {"시점": [2025]}, notes, outside, un)[1] == [2024]
    assert not un and outside and any(n["type"] == "default" for n in notes)


def test_recent_cutoff_only_for_latest_request():
    notes, un = [], {}
    assert recent_cutoff(2005, {"시점요청": ["최신"]}, 2020, notes, un)
    assert un["requested"] == "최근(2020년 이후)" and un["available"] == "~2005"
    assert any(n["type"] == "missing" and "2020년 이후" in n["text"] for n in notes)
    for last, f in [(2020, {"시점요청": ["최신"]}), (2024, {"시점요청": ["최신"]}), (2005, {})]:
        notes, un = [], {}
        assert not recent_cutoff(last, f, 2020, notes, un) and not un and not notes


def test_unit_keeps_only_unavailable_top_record():
    un = {"record": {"metadata": {"period_unavailable": {"requested": "2025년"}}}}
    other = {"record": {"metadata": {}}}
    u = {"views": [un, other, other], "notes": []}
    keep_unavailable_only(u)
    assert u["views"] == [un] and u["notes"]
    u = {"views": [other, un], "notes": []}
    keep_unavailable_only(u)
    assert len(u["views"]) == 2 and not u["notes"]
    keep_unavailable_only({"views": [], "notes": []})
