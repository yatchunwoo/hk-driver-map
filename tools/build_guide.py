"""Build guide.html: today's pump prices, private-car tunnel tolls and car park
hourly charges, as a plain readable page (also gives search engines real text).

Usage: python build_guide.py <site folder>
Reads data/oilprice.json and data/tolls.json; downloads the Transport
Department car park basic info.
"""
import datetime, html, json, os, re, sys, urllib.request

CARPARKS = "https://resource.data.one.gov.hk/td/carpark/basic_info_all.json"
BRANDS = {"esso": "埃索 Esso", "shell": "蜆殼 Shell", "caltex": "加德士 Caltex", "sinopec": "中石化 Sinopec", "petrochina": "中國石油 PetroChina"}
FUELS = [("std", "無鉛汽油"), ("prem", "特級無鉛"), ("diesel", "柴油")]
e = html.escape


def hhmm(m):
    m = int(round(m))
    return f"{m // 60:02d}:{m % 60:02d}"


def bands(rows):
    """Collapse the 2-minute steps into readable bands: steady prices + 'changing' spans."""
    rows = sorted(rows)
    out, i = [], 0
    while i < len(rows):
        s, end, p = rows[i]
        if end - s >= 10:
            out.append((hhmm(s), hhmm(end + 1) if end < 1439 else "24:00", f"${p:g}"))
            i += 1
            continue
        j, lo, hi = i, p, p
        while j < len(rows) and rows[j][1] - rows[j][0] < 10:
            lo, hi = min(lo, rows[j][2]), max(hi, rows[j][2]); j += 1
        out.append((hhmm(s), hhmm(rows[j - 1][1] + 1), f"${lo:g}–${hi:g}（每 2 分鐘調整）"))
        i = j
    return out


def passes(remark):
    """{'day': 135, 'night': 75, 'month': 3000} from the remark text (private cars only)."""
    out, sec = {}, None
    for raw in re.split(r"\n|<br\s*/?>|[；;]|[,，]\s*(?=[^\d\s])", remark or "", flags=re.I):
        l = raw.strip()
        if not l:
            continue
        k = ("day" if re.search(r"day ?park|日泊", l, re.I) else "night" if re.search(r"night ?park|夜泊", l, re.I)
             else "month" if re.search(r"monthly|月租|每月", l, re.I) else "quarter" if re.search(r"quarterly|季租|每季", l, re.I)
             else "hour" if re.search(r"hourly|per hour|時租|每小時", l, re.I) else None)
        if k:
            sec = k
        if re.search(r"motor ?cycle|電單車|goods|貨車|coach|lorry", l, re.I) and not re.search(r"private car|私家車", l, re.I):
            continue
        m = re.search(r"\$\s?([\d,]+(?:\.\d+)?)", l)
        if m and sec and sec != "hour" and sec not in out:
            out[sec] = float(m.group(1).replace(",", ""))
    return out


def hourly(remark):
    for line in re.split(r"<br\s*/?>|\n", remark or "", flags=re.I):
        m = re.search(r"(?:(\d{1,2}:\d{2})\s*-\s*(\d{1,2}:\d{2})\s*)?\$\s?(\d+(?:\.\d+)?)\s*(?:per hour|/\s*hour)", line, re.I)
        if m and not re.search(r"motor ?cycle|goods|coach", line, re.I):
            return f"${m.group(3)}" + (f"（{m.group(1)}–{m.group(2)}）" if m.group(1) else "")
    return None


