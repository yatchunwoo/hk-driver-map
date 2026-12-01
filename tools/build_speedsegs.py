"""Build data/speed_segments.json: the shape of every road segment that has a
live average speed in the Transport Department "Traffic data of strategic /
major roads" feed (irnAvgSpeed-all.xml).

Usage: python build_speedsegs.py <output data folder> <CENTERLINE.gml> <speed_segments_info.csv>
Sources: https://data.gov.hk/en-data/dataset/hk-td-sm_4-traffic-data-strategic-major-roads
         https://data.gov.hk/en-data/dataset/hk-td-tis_15-road-network-v2 (CENTERLINE.gml)
"""
import csv, io, json, math, os, re, sys

sys.path.insert(0, os.path.dirname(__file__))
from build_data import hk80_to_wgs84  # noqa: E402


def thin(pts, step=25.0):  # keep a point every ~25 m (grid is in metres)
    out, last = [pts[0]], pts[0]
    for p in pts[1:-1]:
        if math.hypot(p[0] - last[0], p[1] - last[1]) >= step:
            out.append(p); last = p
    out.append(pts[-1])
    return out


def main(out, gml_path, csv_path):
    wanted = {r[0] for r in csv.reader(io.StringIO(open(csv_path, encoding="utf-8-sig").read())) if r and r[0].isdigit()}
    segs, buf = {}, ""
    with open(gml_path, encoding="utf-8", errors="replace") as f:
        while True:
            chunk = f.read(8 << 20)
            buf += chunk
            parts = buf.split("<core:cityObjectMember>")
            buf = parts.pop() if chunk else ""
            for obj in parts:
                m = re.search(r'name="ROUTE_ID">\s*<gen:value>(\d+)<', obj)
                if not m or m.group(1) not in wanted:
                    continue
                pl = re.search(r"<gml:posList>([^<]+)</gml:posList>", obj)
                if not pl:
                    continue
                v = list(map(float, pl.group(1).split()))
                pts = thin([(v[i], v[i + 1]) for i in range(0, len(v), 2)])
                segs[m.group(1)] = [[round(c, 5) for c in hk80_to_wgs84(e, n)] for e, n in pts]
            if not chunk:
                break
    with open(os.path.join(out, "speed_segments.json"), "w") as fh:
        json.dump(segs, fh, separators=(",", ":"))
    print(len(wanted), "segments wanted,", len(segs), "found")


if __name__ == "__main__":
    main(*sys.argv[1:4])
