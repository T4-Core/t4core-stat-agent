"""근거 없는 값 지우기 — 항목 이름 조각으로 맞는 조건은 그 항목 이름으로 바꿔 남김 (HCX·duckdb 없음)

'2020년 나주시에서 목욕시설을 다른 가구와 함께 쓰는 일반가구는 몇 가구야?'
  재작성은 조건 '주거 형태=목욕시설 공동 사용' 을 냈는데, 항목 이름은 '목욕시설_있음_공동사용' 이라
  사전·질문 어디에도 글자 그대로 없어서 지워졌고 → View 가 '일반가구' 전체 값을 답하던 문제
"""
from backend.rag.query_analyzer.vocab import Vocab, check_value, describe, prune_slots


def _e(name, slot="지표", unit="가구"):
    return {"name": name, "slot": slot, "unit": unit, "dim": "", "n_tables": 1, "tables": ["DT_1JC2024"]}


VOCAB = Vocab(entries=[_e(n) for n in [
    "일반가구", "목욕시설_있음", "목욕시설_있음_단독사용", "목욕시설_있음_공동사용", "목욕시설_없음",
    "부엌_현대식_공동사용", "화장실_수세식_공동사용", "화장실_재래식_공동사용"]])
Q = "2020년 나주시에서 목욕시설을 다른 가구와 함께 쓰는 일반가구는 몇 가구야?"


def test_axis_value_pieces_renamed():
    r = check_value("주거 형태=목욕시설 공동 사용", "조건", Q, VOCAB)
    assert r["verdict"] == "rename" and r["canon"] == ["목욕시설_있음_공동사용"], r
    # 축 없이 값만 와도 같게
    assert check_value("목욕시설 공동사용", "조건", Q, VOCAB)["canon"] == ["목욕시설_있음_공동사용"]


def test_prune_puts_item_name_in_slot():
    raw = {"대상": ["일반가구"], "지표": ["가구수"], "조건": ["주거 형태=목욕시설 공동 사용"]}
    new, log = prune_slots(raw, Q, VOCAB, hints=[])
    assert new["조건"] == ["목욕시설_있음_공동사용"]
    assert any("목욕시설_있음_공동사용" in m for m in describe(log))


def test_pieces_need_question_word():
    # 이름 조각이 질문에 하나도 없으면 지어낸 값일 수 있음 → 예전처럼 지움
    q = "2020년 나주시 일반가구는 몇 가구야?"
    assert check_value("주거 형태=목욕시설 공동 사용", "조건", q, VOCAB)["verdict"] == "drop"


def test_pieces_must_be_whole_and_unique():
    # 조각 일부만 ('공동 사용') · 여러 항목에 걸리는 말은 고르지 않음
    q = "화장실을 다른 가구와 함께 쓰는 가구"
    assert check_value("공동 사용", "조건", q, VOCAB)["verdict"] == "drop"
    # '화장실 공동사용' → 수세식·재래식 두 항목 (채움 조각이 아닌 '수세식'·'재래식' 은 건너뛰지 않음)
    assert check_value("화장실 공동사용", "조건", q, VOCAB)["verdict"] == "drop"
