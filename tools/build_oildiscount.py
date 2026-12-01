"""Build data/oildiscount.json: this week's petrol / diesel discounts of every oil
company, day by day, from the Consumer Council "Oil Price Watch" weekly table.

Usage: python build_oildiscount.py <output data folder>
Source: https://oil-price.consumer.org.hk/tc/weekly-discount (and /en, /diesel)
Prices and offers are as published by the oil companies.
"""
import datetime, html, json, os, re, sys, urllib.request

BASE = "https://oil-price.consumer.org.hk"
PAGES = {"petrol": "/{l}/weekly-discount", "diesel": "/{l}/diesel/weekly-discount"}
COMPANY = {"11": "sinopec", "12": "petrochina", "14": "caltex", "9765": "esso", "13": "shell"}
UA = {"User-Agent": "Mozilla/5.0 (compatible; hk-driver-map/1.0)"}


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
        return r.read().decode("utf-8")


def text(h):
    h = re.sub(r"<br\s*/?>", " ", h)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", h))).strip()


def parse(page):
    i = page.find('id="loadResult"')
    page = page[i:] if i >= 0 else page
    out, seen = [], set()
    for t in re.findall(r'<table class="tb__table tb__item"(.*?)</table>', page, re.S):
        title = html.unescape(re.search(r'title="([^"]*)"', t).group(1))
        if title in seen:
            continue
        seen.add(title)
        co = re.search(r"/f/company/(\d+)/", t)
        rows = []
        for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", t, re.S):
            sub = re.search(r'<td class="tb__subhead"[^>]*>(.*?)</td>', tr, re.S)
            if not sub:
                continue
            days = []
            for span, inner in re.findall(r'<td class="tb__cell[^"]*" colspan="(\d+)"[^>]*>(.*?)</td>', tr, re.S):
                main = re.search(r'<span class="tb__text[^"]*"[^>]*>(.*?)</span>', inner, re.S)
                note = re.search(r"<div class='tooltipster__body'>(.*?)</div>", inner, re.S)
                cell = [text(main.group(1)) if main else "", text(note.group(1)) if note else ""]
                days += [cell] * int(span)
            if any(c[0] for c in days):
                rows.append({"h": text(sub.group(1)), "d": days[:7]})
        out.append({"title": title, "co": COMPANY.get(co.group(1), "") if co else "", "rows": rows})
    return out


def fuel_of(title, kind):
    if kind == "diesel":
        return "diesel"
    return "prem" if re.search(r"特級|Premium", title, re.I) else "std"


def main(out):
    hk = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8)))
    items = []
    for kind, path in PAGES.items():
        zh, en = parse(get(BASE + path.format(l="tc"))), parse(get(BASE + path.format(l="en")))
        for k, z in enumerate(zh):
            e = en[k] if k < len(en) and en[k]["co"] == z["co"] else None
            rows = []
            for j, r in enumerate(z["rows"]):
                er = e["rows"][j] if e and j < len(e["rows"]) else None
                rows.append({"zh": r["h"], "en": er["h"] if er else "",
                             "d": [[c[0], c[1], er["d"][n][0] if er and n < len(er["d"]) else "", er["d"][n][1] if er and n < len(er["d"]) else ""] for n, c in enumerate(r["d"])]})
            items.append({"co": z["co"], "fuel": fuel_of(z["title"] + (e["title"] if e else ""), kind),
                          "zh": z["title"], "en": e["title"] if e else "", "rows": rows})
    if not items:
        sys.exit("no discount tables found")
    with open(os.path.join(out, "oildiscount.json"), "w", encoding="utf-8") as f:
        json.dump({"from": hk.strftime("%Y-%m-%d"), "items": items}, f, ensure_ascii=False, separators=(",", ":"))
    print(len(items), "products")


if __name__ == "__main__":
    main(sys.argv[1])
