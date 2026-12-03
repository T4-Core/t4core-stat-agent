"""[NEW KOS-65] 슬롯 값 정규화 — 같은 값을 같은 형태로 비교한다

  normalize_value("지역", "부산")      → "부산광역시"
  normalize_value("시점", "2020 년")   → "2020"
  normalize_value("성별", "남성")      → "남자"

state(차집합) · validate(제거 대상 확인) · compose(남길 표면 판정)가 각자 비교하면 별칭(부산 ↔ 부산광역시)이 어긋나
`REMOVE_ABSENT` 가 거짓으로 난다. 비교는 항상 이 함수를 거친다.
"""
from __future__ import annotations

import re
from functools import lru_cache


@lru_cache(maxsize=1)
def _aliases() -> dict[str, dict[str, str]]:
    from backend.rag.query_analyzer.extract import SEX, SIDO
    sido = {name: full for full, names in SIDO.items() for name in (full, *names)}
    sex = {name: full for full, names in SEX.items() for name in (full, *names)}
    return {"지역": sido, "성별": sex}


def normalize_value(slot: str, value) -> str:
    v = str(value).strip()
    if slot == "시점":
        return re.sub(r"\s+", "", v).removesuffix("년")
    table = _aliases().get(slot)
    return table.get(v, v) if table else v
