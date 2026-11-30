"""Download Consumer Council pump prices into data/oilprice.json.

Usage: python update_oilprice.py <output data folder>
Source: https://data.gov.hk/en-data/dataset/cc-oilprice-oilprice
"""
import datetime, json, os, sys, urllib.request

URL = "https://www.consumer.org.hk/pricewatch/oilwatch/opendata/oilprice.json"
KEYS = {"Standard Petrol": "std", "Premium Petrol": "prem", "Diesel": "diesel"}


def main(out):
    with urllib.request.urlopen(URL, timeout=60) as r:
        raw = json.loads(r.read().decode("utf-8-sig"))
    prices = {}
    for t in raw:
        key = KEYS.get(t["type"]["en"])
        if key:
            prices[key] = {p["vendor"]["en"].lower(): float(p["price"]) for p in t["prices"] if p.get("price")}
    path = os.path.join(out, "oilprice.json")
    old = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {}
    if old.get("prices") == prices:
        print("unchanged")
        return
    hk_today = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).strftime("%Y-%m-%d")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"updated": hk_today, "prices": prices}, f, ensure_ascii=False, indent=1)
    print("updated", prices)


if __name__ == "__main__":
    main(sys.argv[1])
