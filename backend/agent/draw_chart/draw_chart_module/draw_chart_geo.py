"""
모듈 5 지도 — [NEW 12-04] 시도보다 작은 지역(시군구 · 구가 있는 시)의 이름 맞추기 · 그릴 범위 · 경계 읽기 · 칸 배치

  지도 렌더러(draw_chart_renderers.draw_map)가 표의 지역 이름을 받아 어떤 지도로 그릴지 정할 때 쓴다. 그리기는 렌더러가 한다.
    geo/regions.json          지역 목록: 코드 · 이름 · 시도 · 수준(시군구 / 시) · 상위 시 · 글씨 자리. 이름 맞추기와 칸 지도 배치에 쓴다
    geo/sigungu.geojson       시군구 252곳 + 구가 있는 시 12곳 경계 (자세한 판, 시도 1~3곳에 걸친 지도)
    geo/sigungu_lite.geojson  같은 경계의 가벼운 판 (시도 4곳 이상에 걸친 지도: 전국 시군구)
  셋 다 geo/build_sigungu.py 가 만든다 (출처 · 만드는 법은 geo/README.md)

  표의 지역 이름은 코드 없이 이름만 온다 (같은 이름이 표 안에 여럿일 때만 앞에 상위 지역: '서울특별시 중구', '포항시 남구').
  통계표마다 지역 코드 체계가 달라(통계청 11010 · 주민등록 11110) 코드 대신 이름으로 맞춘다.
"""
import functools
import json
import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

GEO_DIR = Path(__file__).resolve().parent / "geo"
REGIONS_JSON = GEO_DIR / "regions.json"
SIGUNGU_GEOJSON = GEO_DIR / "sigungu.geojson"
SIGUNGU_LITE_GEOJSON = GEO_DIR / "sigungu_lite.geojson"
LITE_FROM_SIDO = 4                  # 그릴 범위가 시도 이만큼 이상에 걸치면 가벼운 판 (그림 하나가 1MB 를 넘지 않게)
INSET_CODES = {"37630"}             # 울릉군: 다른 지역과 함께 그릴 때는 오른쪽 위 작은 지도로 (본 지도가 동해로 늘어나지 않게)
TILE_ROOM = 2.0                     # 칸 지도: 칸 수 = 지역 수 × 이 값 (빈칸이 있어야 지역이 제자리 가까이 놓인다)

# 시도를 뜻하는 이름 (약칭 · 옛 이름 포함). '광주시'(경기) · '세종시' · '제주시' 는 시군구라 넣지 않는다
SIDO_FULL = {"서울": "서울특별시", "부산": "부산광역시", "대구": "대구광역시", "인천": "인천광역시", "광주": "광주광역시",
             "대전": "대전광역시", "울산": "울산광역시", "세종": "세종특별자치시", "경기": "경기도", "강원": "강원특별자치도",
             "충북": "충청북도", "충남": "충청남도", "전북": "전북특별자치도", "전남": "전라남도", "경북": "경상북도",
             "경남": "경상남도", "제주": "제주특별자치도"}
SIDO_ALIAS = {**{s: s for s in SIDO_FULL}, **{f: s for s, f in SIDO_FULL.items()},
              "서울시": "서울", "부산시": "부산", "대구시": "대구", "인천시": "인천", "대전시": "대전", "울산시": "울산",
              "강원도": "강원", "전라북도": "전북", "제주도": "제주"}
NATIONAL = {"전국", "전체", "계", "합계", "총계", "전국계", "전국합계"}


def squash(s):
    return re.sub(r"\s+", "", str(s))


def norm(s):
    """이름 비교용: 띄어쓰기 · 가운뎃점 없앰, '장안제1동' → '장안1동' (주민등록 · 통계청 표기 차이)"""
    return re.sub(r"제(\d)", r"\1", re.sub(r"[\s·.]", "", str(s)))


def sido_of_name(name):
    """이름 전체가 시도면 약칭, 아니면 None ('서울특별시' → '서울', '광주시' → None)"""
    return SIDO_ALIAS.get(squash(name))


# ── 지역 목록 ───────────────────────────────────────
@functools.cache
def region_index():
    """(코드 → 지역, 이름 → [코드]). 처음 한 번만 읽는다. 지역 = {code, name, short, sido, level, label, parent?}"""
    data = json.loads(REGIONS_JSON.read_text(encoding="utf-8"))
    regions = {r["code"]: r for r in data["regions"]}
    if not regions:
        raise ValueError("지역 목록이 비어 있음")
    by_name = defaultdict(list)
    for r in regions.values():
        for k in dict.fromkeys((norm(r["short"]), norm(r["name"]))):
            by_name[k].append(r["code"])
    return regions, dict(by_name)


