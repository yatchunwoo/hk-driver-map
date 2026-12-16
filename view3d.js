/* Everyday map: the colourful vector base layer, and a tilted 3D view for looking around.

   VecBase       a Leaflet layer. It loads the vector map when first shown and calls
                 onFail if the phone or network cannot show it. On a slow connection the
                 plain map (`plain`) fills in until the vector map is ready.
   V3.enter(leafletMap, {night, lang, onTurn}) / V3.exit() / V3.restyle({night, lang})
                 The 3D view copies whatever is on the Leaflet map (pins, routes, yellow lines),
                 passes taps back to it, and keeps both maps at the same place. So every feature
                 of the page works in 3D without knowing about it.                              */
const loadBridge = (() => {
  let p;
  return () => p ??= N3.load().then(() => new Promise((ok, no) => {
    const s = document.createElement('script'); s.src = 'https://unpkg.com/@maplibre/maplibre-gl-leaflet@0.0.22/leaflet-maplibre-gl.js';
    s.onload = ok; s.onerror = () => no(new Error('map bridge')); document.head.append(s);
  })).catch(e => { p = null; throw e; });
})();

const VecBase = L.Layer.extend({
  options:{attribution:'© <a href="https://openfreemap.org">OpenFreeMap</a> © OpenMapTiles © OpenStreetMap · TD'},
  initialize(get, plain, onReady, onFail) { this._get = get; this._plain = plain; this._ready = onReady; this._fail = onFail; }, // get() -> {night, lang}
  onAdd(m) { this._start(m); },
  async _start(m) {
    const my = this._tok = {};
    const fail = e => { if (this._tok !== my) return; console.warn('vector map unavailable', e); this._fail(); };
    const t = setTimeout(() => fail(new Error('slow')), 20000);
    this._wait = setTimeout(() => { if (this._tok === my) { m.addLayer(this._plain); this._ready(); } }, 1500);
    try {
      await loadBridge(); if (this._tok !== my) return clearTimeout(t);
      const o = this._get(); this._key = JSON.stringify(o);
      this._gl = L.maplibreGL({style:N3.style(o.night, o.lang, 'flat'), interactive:false, padding:.15, pixelRatio:Math.min(devicePixelRatio || 1, 2), fadeDuration:150, localIdeographFontFamily:N3.font});
      this._gl.addTo(m);
      const g = this._gl.getMaplibreMap(); N3.icons(g, o.night);
      const box = this._gl.getContainer(); box.style.opacity = 0;
      g.once('load', () => { clearTimeout(t); clearTimeout(this._wait); if (this._tok !== my) return; box.style.opacity = 1; if (m.hasLayer(this._plain)) { m.removeLayer(this._plain); this._ready(); } });
    } catch (e) { clearTimeout(t); this._drop(m); fail(e); }
  },
  onRemove(m) { this._tok = null; clearTimeout(this._wait); if (m.hasLayer(this._plain)) m.removeLayer(this._plain); this._drop(m); },
  _drop(m) { // a phone without WebGL leaves the layer half added: give it a stand-in so Leaflet can take it off cleanly
    const g = this._gl; this._gl = null; if (!g) return;
    g._glMap ||= {remove() {}}; m.removeLayer(g);
  },
  refresh() { // after a change of language or night mode
    const g = this._gl?.getMaplibreMap(), o = this._get(), k = JSON.stringify(o);
    if (!g || k === this._key) return;
    this._key = k; N3.icons(g, o.night); g.setStyle(N3.style(o.night, o.lang, 'flat'), {diff:false});
  },
});

