"""Build data/tolls.json: private-car tolls of tunnels / bridges and where their
toll points are, from the Transport Department Road Network dataset.

Usage: python build_tolls.py <output data folder> [<download folder>]
Downloads TUN_BRIDGE_TOLL.csv, TUN_BRIDGE_TV_TOLL.csv and TRAFFIC_FEATURES.gml
unless they are already in <download folder>.
Source: https://data.gov.hk/en-data/dataset/hk-td-tis_15-road-network-v2
"""
import csv, datetime, io, json, os, re, sys, urllib.request

sys.path.insert(0, os.path.dirname(__file__))
from build_data import hk80_to_wgs84  # noqa: E402

BASE = "https://static.data.gov.hk/td/road-network-v2/"


def fetch(name, folder):
    if folder and os.path.exists(os.path.join(folder, name)):
        return open(os.path.join(folder, name), "rb").read()
    with urllib.request.urlopen(BASE + name, timeout=300) as r:
        return r.read()


def day(s):  # "17/07/2026 00:00:00" -> date
    return datetime.datetime.strptime(s[:10], "%d/%m/%Y").date()


def minutes(t):  # "07:29:59" -> 449.98
    h, m, sec = map(int, t.split(":"))
    return round(h * 60 + m + sec / 60, 2)


def main(out, folder=None):
    today = (datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8)))).date()
    gml = fetch("TRAFFIC_FEATURES.gml", folder).decode("utf-8")
    points = {}
    for obj in gml.split("<core:cityObjectMember>")[1:]:
        a = dict(re.findall(r'name="(\w+)">\s*<gen:value>([^<]*)<', obj))
        pos = re.search(r"<gml:pos>([^<]+)<", obj)
        if a.get("FEATURE_TYPE") == "3" and pos:  # toll plaza
            e, n = map(float, pos.group(1).split())
            la, lo = hk80_to_wgs84(e, n)
            points[a["FEATURE_ID"]] = [round(la, 6), round(lo, 6)]

    fixed = list(csv.DictReader(io.StringIO(fetch("TUN_BRIDGE_TOLL.csv", folder).decode("utf-8-sig"))))
    varying = list(csv.DictReader(io.StringIO(fetch("TUN_BRIDGE_TV_TOLL.csv", folder).decode("utf-8-sig"))))

    tolls = {}
    def entry(r):
        name = r["TUNNEL_BRIDGE_NAME"]
        if "Backup" in name:
            return None
        t = tolls.setdefault(name, {"n": r["TUNNEL_BRIDGE_CHINESE_NAME"], "ne": name,
                                    "pts": [points[i] for i in (r["FEATURE_ID_1"], r["FEATURE_ID_2"]) if i in points]})
        return t

    # vehicle classes: PC private car, TA taxi, LGV light goods (time-varying tables call it OTH), MC motorcycle
    FIXED_CLS, TV_CLS = ("PC", "TA", "LGV", "MC"), ("PC", "TA", "OTH", "MC")
    best = {}
    for r in fixed:
        cls = r["VEHICLE_CLASS_DESCRIPTION"]
        if cls not in FIXED_CLS or day(r["EFFECTIVE_DATE"]) > today:
            continue
        t, key = entry(r), (r["TUNNEL_BRIDGE_NAME"], cls)
        if t and (key not in best or day(r["EFFECTIVE_DATE"]) > best[key]):
            best[key] = day(r["EFFECTIVE_DATE"])
            t.setdefault("fixed", {})["LGV" if cls == "LGV" else cls] = float(r["GAZETTED_TOLL"])
    latest = {}
    for r in varying:
        if r["VEHICLE_CLASS_DESCRIPTION"] in TV_CLS and day(r["EFFECTIVE_DATE"]) <= today:
            k = (r["TUNNEL_BRIDGE_NAME"], r["VEHICLE_CLASS_DESCRIPTION"])
            latest[k] = max(latest.get(k, day(r["EFFECTIVE_DATE"])), day(r["EFFECTIVE_DATE"]))
    for r in varying:
        cls = r["VEHICLE_CLASS_DESCRIPTION"]
        k = (r["TUNNEL_BRIDGE_NAME"], cls)
        if k not in latest or day(r["EFFECTIVE_DATE"]) != latest[k]:
            continue
        t = entry(r)
        if t:
            # day code A: Monday to Saturday; B: Sundays and public holidays
            t.setdefault("tv", {}).setdefault("LGV" if cls == "OTH" else cls, {}).setdefault(r["DAY_OF_WEEK"], []).append(
                [minutes(r["START_TIME"]), minutes(r["END_TIME"]), float(r["GAZETTED_TOLL"])])
    rows = [t for t in tolls.values() if t["pts"] and ("fixed" in t or "tv" in t)]
    path = os.path.join(out, "tolls.json")
    if os.path.exists(path) and json.load(open(path, encoding="utf-8")).get("tolls") == rows:
        print("unchanged")
        return
    with open(os.path.join(out, "tolls.json"), "w", encoding="utf-8") as f:
        json.dump({"updated": today.isoformat(), "tolls": rows}, f, ensure_ascii=False, separators=(",", ":"))
    for t in rows:
        print(t["ne"], t.get("fixed"), {k: {d: len(x) for d, x in v.items()} for k, v in t.get("tv", {}).items()}, len(t["pts"]))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
