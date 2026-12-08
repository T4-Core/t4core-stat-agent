"""원 질문이 지정한 분자·분모를 View 의 같은 시점과 지역 값에 연결한다."""
import re
from dataclasses import dataclass, replace

from backend.agent.chart_calculate import region_scope
from backend.agent.chart_calculate.display import unit_of
from backend.agent.chart_calculate.select import (
    ITEM_COL,
    REGION_HINTS,
    VALUE_COL,
    region_key,
    region_value,
    select_rows,
)
from backend.core.korean import strip_unit
from backend.schemas.chart import Operand
from backend.schemas.record import Record

TIME = "시점"
_PERCENT = r"(?:비중|비율|구성비|(?:몇\s*)?(?:%|퍼센트)(?!\s*[pP]))"
_PER = re.compile(r"(?:인구\s*)?(?:(?P<thousand>천|1,?000)\s*명\s*당|1\s*(?:인|명)\s*당|인\s*당)")
_BASIS = re.compile(r"\s+(?:중(?:에서|에)?|가운데|대비)\s+")
_SUBJECT = re.compile(r"(?:은|는|이|가)\s+")
_YEAR = re.compile(r"(?<!\d)\d{4}\s*년")
_CHANGE = re.compile(r"%\s*[pP]|퍼센트\s*포인트|증감|얼마나\s*(?:변|늘|줄|달라)|차이")
_TIME_CHANGE = re.compile(r"전년|작년|\d+\s*년\s*(?:전|보다|에\s*비해)")
_RANK = re.compile(r"순위|상위|하위|가장|최고|최저|1위")
_BEFORE_SHARE = re.compile(r"(?:이|가)?\s*차지하는\s*$")
_TOTAL = {"계", "합계", "총계", "전체"}


def _core(label: str) -> str:
    word = re.sub(r"[\s_·-]", "", strip_unit(label))
    word = re.sub(r"^(?:전체|총)(?=.{2})", "", word)
    return re.sub(r"(?:건수|명수|인원수|수)$", "", word)


def _phrase(text: str, regions: list[str]) -> str:
    text = _YEAR.sub(" ", text).strip(" ,·?")
    text = re.sub(r"^(?:시\s*도|시군구|지역)\s*별\s*", "", text)
    if (words := text.split(maxsplit=1)) and len(words) > 1:
        lead = re.sub(r"(?:에서|의)$", "", words[0])
        if region_key(lead) in {"전국", *(region_key(r) for r in regions)}:
            text = words[1]
    return text


def named_years(question: str) -> list[str]:
    return sorted({m[0][:4] for m in _YEAR.finditer(question)})


@dataclass(frozen=True)
class RateRequest:
    part: str
    total: str
    scale: int | None = None
    change: bool = False
    time_change: bool = False
    rank: bool = False
    lowest: bool = False
    top_n: int | None = None


def _request(question: str, part: str, total: str, scale: int | None = None) -> RateRequest | None:
    from backend.rag.ingestion.normalize import SIDO_CANON

    # '전국 대비 서울'처럼 지역을 피연산자로 묻는 것은 기존 지역별 분모 계획을 쓴다.
    if any(region_key(word) in SIDO_CANON or region_key(word) == "전국" for word in (part, total)):
        return None
    top = re.search(r"(?:상위|하위)\s*([1-9]\d*)", question)
    top_n = int(top[1]) if top else 1 if re.search(r"가장|최고|최저|1위", question) else None
    return RateRequest(part, total, scale, change=bool(_CHANGE.search(question)), time_change=bool(_TIME_CHANGE.search(question)),
                       rank=bool(_RANK.search(question)), lowest=bool(re.search(r"낮|적|작|하위|최저", question)), top_n=top_n)


