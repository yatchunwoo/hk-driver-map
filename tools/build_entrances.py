"""Build data/entrances.json: where cars go in / out of public car parks
(Transport Department Road Network, "run-in / run-out").

Usage: python build_entrances.py <output data folder> [<folder with RUN_IN_OUT.gml>]
Type t: 1 = way in, 2 = way out, 3 = way in and out.
"""
import json, os, re, sys, urllib.request

sys.path.insert(0, os.path.dirname(__file__))
from build_data import hk80_to_wgs84  # noqa: E402

URL = "https://static.data.gov.hk/td/road-network-v2/RUN_IN_OUT.gml"


def main(out, folder=None):
    path = folder and os.path.join(folder, "RUN_IN_OUT.gml")
    if path and os.path.exists(path):
        gml = open(path, encoding="utf-8").read()
    else:
        with urllib.request.urlopen(URL, timeout=300) as r:
            gml = r.read().decode("utf-8")
    rows = []
    for obj in gml.split("<core:cityObjectMember>")[1:]:
        a = dict(re.findall(r'name="(\w+)">\s*<gen:value>([^<]*)<', obj))
        pos = re.search(r"<gml:pos>([^<]+)<", obj)
        if not pos:
            continue
        e, n = map(float, pos.group(1).split())
        la, lo = hk80_to_wgs84(e, n)
        rows.append({"t": int(a.get("RUN_IN_OUT_TYPE") or 3), "n": (a.get("BUILDING_CNAME") or "").strip(),
                     "ne": (a.get("BUILDING_ENAME") or "").strip().title(), "a": (a.get("BUILDING_ADDRESS") or "").strip().title(),
                     "pid": (a.get("PARKING_ID") or "").strip(), "y": round(la, 6), "x": round(lo, 6)})
    with open(os.path.join(out, "entrances.json"), "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, separators=(",", ":"))
    print(len(rows), "car park entrances / exits")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
