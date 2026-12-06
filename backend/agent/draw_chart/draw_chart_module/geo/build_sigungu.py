"""시군구 경계(SHP) → 시군구 경계(GeoJSON) + 지역 목록(JSON). 모듈 5 지도(map) 차트가 쓰는 sigungu.geojson · regions.json 을
다시 만들 때만 쓴다. 설치 없이 파이썬 기본 기능만 쓴다. 원본은 읽기만 한다 (출처 · 받는 곳은 같은 폴더 README.md)

  python -I -X utf8 backend/agent/draw_chart/draw_chart_module/geo/build_sigungu.py <원본 폴더>          (자세한 판 + 지역 목록)
  python -I -X utf8 backend/agent/draw_chart/draw_chart_module/geo/build_sigungu.py <원본 폴더> --lite   (가벼운 판)

  <원본 폴더>: 국토교통부 (센서스경계)시군구경계 BND_SIGUNGU_PG 폴더 (.shp · .dbf · .cpg 가 든 곳). sido.geojson 과 같은 원본
  결과: 이 파일 옆 sigungu.geojson · regions.json (--lite: sigungu_lite.geojson). 같은 원본 · 같은 설정이면 결과 파일도 똑같다

순서 (읽기 · 줄이기 · 좌표 바꾸기는 build_sido.py 를 그대로 쓴다)
  1. SHP(도형) · DBF(이름표) 읽기
  2. 경계선 줄이기: 이웃 시군구가 함께 쓰는 경계는 '한 번만' 줄여 양쪽에 똑같이 쓴다 (틈 · 겹침이 생기지 않게)
     작은 섬은 빼고(시군구마다 가장 큰 조각과 울릉도 · 독도는 남긴다), 바다 · 호수만 둘러싼 작은 구멍은 메운다
     (다른 시군구가 들어앉은 구멍은 크기와 관계없이 남긴다)
  3. 구가 있는 시(수원시 = 장안구 + 권선구 + 팔달구 + 영통구 등 12곳)는 줄인 구 경계를 합쳐 시 경계를 하나 더 만든다
     구끼리 함께 쓰는 선은 2에서 똑같이 줄였으므로 정확히 지워지고, 바깥 경계는 이웃 시군구와 그대로 맞는다
  4. 글씨 자리: 지역 안에서 경계와 가장 먼 곳 (가장 큰 조각 안)
  5. 좌표를 위도 · 경도로 바꾸기
"""
import argparse
import heapq
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))                    # -I 로 실행해도 옆의 build_sido.py 를 찾게
from build_sido import (EAST_MIN_KM2, EAST_THIN_M, KEEP_EAST_X, SIDO, Simplifier, area, inside, ll, log, pack,  # noqa: E402
                        read_dbf, read_shp, thin, to_lonlat, unpack)

HOLE_MIN_KM2 = 10.0              # 이웃 시군구가 없는 구멍(바다 · 호수)만, 이보다 작으면 메운다
LABEL_PRECISION_M = 100          # 글씨 자리 찾기 정밀도 (m)


def _dedupe(ring):
    """연달아 같은 점 빼기 (처음 = 끝 유지)"""
    out = [ring[0]]
    for k in ring[1:]:
        if k != out[-1]:
            out.append(k)
    if out[0] != out[-1]:
        out.append(out[0])
    return out