def requested_rate(question: str, regions: list[str]) -> RateRequest | None:
    if re.search(r"몇\s*배|몇\s*곱절", question):
        return None
    if match := _PER.search(question):
        left = re.sub(r"[을를]\s*$", "", _phrase(question[:match.start()], regions))
        right = re.split(r"(?:을|를)\s|\s+(?:순위|가장|상위|하위|비교)|[?？,]", question[match.end():].strip(), maxsplit=1)[0]
        right = re.sub(r"(수)[가은는]$", r"\1", right)
        part = right if not left or right.startswith(left) else left
        if part:
            return _request(question, part, "인구", 1000 if match["thousand"] else 1)
    start = 0
    for match in _BASIS.finditer(question):
        left, right = _phrase(question[start:match.start()], regions), question[match.end():]
        start = match.end()
        percent = re.search(_PERCENT, right)
        if not percent or _BASIS.search(right[:percent.start()]):
            continue
        part = _BEFORE_SHARE.sub("", _phrase(right[:percent.start()], regions)).strip()
        subject = _SUBJECT.split(left, maxsplit=1) if "대비" in match[0] else [left]
        if not part and len(subject) == 2:
            part = subject[0]
        if part and subject[-1]:
            return _request(question, part, subject[-1])
    if match := re.search(rf"(.+?)(?:은|는|이|가)\s+(.+?)의\s*{_PERCENT}", question):
        return _request(question, _phrase(match[1], regions), _phrase(match[2], regions))
    if re.search(r"(?:1\s*인|한\s*사람)\s*가구\s*(?:비율|비중|구성비)", question):
        return _request(question, "1인가구", "일반가구")
    return None


def refers_to_part(request: RateRequest, text: str) -> bool:
    part = _core(request.part)
    return bool(part and part in _core(text) or part == "1인가구" and re.search(r"가구수|가구원\s*1명", text))


def request_for_unit(question: str, text: str, regions: list[str], *, single: bool) -> RateRequest | None:
    original = requested_rate(question, regions)
    if original and (single or refers_to_part(original, text)):
        return original
    return requested_rate(text, regions)


def _label_score(word: str, label: str, column: str, table_unit: str | None) -> int:
    want, have = _core(word), _core(label)
    if not want or unit_of(label) in {"%", "%p", "배"}:
        return 0
    if want == have:
        return 4 if label.startswith(("총", "전체")) else 3
    if want == "인구" and have in {"주민등록인구", "전체인구"}:
        return 2
    if want == "일반가구" and have in {"일반가구계", "가구"}:
        return 3 if have == "일반가구계" else 2
    if want == "1인가구" and have == "1인" and unit_of(label, table_unit) == "가구":
        return 3
    if want == "외국인" and have == "한국국적을가지지않은자":
        return 4
    if want == "외국인" and have == "외국인주민":
        return 2
    if column == "거주외국인별" and label in _TOTAL and want in {"외국인", "외국인주민"}:
        return 1
    return 0


@dataclass
class _Candidate:
    operand: Operand
    score: int
    region: str | None
    keys: dict[tuple[str, str], float]
    cycle: str | None
    rows: set[tuple[str, ...]]


def _frame(record: Record, region: str | None, years: list[str], regions: list[str]) -> dict[str, list[str]] | None:
    columns, rows = record.table.columns, record.table.rows
    select = {}
    for col, wanted in ((TIME, years), (region, regions)):
        if not wanted:
            continue
        if col not in columns:
            return None
        have = {str(row[columns.index(col)]) for row in rows}
        matched = [region_value(w, have) if col == region else w if w in have else None for w in wanted]
        if None in matched:
            return None
        select[col] = matched
    return select


def _candidate(record: Record, select: dict, region: str | None, col: str, label: str, score: int,
               years: list[str], regions: list[str]) -> _Candidate | None:
    select = {**select, col: [label]}
    columns = record.table.columns
    selected = select_rows(record, select)
    if selected.errors:
        return None
    # 시점·지역 외에 여러 값이 남으면 한 계열로 확정할 수 있는 합계 행만 쓴다.
    for i, axis in enumerate(columns):
        if axis in (TIME, VALUE_COL, region) or axis in select:
            continue
        values = {str(row[i]) for row in selected.rows}
        if len(values) > 1:
            totals = values & _TOTAL
            if len(totals) != 1:
                return None
            select[axis] = sorted(totals)
    selected = select_rows(record, select)
    if selected.errors:
        return None
    ti, gi, vi = columns.index(TIME), columns.index(region) if region else None, columns.index(VALUE_COL)
    keys = {}
    seen = set()
    for row in selected.rows:
        name = str(row[gi]) if gi is not None else ""
        key = (str(row[ti]), region_key(name) if name else "")
        if (*key, name) in seen or key in keys and keys[key] != row[vi]:
            return None
        keys[key] = row[vi]
        seen.add((*key, name))
    if years and set(years) - {t for t, _ in keys} or regions and set(map(region_key, regions)) - {r for _, r in keys}:
        return None
    item = label if col == ITEM_COL else None
    unit = unit_of(label) or unit_of(item, record.metadata.get("unit"))
    if not unit or unit in {"%", "%p", "배"}:
        return None
    return _Candidate(Operand(record_id=record.id, item=item, select=select, unit=unit,
                              unit_source="item" if unit_of(label) else "table"), score, region, keys,
                      record.metadata.get("prd_se"), {tuple(map(str, row)) for row in selected.rows})


