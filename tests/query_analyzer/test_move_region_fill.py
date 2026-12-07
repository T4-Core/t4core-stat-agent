"""이동 질문의 떠난 곳·들어온 곳은 지역 칸에도 (HCX 없음)

'2023년 서울에서 부산으로 이동한 인구수는 몇 명이야?' — HCX 가 서울·부산을 전출지·전입지에만 넣으면
지역 칸이 비어 되묻기(필수 슬롯 지역)가 '지역이 없음' 으로 지역을 다시 물었음
"""
from backend.rag.query_analyzer.slots import SLOT_KEYS
from backend.rag.query_analyzer.validate import validate_slots

Q = "2023년 서울에서 부산으로 이동한 인구수는 몇 명이야?"
FOUND = {"시점": ["2023년"], "지역": ["서울특별시", "부산광역시"]}


def run(q, found, **slots):
    hcx = {**{k: [] for k in SLOT_KEYS}, **slots}
    sub = {**{k: [] for k in SLOT_KEYS}, **slots, "의도": "값 조회"}
    return validate_slots({"question": q, "input_question": q, "rule_found": found, "term_hits": [],
                           "hcx_slots": hcx, "hcx_subs": [sub]})


def test_move_places_fill_region():
    v = run(Q, FOUND, 시점=["2023년"], 전출지=["서울특별시"], 전입지=["부산광역시"], 대상=["인구"], 이동=["전출"],
            지표=["이동자수"])
    s = v["slots"]
    assert s["지역"] == ["서울특별시", "부산광역시"]
    assert s["전출지"] == ["서울특별시"] and s["전입지"] == ["부산광역시"]    # 이동 칸은 그대로
    assert all(ss["지역"] == ["서울특별시", "부산광역시"] for ss in v["sub_slots"])


def test_one_side_fills_region():
    q = "2024년 부산으로 전입한 인구는 몇 명이야?"
    v = run(q, {"시점": ["2024년"], "지역": ["부산광역시"]}, 시점=["2024년"], 전입지=["부산광역시"], 대상=["인구"],
            이동=["전입"], 지표=["인구수"])
    assert v["slots"]["지역"] == ["부산광역시"]


def test_region_given_unchanged():
    v = run(Q, FOUND, 시점=["2023년"], 지역=["부산광역시", "서울특별시"], 전출지=["서울특별시"], 전입지=["부산광역시"],
            대상=["인구"], 지표=["이동자수"])
    assert v["slots"]["지역"] == ["부산광역시", "서울특별시"]                 # HCX 가 채운 순서 그대로
