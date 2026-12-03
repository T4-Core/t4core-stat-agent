"""시군구 경계(SHP) → 시도 17곳 경계(GeoJSON). 모듈 5 지도(map) 차트가 쓰는 sido.geojson 을 다시 만들 때만 쓴다
설치 없이 파이썬 기본 기능만 쓴다. 원본은 읽기만 한다 (원본은 저장소에 넣지 않는다. 출처 · 받는 곳은 같은 폴더 README.md)

  python -I -X utf8 backend/agent/draw_chart/draw_chart_module/geo/build_sido.py <원본 폴더> [--tol 300] [--min-km2 3]

  <원본 폴더>: 국토교통부 (센서스경계)시군구경계 BND_SIGUNGU_PG 폴더 (.shp · .dbf · .cpg 가 든 곳)
  결과: 이 파일 옆 sido.geojson (--out 으로 바꿀 수 있음). 같은 원본 · 같은 설정이면 결과 파일도 똑같다

순서
  1. SHP(도형) · DBF(이름표) 읽기
  2. 시군구 코드 앞 두 자리(시도)별로 합치기: 같은 시도 안의 두 시군구가 함께 쓰는 경계선(반대 방향 변)을 지운다
  3. 경계선 줄이기: 이웃 시도가 함께 쓰는 경계는 '한 번만' 줄여 양쪽에 똑같이 쓴다 (틈 · 겹침이 생기지 않게)
     작은 섬은 빼고(울릉도 · 독도는 남긴다), 작은 구멍(호수 · 간척지 물)은 메운다
  4. 좌표를 위도 · 경도로 바꾸기 (원본: KGD2002 중부원점 2010, EPSG:5186. GRS80 타원체 = WGS84 와 같다고 본다)
"""
import argparse
import array
import json
import math
import struct
import time
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
KEEP_EAST_X = 500_000 * 100      # 원본 x 좌표(cm)가 이보다 동쪽인 섬(울릉도 · 독도)은 작아도 남긴다
EAST_MIN_KM2 = 0.05              # 단, 독도의 동도 · 서도(0.07~0.09km²)보다 작은 바위는 뺀다
EAST_THIN_M = 25                 # 동쪽 섬이 줄이다 사라지면(독도) 이 간격으로만 솎는다
HOLE_MIN_KM2 = 50.0              # 이보다 작은 구멍(호수 · 간척지 물 등 어느 시군구에도 없는 곳)은 메운다. 전남 안의 광주(약 500km²)는 남는다
DIGITS = 4                       # 위도 · 경도 소수 자리 (약 10m)

SIDO = {"11": ("서울특별시", "서울"), "21": ("부산광역시", "부산"), "22": ("대구광역시", "대구"),
        "23": ("인천광역시", "인천"), "24": ("광주광역시", "광주"), "25": ("대전광역시", "대전"),
        "26": ("울산광역시", "울산"), "29": ("세종특별자치시", "세종"), "31": ("경기도", "경기"),
        "32": ("강원특별자치도", "강원"), "33": ("충청북도", "충북"), "34": ("충청남도", "충남"),
        "35": ("전북특별자치도", "전북"), "36": ("전라남도", "전남"), "37": ("경상북도", "경북"),
        "38": ("경상남도", "경남"), "39": ("제주특별자치도", "제주")}
_T0 = time.time()


def log(msg):
    print(f"[{time.time() - _T0:5.1f}s] {msg}", flush=True)


# ── 1. 읽기 ────────────────────────────────────────
def read_dbf(path, enc):
    """이름표(DBF) → 행 목록 [{열 이름: 값}]"""
    data = path.read_bytes()
    n, hlen, rlen = struct.unpack("<IHH", data[4:12])
    fields = [(data[i:i + 11].split(b"\0")[0].decode("ascii"), data[i + 16]) for i in range(32, hlen - 1, 32)]
    rows = []
    for r in range(n):
        p, row = hlen + r * rlen + 1, {}
        for name, length in fields:
            row[name] = data[p:p + length].decode(enc, "replace").strip()
            p += length
        rows.append(row)
    return rows


# 점 = cm 단위 정수 좌표 둘을 정수 하나로 묶은 것 (같은 점이 소수 끝자리 때문에 달라 보이지 않게, 메모리도 아끼게)
OFF, M32, M64 = 1 << 31, (1 << 32) - 1, (1 << 64) - 1


