"""Build data/places.json, a compact landmark index for the search box,
from the Lands Department iGeoCom points of interest.

Usage: python build_places.py <folder with iGeoCOM_POI.geojson> <output data folder>
Each row: [chinese name, english name, lat, lng, chinese area + district]
"""
import json, os, sys


def main(src, out):
    feats = json.load(open(os.path.join(src, "iGeoCOM_POI.geojson"), encoding="utf-8-sig"))["features"]
    rows, seen = [], set()
    for f in feats:
        p, (lng, lat) = f["properties"], f["geometry"]["coordinates"]
        n, ne = (p.get("CHINESENAME") or "").strip(), (p.get("ENGLISHNAME") or "").strip()
        if not (n or ne):
            continue
        key = (n, ne, round(lat, 4), round(lng, 4))
        if key in seen:
            continue
        seen.add(key)
        loc = (p.get("C_AREA") or "") + (p.get("C_DISTRICT") or "").replace("區", "")
        rows.append([n, ne, round(lat, 5), round(lng, 5), loc])
    with open(os.path.join(out, "places.json"), "w", encoding="utf-8") as fh:
        json.dump(rows, fh, ensure_ascii=False, separators=(",", ":"))
    print(len(rows), "places")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
