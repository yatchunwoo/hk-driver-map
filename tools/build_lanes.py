"""Build data/lanes/*.json: how many lanes each road has, for the lane guide in navigation.

Usage: python build_lanes.py <lanes.json> <output data folder>

lanes.json comes from OpenStreetMap (ODbL) through https://overpass-api.de/api/interpreter:
  [out:json][timeout:170];area["ISO3166-1"="HK"]["admin_level"="3"]->.h;
  way["highway"~"^(motorway|trunk|primary|secondary|tertiary|unclassified|residential)(_link)?$"]["lanes"](area.h);
  out tags geom;

One file per 0.02 degree square, named <floor(lat/0.02)>_<floor(lng/0.02)>.json:
  [[lanes along the line, lanes against it (0 = one way), [lat,lng,lat,lng,...]], ...]
Turn arrows per lane are not here: the routing service already sends those.
"""
import json, math, os, shutil, sys
from collections import defaultdict

T = 0.02


def simplify(p, tol=3.0):
    """Douglas-Peucker in metres."""
    if len(p) < 3:
        return p
    kx, ky = 111320 * math.cos(math.radians(22.3)), 111320
    (ay, ax), (by, bx) = p[0], p[-1]
    dx, dy = (bx - ax) * kx, (by - ay) * ky
    L = dx * dx + dy * dy
    worst, wi = 0, 0
    for i in range(1, len(p) - 1):
        px, py = (p[i][1] - ax) * kx, (p[i][0] - ay) * ky
        t = max(0, min(1, (px * dx + py * dy) / L)) if L else 0
        d = math.hypot(px - t * dx, py - t * dy)
        if d > worst:
            worst, wi = d, i
    if worst <= tol:
        return [p[0], p[-1]]
    return simplify(p[:wi + 1], tol)[:-1] + simplify(p[wi:], tol)


def num(v):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def main(src, out):
    tiles, n = defaultdict(list), 0
    for e in json.load(open(src, encoding="utf-8"))["elements"]:
        t, g = e["tags"], [(q["lat"], q["lon"]) for q in e.get("geometry", []) if q]
        total = num(t.get("lanes"))
        if len(g) < 2 or not total or total > 10:
            continue
        ow = t.get("oneway")
        if ow == "-1":
            g.reverse()
        if ow in ("yes", "-1", "true", "1") or t["highway"].startswith("motorway") or t.get("junction") == "roundabout":
            f, b = total, 0
        else:
            f, b = num(t.get("lanes:forward")), num(t.get("lanes:backward"))
            if f is None and b is None:
                if total % 2:  # an odd number with no split given: unknown which way has the extra lane
                    continue
                f = b = total // 2
            f, b = (total - b if f is None else f), (total - f if b is None else b)
            if f < 1 or b < 1:
                continue
        g = simplify(g)
        row = [f, b, [round(v, 5) for q in g for v in q]]
        la, lo = [q[0] for q in g], [q[1] for q in g]
        for y in range(math.floor(min(la) / T), math.floor(max(la) / T) + 1):
            for x in range(math.floor(min(lo) / T), math.floor(max(lo) / T) + 1):
                tiles[f"{y}_{x}"].append(row)
        n += 1
    d = os.path.join(out, "lanes")
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    for k, v in tiles.items():
        json.dump(v, open(os.path.join(d, k + ".json"), "w"), separators=(",", ":"))
    sizes = [os.path.getsize(os.path.join(d, k + ".json")) for k in tiles]
    print(n, "roads,", len(tiles), "files,", sum(sizes) // 1024, "KB, largest", max(sizes) // 1024, "KB")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