# ── 2. 경계선 줄이기 ───────────────────────────────
def simplify(sg_rings, tol, min_km2):
    """{시군구 코드: [고리]} → ({코드: [줄인 고리 [(x, y)] cm]}, {코드: 뺀 섬 개수}, {코드: 메운 구멍 개수})"""
    s = Simplifier(sg_rings, tol)
    simple, dropped, filled = {}, defaultdict(int), defaultdict(int)
    for code, rings in sg_rings.items():
        xys = [[unpack(k) for k in ring] for ring in rings]
        areas = [area(xy) for xy in xys]
        biggest = min(range(len(rings)), key=lambda i: areas[i])          # 가장 큰 바깥 고리 (넓이가 가장 작은 음수)
        keep = []
        for i, (ring, xy, a) in enumerate(zip(rings, xys, areas)):
            east = min(x for x, _ in xy) > KEEP_EAST_X
            if a < 0 and i != biggest and abs(a) < (EAST_MIN_KM2 if east else min_km2) * 1e6:    # 작은 섬
                dropped[code] += 1
                continue
            if 0 < a < HOLE_MIN_KM2 * 1e6 and all(s.neighbor(p, q) is None for p, q in zip(ring, ring[1:])):
                filled[code] += 1                                                       # 물만 둘러싼 작은 구멍
                continue
            r = s.ring(ring)
            if len(r) < 4:
                r = thin(xy, EAST_THIN_M) if (east or i == biggest) else None
            if r is None or len(r) < 4:
                dropped[code] += 1
                continue
            keep.append(r)
        simple[code] = keep
    return simple, dropped, filled


# ── 3. 구가 있는 시 = 구 경계 합치기 ──────────────────
def merge(rings_list):
    """줄인 고리들 [(x, y)] → 함께 쓰는 변(서로 반대 방향)을 지우고 남은 변을 고리로 잇는다 (build_sido.dissolve 와 같은 방법)"""
    edges = {}
    for ring in rings_list:
        ks = [pack(x / 100, y / 100) for x, y in ring]
        for a, b in zip(ks, ks[1:]):
            if a == b:
                continue
            rk = (b, a)
            if edges.get(rk):
                edges[rk] -= 1
                if not edges[rk]:
                    del edges[rk]
            else:
                edges[(a, b)] = edges.get((a, b), 0) + 1
    nxt = defaultdict(list)
    for (a, b), cnt in edges.items():
        nxt[a].extend([b] * cnt)
    out = []
    for start in list(nxt):
        while nxt[start]:
            ring, cur = [start], start
            while True:
                b = nxt[cur].pop()
                ring.append(b)
                cur = b
                if cur == start:
                    break
                if not nxt[cur]:
                    raise RuntimeError(f"합친 고리가 닫히지 않음 ({len(ring)}점)")
            out.append([unpack(k) for k in ring])
    return out