def pack(x, y):
    return ((round(x * 100) + OFF) << 32) | (round(y * 100) + OFF)


def unpack(k):
    return (k >> 32) - OFF, (k & M32) - OFF


def read_shp(path):
    """도형(SHP) → 레코드마다 고리(ring) 목록. 고리 = [점, …] (처음 = 끝)"""
    data = path.read_bytes()
    pos, out = 100, []
    while pos < len(data):
        _, words = struct.unpack(">ii", data[pos:pos + 8])
        pos += 8
        if struct.unpack("<i", data[pos:pos + 4])[0] == 0:          # 빈 도형
            out.append([])
        else:
            nparts, npts = struct.unpack("<ii", data[pos + 36:pos + 44])
            parts = list(struct.unpack(f"<{nparts}i", data[pos + 44:pos + 44 + 4 * nparts])) + [npts]
            xy = array.array("d")
            off = pos + 44 + 4 * nparts
            xy.frombytes(data[off:off + 16 * npts])
            out.append([[pack(x, y) for x, y in zip(xy[2 * a:2 * b:2], xy[2 * a + 1:2 * b:2])]
                        for a, b in zip(parts, parts[1:])])
        pos += words * 2
    return out


# ── 2. 시도별로 합치기 ─────────────────────────────
def dissolve(rows, shapes):
    """{시도 코드: [고리]}. 같은 시도 안에서 두 시군구가 함께 쓰는 변(서로 반대 방향)은 지우고 남은 변을 고리로 잇는다"""
    out = {}
    for code in sorted({r["SIGUNGU_CD"][:2] for r in rows}):
        edges = {}                                   # 방향 있는 변 → 남은 개수. 반대 방향 변이 오면 둘 다 지운다
        for row, rings in zip(rows, shapes):
            if row["SIGUNGU_CD"][:2] != code:
                continue
            for ks in rings:
                for a, b in zip(ks, ks[1:]):
                    if a == b:
                        continue
                    rk = (b << 64) | a
                    c = edges.get(rk)
                    if c:
                        if c == 1:
                            del edges[rk]
                        else:
                            edges[rk] = c - 1
                    else:
                        fk = (a << 64) | b
                        edges[fk] = edges.get(fk, 0) + 1
        nxt = defaultdict(list)
        for ek, cnt in edges.items():
            nxt[ek >> 64].extend([ek & M64] * cnt)
        del edges
        rings = []
        for start in list(nxt):
            while nxt[start]:
                ring, cur = [start], start
                while True:
                    b = nxt[cur].pop()
                    ring.append(b)
                    cur = b
                    if cur == start:
                        break
                    if not nxt[cur]:                   # 닫히지 않는 고리 = 원본 경계가 어긋난 곳
                        raise RuntimeError(f"{code}: 고리가 닫히지 않음 ({len(ring)}점)")
                rings.append(ring)
        out[code] = rings
        log(f"{code} {SIDO.get(code, ('?', '?'))[1]}: 고리 {len(rings)}개, 점 {sum(len(r) for r in rings):,}개")
    return out


# ── 3. 경계선 줄이기 ───────────────────────────────
def thin(points, r):
    """가까운 점 미리 솎기 (r m 안쪽 점은 건너뜀, 처음 · 끝은 남김). points = [(x, y)] cm"""
    r2, out = (r * 100) ** 2, [points[0]]
    lx, ly = points[0]
    for x, y in points[1:-1]:
        if (x - lx) ** 2 + (y - ly) ** 2 >= r2:
            out.append((x, y))
            lx, ly = x, y
    out.append(points[-1])
    return out


def dp(points, tol):
    """더글러스-포커 (허용 오차 tol m). 처음 · 끝 점은 남긴다. points = [(x, y)] cm"""
    n = len(points)
    if n < 3:
        return list(points)
    keep = bytearray(n)
    keep[0] = keep[-1] = 1
    stack, tol2 = [(0, n - 1)], (tol * 100) ** 2
    while stack:
        i, j = stack.pop()
        (x1, y1), (x2, y2) = points[i], points[j]
        dx, dy = x2 - x1, y2 - y1
        seg2 = dx * dx + dy * dy
        best, at = -1.0, -1
        for k in range(i + 1, j):
            px, py = points[k]
            if seg2 == 0:
                d2 = (px - x1) ** 2 + (py - y1) ** 2
            else:
                cross = dx * (py - y1) - dy * (px - x1)
                d2 = cross * cross / seg2
            if d2 > best:
                best, at = d2, k
        if best > tol2:
            keep[at] = 1
            stack += [(i, at), (at, j)]
    return [p for p, k in zip(points, keep) if k]