const V3 = (() => {
  let gl, el, lm, o, on = false, tok = null, mine = false, fromMap = false, timer = 0, popup = null;
  const marks = new Map(), lines = a => Array.isArray(a[0]) ? a.flatMap(lines) : [a.map(q => [q.lng, q.lat])];

  function mirror() {
    if (!on || !gl.getSource('lf')) return;
    const ways = [], dots = [], seen = new Set(), c = lm.getCenter(), list = [];
    lm.eachLayer(l => {
      if (l instanceof L.Marker) list.push(l);
      else if (l instanceof L.Circle || l instanceof L.Polygon) return; // GPS accuracy ring
      else if (l instanceof L.CircleMarker) { const q = l.getLatLng(), s = l.options; dots.push({type:'Feature', properties:{id:l._leaflet_id, c:s.fillColor || s.color, r:s.radius}, geometry:{type:'Point', coordinates:[q.lng, q.lat]}}); }
      else if (l instanceof L.Polyline && l.getLatLngs().length) { const s = l.options; ways.push({type:'Feature', properties:{id:l._leaflet_id, c:s.color, w:s.weight, o:s.opacity ?? 1, d:s.dashArray ? 1 : 0}, geometry:{type:'MultiLineString', coordinates:lines(l.getLatLngs())}}); }
    });
    gl.getSource('lf').setData({type:'FeatureCollection', features:ways});
    gl.getSource('df').setData({type:'FeatureCollection', features:dots});
    // a phone stays smooth with about 120 pins: keep the important ones, then the nearest
    const rank = l => (l.options.zIndexOffset >= 600 ? 0 : 1) * 1e7 + c.distanceTo(l.getLatLng());
    if (list.length > 120) list.sort((a, b) => rank(a) - rank(b)).length = 120;
    for (const l of list) {
      const i = l.options.icon?.options, id = l._leaflet_id; if (!i) continue;
      seen.add(id); if (marks.has(id) && marks.get(id).icon === i) continue;
      marks.get(id)?.drop();
      const d = document.createElement('div'), [w, h] = i.iconSize || [24, 24];
      d.style.cssText = `width:${w}px;height:${h}px;z-index:${l.options.zIndexOffset || 0}`; d.innerHTML = i.html || '';
      const q = l.getLatLng(), m = new maplibregl.Marker({element:d, ...(i.iconAnchor ? {anchor:'top-left', offset:[-i.iconAnchor[0], -i.iconAnchor[1]]} : {})}).setLngLat([q.lng, q.lat]).addTo(gl);
      if (l.options.interactive === false) d.style.pointerEvents = 'none';
      else { d.style.cursor = 'pointer'; d.onclick = e => { e.stopPropagation(); l.fire('click', {latlng:l.getLatLng()}); }; }
      const mv = () => { const p = l.getLatLng(); m.setLngLat([p.lng, p.lat]); }; l.on('move', mv);
      marks.set(id, {icon:i, drop() { l.off('move', mv); m.remove(); marks.delete(id); }});
    }
    for (const [id, m] of [...marks]) if (!seen.has(id)) m.drop();
  }
  const later = () => { clearTimeout(timer); timer = setTimeout(mirror, 60); };

  function layers() {
    const none = {type:'FeatureCollection', features:[]}, under = gl.getLayer('names') ? 'names' : undefined;
    gl.addSource('lf', {type:'geojson', data:none}); gl.addSource('df', {type:'geojson', data:none});
    const paint = {'line-color':['get', 'c'], 'line-width':['*', 1.3, ['get', 'w']], 'line-opacity':['get', 'o']}, layout = {'line-cap':'round', 'line-join':'round'};
    gl.addLayer({id:'lf1', type:'line', source:'lf', filter:['==', ['get', 'd'], 0], layout, paint}, under);
    gl.addLayer({id:'lf2', type:'line', source:'lf', filter:['==', ['get', 'd'], 1], layout, paint:{...paint, 'line-dasharray':[.2, 2]}}, under);
    gl.addLayer({id:'df1', type:'circle', source:'df', paint:{'circle-radius':['interpolate', ['linear'], ['zoom'], 14, ['*', .3, ['get', 'r']], 17, ['*', .8, ['get', 'r']]], 'circle-color':['get', 'c'], 'circle-stroke-color':'#fff', 'circle-stroke-width':1.3}});
    mirror();
  }

  // the two maps follow each other
  const toLeaflet = () => {
    if (!on || mine) return; const c = gl.getCenter();
    fromMap = true; lm.setView([c.lat, c.lng], Math.round(gl.getZoom() + 1), {animate:false}); fromMap = false; later();
  };
  const fly = opt => { mine = true; gl.easeTo(opt); gl.once('moveend', () => { mine = false; }); };
  const toGl = () => {
    if (!on || fromMap) return; const c = lm.getCenter();
    fly({center:[c.lng, c.lat], zoom:lm.getZoom() - 1, duration:600}); later();
  };
  const showPopup = e => {
    if (!on) return; popup?.remove(); const q = e.popup.getLatLng();
    const p = popup = new maplibregl.Popup({maxWidth:'280px', offset:14, focusAfterOpen:false}).setLngLat([q.lng, q.lat]).setHTML(e.popup._contentNode?.innerHTML || '').addTo(gl);
    p.on('close', () => { if (popup === p) { popup = null; lm.closePopup(); } });
  };
  const hidePopup = () => { const p = popup; popup = null; p?.remove(); };
  const EV = {layeradd:later, layerremove:later, moveend:toGl, popupopen:showPopup, popupclose:hidePopup};

  async function enter(leaflet, opts) {
    exit(); const my = tok = {}; lm = leaflet; o = opts;
    await N3.load(); if (my !== tok) return false;
    el = document.createElement('div'); el.id = 'v3'; document.getElementById('map').after(el);
    const c = lm.getCenter();
    gl = new maplibregl.Map({container:el, style:N3.style(o.night, o.lang, 'tilt'), center:[c.lng, c.lat], zoom:lm.getZoom() - 1, pitch:0, maxPitch:72, minZoom:7, maxZoom:19, attributionControl:false, pixelRatio:Math.min(devicePixelRatio || 1, 2), localIdeographFontFamily:N3.font});
    gl.addControl(new maplibregl.AttributionControl({compact:true}), 'top-left');
    N3.icons(gl, o.night);
    const me = gl;
    await new Promise((ok, no) => { const t = setTimeout(() => no(new Error('map did not load')), 15000); me.once('load', () => { clearTimeout(t); ok(); }); });
    if (my !== tok) return false;
    const credit = el.querySelector('.maplibregl-ctrl-attrib'); credit?.classList.remove('maplibregl-compact-show'); credit?.removeAttribute('open');
    on = true; layers(); lm.on(EV); gl.on('moveend', toLeaflet);
    gl.on('rotate', () => o.onTurn?.(gl.getBearing()));
    for (const ev of ['dragstart', 'zoomstart', 'rotatestart', 'pitchstart']) gl.on(ev, e => { if (e.originalEvent) mine = false; }); // the user takes over
    gl.on('click', e => {
      const b = 8, hit = gl.queryRenderedFeatures([[e.point.x - b, e.point.y - b], [e.point.x + b, e.point.y + b]], {layers:['df1', 'lf1', 'lf2']});
      const latlng = L.latLng(e.lngLat.lat, e.lngLat.lng);
      for (const f of hit) { const l = lm._layers[f.properties.id]; if (l && l.options.interactive !== false && l.listens('click')) return void l.fire('click', {latlng}); }
      lm.fire('click', {latlng});
    });
    el.classList.add('on');
    fly({center:lm.getCenter(), pitch:58, bearing:-18, zoom:Math.max(lm.getZoom() - 1, 15.6), duration:1100});
    gl.once('moveend', toLeaflet);
    return true;
  }
  function exit() {
    tok = null; clearTimeout(timer); if (on) lm.off(EV); on = false; mine = false; popup = null;
    for (const m of [...marks.values()]) m.drop();
    if (gl) { gl.remove(); gl = null; } el?.remove(); el = null;
  }
  function restyle(n) {
    if (!on || (n.night === o.night && n.lang === o.lang)) return;
    Object.assign(o, n); N3.icons(gl, o.night); gl.setStyle(N3.style(o.night, o.lang, 'tilt'), {diff:false}); gl.once('style.load', layers);
  }
  return {enter, exit, restyle, north() { gl?.easeTo({bearing:0, duration:500}); }, get on() { return on; }, get map() { return gl; }, get marks() { return marks; }};
})();