def children_of(code):
    regions, _ = region_index()
    return [c for c, r in regions.items() if r.get("parent") == code]


def ancestors(code):
    """이 지역을 가리킬 수 있는 상위 이름 (시도 약칭 · 전체 이름 · 별칭, 상위 시)"""
    regions, _ = region_index()
    r = regions[code]
    out = {norm(a) for a, s in SIDO_ALIAS.items() if s == r["sido"]}
    if p := r.get("parent"):
        out.add(norm(regions[p]["name"]))
    return out


def candidates(name):
    """표의 이름 하나 → 지역 코드 후보. 앞 낱말(상위 지역)이 있으면 그 아래에 있는 것만"""
    _, by_name = region_index()
    words = str(name).split()
    if not words:
        return []
    cand = list(by_name.get(norm(words[-1]), []))
    if not cand and len(words) > 1:
        cand = list(by_name.get(norm(name), []))
        words = words[-1:]
    for q in words[:-1]:
        cand = [c for c in cand if norm(q) in ancestors(c)]
    return cand


# ── 행 분류 → 그릴 계획 ──────────────────────────────
@dataclass
class AreaPlan:
    """시도보다 작은 지역 지도의 계획. rows = [(행 번호, 표의 이름, 코드)] — 그릴 행. context = 그 범위의 지역 코드 전부 (회색 포함)"""
    rows: list = field(default_factory=list)
    context: list = field(default_factory=list)
    sidos: list = field(default_factory=list)
    warns: list = field(default_factory=list)


def classify(names):
    """표의 지역 이름들 → [(종류, 값)] 종류: national / sido(약칭) / sub([코드 후보]) / unknown
    지역 목록을 읽지 못하면 시군구는 모두 unknown (예외는 위로)"""
    out = []
    for n in names:
        if squash(n) in NATIONAL:
            out.append(("national", None))
        elif s := sido_of_name(n):
            out.append(("sido", s))
        elif cand := candidates(n):
            out.append(("sub", cand))
        else:
            out.append(("unknown", None))
    return out


def plan_area(names, kinds):
    """시군구 지도 계획 (AreaPlan). 행 종류(classify 결과)를 받아
      · 같은 이름이 여러 곳(중구 · 고성군)이면 다른 행들이 있는 시도로 정한다. 그래도 여럿이면 빼고 경고
      · 전국 · 시도 행은 상위 합계로 보고 뺀다
      · 구가 있는 시와 그 구가 함께 오면: 다른 지역도 있으면 시로 그리고 구 행을 빼고, 그 시의 구들뿐이면 시 행(합계)을 뺀다
      · 같은 지역이 두 번이면 마지막 행"""
    regions, _ = region_index()
    plan = AreaPlan()
    sure = Counter(regions[k[1][0]]["sido"] for k in kinds if k[0] == "sub" and len(k[1]) == 1)
    picked, unknown, ambiguous, upper = {}, [], [], []
    for i, (name, (kind, val)) in enumerate(zip(names, kinds)):
        if kind in ("national", "sido"):
            upper.append(str(name))
            continue
        if kind == "unknown":
            unknown.append(str(name))
            continue
        cand = val
        if len(cand) > 1 and sure:
            top = max(sure.values())
            cand = [c for c in cand if sure.get(regions[c]["sido"]) == top] or cand
        if len(cand) > 1:
            ambiguous.append(str(name))
            continue
        picked[i] = cand[0]
    # 구가 있는 시 ↔ 그 구
    codes = set(picked.values())
    drop, merged = set(), []
    for city in sorted(c for c in codes if regions[c]["level"] == "시"):
        kids = codes & set(children_of(city))
        if not kids:
            continue
        if codes - kids - {city}:
            drop |= kids
            merged.append(f"{regions[city]['name']} {len(kids)}")
        else:
            drop.add(city)
            upper.append(regions[city]["name"])
    if merged:
        plan.warns.append(f"구가 있는 시는 시 전체로 그림 (구 행 {len(drop)}개 제외: {' · '.join(merged)})")
    rows, twice = {}, []
    for i, code in picked.items():
        if code in drop:
            continue
        if code in rows:
            twice.append(str(names[i]))
        rows[code] = (i, str(names[i]), code)
    plan.rows = sorted(rows.values())
    if upper:
        plan.warns.append(f"상위 지역 합계 행 {len(upper)}개 제외: {', '.join(upper)}")
    if unknown:
        plan.warns.append(f"지도에 없는 지역 {len(unknown)}개 제외: {', '.join(unknown)}")
    if ambiguous:
        plan.warns.append(f"같은 이름이 여러 곳이라 위치를 정하지 못해 제외: {', '.join(ambiguous)}")
    if twice:
        plan.warns.append(f"같은 지역의 행이 여럿 → 마지막 행으로 그림: {', '.join(twice)}")
    plan.context, plan.sidos = context_of([c for _, _, c in plan.rows])
    return plan