def area(ring):
    """넓이 m². 시계 방향(SHP 의 바깥 고리)이 음수, 반시계(구멍)가 양수. ring = [(x, y)] cm"""
    s = 0
    for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
        s += x1 * y2 - x2 * y1
    return s / 2 / 10000


class Simplifier:
    """이웃 시도와 함께 쓰는 경계선은 어느 쪽에서 오든 같은 결과가 되게 줄인다 (틈 · 겹침 없음)"""

    def __init__(self, sido_rings, tol):
        self.tol, self.memo, self.side = tol, {}, {}   # side: 방향 있는 변 → 그 변을 가진 시도
        for code, rings in sido_rings.items():
            ci = int(code)
            for ring in rings:
                for a, b in zip(ring, ring[1:]):
                    self.side[(a << 64) | b] = ci

    def neighbor(self, a, b):
        """이 변의 건너편 시도 (바다면 None)"""
        return self.side.get((b << 64) | a)

    def arc(self, arc):
        """선 하나 줄이기: 방향을 정해 한 번만 줄이고, 반대쪽에서 오면 뒤집어 쓴다"""
        fwd = arc[0] < arc[-1] or (arc[0] == arc[-1] and arc[1] < arc[-2])
        canon = tuple(arc) if fwd else tuple(reversed(arc))
        if canon not in self.memo:
            pts = thin([unpack(k) for k in canon], self.tol / 5)
            if canon[0] == canon[-1]:                # 닫힌 선: 가장 먼 점을 하나 더 고정해 두 조각으로 줄인다
                x0, y0 = pts[0]
                far = max(range(len(pts)), key=lambda k: (pts[k][0] - x0) ** 2 + (pts[k][1] - y0) ** 2)
                self.memo[canon] = dp(pts[:far + 1], self.tol)[:-1] + dp(pts[far:], self.tol)
            else:
                self.memo[canon] = dp(pts, self.tol)
        out = self.memo[canon]
        return list(out) if fwd else list(reversed(out))

    def ring(self, ring):
        """고리 줄이기: 건너편 시도가 바뀌는 점에서 선을 나눠 선마다 줄인다 → [(x, y)] cm (처음 = 끝)"""
        pts = ring[:-1]
        n = len(pts)
        nb = [self.neighbor(pts[i], pts[(i + 1) % n]) for i in range(n)]
        cuts = [i for i in range(n) if nb[i - 1] != nb[i]]
        if not cuts:                                 # 고리 전체가 한 선 (섬, 광주처럼 둘러싸인 곳)
            lo = min(range(n), key=lambda i: pts[i])   # 시작점을 정해 두 쪽이 같은 선으로 보게
            return self.arc(pts[lo:] + pts[:lo] + [pts[lo]])
        out = []
        for c, d in zip(cuts, cuts[1:] + [cuts[0] + n]):
            out.extend(self.arc([pts[k % n] for k in range(c, d + 1)])[:-1])
        return out + [out[0]]


def simplify(sido_rings, tol, min_km2):
    """→ ({시도 코드: [줄인 고리]}, {시도 코드: 뺀 섬 개수})"""
    s = Simplifier(sido_rings, tol)
    simple, dropped = {}, defaultdict(int)
    for code, rings in sido_rings.items():
        keep = []
        for ring in rings:
            xy = [unpack(k) for k in ring]
            east = min(x for x, _ in xy) > KEEP_EAST_X
            a = area(xy)
            if a < 0 and abs(a) < (EAST_MIN_KM2 if east else min_km2) * 1e6:   # 작은 섬 (바깥 고리만)
                dropped[code] += 1
                continue
            if 0 < a < HOLE_MIN_KM2 * 1e6:                                  # 작은 구멍은 메운다
                continue
            r = s.ring(ring)
            if len(r) < 4:
                r = thin(xy, EAST_THIN_M) if east else None
            if r is None or len(r) < 4:
                dropped[code] += 1
                continue
            keep.append(r)
        simple[code] = keep
    return simple, dropped