def main(site):
    hk = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8)))
    oil = json.load(open(os.path.join(site, "data", "oilprice.json"), encoding="utf-8"))
    tolls = json.load(open(os.path.join(site, "data", "tolls.json"), encoding="utf-8"))["tolls"]
    req = urllib.request.Request(CARPARKS, headers={"User-Agent": "Mozilla/5.0 (compatible; hk-driver-map-builder)"})
    with urllib.request.urlopen(req, timeout=120) as r:
        parks = json.loads(r.read().decode("utf-8-sig"))["car_park"]

    # fuel
    brands = sorted({b for f in oil["prices"].values() for b in f})
    fuel_rows = "".join(
        f"<tr><th scope='row'>{e(BRANDS.get(b, b))}</th>" + "".join(
            f"<td>${oil['prices'].get(k, {}).get(b, 0):.2f}</td>" for k, _ in FUELS) + "</tr>" for b in brands)

    # tolls
    fixed = sorted([t for t in tolls if (t.get("fixed") or {}).get("PC") is not None], key=lambda t: t["fixed"]["PC"])
    fixed_rows = "".join(f"<tr><th scope='row'>{e(t['n'])}<span class='en'>{e(t['ne'])}</span></th><td>${t['fixed']['PC']:g}</td></tr>" for t in fixed)
    tv_html = ""
    for t in [t for t in tolls if (t.get("tv") or {}).get("PC")]:
        parts = []
        for code, label in (("A", "星期一至六"), ("B", "星期日及公眾假期")):
            if t["tv"]["PC"].get(code):
                rows = "".join(f"<tr><td>{a}–{b}</td><td>{p}</td></tr>" for a, b, p in bands(t["tv"]["PC"][code]))
                parts.append(f"<div class='tv'><h4>{label}</h4><table><thead><tr><th>時間</th><th>收費</th></tr></thead><tbody>{rows}</tbody></table></div>")
        tv_html += f"<section class='tunnel'><h3>{e(t['n'])} <span class='en'>{e(t['ne'])}</span></h3><div class='tvs'>{''.join(parts)}</div></section>"

    # car parks with a published hourly charge, by district
    by_d = {}
    for p in parks:
        fee = hourly(p.get("remark_en"))
        ps = passes(p.get("remark_en"))
        if fee or ps:
            by_d.setdefault(p.get("district_tc") or "其他", []).append((p["name_tc"], fee or "—", p.get("height") or None, ps))
    park_html = ""
    for d in sorted(by_d):
        money = lambda v: f"${v:,.0f}" if v is not None else "—"
        rows = "".join(f"<tr><th scope='row'>{e(n)}</th><td>{e(f)}</td><td>{money(ps.get('day'))}</td><td>{money(ps.get('night'))}</td><td>{money(ps.get('month'))}</td><td>{f'{h:g} 米' if h else '—'}</td></tr>"
                       for n, f, h, ps in sorted(by_d[d], key=lambda r: r[0]))
        park_html += f"<details><summary>{e(d)}（{len(by_d[d])}）</summary><div class='wrap'><table><thead><tr><th>停車場</th><th>時租</th><th>日泊</th><th>夜泊</th><th>月租</th><th>限高</th></tr></thead><tbody>{rows}</tbody></table></div></details>"
    n_parks = sum(len(v) for v in by_d.values())

    page = f"""<!DOCTYPE html>
<html lang="zh-HK">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>香港油價、隧道費及停車場收費 · 香港車主地圖</title>
<meta name="description" content="香港今日油價（消委會）、私家車隧道費時間表、{n_parks} 個停車場時租、日泊、夜泊、月租及限高，資料來自政府開放數據，每日更新。">
<style>
  :root{{--ink:#14232a;--muted:#5d6b72;--line:#dfe5e7;--bg:#ffffff;--soft:#f2f5f5;--brand:#0f3d3e;
    --font:"Noto Sans HK","PingFang HK","Microsoft JhengHei",system-ui,sans-serif}}
  @media (prefers-color-scheme:dark){{:root{{--ink:#e6eef0;--muted:#9fb0b6;--line:#2b3a40;--bg:#101b1f;--soft:#18272c;--brand:#7cc4c6;color-scheme:dark}}}}
  *{{box-sizing:border-box}}
  body{{margin:0;background:var(--bg);color:var(--ink);font-family:var(--font);line-height:1.6;
    padding-block:24px 48px;padding-left:max(16px,env(safe-area-inset-left,0px));padding-right:max(16px,env(safe-area-inset-right,0px))}}
  main{{max-width:760px;margin:0 auto;display:flex;flex-direction:column;gap:18px}}
  h1{{font-size:24px;margin:0;text-wrap:balance}} h2{{font-size:19px;margin:8px 0 0}} h3{{font-size:16px;margin:0}} h4{{font-size:13px;margin:0 0 4px;color:var(--muted)}}
  p{{margin:0}} .meta,.en{{color:var(--muted);font-size:13px}} .en{{display:block;font-weight:400}}
  table{{border-collapse:collapse;width:100%;font-size:14px;font-variant-numeric:tabular-nums}}
  th,td{{text-align:left;padding:6px 8px;border-bottom:1px solid var(--line);vertical-align:top}}
  thead th{{font-size:12px;color:var(--muted);font-weight:600}}
  .wrap{{overflow-x:auto}}
  .tvs{{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:12px}}
  .tunnel{{border:1px solid var(--line);border-radius:12px;padding:12px;display:flex;flex-direction:column;gap:8px}}
  details{{border:1px solid var(--line);border-radius:10px;padding:8px 12px}} summary{{cursor:pointer;font-weight:600}}
  a{{color:var(--brand)}} .back{{font-weight:700}}
  ul{{margin:0;padding-left:20px}}
</style>
</head>
<body>
<main>
  <p><a class="back" href="./">← 返回地圖</a></p>
  <h1>香港油價、隧道費及停車場收費</h1>
  <p class="meta">更新：{hk:%Y-%m-%d %H:%M}（香港時間）· 資料來自香港政府開放數據</p>

  <h2>今日油價（每公升）</h2>
  <div class="wrap"><table><thead><tr><th>油公司</th>{"".join(f"<th>{n}</th>" for _, n in FUELS)}</tr></thead><tbody>{fuel_rows}</tbody></table></div>
  <p class="meta">消費者委員會公佈嘅牌價，未計會員或信用卡折扣。牌價更新：{e(oil.get('updated', ''))}。</p>

  <h2>私家車隧道費</h2>
  <div class="wrap"><table><thead><tr><th>隧道／管制區</th><th>收費</th></tr></thead><tbody>{fixed_rows}</tbody></table></div>
  <h2>分時段收費（私家車）</h2>
  <p class="meta">三條過海隧道同大欖隧道按時段收費，繁忙時間前後每 2 分鐘調整一次。</p>
  {tv_html}

  <h2>停車場收費（{n_parks} 個）</h2>
  <p class="meta">運輸署停車場資料中有公佈私家車收費嘅停車場：時租、日泊、夜泊同月租，按地區分類。收費以現場為準。</p>
  {park_html}

  <h2>上落客貨小貼士</h2>
  <ul>
    <li>雙黃線（全日禁區）：任何時間都唔可以停車上落客貨。</li>
    <li>單黃線（限時禁區）：喺路牌顯示嘅時間內唔可以停車上落客貨。</li>
    <li>有啲禁區只限制的士、小巴或者貨車，私家車一般唔受影響。</li>
    <li>一切以現場交通標誌為準。地圖放大後可以點路邊黃線睇規則。</li>
  </ul>

  <h2>資料來源</h2>
  <ul class="meta">
    <li>油價：消費者委員會（data.gov.hk）</li>
    <li>隧道費、停車場收費、上落客貨限制：運輸署</li>
    <li>地圖：地政總署</li>
  </ul>
  <p><a class="back" href="./">← 返回地圖</a> · <a href="privacy.html">私隱政策</a></p>
</main>
</body>
</html>
"""
    open(os.path.join(site, "guide.html"), "w", encoding="utf-8").write(page)
    print("guide.html:", len(fuel_rows) > 0, len(fixed), "fixed tolls,", n_parks, "car parks")


if __name__ == "__main__":
    main(sys.argv[1])
