"""Build data/cameras.json: red light camera junctions and speed enforcement
camera housings, from the Transport Department.

Usage: python build_cameras.py <output data folder>
Sources: https://data.gov.hk/en-data/dataset/hk-td-tis_25-junctions-with-rlc
         https://data.gov.hk/en-data/dataset/hk-td-tis_26-locations-of-sec
"""
import io, json, os, re, sys, urllib.request, zipfile

SRC = {"rlc": "https://www.td.gov.hk/datagovhk_td/junctions-with-rlc/resources/junctions_with_rlc.kmz",
       "sec": "https://www.td.gov.hk/datagovhk_td/locations-of-sec/resources/locations_of_sec.kmz"}
UA = {"User-Agent": "Mozilla/5.0 (compatible; hk-driver-map-builder)"}


def main(out):
    rows = []
    for kind, url in SRC.items():
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120) as r:
            z = zipfile.ZipFile(io.BytesIO(r.read()))
        kml = z.read(next(n for n in z.namelist() if n.endswith(".kml"))).decode("utf-8")
        for pm in re.findall(r"<Placemark[^>]*>(.*?)</Placemark>", kml, re.S):
            data = dict(re.findall(r'<SimpleData name="(\w+)">([^<]*)</SimpleData>', pm))
            if not data:  # some KML exports keep attributes only in the HTML description table
                data = dict(re.findall(r"<th>(\w+)</th>\s*<td>([^<]*)</td>", pm))
            c = re.search(r"<coordinates>\s*([-\d.]+),([-\d.]+)", pm)
            if not c:
                continue
            rows.append({"k": kind, "n": data.get("SITE_DESC_CHI", "").strip(), "ne": data.get("SITE_DESC_ENG", "").strip().title(),
                         "y": round(float(c.group(2)), 6), "x": round(float(c.group(1)), 6)})
    with open(os.path.join(out, "cameras.json"), "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, separators=(",", ":"))
    print(sum(r["k"] == "rlc" for r in rows), "red light cameras,", sum(r["k"] == "sec" for r in rows), "speed cameras")


if __name__ == "__main__":
    main(sys.argv[1])
