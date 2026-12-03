"""차트 표현 정규화 — 띄어 쓴 여러 낱말 이름('누적 막대')과 'X 말고 Y' 의 구절 단위 해석 (리뷰 2026-12-03)"""
import pytest

from backend.agent.conversation.chart_norm import normalize
from backend.agent.conversation.validate import validate
from backend.schemas.conversation import ChartRequestNorm, TurnPlan


@pytest.mark.parametrize("question,target,removed", [
    ("차트를 누적 막대로 바꿔줘", "stacked_bar", []),
    ("누적막대로 바꿔줘", "stacked_bar", []),
    ("누적 막대 말고 원으로", "pie", ["stacked_bar"]),
    ("누적 막대에서 꺾은선으로", "line", ["stacked_bar"]),
    ("막대에서 원으로", "pie", ["bar"]),
    # 기존 정상 사례 유지
    ("막대그래프 말고 원으로", "pie", ["bar"]),
    ("막대 대신 선그래프로", "line", ["bar"]),
    ("원으로 바꿔줘", "pie", []),
    ("꺾은선으로 그려줘", "line", []),
    ("선 그래프로", "line", []),
    ("파이차트로", "pie", []),
])
def test_normalize(question, target, removed):
    n = normalize(question)
    assert n is not None and (n.target, n.removed) == (target, removed)


@pytest.mark.parametrize("question", ["대구도 보여줘", "서울 말고 부산", "성별도 나눠서 보여줘", "2020년은?"])
def test_not_chart_request(question):
    assert normalize(question) is None


def test_validator_accepts_spaced_stacked_bar():
    """분류기가 stacked_bar 를 내면 검증기도 같은 유형으로 읽어야 확인 질문으로 빠지지 않는다"""
    plan = TurnPlan(action="RECHART", by="hcx", chart=ChartRequestNorm(target="stacked_bar", phrase="누적 막대"))
    last_ok = {"selected": [{"record_id": "r1"}]}
    assert validate(plan, [], last_ok, "차트를 누적 막대로 바꿔줘") == []
