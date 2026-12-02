"""시점 규칙 — 해끼리 비교(비교축 연도)인데 시점이 없으면 표의 수록 기간 전체 (clarify.apply_time_rules)"""
from backend.core.settings import Settings
from backend.rag.query_analyzer.clarify import apply_time_rules, missing_required, year_axis

S = Settings()


def test_year_axis_without_time_uses_whole_period():
    # '혼인건수가 가장 적은 해는?' → 비교축 연도 · 의도 순위 · 시점 없음. 재작성 모듈의 최신 연도 추정도 지움
    raw, rules = apply_time_rules({"비교축": ["연도"], "시점": ["2025년"], "지표": ["혼인건수"]},
                                  "혼인건수가 가장 적은 해는?", ["순위"], S)
    assert raw["시점"] == [] and "수록 기간 전체" in rules[0]
    assert S.year_compare_years == 0


def test_year_axis_recent_n_when_configured():
    raw, rules = apply_time_rules({"비교축": ["연도"]}, "혼인건수가 가장 많은 해", ["순위"],
                                  S.model_copy(update={"year_compare_years": 10, "base_year": 2025}))
    assert raw["시점"][0] == "2016년" and raw["시점"][-1] == "2025년" and len(raw["시점"]) == 10 and "최근 10년" in rules[0]


def test_explicit_period_and_trend_unchanged():
    assert apply_time_rules({"비교축": ["연도"], "시점": ["2016년"]}, "최근 10년 혼인건수가 많은 해 순서대로", ["순위"], S)[1] == []
    assert "최근 5년" in apply_time_rules({"비교축": ["연도"]}, "혼인건수 추이", ["추이"], S)[1][0]
    assert apply_time_rules({"비교축": ["시도"]}, "혼인건수가 가장 많은 시도", ["순위"], S) == ({"비교축": ["시도"]}, [])


def test_year_axis_does_not_ask_for_time():
    grounded = {"지역": [{"grounded": True}], "대상": [{"grounded": True, "value": "혼인건수"}]}
    assert year_axis({"비교축": ["연도"]}, S) == "연도"
    assert not [x for x in missing_required(grounded, {"비교축": ["연도"]}, S) if x[0] == "시점"]
    assert [x for x in missing_required(grounded, {"비교축": ["시도"]}, S) if x[0] == "시점"]


def test_recent_words_mean_latest_table():
    """'요즘·최근·근래·요새·최신' (연도 명시 없음) → 시점을 비우고 시점요청=최신 (표마다 가진 최신 연도.
    2020년 이전에 끝난 표는 View 가 '없음'). 재작성 모듈이 추정한 연도도 지움"""
    for w in ["요즘", "최근", "근래", "요새", "최신"]:
        raw, rules = apply_time_rules({"시점": ["2025년"], "대상": ["다문화 출생아"]}, f"{w} 다문화 출생아는 몇 명이야?", [], S)
        assert raw["시점"] == [] and raw["시점요청"] == ["최신"] and "가진 표 중 최신" in rules[0], w


def test_current_words_mean_current_year_only():
    """'현재·지금' → 시점 current_year(2025) 하나 + 시점요청=현재 (그 해가 없는 표는 다른 해로 대신하지 않고 '없음').
    설정 파일의 recent_words 에 현재·지금이 남아 있어도 현재 규칙이 먼저. '지금까지' 는 현재가 아님"""
    old_yaml = S.model_copy(update={"recent_words": ["최근", "요즘", "현재", "지금", "근래", "요새"]})
    for s in (S, old_yaml):
        for w in ["현재", "지금"]:
            raw, rules = apply_time_rules({"시점": ["2024년"]}, f"{w} 경기도 외국인주민은 몇 명이야?", [], s)
            assert raw["시점"] == ["2025년"] and raw["시점요청"] == ["현재"] and "2025년만" in rules[0], w
    assert apply_time_rules({}, "지금까지 태어난 아이 수", [], S) == ({}, [])
    assert S.current_year == 2025 and S.recent_min_year == 2020


def test_explicit_time_and_trend_beat_recent_words():
    """'작년'·'최근 3년' 처럼 시점이 명시되면 그대로, '추이' 는 최근 N년. 시점 말이 없으면 규칙 없음 (soft 가 최신으로)"""
    assert apply_time_rules({"시점": ["2025년"]}, "작년 다문화 출생아는 몇 명이야?", [], S) == ({"시점": ["2025년"]}, [])
    assert apply_time_rules({"시점": ["2023년", "2024년", "2025년"]}, "최근 3년 출생아 수", [], S)[1] == []
    assert "최근 5년" in apply_time_rules({}, "최근 다문화 출생아 추이", ["추이"], S)[1][0]
    assert apply_time_rules({}, "출생아 수", [], S) == ({}, [])


def test_latest_marker_is_not_asked():
    """strict 에서도 '요즘' 으로 일부러 비운 시점은 되묻지 않음"""
    grounded = {"지역": [{"grounded": True}], "대상": [{"grounded": True, "value": "4인 가구"}]}
    raw, _ = apply_time_rules({}, "요즘 4인 가구 수", [], S)
    assert not [x for x in missing_required(grounded, raw, S) if x[0] == "시점"]
    assert [x for x in missing_required(grounded, {"시점": []}, S) if x[0] == "시점"]


def test_four_digit_amount_is_not_a_year():
    """'1000만원' 같은 네 자리 수는 명시 연도가 아님 → '요즘' 규칙이 적용됨. 19xx·20xx 는 연도"""
    raw, rules = apply_time_rules({}, "요즘 소득 1000만원 이상 가구", [], S)
    assert raw["시점요청"] == ["최신"] and rules
    assert apply_time_rules({"시점": ["2020년"]}, "요즘 말고 2020 기준 가구", [], S)[1] == []


def test_time_markers_reach_view_filters():
    """시점요청=최신 은 연도 없이, 시점요청=현재 는 연도와 함께 View·검색 필터까지 (명시 연도면 최신 표시는 넣지 않음)"""
    from backend.rag.query_analyzer.adapter import to_view_filters
    assert to_view_filters({"대상": ["4인가구"], "시점요청": ["최신"]})["시점요청"] == ["최신"]
    assert "시점요청" not in to_view_filters({"시점": ["2020년"], "시점요청": ["최신"]})
    vf = to_view_filters({"대상": ["외국인주민"], "시점": ["2025년"], "시점요청": ["현재"]})
    assert vf["시점"] == [2025] and vf["시점요청"] == ["현재"]


def test_time_rules_reach_sub_slots():
    """재작성 모듈이 나눈 하위 질문 슬롯에도 같은 시점 규칙 (하위 단위에 HCX 추정 연도가 남지 않게)"""
    from backend.rag.query_analyzer.clarify import apply_time_rules_subs
    subs = apply_time_rules_subs([{"지역": ["서울"], "시점": ["2025년"]}, {"지역": ["부산"], "시점": ["2025년"]}],
                                 "요즘 서울과 부산 출생아 수", [], S)
    assert [x["시점"] for x in subs] == [[], []] and all(x["시점요청"] == ["최신"] for x in subs)
    assert apply_time_rules_subs([{"시점": ["2020년"]}], "2020년 서울과 부산 출생아 수", [], S) == [{"시점": ["2020년"]}]
    assert apply_time_rules_subs([], "요즘 출생아 수", [], S) == []
