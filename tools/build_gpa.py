"""Build data/gpa_parks.json: parking charges of government car parks (most have
EV chargers), from the Government Property Agency.

Usage: python build_gpa.py <output data folder>
Source: https://data.gov.hk/en-data/dataset/hk-gpa-msd-gpa-psi-t-cp
"""
import json, os, sys, urllib.request

URL = "https://www.gpa.gov.hk/doc/psi/ds/psi-t-cp_{}.json"
UA = {"User-Agent": "Mozilla/5.0 (compatible; hk-driver-map-builder)"}


def load(lang):
    with urllib.request.urlopen(urllib.request.Request(URL.format(lang), headers=UA), timeout=120) as r:
        d = json.loads(r.read().decode("utf-8-sig"), strict=False)
    return d if isinstance(d, list) else next(iter(d.values()))


def main(out):
    tc, en = load("TC"), load("ENG")
    rows = []
    # the English list is in a different order: match rows by hotline + charger counts
    key = lambda v: (v[13].replace(" ", ""), v[7], v[8], v[9], v[10])
    en_by = {key(list(x.values())): list(x.values()) for x in en}
    for r in tc:
        vals = list(r.values())
        e = en_by.get(key(vals), [])
        # columns: name, district, address, vehicle types, size, height, hours, 4 x charger counts, disabled spaces, charges, hotline, website
        rows.append({"n": vals[0], "a": vals[2], "fee": vals[12].strip(),
                     "ne": e[0] if e else "", "feee": e[12].strip() if e else "", "tel": vals[13]})
    with open(os.path.join(out, "gpa_parks.json"), "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, separators=(",", ":"))
    print(len(rows), "government car parks")


if __name__ == "__main__":
    main(sys.argv[1])
