"""[NEW] 모듈 3 Decision 수집 (KOS-63) — QA 가 채택한 출력에 대응하는 Decision 만 고른다

  cap = Capture()
  run_modules_with_qa(vs, mods={"module3": cap})     # 호출마다 (decision, 출력 해시) 기록
  cap.adopted(result["module3"])                     # 최종 출력 해시와 같은 기록의 Decision (없으면 None)

QA 는 메모 재시도 뒤에도 첫 결과를 채택할 수 있어(qa_nodes._note_compare, kept="first") '마지막 Decision' 은 쓰지 않는다.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any


def output_hash(out) -> str:
    d = out.model_dump(mode="json") if hasattr(out, "model_dump") else out
    return hashlib.sha1(json.dumps(d, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()


class Capture:
    def __init__(self, run=None):
        self.calls: list[tuple[dict | None, str]] = []
        self._run = run

    # [CHANGED KOS-69] 이전: def __call__(self, request, decision=None, chat=None) — QA 가 항목 신뢰(switches.TRUST_LLM_ITEM)를
    #   켜면 trust_item=True 를 키워드로 넘긴다. 꺼져 있으면 지금과 같은 인자로 부른다 (테스트가 끼우는 run 은 이 인자를 모른다)
    def __call__(self, request, decision=None, chat=None, trust_item=False):
        run = self._run
        if run is None:
            from backend.agent.chart_calculate.pipeline import run_module3_trace as run
        trace = run(request, decision, chat, trust_item=True) if trust_item else run(request, decision, chat)
        dec = trace.decide.decision if getattr(trace, "decide", None) is not None else None
        self.calls.append((dec.model_dump(mode="json") if hasattr(dec, "model_dump") else dec, output_hash(trace.output)))
        return trace.output

    def adopted(self, module3: dict[str, Any] | None) -> dict | None:
        if not module3:
            return None
        h = output_hash(module3)
        return next((d for d, oh in self.calls if oh == h and d is not None), None)


class Module2Memo:
    """모듈 2 사전 결과 — QA 의 첫 호출 입력이 사전 실행과 같을 때만 돌려준다 (다르면 실제 모듈)"""

    def __init__(self, bundle: dict, view_input: dict, use_llm: bool, output: dict, run=None):
        self.key = self._key(bundle, view_input, use_llm)
        self.output, self.used = output, False
        self._run = run

    @staticmethod
    def _key(bundle, view_input, use_llm):
        return hashlib.sha1(json.dumps([bundle, view_input, use_llm], ensure_ascii=False, sort_keys=True,
                                       default=str).encode()).hexdigest()

    def __call__(self, bundle, view_input, use_llm=True):
        if not self.used and self._key(bundle, view_input, use_llm) == self.key:
            self.used = True
            return self.output
        run = self._run
        if run is None:
            from backend.agent.chart_decision import run_chart_decision as run
        return run(bundle, view_input, use_llm=use_llm)