# ── 4. 글씨 자리 (polylabel: 다각형 안에서 경계와 가장 먼 점) ──
def _seg_d2(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    if dx or dy:
        t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
        ax, ay = ax + t * dx, ay + t * dy
    return (px - ax) ** 2 + (py - ay) ** 2


def _signed(x, y, poly):
    hit, d2 = False, math.inf
    for ring in poly:
        for (ax, ay), (bx, by) in zip(ring, ring[1:]):
            if (ay > y) != (by > y) and x < (bx - ax) * (y - ay) / (by - ay) + ax:
                hit = not hit
            d2 = min(d2, _seg_d2(x, y, ax, ay, bx, by))
    return math.sqrt(d2) * (1 if hit else -1)


def polylabel(poly, precision):
    """poly = [바깥 고리, 구멍 …] (cm). 셀을 나눠 가며 경계와 가장 먼 안쪽 점을 찾는다 (mapbox polylabel 과 같은 방법)"""
    xs, ys = [p[0] for p in poly[0]], [p[1] for p in poly[0]]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    size = min(x1 - x0, y1 - y0)
    if size <= 0:
        return x0, y0
    heap, n = [], 0

    def push(x, y, h):
        nonlocal n
        d = _signed(x, y, poly)
        heapq.heappush(heap, (-(d + h * math.sqrt(2)), n, d, x, y, h))
        n += 1

    h = size / 2
    x = x0
    while x < x1:
        y = y0
        while y < y1:
            push(x + h, y + h, h)
            y += size
        x += size
    a = area(poly[0])
    cx = sum((p[0] + q[0]) * (p[0] * q[1] - q[0] * p[1]) for p, q in zip(poly[0], poly[0][1:])) / (6 * a) if a else x0
    cy = sum((p[1] + q[1]) * (p[0] * q[1] - q[0] * p[1]) for p, q in zip(poly[0], poly[0][1:])) / (6 * a) if a else y0
    best = (_signed(cx, cy, poly), cx, cy)
    while heap:
        neg, _, d, x, y, h = heapq.heappop(heap)
        if d > best[0]:
            best = (d, x, y)
        if -neg - best[0] <= precision:
            continue
        h /= 2
        for dx in (-h, h):
            for dy in (-h, h):
                push(x + dx, y + dy, h)
    return best[1], best[2]


# ── 5. GeoJSON ─────────────────────────────────────
def polygons(rings):
    """줄인 고리 → [[바깥, 구멍 …]] (구멍은 그 구멍을 품은 조각에 붙인다)"""
    outers = [r for r in rings if area(r) < 0]
    polys = [[r] for r in outers]
    for hole in (r for r in rings if area(r) > 0):
        host = next((p for p in polys if inside(hole[0], p[0])), None)
        if host is not None:
            host.append(hole)
    return polys


def feature(code, rings, props):
    polys = polygons(rings)
    coords = []
    for p in polys:
        rings_ll = [ll(r) for r in p]
        if rings_ll[0] is None:
            continue
        coords.append([rings_ll[0]] + [h for h in rings_ll[1:] if h is not None])
    main = max(polys, key=lambda p: -area(p[0]))
    lx, ly = polylabel(main, LABEL_PRECISION_M * 100)
    lon, lat = to_lonlat(lx / 100, ly / 100)
    props = {**props, "label": [round(lon, 4), round(lat, 4)]}
    return {"type": "Feature", "id": code, "properties": props, "geometry": {"type": "MultiPolygon", "coordinates": coords}}


def main(argv=None):
    ap = argparse.ArgumentParser(description="시군구 경계(SHP) → 시군구 경계(GeoJSON) + 지역 목록")
    ap.add_argument("src", type=Path, help="BND_SIGUNGU_PG 폴더 (.shp · .dbf · .cpg)")
    ap.add_argument("--lite", action="store_true",
                    help="가벼운 판 (시도 4곳 이상에 걸친 지도용): --tol 300 --min-km2 3, 결과 sigungu_lite.geojson, 지역 목록은 만들지 않음")
    ap.add_argument("--out", type=Path, help="경계 결과 (기본: 이 파일 옆 sigungu.geojson, --lite 면 sigungu_lite.geojson)")
    ap.add_argument("--index", type=Path, help="지역 목록 결과 (기본: 이 파일 옆 regions.json, --lite 면 만들지 않음)")
    ap.add_argument("--tol", type=float, help="경계선 줄이기 허용 오차 m (기본 100, --lite 면 300)")
    ap.add_argument("--min-km2", type=float, help="이보다 작은 섬은 뺀다 km² (기본 1, --lite 면 3)")
    a = ap.parse_args(argv)
    a.tol = a.tol or (300.0 if a.lite else 100.0)
    a.min_km2 = a.min_km2 or (3.0 if a.lite else 1.0)
    a.out = a.out or HERE / ("sigungu_lite.geojson" if a.lite else "sigungu.geojson")
    a.index = a.index or (None if a.lite else HERE / "regions.json")

    shp = next(a.src.glob("*.shp"))
    cpg = shp.with_suffix(".cpg")
    enc = {"949": "cp949", "": "cp949"}.get(cpg.read_text().strip() if cpg.exists() else "", "utf-8")
    rows = read_dbf(shp.with_suffix(".dbf"), enc)
    shapes = read_shp(shp)
    if len(rows) != len(shapes):
        raise RuntimeError(f"이름표 {len(rows)}행 ≠ 도형 {len(shapes)}개")
    base_dates = sorted({r["BASE_DATE"] for r in rows})
    if unknown := sorted({r["SIGUNGU_CD"][:2] for r in rows} - set(SIDO)):
        raise RuntimeError(f"모르는 시도 코드: {unknown} (build_sido.py 의 SIDO 표에 추가)")
    name = {r["SIGUNGU_CD"]: r["SIGUNGU_NM"] for r in rows}
    sg_rings = {r["SIGUNGU_CD"]: [_dedupe(ring) for ring in rings] for r, rings in zip(rows, shapes) if rings}
    del shapes
    log(f"시군구 {len(rows)}곳, 점 {sum(len(x) for rs in sg_rings.values() for x in rs):,}개, 기준일 {base_dates}")

    simple, dropped, filled = simplify(sg_rings, a.tol, a.min_km2)
    log(f"줄인 뒤 점 {sum(len(r) for rs in simple.values() for r in rs):,}개, 뺀 섬 {sum(dropped.values()):,}개, "
        f"메운 구멍 {sum(filled.values())}개 ({a.tol:g}m, {a.min_km2:g}km²)")

    # 구가 있는 시: 이름이 '수원시 장안구' 처럼 두 낱말 → 시 코드 = 앞 네 자리 + '0' (31011 → 31010)
    cities = defaultdict(list)
    for code in sorted(simple):
        if " " in name[code]:
            cities[code[:4] + "0"].append(code)
    features, index = [], []
    for code in sorted(set(simple) | set(cities)):
        full, short = SIDO[code[:2]]
        if code in cities:
            kids = cities[code]
            city = name[kids[0]].split()[0]
            if code in name:
                raise RuntimeError(f"시 코드 {code} 가 원본에 이미 있음 ({name[code]})")
            rings = merge([r for k in kids for r in simple[k]])
            props = {"code": code, "name": city, "short": city, "sido": short, "level": "시", "children": kids}
        else:
            rings = simple[code]
            nm = name[code]
            props = {"code": code, "name": nm, "short": nm.split()[-1], "sido": short, "level": "시군구",
                     **({"parent": code[:4] + "0"} if " " in nm else {})}
        f = feature(code, rings, props)
        features.append(f)
        index.append({k: f["properties"][k] for k in ("code", "name", "short", "sido", "level", "label")}
                     | ({"parent": props["parent"]} if "parent" in props else {}))
    log(f"구가 있는 시 {len(cities)}곳: {', '.join(name[k[0]].split()[0] for k in cities.values())}")

    meta = {"source": "국토교통부_(센서스경계)시군구경계 (공공데이터포털 15125064)", "file": shp.name,
            "base_date": ",".join(base_dates), "crs": "EPSG:4326 경위도 (원본 EPSG:5186)", "tolerance_m": a.tol,
            "min_island_km2": a.min_km2, "east_min_km2": EAST_MIN_KM2, "hole_fill_km2": HOLE_MIN_KM2,
            "builder": "build_sigungu.py"}
    a.out.write_text(json.dumps({"type": "FeatureCollection", "metadata": meta, "features": features},
                                ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    if a.index:
        sido_names = {short: full for full, short in SIDO.values()}
        a.index.write_text(json.dumps({"metadata": {**meta, "levels": ["시군구", "시"], "sido": sido_names}, "regions": index},
                                      ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    # ── 점검 ──
    pts = [p for f in features if f["properties"]["level"] == "시군구"
           for poly in f["geometry"]["coordinates"] for r in poly for p in r]
    log(f"결과 {a.out.name}: {a.out.stat().st_size / 1024:.0f}KB (시군구 {sum(f['properties']['level'] == '시군구' for f in features)}곳 "
        f"+ 시 {len(cities)}곳), 시군구 점 {len(pts):,}개"
        + (f" / {a.index.name}: {a.index.stat().st_size / 1024:.0f}KB" if a.index else ""))
    by_sido = defaultdict(int)
    for f in features:
        by_sido[f["properties"]["sido"]] += len(json.dumps(f["geometry"], separators=(",", ":")))
    log("시도별 경계 크기(KB): " + ", ".join(f"{k} {v / 1024:.0f}" for k, v in by_sido.items()))
    bad = [f["properties"]["name"] for f in features if not f["geometry"]["coordinates"]]
    if bad:
        log(f"!! 도형이 빈 지역: {bad}")
    outside = []
    for f in features:
        lon, lat = f["properties"]["label"]
        if not any(inside((lon, lat), poly[0]) and not any(inside((lon, lat), h) for h in poly[1:])
                   for poly in f["geometry"]["coordinates"]):
            outside.append(f["properties"]["name"])
    log(f"글씨 자리가 지역 밖: {outside or '없음'}")


if __name__ == "__main__":
    main()