# ── 4. 위도 · 경도로 (EPSG:5186 횡메르카토르 역변환, Snyder) ──
A, F = 6378137.0, 1 / 298.257222101
E2 = F * (2 - F)
EP2 = E2 / (1 - E2)
LAT0, LON0, FE, FN, K0 = math.radians(38.0), math.radians(127.0), 200000.0, 600000.0, 1.0
E1 = (1 - math.sqrt(1 - E2)) / (1 + math.sqrt(1 - E2))
MC = 1 - E2 / 4 - 3 * E2 ** 2 / 64 - 5 * E2 ** 3 / 256


def meridian(phi):
    return A * (MC * phi - (3 * E2 / 8 + 3 * E2 ** 2 / 32 + 45 * E2 ** 3 / 1024) * math.sin(2 * phi)
                + (15 * E2 ** 2 / 256 + 45 * E2 ** 3 / 1024) * math.sin(4 * phi) - (35 * E2 ** 3 / 3072) * math.sin(6 * phi))


M0 = meridian(LAT0)


def to_lonlat(x, y):
    """원본 좌표 (m) → (경도, 위도)"""
    mu = (M0 + (y - FN) / K0) / (A * MC)
    p1 = (mu + (3 * E1 / 2 - 27 * E1 ** 3 / 32) * math.sin(2 * mu) + (21 * E1 ** 2 / 16 - 55 * E1 ** 4 / 32) * math.sin(4 * mu)
          + (151 * E1 ** 3 / 96) * math.sin(6 * mu) + (1097 * E1 ** 4 / 512) * math.sin(8 * mu))
    s, c, t = math.sin(p1), math.cos(p1), math.tan(p1)
    C1, T1 = EP2 * c * c, t * t
    N1 = A / math.sqrt(1 - E2 * s * s)
    R1 = A * (1 - E2) / (1 - E2 * s * s) ** 1.5
    D = (x - FE) / (N1 * K0)
    lat = p1 - (N1 * t / R1) * (D ** 2 / 2 - (5 + 3 * T1 + 10 * C1 - 4 * C1 ** 2 - 9 * EP2) * D ** 4 / 24
                                + (61 + 90 * T1 + 298 * C1 + 45 * T1 ** 2 - 252 * EP2 - 3 * C1 ** 2) * D ** 6 / 720)
    lon = LON0 + (D - (1 + 2 * T1 + C1) * D ** 3 / 6
                  + (5 - 2 * C1 + 28 * T1 - 3 * C1 ** 2 + 8 * EP2 + 24 * T1 ** 2) * D ** 5 / 120) / c
    return math.degrees(lon), math.degrees(lat)


def ll(ring):
    """고리 → [[경도, 위도]] (소수 DIGITS 자리). 반올림으로 납작해진 고리(서로 다른 점 4개 미만)는 None"""
    out = []
    for x, y in ring:
        lon, lat = to_lonlat(x / 100, y / 100)
        p = [round(lon, DIGITS), round(lat, DIGITS)]
        if not out or p != out[-1]:
            out.append(p)
    if out[0] != out[-1]:
        out.append(out[0])
    return out if len({tuple(p) for p in out}) >= 4 else None


def inside(pt, ring):
    x, y = pt
    hit = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            hit = not hit
    return hit


def features_of(simple):
    """시도마다 Feature 하나 (id = 약칭 '서울', 도형 = MultiPolygon). 구멍은 그 구멍을 품은 조각에 붙인다"""
    features = []
    for code, rings in simple.items():
        outers = [r for r in rings if area(r) < 0]
        holes = [r for r in rings if area(r) > 0]
        polys = [[r] for r in outers]
        for h in holes:
            host = next((p for p in polys if inside(h[0], p[0])), None)
            if host is not None:
                host.append(h)
        coords = []
        for p in polys:
            rings_ll = [ll(r) for r in p]
            if rings_ll[0] is None:                  # 바깥 고리가 납작해지면 조각째 뺀다
                continue
            coords.append([rings_ll[0]] + [h for h in rings_ll[1:] if h is not None])
        full, short = SIDO[code]
        features.append({"type": "Feature", "id": short,
                         "properties": {"code": code, "name": full, "short": short},
                         "geometry": {"type": "MultiPolygon", "coordinates": coords}})
    return features


