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


def test_recent_word_as_latest_when_configured():
    """'요즘·최근·지금' (연도 명시 없음): 기본은 base_year. recent_as_latest 면 시점을 비워 각 표의 최신 연도로
    (정답 표가 base_year 보다 한 해 늦게 공표돼도 연도 계수로 잘리지 않게). '작년'·'최근 3년'·'추이' 는 그대로"""
    s = S.model_copy(update={"base_year": 2025})
    q = "요즘 다문화 출생아는 몇 명이야?"
    assert apply_time_rules({"시점": ["2025년"], "대상": ["다문화 출생아"]}, q, [], s)[0]["시점"] == ["2025년"]
    on = s.model_copy(update={"recent_as_latest": True})
    raw, rules = apply_time_rules({"시점": ["2025년"], "대상": ["다문화 출생아"]}, q, [], on)
    assert raw["시점"] == [] and "최신 연도" in rules[0]
    assert apply_time_rules({"시점": ["2025년"]}, "작년 다문화 출생아는 몇 명이야?", [], on) == ({"시점": ["2025년"]}, [])
    assert "최근 5년" in apply_time_rules({}, "최근 다문화 출생아 추이", ["추이"], on)[1][0]


def test_recent_latest_marker_and_words():
    """최신 요청 표시(시점요청=최신) · '최신' 은 설정을 켰을 때만 최근 단어 · strict 에서도 일부러 비운 시점은 되묻지 않음"""
    on = S.model_copy(update={"base_year": 2025, "recent_as_latest": True})
    raw, _ = apply_time_rules({"시점": ["2025년"]}, "요즘 4인 가구 수", [], on)
    assert raw["시점요청"] == ["최신"]
    assert apply_time_rules({}, "최신 4인 가구 수", [], on)[0]["시점요청"] == ["최신"]
    assert apply_time_rules({}, "최신 4인 가구 수", [], S.model_copy(update={"base_year": 2025}))[1] == []
    grounded = {"지역": [{"grounded": True}], "대상": [{"grounded": True, "value": "4인 가구"}]}
    assert not [x for x in missing_required(grounded, raw, on) if x[0] == "시점"]
    assert [x for x in missing_required(grounded, {"시점": []}, on) if x[0] == "시점"]


def test_four_digit_amount_is_not_a_year():
    """'1000만원' 같은 네 자리 수는 명시 연도가 아님 → '요즘' 규칙이 적용됨. 19xx·20xx 는 연도"""
    s = S.model_copy(update={"base_year": 2025})
    raw, rules = apply_time_rules({}, "요즘 소득 1000만원 이상 가구", [], s)
    assert raw["시점"] == ["2025년"] and rules
    assert apply_time_rules({"시점": ["2020년"]}, "요즘 말고 2020 기준 가구", [], s)[1] == []


def test_latest_marker_reaches_view_filters():
    """시점요청=최신 은 View·검색 필터까지 (명시 연도가 있으면 넣지 않음)"""
    from backend.rag.query_analyzer.adapter import to_view_filters
    assert to_view_filters({"대상": ["4인가구"], "시점요청": ["최신"]})["시점요청"] == ["최신"]
    assert "시점요청" not in to_view_filters({"시점": ["2020년"], "시점요청": ["최신"]})
