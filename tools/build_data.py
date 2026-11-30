"""Convert Transport Department Road Network data (HK1980 grid) into small
WGS84 JSON tiles for hk-map.html.

Usage: python build_data.py <folder with NSR.gml and ON_STREET_PARK.csv> <output data folder>
Source: https://data.gov.hk/en-data/dataset/hk-td-tis_15-road-network-v2
"""
import csv, json, math, os, re, sys
from collections import defaultdict

# ---- HK1980 Grid -> HK80 geodetic -> WGS84 (LandsD parameters) ----
A = 6378388.0
F = 1 / 297.0
E2 = 2 * F - F * F
EP2 = E2 / (1 - E2)
LAT0 = math.radians(22 + 18 / 60 + 43.68 / 3600)
LON0 = math.radians(114 + 10 / 60 + 42.80 / 3600)
N0, E0, K0 = 819069.80, 836694.05, 1.0


def merid(phi):
    e4, e6 = E2 * E2, E2 ** 3
    return A * ((1 - E2 / 4 - 3 * e4 / 64 - 5 * e6 / 256) * phi
                - (3 * E2 / 8 + 3 * e4 / 32 + 45 * e6 / 1024) * math.sin(2 * phi)
                + (15 * e4 / 256 + 45 * e6 / 1024) * math.sin(4 * phi)
                - (35 * e6 / 3072) * math.sin(6 * phi))


M0 = merid(LAT0)


def hk80_to_wgs84(e, n):
    m = M0 + (n - N0) / K0
    phi = m / A
    for _ in range(10):
        phi += (m - merid(phi)) / (A * (1 - E2))
    s, c, t = math.sin(phi), math.cos(phi), math.tan(phi)
    nu = A / math.sqrt(1 - E2 * s * s)
    rho = A * (1 - E2) / (1 - E2 * s * s) ** 1.5
    T, C = t * t, EP2 * c * c
    D = (e - E0) / (nu * K0)
    lat = phi - (nu * t / rho) * (D * D / 2 - (5 + 3 * T + 10 * C - 4 * C * C - 9 * EP2) * D ** 4 / 24)
    lon = LON0 + (D - (1 + 2 * T + C) * D ** 3 / 6) / c
    # HK80 -> WGS84 shift published by LandsD (accurate to ~1-2 m)
    return math.degrees(lat) - 5.5 / 3600, math.degrees(lon) + 8.8 / 3600


TILE = 0.01  # degrees (~1.1 km)


def tile_key(lat, lng):
    return f"{math.floor(lat / TILE)}_{math.floor(lng / TILE)}"


def main(src, out):
    tiles = defaultdict(lambda: {"n": [], "p": [], "s": []})

    # No-stopping restrictions (lines)
    gml = open(os.path.join(src, "NSR.gml"), encoding="utf-8").read()
    count = 0
    for obj in gml.split("<core:cityObjectMember>")[1:]:
        a = dict(re.findall(r'name="(\w+)">\s*<gen:value>([^<]*)<', obj))
        rm = (a.get("REMARKS") or "").replace("&amp;", "&").strip()
        for pl in re.findall(r"<gml:posList>([^<]+)</gml:posList>", obj):
            v = list(map(float, pl.split()))
            pts = [hk80_to_wgs84(v[i], v[i + 1]) for i in range(0, len(v), 2)]
            coords = [[round(la, 6), round(lo, 6)] for la, lo in pts]
            mid = pts[len(pts) // 2]
            tiles[tile_key(*mid)]["n"].append({
                "v": int(a.get("VEHICLE_TYPE") or 1), "t": int(a.get("TIME_ZONE") or 5),
                "d": int(a.get("EFFECTIVE_DAY") or 4), "r": rm, "c": coords})
            count += 1
    print("NSR lines:", count)

    # On-street parking spaces (points)
    desc, desc_idx = [], {}
    n = 0
    with open(os.path.join(src, "ON_STREET_PARK.csv"), encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            try:
                la, lo = hk80_to_wgs84(float(r["X_COOR"]), float(r["Y_COOR"]))
            except (ValueError, KeyError):
                continue
            d = [r["STREET_NAME_CHI"], r["METER_NONMETER"], r["VEHICLE_TYPE_DESCRIPTION_1"],
                 r["PARK_METER_PERIOD_DESC"], r["OPERATIVE_HOUR_CHI"], r["IRNP_REMARKS_CHI"]]
            k = "|".join(d)
            if k not in desc_idx:
                desc_idx[k] = len(desc)
                desc.append(d)
            tiles[tile_key(la, lo)]["p"].append([round(la, 6), round(lo, 6), desc_idx[k]])
            n += 1
    print("On-street spaces:", n, "descriptions:", len(desc))

    # Speed limits (lines); roads not listed are 50 km/h. A line is stored in every tile it touches.
    gml = open(os.path.join(src, "SPEED_LIMIT.gml"), encoding="utf-8").read()
    n = 0
    for obj in gml.split("<core:cityObjectMember>")[1:]:
        a = dict(re.findall(r'name="(\w+)">\s*<gen:value>([^<]*)<', obj))
        m = re.match(r"(\d+)", a.get("SPEED_LIMIT") or "")
        if not m:
            continue
        for pl in re.findall(r"<gml:posList>([^<]+)</gml:posList>", obj):
            v = list(map(float, pl.split()))
            pts = [hk80_to_wgs84(v[i], v[i + 1]) for i in range(0, len(v), 2)]
            coords = [[round(la, 5), round(lo, 5)] for la, lo in pts]
            for k in {tile_key(la, lo) for la, lo in pts}:
                tiles[k]["s"].append([int(m.group(1)), coords])
            n += 1
    print("Speed limit lines:", n)

    os.makedirs(os.path.join(out, "tiles"), exist_ok=True)
    for k, v in tiles.items():
        with open(os.path.join(out, "tiles", k + ".json"), "w", encoding="utf-8") as f:
            json.dump(v, f, ensure_ascii=False, separators=(",", ":"))
    with open(os.path.join(out, "parking_desc.json"), "w", encoding="utf-8") as f:
        json.dump(desc, f, ensure_ascii=False, separators=(",", ":"))
    print("tiles:", len(tiles))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
