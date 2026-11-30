"""Build data/pois.json (petrol, LPG, EV chargers, car parks, toilets) from
Hong Kong government open data.

Usage: python build_pois.py <download folder> <output data folder>

Expected files in <download folder> (re-download to refresh):
  iGeoCOM_POI.geojson  Lands Department iGeoCom (unzip of
      https://open.hkmapservice.gov.hk/OpenData/directDownload?productName=iGeoCom&sheetName=iGeoCom&productFormat=GEOJSON)
  ev.geojson           EPD EV chargers for public access
      https://portal.csdi.gov.hk/csdi-webpage/file-api?dataset_id=epd_rcd_1631080339740_69941&format=geojson&layer_name=geotagging
  fehd.geojson         FEHD facility locations
      https://portal.csdi.gov.hk/csdi-webpage/file-api?dataset_id=fehd_rcd_1629969687926_30590&format=geojson&layer_name=FEHD_FACI
"""
import json, math, os, re, sys


def load(path):
    return json.load(open(path, encoding="utf-8-sig"))["features"]


def dist(a, b):
    dy = (a[0] - b[0]) * 111320
    dx = (a[1] - b[1]) * 111320 * math.cos(math.radians(22.3))
    return math.hypot(dx, dy)


def near(p, items, m):
    return next((x for x in items if dist((p["y"], p["x"]), (x["y"], x["x"])) < m), None)


def main(src, out):
    pois = []

    # Lands Department points of interest: petrol, LPG, car parks, other toilets
    ig = load(os.path.join(src, "iGeoCOM_POI.geojson"))
    ig_toilets = []
    for f in ig:
        p, (lng, lat) = f["properties"], f["geometry"]["coordinates"]
        t = p["TYPE"]
        cat = {"PFS": "fuel", "LPG": "lpg", "CPO": "park", "TOI": "wc"}.get(t)
        if not cat:
            continue
        item = {"c": cat, "n": p["CHINESENAME"] or p["ENGLISHNAME"], "a": p["C_ADDRESS"] or p["E_ADDRESS"] or "",
                "y": round(lat, 6), "x": round(lng, 6), "s": "地政總署",
                "ne": p["ENGLISHNAME"] or "", "ae": p["E_ADDRESS"] or ""}
        if p.get("TEL_NO"):
            item["tel"] = p["TEL_NO"]
        if cat == "fuel":  # brand, to match Consumer Council pump prices
            m = re.match(r"(esso|shell|caltex|sinopec|petrochina)", (p["ENGLISHNAME"] or "").lower())
            if m:
                item["b"] = m.group(1)
        if cat == "wc":
            ig_toilets.append(item)
        else:
            pois.append(item)

    # EPD public EV chargers
    for f in load(os.path.join(src, "ev.geojson")):
        p, (lng, lat) = f["properties"], f["geometry"]["coordinates"]
        num = lambda k: int(p.get(k) or 0) if str(p.get(k) or "0").isdigit() else 0
        std = num("STANDARD_BS1363_no")
        med = sum(num(k) for k in p if k.startswith("MEDIUM_") and k.endswith("_no"))
        quick = sum(num(k) for k in p if (k.startswith("QUICK_") or k.startswith("FAST_")) and k.endswith("_no"))
        plugs = []
        for key, label in [("CHAdeMO", "CHAdeMO"), ("CCS_DC_COMBO", "CCS"), ("IEC62196", "Type 2"),
                           ("SAEJ1772", "J1772"), ("GB_T", "GB/T"), ("BS1363", "BS1363")]:
            n = sum(num(k) for k in p if key in k and k.endswith("_no"))
            if n:
                plugs.append([label, n])
        pois.append({"c": "ev", "n": p.get("LOCATION_TC") or p.get("LOCATION_EN"), "a": p.get("ADDRESS_TC") or "",
                     "y": round(lat, 6), "x": round(lng, 6), "s": "環境保護署",
                     "ev": [std, med, quick], "plugs": plugs,
                     "ne": p.get("LOCATION_EN") or "", "ae": p.get("ADDRESS_EN") or ""})

    # FEHD toilets (merge accessible / universal toilets at the same spot)
    fehd = []
    for f in load(os.path.join(src, "fehd.geojson")):
        p, (lng, lat) = f["properties"], f["geometry"]["coordinates"]
        kind = p.get("SEARCH02_TC")
        if kind not in ("公廁", "暢通易達洗手間", "通用洗手間", "公共浴室"):
            continue
        item = {"c": "wc", "n": p.get("NAME_TC") or p.get("NAME_EN"), "a": p.get("ADDRESS_TC") or "",
                "y": round(lat, 6), "x": round(lng, 6), "s": "食環署",
                "ne": p.get("NAME_EN") or "", "ae": p.get("ADDRESS_EN") or ""}
        hours_en = (p.get("NSEARCH04_EN") or "").strip()
        hours = (p.get("NSEARCH04_TC") or "").strip()
        same = near(item, fehd, 30)
        if same:
            if kind in ("暢通易達洗手間", "通用洗手間"):
                same["acc"] = 1
            if hours and not same.get("h"):
                same["h"], same["he"] = hours, hours_en
            continue
        if kind in ("暢通易達洗手間", "通用洗手間"):
            item["acc"] = 1
        if hours:
            item["h"], item["he"] = hours, hours_en
        fehd.append(item)
    pois += fehd
    # LandsD toilets not already covered by FEHD (e.g. park and pier toilets)
    pois += [t for t in ig_toilets if not near(t, fehd, 40)]

    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "pois.json"), "w", encoding="utf-8") as f:
        json.dump(pois, f, ensure_ascii=False, separators=(",", ":"))
    from collections import Counter
    print(Counter(p["c"] for p in pois))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