def context_of(codes):
    """그릴 범위 = 그 행들이 있는 시도의 지역 전부 (회색 '자료 없음' 포함). 한 시의 구들뿐이면 그 시의 구들.
    구가 있는 시는 그 구 행이 있으면 구로, 없으면 시 하나로 → ([코드], [시도 약칭])"""
    regions, _ = region_index()
    drawn = set(codes)
    parents = {regions[c].get("parent") for c in drawn}
    if len(parents) == 1 and None not in parents:                       # 수원시의 구들만
        city = parents.pop()
        return children_of(city), [regions[city]["sido"]]
    sidos = sorted({regions[c]["sido"] for c in drawn}, key=list(SIDO_FULL).index)
    split = {regions[c]["parent"] for c in drawn if regions[c].get("parent")}       # 구로 그릴 시
    out = []
    for c, r in regions.items():
        if r["sido"] not in sidos:
            continue
        if r["level"] == "시" and c in split:
            continue
        if r.get("parent") and r["parent"] not in split:
            continue
        out.append(c)
    return out, sidos


# ── 경계 ────────────────────────────────────────────
@functools.cache
def _shapes(path):
    feats = json.loads(Path(path).read_text(encoding="utf-8"))["features"]
    if not feats:
        raise ValueError("경계가 비어 있음")
    return {f["id"]: f for f in feats}


def shapes_for(sidos):
    """그릴 범위의 시도 수에 맞는 경계 {코드: Feature} → (경계, 파일 이름). 고른 판을 못 읽으면 다른 판 (둘 다 못 읽으면 예외)"""
    order = [SIGUNGU_LITE_GEOJSON, SIGUNGU_GEOJSON] if len(sidos) >= LITE_FROM_SIDO else [SIGUNGU_GEOJSON, SIGUNGU_LITE_GEOJSON]
    err = None
    for p in order:
        try:
            return _shapes(str(p)), p.name
        except (OSError, ValueError, KeyError, TypeError) as e:
            err = err or e
    raise err


# ── 칸 지도 배치 (경계를 읽지 못할 때) ─────────────────
def tile_layout(points):
    """{키: (경도, 위도)} → {키: (열, 행)}. 지역의 대략 위치를 격자 칸에 놓는다 (행 0 = 북쪽)
    칸 수는 지역 수의 약 2배 (1.5배면 경기 지도에서 평택이 김포 줄로 밀렸다). 지역마다 제자리에서 가장 가까운 빈칸 (북쪽 · 서쪽 지역부터)"""
    if not points:
        return {}
    lat0 = sum(la for _, la in points.values()) / len(points)
    xy = {k: (lo * math.cos(math.radians(lat0)), la) for k, (lo, la) in points.items()}
    xs, ys = [p[0] for p in xy.values()], [p[1] for p in xy.values()]
    w, h = (max(xs) - min(xs)) or 1e-9, (max(ys) - min(ys)) or 1e-9
    n = len(points)
    ncol = max(1, round(math.sqrt(n * TILE_ROOM * w / h)))
    nrow = max(1, math.ceil(n * TILE_ROOM / ncol))
    if n == 1:
        ncol = nrow = 1
    target = {k: ((x - min(xs)) / w * (ncol - 1), (max(ys) - y) / h * (nrow - 1)) for k, (x, y) in xy.items()}
    free = {(c, r) for c in range(ncol) for r in range(nrow)}
    out = {}
    for k in sorted(target, key=lambda k: (target[k][1], target[k][0])):
        tx, ty = target[k]
        if not free:                                                 # 칸이 모자라면 한 줄 더
            free = {(c, nrow) for c in range(ncol)}
            nrow += 1
        cell = min(free, key=lambda cr: ((cr[0] - tx) ** 2 + (cr[1] - ty) ** 2, cr[1], cr[0]))
        free.discard(cell)
        out[k] = cell
    return out