def main(argv=None):
    ap = argparse.ArgumentParser(description="시군구 경계(SHP) → 시도 17곳 경계(GeoJSON)")
    ap.add_argument("src", type=Path, help="BND_SIGUNGU_PG 폴더 (.shp · .dbf · .cpg)")
    ap.add_argument("--out", type=Path, default=HERE / "sido.geojson", help="결과 파일 (기본: 이 파일 옆 sido.geojson)")
    ap.add_argument("--tol", type=float, default=300.0, help="경계선 줄이기 허용 오차 m (기본 300)")
    ap.add_argument("--min-km2", type=float, default=3.0, help="이보다 작은 섬은 뺀다 km² (기본 3)")
    a = ap.parse_args(argv)

    shp = next(a.src.glob("*.shp"))
    cpg = shp.with_suffix(".cpg")
    enc = {"949": "cp949", "": "cp949"}.get(cpg.read_text().strip() if cpg.exists() else "", "utf-8")
    rows = read_dbf(shp.with_suffix(".dbf"), enc)
    shapes = read_shp(shp)
    if len(rows) != len(shapes):
        raise RuntimeError(f"이름표 {len(rows)}행 ≠ 도형 {len(shapes)}개")
    base_dates = sorted({r["BASE_DATE"] for r in rows})
    log(f"시군구 {len(rows)}개, 점 {sum(len(r) for s in shapes for r in s):,}개, 기준일 {base_dates}")
    if unknown := sorted({r["SIGUNGU_CD"][:2] for r in rows} - set(SIDO)):
        raise RuntimeError(f"모르는 시도 코드: {unknown} (SIDO 표에 추가)")

    sido_rings = dissolve(rows, shapes)
    del shapes
    simple, dropped = simplify(sido_rings, a.tol, a.min_km2)
    log(f"줄인 뒤 점 {sum(len(r) for rs in simple.values() for r in rs):,}개, 뺀 작은 섬 {sum(dropped.values()):,}개 "
        f"({a.tol:g}m, {a.min_km2:g}km²)")
    features = features_of(simple)

    gj = {"type": "FeatureCollection",
          "metadata": {"source": "국토교통부_(센서스경계)시군구경계 (공공데이터포털 15125064)", "file": shp.name,
                       "base_date": ",".join(base_dates), "crs": "EPSG:4326 경위도 (원본 EPSG:5186)",
                       "tolerance_m": a.tol, "min_island_km2": a.min_km2, "east_min_km2": EAST_MIN_KM2,
                       "hole_fill_km2": HOLE_MIN_KM2, "digits": DIGITS, "builder": "build_sido.py"},
          "features": features}
    a.out.write_text(json.dumps(gj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    # ── 점검 ──
    xs = [p[0] for f in features for poly in f["geometry"]["coordinates"] for r in poly for p in r]
    ys = [p[1] for f in features for poly in f["geometry"]["coordinates"] for r in poly for p in r]
    log(f"결과 {a.out.name}: {a.out.stat().st_size / 1024:.0f}KB, 점 {len(xs):,}개, 경도 {min(xs)}~{max(xs)}, 위도 {min(ys)}~{max(ys)}")
    log(f"원점 확인 (200000, 600000) → {to_lonlat(200000, 600000)} (127, 38 이어야 함)")
    for f in features:
        polys = f["geometry"]["coordinates"]
        log(f"  {f['properties']['short']}: 조각 {len(polys)}개, 구멍 {sum(len(p) - 1 for p in polys)}개, "
            f"점 {sum(len(r) for p in polys for r in p):,}개, 뺀 섬 {dropped[f['properties']['code']]}개")
    if lost := [SIDO[c][1] for c in SIDO if c not in simple]:
        log(f"!! 빠진 시도: {lost}")
    gunwi = [(r["SIGUNGU_CD"], SIDO[r["SIGUNGU_CD"][:2]][0]) for r in rows if r["SIGUNGU_NM"] == "군위군"]
    log(f"군위군(2023년 경북 → 대구): {gunwi}")


if __name__ == "__main__":
    main()
