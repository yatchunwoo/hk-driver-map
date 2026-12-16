"""Build data/tour.json: drinking water, sights, and toilets in malls / other places
that data/pois.json does not have. Run after build_pois.py.

Usage: python build_tour.py <download folder> <output data folder>

Expected files in <download folder> (re-download to refresh, once or twice a year):
  lcsd_tc.csv, lcsd_en.csv   https://www.lcsd.gov.hk/datagovhk/fac-wd/lcsd_wd_{tc,en}.csv
  epd.json    https://portal.csdi.gov.hk/server/services/common/epd_rcd_1638154342238_45289/MapServer/WFSServer
              ?service=wfs&version=2.0.0&request=GetFeature&typenames=csdi:EPDWD&outputFormat=GEOJSON&srsName=EPSG:4326&count=10000
  att_tc.csv, att_en.csv     https://www.tourism.gov.hk/datagovhk/major_attractions/major_attractions_info_{tc,en}.csv
  osm.json, malls.json       OpenStreetMap (ODbL) through https://overpass-api.de/api/interpreter, with
      area["ISO3166-1"="HK"]["admin_level"="3"]->.h; and
      osm.json:   amenity=toilets, amenity=drinking_water, tourism=attraction|museum|viewpoint|theme_park|zoo|aquarium|gallery; out center tags;
      malls.json: nwr["shop"="mall"](area.h); out tags center bb;

Fields: c wc|water|sight, n/ne name, a/ae address, y, x, s source, plus
  mall 1 = inside a mall; est 1 = mall whose toilet position is not mapped; h/he hours;
  loc/loce where the dispenser is; tmp temperature code; ds/dse description; top 1 = Tourism Commission list
"""
import csv, io, json, math, os, re, sys
from collections import Counter

# Well-known places the Tourism Commission list leaves out: (name in the Lands Department list, district ending)
FAMOUS = [("黃大仙祠", "黃大仙黃大仙"), ("南蓮園池", ""), ("志蓮淨苑", ""), ("文武廟", "上環中西"), ("大館", ""), ("元創方", ""),
          ("昂坪市集", ""), ("昂坪360", ""), ("寶蓮禪寺", ""), ("中環街市", ""), ("萬佛寺", "沙田沙田"), ("九龍寨城公園", ""), ("香港濕地公園", ""),
          ("大澳棚屋", ""), ("淺水灣泳灘", ""), ("石澳泳灘", ""), ("美利樓", ""), ("花墟", "旺角油尖旺"), ("灣仔藍屋", ""), ("北帝廟", "長洲離島"),
          ("香港公園", ""), ("林村許願廣場", ""), ("維多利亞公園", ""), ("九龍公園", ""), ("鴨寮街跳蚤市場", ""), ("通菜街(金魚街)", ""), ("香港文化中心", "")]
# Famous ones that OpenStreetMap has; shown first like the Tourism Commission list
TOP_OSM = {"天壇大佛", "天際100", "香港藝術館", "香港歷史博物館", "香港科學館", "香港太空館", "香港故宮文化博物館", "M+", "香港摩天輪", "香港海事博物館",
           "香港文化博物館", "香港動植物公園", "1881 Heritage", "中環至半山自動扶手電梯系統", "園圃街雀鳥花園", "山頂纜車", "太平山獅子亭"}
# Parts of a theme park, offices and the like: not places to go to by themselves
SKIP = {"海洋奇觀", "爬蟲館", "昆蟲屋", "百鳥苑", "文物館", "海濱樂園", "高峰樂園", "海豚廣場", "HKMA Information Centre", "金百利", "西區公眾貨物裝卸區", "花園道",
        "香港禮賓府", "觀景台", "香港迪士尼樂園", "油麻地果欄", "天空走廊", "小丑石", "自殺崖", "Watchtower"}
RENAME = {"1881": ("1881 Heritage", "1881 Heritage"), "黄大仙信俗文化馆": ("黃大仙信俗文化館", "Cultural Centre for Wong Tai Sin Belief and Customs")}

ZH = r"\u3400-\u9fff\uf900-\ufaff"


def dist(a, b):
    return math.hypot((a["y"] - b["y"]) * 111320, (a["x"] - b["x"]) * 111320 * math.cos(math.radians(22.3)))


def near(p, items, m):
    return next((q for q in items if dist(p, q) < m), None)


def rows(path, enc):
    return list(csv.reader(io.StringIO(open(path, "rb").read().decode(enc))))


def osm(path):
    out = []
    for e in json.load(open(path, encoding="utf-8"))["elements"]:
        b = e.get("bounds")
        c = e if "lat" in e else e.get("center") or (b and {"lat": (b["minlat"] + b["maxlat"]) / 2, "lon": (b["minlon"] + b["maxlon"]) / 2})
        if c:
            out.append({"y": round(c["lat"], 6), "x": round(c["lon"], 6), "t": e["tags"], "b": e.get("bounds")})
    return out