def _candidates(word: str, records: list[Record], years: list[str], regions: list[str], area_axis: str | None):
    for record in records:
        cols = record.table.columns
        geo = [c for c in cols if c not in (TIME, ITEM_COL, VALUE_COL) and any(h in c for h in REGION_HINTS)]
        if TIME not in cols or len(geo) > 1:
            continue
        region = geo[0] if geo else None
        # 시군구 비교의 시도는 범위다. View 의 원래 지역 코드로 확인했을 때만 그 안의 행을 쓴다.
        scope = [] if area_axis and len(regions) == 1 and region and region_scope.within(record, regions) else regions
        select = _frame(record, region, years, scope)
        if select is None:
            continue
        for i, col in enumerate(cols):
            if col in (TIME, VALUE_COL, region):
                continue
            for label in dict.fromkeys(str(r[i]) for r in record.table.rows):
                # 이 표의 '외국인' 항목명은 총인구 행에도 붙는다. 분자는 분류 값으로 정한다.
                if col == ITEM_COL and label == "외국인" and "거주외국인별" in cols:
                    continue
                score = _label_score(word, label, col, record.metadata.get("unit"))
                if score and (hit := _candidate(record, select, region, col, label, score, years, scope)):
                    yield hit


def _compatible(part: _Candidate, total: _Candidate, request: RateRequest) -> bool:
    if part.cycle != total.cycle or bool(part.region) != bool(total.region):
        return False
    if request.scale is not None and total.operand.unit != "명" or request.scale is None and part.operand.unit != total.operand.unit:
        return False
    if part.operand.record_id == total.operand.record_id and part.rows & total.rows:
        return False
    return part.keys.keys() <= total.keys.keys() and all(0 <= v and 0 < total.keys[k] and (request.scale or v <= total.keys[k])
                                                       for k, v in part.keys.items())


def _keep_regions(candidate: _Candidate, record: Record, names: set[str]) -> _Candidate:
    col = candidate.region
    i = record.table.columns.index(col)
    rows = {row for row in candidate.rows if region_key(row[i]) in names}
    operand = candidate.operand.model_copy(update={"select": {**candidate.operand.select, col: sorted({row[i] for row in rows})}})
    return replace(candidate, operand=operand, rows=rows, keys={k: v for k, v in candidate.keys.items() if k[1] in names})


def _municipalities(part: _Candidate, total: _Candidate, by_id: dict[str, Record]) -> tuple[_Candidate, _Candidate]:
    if not part.region or not total.region:
        return part, total
    part_rec, total_rec = by_id[part.operand.record_id], by_id[total.operand.record_id]
    names = {name for _, name in part.keys}
    districts = region_scope.city_districts(part_rec, part.region, names)
    districts |= region_scope.city_districts(total_rec, total.region, names)
    if not districts:
        return part, total
    names -= districts
    return _keep_regions(part, part_rec, names), _keep_regions(total, total_rec, names)


def bind_rate(request: RateRequest, records: list[Record], years: list[str], regions: list[str],
              area_axis: str | None = None) -> tuple[_Candidate, _Candidate] | None:
    parts = list(_candidates(request.part, records, years, regions, area_axis))
    totals = list(_candidates(request.total, records, years, regions, area_axis))
    pairs = ((a, b) for a in parts for b in totals)
    if request.rank and area_axis == "시군구":
        by_id = {r.id: r for r in records}
        pairs = (_municipalities(a, b, by_id) for a, b in pairs)
    compatible = ((a, b) for a, b in pairs if _compatible(a, b, request))
    return max(compatible, default=None, key=lambda pair: (pair[0].score, pair[1].score,
                                                          pair[0].operand.record_id == pair[1].operand.record_id))
