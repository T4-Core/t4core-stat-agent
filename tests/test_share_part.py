"""비율 질문 'X 중 Y 의 비율' — Y(부분)를 정하는 슬롯 (HCX·DuckDB·검색 없음)

'2025년에 경기도에서 아내가 죽고 재혼한 남자 중 75세 이상의 비율은?'
  1) 분모 단위('죽고 재혼한 남자')가 본 질의의 연령(75세 이상)을 물려받아 분모도 75세 이상만 세던 문제
     → 분모 단위에는 부분 슬롯(연령)을 넘기지 않음. 지역·시점·성별(전체 쪽 조건)은 그대로
  2) View 가 75세 이상 줄만 넣어 같은 표의 분모(연령 계)가 없던 문제
     → 비율 질문이면 부분 슬롯으로 좁힌 칸의 계도 함께 (지역 칸은 아님 — 경기도 질문에 전국이 끼지 않게)
"""
import pytest

from backend.rag.query_analyzer.roles import add_role_units, share_part_slots
from backend.rag.view.build import share_totals

Q = "2025년에 경기도에서 아내가 죽고 재혼한 남자 중 75세 이상의 비율은?"
F = {"시점": [2025], "지역": ["경기도"], "대상": ["재혼"], "성별": ["남자"], "지표": ["인구수"],
     "연령": {"from": 75, "to": None}, "의도": "비교", "원문표현": ["아내"]}


@pytest.mark.parametrize("q, f, want", [
    (Q, F, {"연령"}),
    ("전체 인구 중 여자의 비율은?", {"성별": ["여자"], "지표": ["인구수"]}, {"성별"}),
    ("65세 이상 인구 중 여자가 차지하는 비중", {"성별": ["여자"], "연령": {"from": 65, "to": None}}, {"성별"}),  # 연령은 전체 쪽
    ("1인 가구 중 고령자 가구의 비율", {"대상": ["1인가구"], "연령": {"from": 65, "to": None}}, {"연령"}),
    ("일반가구 중 보증부월세 가구의 비율", {"대상": ["일반가구"], "조건": ["보증부월세"]}, {"조건"}),
    ("2025년 경기도 75세 이상 재혼 건수", F, set()),                                       # 비율 질문 아님
])
def test_share_part_slots(q, f, want):
    assert share_part_slots(q, f) == want


def test_denominator_unit_drops_part_slots():
    vb = {"filters": dict(F), "search_text": "남자 재혼 인구수 아내", "sub_questions": [], "sub_filters": []}
    assert add_role_units(Q, vb) == [("분모", "죽고 재혼한 남자")]
    den = vb["sub_filters"][-1]
    assert den["역할"] == "분모" and "연령" not in den                                   # 분모는 75세 이상이 아님
    assert den["지역"] == ["경기도"] and den["시점"] == [2025] and den["성별"] == ["남자"]  # 전체 쪽 조건은 그대로
    assert vb["sub_filters"][0]["연령"] == {"from": 75, "to": None}                      # 부분(본 질의)은 그대로


# ── View: 좁힌 칸의 계도 함께 ──
def lv(kind, names, obj):
    return {"kind": kind, "obj_nm": obj, "level": obj, "default_code": "0",
            "codes": [{"code": str(i), "name": n, "is_total": n in ("계", "전국"), "depth": 0 if n in ("계", "전국") else 1}
                      for i, n in enumerate(names)]}


def test_share_totals_adds_total_of_part_level():
    ages = lv("ages", ["계", "70 - 74세", "75세 이상"], "연령별")
    regions = lv("regions", ["전국", "경기도"], "시도별")
    dims = {"시도별": (regions, [regions["codes"][1]]), "연령별": (ages, [ages["codes"][2]])}
    notes = []
    share_totals(dims, {"연령"}, notes)
    assert [c["name"] for c in dims["연령별"][1]] == ["계", "75세 이상"]
    assert [c["name"] for c in dims["시도별"][1]] == ["경기도"]                           # 지역 칸은 그대로
    assert any(n["type"] == "share" for n in notes)


def test_share_totals_noop():
    ages = lv("ages", ["계", "75세 이상"], "연령별")
    dims = {"연령별": (ages, [ages["codes"][1]])}
    share_totals(dims, set(), [])                                                        # 비율 질문 아님
    assert [c["name"] for c in dims["연령별"][1]] == ["75세 이상"]
    dims = {"연령별": (ages, [ages["codes"][0]])}
    share_totals(dims, {"연령"}, [])                                                     # 이미 계
    assert [c["name"] for c in dims["연령별"][1]] == ["계"]


def test_run_query_passes_share_only_to_part_unit(monkeypatch):
    import backend.rag.view.run as R
    seen = []

    def fake_build(tbl, f, num, con=None, text=None, share=()):
        seen.append((f.get("역할"), set(share)))
        return {"id": num, "table": {"rows": []}}, []

    class Con:
        def close(self):
            pass
    monkeypatch.setattr(R, "build_view", fake_build)
    monkeypatch.setattr(R, "connect", lambda: Con())
    vb = {"original": Q, "rewritten": "2025년 경기도 남자 75세 이상 재혼 인구수", "search_text": "남자 재혼 인구수", "filters": dict(F),
          "sub_questions": [], "sub_filters": []}
    add_role_units(Q, vb)

    def fn(q, k, filters=None, question=None, unit=None):
        return [{"tbl_id": "T", "rank": 1}]
    R.run_query(vb, n_views=1, search_fn=fn, skip_main=True)
    assert seen == [(None, {"연령"}), ("분모", set())]
    seen.clear()
    R.run_query({**vb, "original": "2025년 경기도 75세 이상 재혼 건수"}, n_views=1, search_fn=fn, skip_main=True)
    assert all(s == set() for _, s in seen)                                              # 비율 질문 아니면 그대로
