"""Decision 수집 — 채택된 출력 해시로 대응, 모듈 2 사전 결과는 같은 입력의 첫 호출에만"""
from types import SimpleNamespace

from backend.agent.conversation.capture import Capture, Module2Memo, output_hash


def _trace(dec, out):
    return SimpleNamespace(decide=SimpleNamespace(decision=dec), output=out)


def test_first_result_kept_after_retry_maps_to_first_decision():
    outs = iter([_trace({"charts": [1]}, {"o": 1}), _trace({"charts": [2]}, {"o": 2})])
    cap = Capture(run=lambda req, dec, chat: next(outs))
    first = cap("req")
    cap("req")                                       # 메모 재시도
    assert cap.adopted(first) == {"charts": [1]}     # QA 가 kept="first"
    assert cap.adopted({"o": 2}) == {"charts": [2]}


def test_no_match_or_no_call_is_none():
    cap = Capture(run=lambda req, dec, chat: _trace({"c": 1}, {"o": 1}))
    assert cap.adopted({"o": 9}) is None and cap.adopted(None) is None
    assert Capture().adopted({"o": 1}) is None       # mods 를 쓰지 못한 경로


def test_output_hash_is_key_order_independent():
    assert output_hash({"a": 1, "b": 2}) == output_hash({"b": 2, "a": 1})


def test_module2_memo_only_first_identical_call():
    real = []
    memo = Module2Memo({"q": 1}, {"v": 1}, True, {"pre": True}, run=lambda b, v, use_llm: real.append(1) or {"real": 1})
    assert memo({"q": 1}, {"v": 1}, use_llm=True) == {"pre": True}
    assert memo({"q": 1}, {"v": 1}, use_llm=True) == {"real": 1}      # 재시도는 실제 모듈
    memo2 = Module2Memo({"q": 1}, {"v": 1}, True, {"pre": True}, run=lambda b, v, use_llm: {"real": 2})
    assert memo2({"q": 2}, {"v": 1}, use_llm=True) == {"real": 2}     # 입력이 다르면 실제 모듈
