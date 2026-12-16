"""Road height limits below 4.6 m (low bridges, tunnels, height bars) from OpenStreetMap -> data/heights.json
4.6 m is the general legal maximum vehicle height in Hong Kong, so higher limits never matter.
Output: [[limit, zh name, en name, [[lat, lon], ...]], ...]; one point = a height bar or gate.
Usage: python tools/build_heights.py [saved_overpass.json]"""
import json, re, sys, urllib.parse, urllib.request
Q = '''[out:json][timeout:120];(way["highway"]["maxheight"](22.1,113.5,22.6,114.5);way["highway"]["maxheight:physical"](22.1,113.5,22.6,114.5);node["barrier"]["maxheight"](22.1,113.5,22.6,114.5););out tags geom;'''
SKIP = {'footway', 'path', 'steps', 'pedestrian', 'cycleway', 'elevator', 'proposed', 'construction', 'corridor'}
def metres(v):
    m = re.fullmatch(r"(\d+)'\s*(?:(\d+)\"?)?", v.strip())
    if m: return round(int(m[1]) * .3048 + int(m[2] or 0) * .0254, 2)
    m = re.fullmatch(r'(\d+(?:\.\d+)?)\s*m?', v.strip())
    return float(m[1]) if m else None
def main():
    if len(sys.argv) > 1: d = json.load(open(sys.argv[1], encoding='utf-8'))
    else:
        r = urllib.request.Request('https://overpass-api.de/api/interpreter', urllib.parse.urlencode({'data': Q}).encode(), {'User-Agent': 'map-data-builder/1.0'})
        d = json.load(urllib.request.urlopen(r, timeout=150))
    out = []
    for e in d['elements']:
        t = e['tags']
        if t.get('highway') in SKIP or (e['type'] == 'node' and 'barrier' not in t): continue
        hs = [h for h in (metres(t.get(k, '')) for k in ('maxheight', 'maxheight:physical')) if h]
        if not hs or not 1.5 <= min(hs) < 4.6: continue
        g = [[e['lat'], e['lon']]] if e['type'] == 'node' else [[p['lat'], p['lon']] for p in e['geometry']]
        n = t.get('name', '')
        zh = t.get('name:zh') or ''.join(re.findall(r'[\u3400-\u9fff－–（）]+', n)); en = t.get('name:en') or re.sub(r'[\u3400-\u9fff－（）]+', '', n).strip()
        out.append([min(hs), zh, en, [[round(a, 6), round(b, 6)] for a, b in g]])
    if len(out) < 100: raise SystemExit(f'only {len(out)} limits: source looks broken, file left alone')
    out.sort(key=lambda x: (x[0], x[1], x[3][0]))
    json.dump(out, open('data/heights.json', 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print(len(out), 'limits')
main()
