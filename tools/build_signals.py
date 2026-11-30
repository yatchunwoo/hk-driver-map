"""Build data/signals.json: one point per signal-controlled junction / crossing,
from the Transport Department Traffic Aids Drawings (traffic light layer).

Usage: python build_signals.py <output data folder> [<folder with DTAD_TRAFFIC_LIGHT_PT.gml>]
Source: https://data.gov.hk/en-data/dataset/hk-td-tis_16-traffic-aids-drawings-v2
Vehicle signal heads (codes P01-P19, S01-S19) within 40 m of each other are
grouped into one junction; buttons, bollards and railway wig-wags are ignored.
"""
import json, os, re, sys, urllib.request
from collections import defaultdict

sys.path.insert(0, os.path.dirname(__file__))
from build_data import hk80_to_wgs84  # noqa: E402

URL = "https://static.data.gov.hk/td/traffic-aids-drawings-v2/DTAD_TRAFFIC_LIGHT_PT.gml"
VEHICLE = re.compile(r"^[PS](0\d|1\d)[LR]?$")
LINK = 40.0  # metres


def main(out, folder=None):
    path = folder and os.path.join(folder, "DTAD_TRAFFIC_LIGHT_PT.gml")
    if path and os.path.exists(path):
        gml = open(path, encoding="utf-8").read()
    else:
        with urllib.request.urlopen(URL, timeout=600) as r:
            gml = r.read().decode("utf-8")
    pts = []
    for obj in gml.split("<core:cityObjectMember>")[1:]:
        ref = re.search(r'name="REFNAME">\s*<gen:value>([^<]*)<', obj)
        pos = re.search(r"<gml:pos>([^<]+)<", obj)
        if ref and pos and VEHICLE.match(ref.group(1).strip()):
            e, n = map(float, pos.group(1).split())
            pts.append((e, n))
    # union-find on a 40 m grid (HK1980 grid is in metres)
    parent = list(range(len(pts)))
    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]; i = parent[i]
        return i
    grid = defaultdict(list)
    for i, (e, n) in enumerate(pts):
        grid[(int(e // LINK), int(n // LINK))].append(i)
    for (gx, gy), ids in grid.items():
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for j in grid.get((gx + dx, gy + dy), ()):
                    for i in ids:
                        if i < j and (pts[i][0] - pts[j][0]) ** 2 + (pts[i][1] - pts[j][1]) ** 2 <= LINK ** 2:
                            parent[find(i)] = find(j)
    groups = defaultdict(list)
    for i in range(len(pts)):
        groups[find(i)].append(pts[i])
    rows = []
    for g in groups.values():
        e = sum(p[0] for p in g) / len(g); n = sum(p[1] for p in g) / len(g)
        la, lo = hk80_to_wgs84(e, n)
        rows.append([round(la, 5), round(lo, 5)])
    with open(os.path.join(out, "signals.json"), "w") as f:
        json.dump(rows, f, separators=(",", ":"))
    print(len(pts), "vehicle signal heads ->", len(rows), "junctions")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