def names(t):
    """(Chinese, English) from name:zh / name:en, else split 'name' ("海港城 Harbour City")."""
    raw = (t.get("name") or "").strip()
    zh = t.get("name:zh-Hant-HK") or t.get("name:zh-Hant") or t.get("name:zh") or ""
    en = t.get("name:en") or ""
    if not zh and re.search(f"[{ZH}]", raw):
        zh = re.sub(r"\s+[A-Za-z0-9(][^%s]*$" % ZH, "", raw).strip()
    if not en:
        m = re.search(r"[A-Za-z][^%s]*$" % ZH, raw)
        en = m.group(0).strip() if m else ""
    return zh or en, en or zh


def main(src, out):
    f = lambda n: os.path.join(src, n)
    have = [p for p in json.load(open(os.path.join(out, "pois.json"), encoding="utf-8")) if p["c"] == "wc"]
    places = [{"y": r[2], "x": r[3], "n": r[0], "ne": r[1]} for r in json.load(open(os.path.join(out, "places.json"), encoding="utf-8")) if r[0] and r[1] and r[0] != "亭" and not re.search("郵箱|垃圾|變電|變壓|電視發射|外$", r[0])]

    def by(p):  # "near X" for things without a name
        c = [q for q in places if abs(q["y"] - p["y"]) < .002 and abs(q["x"] - p["x"]) < .002]
        q = min(c, key=lambda q: dist(p, q), default=None)
        return (f"近{q['n']}", "Near " + (q["ne"].title() if q["ne"].isupper() else q["ne"])) if q else ("", "")

    # ---- drinking water: LCSD list, then other government venues (EPD), then OpenStreetMap ----
    water = []
    fix = lambda v: v.strip().strip("\ufeff")
    def lcsd(p):
        return [[fix(x) for x in (next(csv.reader([r[0]])) if len(r) == 1 else r)] for r in rows(f(p), "utf-16")][1:]
    tc, en = lcsd("lcsd_tc.csv"), lcsd("lcsd_en.csv")
    assert len(tc) == len(en)
    hm = lambda v: ":".join(v.split(":")[:2])
    for a, b in zip(tc, en):
        if len(a) < 14 or len(b) < 14:
            continue
        try:
            y, x = round(float(a[5]), 6), round(float(a[6]), 6)
            same_row = abs(y - float(b[5])) < .001 and abs(x - float(b[6])) < .001
        except ValueError:
            continue
        if not same_row:  # the two language files are in the same order; skip anything that is not
            print("skipped, rows differ:", a[0], b[0])
            continue
        h = "" if not a[9] else "24 小時" if (hm(a[9]), hm(a[10])) in (("00:00", "24:00"), ("00:00", "23:59")) else f"{hm(a[9])}–{hm(a[10])}"
        it = {"c": "water", "n": a[0], "ne": b[0], "a": a[1], "ae": b[1], "y": y, "x": x, "s": "康文署", "loc": a[4], "loce": b[4]}
        if h:
            it["h"], it["he"] = h, h.replace("24 小時", "24 hours")
        t = b[12].lower()
        it["tmp"] = "".join(k for k, w in (("h", "hot"), ("w", "warm"), ("c", "cold"), ("c", "chill"), ("a", "ambient")) if w in t)
        same = next((q for q in water if q["n"] == it["n"] and dist(q, it) < 25), None)
        if same:
            if it["loc"] not in same["loc"]:
                same["loc"] += "；" + it["loc"]; same["loce"] += "; " + it["loce"]
            same["tmp"] = "".join(dict.fromkeys(same["tmp"] + it["tmp"]))
            continue
        water.append(it)
    for g in json.load(open(f("epd.json"), encoding="utf-8"))["features"]:
        p = g["properties"]
        it = {"c": "water", "n": p["NameTC"], "ne": p["NameEN"], "a": p["AddressTC"] or "", "ae": p["AddressEN"] or "",
              "y": round(p["Latitude"], 6), "x": round(p["Longitude"], 6), "s": "環境保護署"}
        if near(it, water, 40) or any(q["n"] == it["n"] and dist(q, it) < 400 for q in water):
            continue
        water.append(it)
    O = osm(f("osm.json"))
    for e in O:
        if e["t"].get("amenity") != "drinking_water" or e["t"].get("access") in ("private", "no", "customers", "permit") or near(e, water, 50):
            continue
        a, ae = by(e)
        n, ne = names(e["t"])
        water.append({"c": "water", "n": n or "飲水機", "ne": ne or "Drinking water", "a": a, "ae": ae, "y": e["y"], "x": e["x"], "s": "OpenStreetMap"})

    # (OpenStreetMap "level" counts from 0 and does not match the floor signs, so it is left out)
    # ---- toilets: mapped ones missing from the government lists, then malls without a mapped toilet ----
    malls = []
    for m in osm(f("malls.json")):
        b = m["b"]
        if not b or not m["t"].get("name"):
            continue
        m["n"], m["ne"] = names(m["t"])
        m["area"] = (b["maxlat"] - b["minlat"]) * 111320 * (b["maxlon"] - b["minlon"]) * 103000
        malls.append(m)
    malls.sort(key=lambda m: m["area"])
    wc, served = [], []
    for e in O:
        t = e["t"]
        if t.get("amenity") != "toilets" or t.get("access") in ("private", "no", "permit"):
            continue
        m = next((m for m in malls if m["b"]["minlat"] <= e["y"] <= m["b"]["maxlat"] and m["b"]["minlon"] <= e["x"] <= m["b"]["maxlon"]), None)
        n, ne = names(t)
        public = near(e, have, 40) or "公廁" in n or "FEHD" in t.get("operator", "") or "食物環境" in t.get("operator", "")
        if near(e, have, 40) or near(e, wc, 25):
            continue
        it = {"c": "wc", "y": e["y"], "x": e["x"], "s": "OpenStreetMap"}
        if m and not public:
            it.update(n=m["n"] + " 洗手間", ne=m["ne"] + " toilet", a="", ae="", mall=1)
            served.append(m)
        else:
            if t.get("access") == "customers":
                continue
            a, ae = by(e)
            it.update(n=n or "洗手間", ne=ne or "Toilet", a=a, ae=ae)
        if t.get("wheelchair") in ("yes", "designated"):
            it["acc"] = 1
        wc.append(it)
    seen = list(served)
    for m in sorted(malls, key=lambda m: -m["area"]):
        if m["area"] < 6000 or any(q["n"] == m["n"] and dist(q, m) < 400 for q in seen):
            continue
        seen.append(m)
        wc.append({"c": "wc", "n": m["n"], "ne": m["ne"], "a": "", "ae": "", "y": m["y"], "x": m["x"], "s": "OpenStreetMap", "mall": 1, "est": 1})

    # ---- sights: Tourism Commission list, then notable OpenStreetMap places ----
    sight = []
    for a, b in zip(rows(f("att_tc.csv"), "utf-8-sig")[1:], rows(f("att_en.csv"), "utf-8-sig" if open(f("att_en.csv"), "rb").read(3) == b"\xef\xbb\xbf" else "cp1252")[1:]):
        m = re.findall(r"[\d.]+", a[3])
        if len(m) < 2 or a[0] == "綠色旅遊":  # "green tourism" is a theme, not a place
            continue
        it = {"c": "sight", "n": a[0].strip(), "ne": b[0].strip(), "a": a[2].strip(), "ae": b[2].strip(), "y": round(float(m[0]), 6), "x": round(float(m[1]), 6),
              "s": "旅遊事務署", "top": 1, "ds": a[1].strip(), "dse": b[1].strip()}
        if b[5].strip().startswith("http"):
            it["url"] = b[5].strip().split()[0]
        sight.append(it)
    raw = json.load(open(os.path.join(out, "places.json"), encoding="utf-8"))
    for want, end in FAMOUS:
        r = next((r for r in raw if r[0] == want and r[1] and r[4].endswith(end)), None)
        if not r:
            print("not in the place list:", want); continue
        it = {"c": "sight", "n": r[0], "ne": r[1].title() if r[1].isupper() and len(r[1]) > 4 else r[1], "a": r[4], "y": r[2], "x": r[3], "s": "地政總署", "top": 1}
        if not near(it, sight, 40):
            sight.append(it)
    key = lambda s: re.sub(r"[^\w]", "", s)
    for e in O:
        t = e["t"]; k = t.get("tourism")
        if not k or not t.get("name") or t.get("access") in ("private", "no") or t.get("attraction"):
            continue
        if k in ("attraction", "gallery") and not any(x in t for x in ("wikidata", "wikipedia", "heritage", "historic")):
            continue
        n, ne = names(t)
        n, ne = RENAME.get(n, (n, ne))
        if n in SKIP or (k != "museum" and n not in TOP_OSM and not re.search(f"[{ZH}]", n)):
            continue
        a, ae = by(e)
        it = {"c": "sight", "n": n, "ne": ne, "a": a, "ae": ae, "y": e["y"], "x": e["x"], "s": "OpenStreetMap", "k": k}
        if n in TOP_OSM:
            it["top"] = 1
        if near(it, sight, 60) or any(key(q["n"]) == key(n) or (dist(q, it) < 1500 and key(n) in key(q["n"])) for q in sight):
            continue
        u = t.get("website") or t.get("contact:website") or ""
        if u.startswith("http"):
            it["url"] = u
        sight.append(it)

    data = [{k: v for k, v in p.items() if v != ""} for p in water + wc + sight]
    with open(os.path.join(out, "tour.json"), "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, separators=(",", ":"))
    print(Counter((p["c"], p["s"], p.get("mall", 0) + p.get("est", 0)) for p in data))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
