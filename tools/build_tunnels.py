"""Road tunnels and covered roads (no GPS inside) from OpenStreetMap -> data/tunnels.json: [[[lat, lon], ...], ...]
Usage: python tools/build_tunnels.py"""
import json, urllib.parse, urllib.request
Q = '''[out:json][timeout:120];way["highway"~"^(motorway|trunk|primary|secondary|tertiary|unclassified|residential|motorway_link|trunk_link|primary_link|secondary_link|tertiary_link)$"]["tunnel"]["tunnel"!="no"](22.1,113.5,22.6,114.5);out tags geom;'''
d = None
for u in ('https://overpass-api.de/api/interpreter', 'https://maps.mail.ru/osm/tools/overpass/api/interpreter', 'https://overpass.kumi.systems/api/interpreter'):
    try:
        d = json.load(urllib.request.urlopen(urllib.request.Request(u, urllib.parse.urlencode({'data': Q}).encode(), {'User-Agent': 'map-data-builder/1.0'}), timeout=150)); break
    except Exception as e: print(u, e)
out = sorted([[round(p['lat'], 6), round(p['lon'], 6)] for p in e['geometry']] for e in (d or {}).get('elements', []))
if len(out) < 100: raise SystemExit(f'only {len(out)} tunnels: file left alone')
json.dump(out, open('data/tunnels.json', 'w'), separators=(',', ':')); print(len(out), 'tunnel pieces')
