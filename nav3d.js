/* 3D navigation view: a tilted vector map that turns with the car.
   The map library itself loads only when needed; the map style here is shared with view3d.js. If the phone has no WebGL, or the map
   service cannot be reached, start() rejects and the page keeps using its flat map.

   N3.start(opts)  opts: {pts, cum, night, lang, foot, pins:[{y,x,html}], slow:[{pts,color}]}
   N3.setRoute(opts)        after a recalculation (same fields)
   N3.turn(at | null)       draws the white arrow on the road at the next turn
   N3.fix({q, pos, on, kmh, heading, dNext})   one position update
   N3.night(bool), N3.stop()                                                          */
const N3 = (() => {
  const LIB = 'https://unpkg.com/maplibre-gl@4.7.1/dist/maplibre-gl';
  const TILES = 'https://tiles.openfreemap.org/planet';
  let map, el, R, lib, raf = 0, ready = false, opts = {}, pins = [], puck, turnAt = null;
  let cur = 0, target = 0, speed = 0, free = null, heading = 0, zoom = 17, pitch = 58, last = 0, drawn = -99, freeUntil = 0, flat = false, dNext = 1e9, gen = 0;

  const load = () => lib ??= new Promise((ok, no) => {
    const c = document.createElement('link'); c.rel = 'stylesheet'; c.href = LIB + '.css'; document.head.append(c);
    const s = document.createElement('script'); s.src = LIB + '.js'; s.onload = ok; s.onerror = () => { lib = null; no(new Error('map library')); }; document.head.append(s);
  });

  // ---- look ----
  const DAY = {bg:'#f4f4f1', green:'#d2ebc8', water:'#a8d8f0', block:'#ececea', bld:'#dedcd6', bldTop:'#f3f1ec', case:'#cfd6da', minor:'#ffffff', main:'#ffffff', big:'#ffedb3', mway:'#ffd27a', tunnel:'#d9dfe2', path:'#d7d2c6', text:'#33434b', halo:'#ffffff', sky:'#cfe6f5', route:'#1769ff', edge:'#0a3fb0'};
  const NIGHT = {bg:'#16212a', green:'#1c352e', water:'#10304a', block:'#1b2832', bld:'#27353f', bldTop:'#31424d', case:'#0f181f', minor:'#33444f', main:'#3d505c', big:'#57606a', mway:'#6d6550', tunnel:'#26333c', path:'#2b3943', text:'#d5e0e6', halo:'#16212a', sky:'#0e1a24', route:'#3d8bff', edge:'#bcd6ff'};
  const W = (a, b, c) => ['interpolate', ['exponential', 1.6], ['zoom'], 11, a, 15, b, 19, c];
  // Places on the map: one coloured badge per kind. Class names come from the OpenMapTiles data.
  const KIND = {rail:['🚇', '#c0392b', ['railway', 'rail']], ferry:['⛴️', '#1f6fb2', ['ferry_terminal', 'harbor']], food:['🍴', '#e8792b', ['restaurant', 'fast_food', 'ice_cream', 'bakery']], cafe:['☕', '#a5673f', ['cafe', 'bar', 'beer']],
    shop:['🛍️', '#d9558b', ['shop', 'clothing_store', 'grocery', 'alcohol_shop', 'music']], med:['➕', '#d64545', ['hospital', 'pharmacy', 'doctors', 'dentist']], edu:['🎓', '#7a6bd1', ['school', 'college', 'library']], bed:['🛏️', '#4b6cb7', ['lodging']],
    see:['🏛️', '#8e5bb5', ['attraction', 'museum', 'art_gallery', 'monument', 'castle', 'theatre', 'cinema', 'stadium', 'town_hall']], park:['🌳', '#3f9b57', ['park', 'garden', 'playground', 'zoo', 'picnic_site']], pray:['🙏', '#8a7a5c', ['place_of_worship']], bank:['🏦', '#4d7c8a', ['bank']], cop:['👮', '#34568b', ['police', 'fire_station']]};
  const kindOf = keys => ['match', ['get', 'class'], ...keys.flatMap(k => [KIND[k][2], 'k-' + k]), 'k-shop'];
  function badge([sym, color]) {
    const c = document.createElement('canvas'); c.width = c.height = 52; const g = c.getContext('2d');
    g.shadowColor = 'rgba(0,0,0,.35)'; g.shadowBlur = 4; g.shadowOffsetY = 1; g.fillStyle = '#fff'; g.beginPath(); g.arc(26, 25, 22, 0, 7); g.fill();
    g.shadowColor = 'transparent'; g.fillStyle = color; g.beginPath(); g.arc(26, 25, 19, 0, 7); g.fill();
    g.font = '22px "Apple Color Emoji","Segoe UI Emoji","Noto Color Emoji",sans-serif'; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillStyle = '#fff'; g.fillText(sym, 26, 27);
    return g.getImageData(0, 0, 52, 52);
  }
  function shield() {
    const c = document.createElement('canvas'); c.width = 44; c.height = 44; const g = c.getContext('2d');
    g.beginPath(); g.moveTo(8, 4); g.lineTo(36, 4); g.quadraticCurveTo(41, 4, 41, 9); g.lineTo(41, 22); g.quadraticCurveTo(40, 36, 22, 42); g.quadraticCurveTo(4, 36, 3, 22); g.lineTo(3, 9); g.quadraticCurveTo(3, 4, 8, 4); g.closePath();
    g.fillStyle = '#ffd400'; g.fill(); g.lineWidth = 3; g.strokeStyle = '#1c1c1c'; g.stroke(); return g.getImageData(0, 0, 44, 44);
  }
  function icons(m, night) { // images are drawn here when the map first asks for them
    m._night = night; if (m._icons) return; m._icons = true;
    m.on('styleimagemissing', e => {
      if (m.hasImage(e.id)) return;
      if (e.id === 'chev') m.addImage('chev', chevron(m._night ? '#dfe9ef' : '#5d7079'));
      else if (e.id === 'shield') m.addImage('shield', shield(), {pixelRatio:2});
      else if (e.id.startsWith('k-')) m.addImage(e.id, badge(KIND[e.id.slice(2)]), {pixelRatio:2});
    });
  }
  // mode: 'nav' (driving), 'flat' (everyday map from above), 'tilt' (3D looking around)
  function style(P, lang, mode = 'nav') {
    const H = ['coalesce', ['get', 'render_height'], 10];
    const height = mode === 'nav' ? ['min', 42, ['*', .42, H]] : mode === 'flat' ? ['min', 22, ['*', .25, H]] : ['*', .85, H];
    const zh = lang.startsWith('zh');
    const name = zh ? ['coalesce', ['get', 'name:zh-Hant'], ['get', 'name:zh'], ['get', 'name']] : ['coalesce', ['get', 'name:en'], ['get', 'name']];
    const poi = (id, keys, minzoom, rank) => ({id, type:'symbol', source:'v', 'source-layer':'poi', minzoom, filter:['all', ['<=', ['get', 'rank'], rank], ['in', ['get', 'class'], ['literal', keys.flatMap(k => KIND[k][2])]]],
      layout:{'icon-image':kindOf(keys), 'icon-size':['interpolate', ['linear'], ['zoom'], 14, .7, 18, 1], 'text-field':name, 'text-font':['Noto Sans Regular'], 'text-size':12, 'text-anchor':'top', 'text-offset':[0, 1.1], 'text-optional':true, 'text-max-width':8, 'icon-padding':mode === 'nav' ? 14 : 5, 'symbol-sort-key':['get', 'rank']},
      paint:{'text-color':P === NIGHT ? '#cfdbe1' : ['match', ['get', 'class'], ...keys.flatMap(k => [KIND[k][2], KIND[k][1]]), P.text], 'text-halo-color':P.halo, 'text-halo-width':1.5}});
    const pois = mode === 'nav' ? [poi('poi', ['med', 'see', 'park', 'rail'], 16, 8)] : [poi('poi4', ['food', 'cafe', 'shop', 'bank', 'pray', 'bed'], 17.5, 60), {...poi('poi3', ['food', 'cafe', 'shop', 'bank', 'pray', 'bed'], 16, 8), maxzoom:17.5}, poi('poi2', ['med', 'edu', 'see', 'park', 'cop', 'ferry'], 14.5, 25), poi('poi1', ['rail'], 13, 99)];
    const road = (id, cls, color, w, extra) => {
      const f = ['all', ['in', ['get', 'class'], ['literal', cls]], ['!=', ['get', 'brunnel'], 'tunnel'], ...(extra || [])];
      const base = {source:'v', 'source-layer':'transportation', type:'line', filter:f, layout:{'line-cap':'round', 'line-join':'round'}};
      return [{...base, id:id + '-c', paint:{'line-color':P.case, 'line-width':W(w[0] + .8, w[1] + 1.6, w[2] + 5)}}, {...base, id, paint:{'line-color':color, 'line-width':W(...w)}}];
    };
    const sets = [['minor', ['minor', 'service', 'raceway'], P.minor, [.4, 5, 34]], ['main', ['secondary', 'tertiary'], P.main, [1, 8, 56]], ['big', ['primary', 'trunk'], P.big, [1.5, 10, 70]], ['mway', ['motorway'], P.mway, [2, 11, 78]]].map(a => road(...a));
    return {
      version:8, glyphs:'https://tiles.openfreemap.org/fonts/{fontstack}/{range}.pbf',
      sources:{v:{type:'vector', url:TILES}},
      sky:{'sky-color':P.sky, 'horizon-color':P.bg, 'fog-color':P.bg, 'sky-horizon-blend':.6, 'horizon-fog-blend':.6, 'fog-ground-blend':.75},
      light:{anchor:'map', color:'#ffffff', intensity:.28, position:[1.3, 210, 35]},
      layers:[
        {id:'bg', type:'background', paint:{'background-color':P.bg}},
        {id:'block', type:'fill', source:'v', 'source-layer':'landuse', paint:{'fill-color':P.block, 'fill-opacity':.6}},
        {id:'cover', type:'fill', source:'v', 'source-layer':'landcover', filter:['in', ['get', 'class'], ['literal', ['wood', 'grass', 'farmland', 'wetland']]], paint:{'fill-color':P.green}},
        {id:'park', type:'fill', source:'v', 'source-layer':'park', paint:{'fill-color':P.green, 'fill-opacity':.6}},
        {id:'water', type:'fill', source:'v', 'source-layer':'water', filter:['!=', ['get', 'brunnel'], 'tunnel'], paint:{'fill-color':P.water}},
        {id:'tunnel', type:'line', source:'v', 'source-layer':'transportation', filter:['all', ['==', ['get', 'brunnel'], 'tunnel'], ['!', ['in', ['get', 'class'], ['literal', ['rail', 'transit', 'path']]]]], paint:{'line-color':P.tunnel, 'line-width':W(1, 7, 50), 'line-dasharray':[2, .6]}},
        ...(mode === 'nav' ? [] : [{id:'rail', type:'line', source:'v', 'source-layer':'transportation', minzoom:12, filter:['all', ['in', ['get', 'class'], ['literal', ['rail', 'transit']]], ['!=', ['get', 'brunnel'], 'tunnel']], paint:{'line-color':P === NIGHT ? '#5b7280' : '#98a9b3', 'line-width':W(.8, 2, 7), 'line-dasharray':[3, 1]}}]),
        {id:'path', type:'line', source:'v', 'source-layer':'transportation', minzoom:15, filter:['==', ['get', 'class'], 'path'], paint:{'line-color':P.path, 'line-width':W(.3, 1.5, 8), 'line-dasharray':[2, 1]}},
        ...sets.map(s => s[0]), ...sets.map(s => s[1]),
        {id:'oneway', type:'symbol', source:'v', 'source-layer':'transportation', minzoom:16, filter:['all', ['==', ['get', 'oneway'], 1], ['in', ['get', 'class'], ['literal', ['minor', 'secondary', 'tertiary', 'primary', 'trunk']]]], layout:{'symbol-placement':'line', 'symbol-spacing':160, 'icon-image':'chev', 'icon-size':mode === 'nav' ? .5 : .26, 'icon-rotation-alignment':'map'}, paint:{'icon-opacity':.45}},
        // towers are drawn lower than they are while driving and from above, or they would hide the roads
        {id:'bld', type:'fill-extrusion', source:'v', 'source-layer':'building', minzoom:mode === 'nav' ? 14.5 : 14, filter:['!=', ['get', 'hide_3d'], true], paint:{
          'fill-extrusion-color':mode === 'nav' || P === NIGHT ? ['interpolate', ['linear'], H, 5, P.bld, 80, P.bldTop] : ['interpolate', ['linear'], H, 5, '#e9e6df', 30, '#ebe7e0', 90, '#e2e6ea', 200, '#d3dde6'],
          'fill-extrusion-height':height, 'fill-extrusion-base':0, 'fill-extrusion-opacity':mode === 'nav' ? .72 : .88, 'fill-extrusion-vertical-gradient':true}},
        {id:'names', type:'symbol', source:'v', 'source-layer':'transportation_name', minzoom:13, filter:['!', ['in', ['get', 'class'], ['literal', ['ferry', 'path', 'track', 'rail', 'transit']]]], layout:{'symbol-placement':'line', 'text-field':name, 'text-font':['Noto Sans Bold'], 'text-size':['interpolate', ['linear'], ['zoom'], 13, 11, 18, 17], 'symbol-spacing':260, 'text-max-angle':35}, paint:{'text-color':P.text, 'text-halo-color':P.halo, 'text-halo-width':1.8}},
        ...pois,
        // route numbers, as on Hong Kong road signs
        {id:'shield', type:'symbol', source:'v', 'source-layer':'transportation_name', minzoom:10.5, filter:['all', ['has', 'ref'], ['<=', ['get', 'ref_length'], 2], ['in', ['get', 'class'], ['literal', ['motorway', 'trunk', 'primary']]]], layout:{'symbol-placement':'line', 'symbol-spacing':420, 'icon-image':'shield', 'icon-rotation-alignment':'viewport', 'text-rotation-alignment':'viewport', 'icon-pitch-alignment':'viewport', 'text-pitch-alignment':'viewport', 'text-field':['get', 'ref'], 'text-font':['Noto Sans Bold'], 'text-size':12}, paint:{'text-color':'#1c1c1c'}},
        // big districts first; village names only when zoomed in
        {id:'place', type:'symbol', source:'v', 'source-layer':'place', maxzoom:15, filter:['any', ['!', ['in', ['get', 'class'], ['literal', ['village', 'hamlet', 'isolated_dwelling', 'neighbourhood', 'quarter']]]], ['>=', ['zoom'], 13]], layout:{'text-field':name, 'text-font':['Noto Sans Bold'], 'text-size':['interpolate', ['linear'], ['zoom'], 10, 12, 14, 15], 'text-padding':10, 'symbol-sort-key':['coalesce', ['get', 'rank'], 20]}, paint:{'text-color':P === NIGHT ? P.text : '#4c5c66', 'text-halo-color':P.halo, 'text-halo-width':1.6}},
      ],
    };
  }
  const font = '"Noto Sans HK","PingFang HK","Microsoft JhengHei",sans-serif';
  const pal = () => opts.night ? NIGHT : DAY;

  // ---- geometry (points are [lat, lng]; the map wants [lng, lat]) ----
  const rad = Math.PI / 180;
  const flip = a => a.map(([y, x]) => [x, y]);
  const bearing = (a, b) => { const k = Math.cos(a[0] * rad); return (Math.atan2((b[1] - a[1]) * k, b[0] - a[0]) / rad + 360) % 360; };
  const turnTo = (a, b) => ((b - a + 540) % 360) - 180;
  function at(d) { // point d metres along the route
    const {pts, cum} = R; d = Math.max(0, Math.min(d, cum[cum.length - 1]));
    let lo = 0, hi = cum.length - 1; while (hi - lo > 1) { const m = (lo + hi) >> 1; cum[m] <= d ? lo = m : hi = m; }
    const L = cum[hi] - cum[lo], f = L ? (d - cum[lo]) / L : 0, a = pts[lo], b = pts[hi] || a;
    return {i:lo, p:[a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f]};
  }
  function slice(from, to) {
    const a = at(from), b = at(to);
    const g = flip([a.p, ...R.pts.slice(a.i + 1, b.i + 1), b.p]);
    return g.length > 1 ? g : [...g, ...g];
  }
  const line = g => ({type:'Feature', properties:{}, geometry:{type:'LineString', coordinates:g}});
  const none = {type:'FeatureCollection', features:[]};

  function chevron(color, size = 48, w = 9) {
    const c = document.createElement('canvas'); c.width = c.height = size; const g = c.getContext('2d');
    g.strokeStyle = color; g.lineWidth = w; g.lineCap = g.lineJoin = 'round'; g.beginPath(); g.moveTo(size * .35, size * .2); g.lineTo(size * .65, size * .5); g.lineTo(size * .35, size * .8); g.stroke();
    return g.getImageData(0, 0, size, size);
  }
  function head() { // arrowhead of the turn arrow on the road
    const c = document.createElement('canvas'); c.width = c.height = 64; const g = c.getContext('2d');
    g.beginPath(); g.moveTo(6, 8); g.lineTo(58, 32); g.lineTo(6, 56); g.closePath(); g.lineJoin = 'round';
    g.strokeStyle = '#0b2f86'; g.lineWidth = 9; g.stroke(); g.fillStyle = '#fff'; g.fill(); return g.getImageData(0, 0, 64, 64);
  }
  function addRoute() { // everything that is ours goes on top of the base map
    const P = pal(), round = {'line-cap':'round', 'line-join':'round'};
    if (!map.hasImage('chev')) map.addImage('chev', chevron(opts.night ? '#dfe9ef' : '#5d7079'));
    if (!map.hasImage('flow')) map.addImage('flow', chevron('#ffffff', 48, 8));
    if (!map.hasImage('head')) map.addImage('head', head());
    for (const id of ['route', 'slow', 'turn', 'tip']) map.addSource(id, {type:'geojson', data:none});
    const w = opts.foot ? W(2, 5, 16) : W(4, 10, 34), under = map.getLayer('names') ? 'names' : undefined;
    map.addLayer({id:'r-edge', type:'line', source:'route', layout:round, paint:{'line-color':P.edge, 'line-width':opts.foot ? W(3, 7, 20) : W(6, 14, 42)}}, under);
    map.addLayer({id:'r-fill', type:'line', source:'route', layout:round, paint:{'line-color':opts.foot ? '#8b5cf6' : P.route, 'line-width':w}}, under);
    map.addLayer({id:'r-slow', type:'line', source:'slow', layout:round, paint:{'line-color':['get', 'c'], 'line-width':w}}, under);
    map.addLayer({id:'r-flow', type:'symbol', source:'route', minzoom:14, layout:{'symbol-placement':'line', 'symbol-spacing':70, 'icon-image':'flow', 'icon-size':.36, 'icon-rotation-alignment':'map', 'icon-allow-overlap':true, 'icon-ignore-placement':true}, paint:{'icon-opacity':.85}}, under);
    map.addLayer({id:'t-edge', type:'line', source:'turn', layout:round, paint:{'line-color':'#0b2f86', 'line-width':W(3, 9, 24)}}, under);
    map.addLayer({id:'t-fill', type:'line', source:'turn', layout:round, paint:{'line-color':'#ffffff', 'line-width':W(2, 6, 17)}}, under);
    map.addLayer({id:'t-tip', type:'symbol', source:'tip', layout:{'icon-image':'head', 'icon-size':['interpolate', ['exponential', 1.6], ['zoom'], 13, .2, 16, .5, 19, 1.1], 'icon-rotate':['get', 'b'], 'icon-rotation-alignment':'map', 'icon-pitch-alignment':'map', 'icon-allow-overlap':true, 'icon-ignore-placement':true}});
    drawn = -99; drawTurn(); drawSlow();
  }
  function drawTurn() {
    if (!map?.getSource('turn')) return;
    if (turnAt == null || !R) { map.getSource('turn').setData(none); map.getSource('tip').setData(none); return; }
    const total = R.cum[R.cum.length - 1], a = Math.max(0, turnAt - 32), b = Math.min(total, turnAt + 34), end = at(b).p;
    map.getSource('turn').setData(line(slice(a, b)));
    map.getSource('tip').setData({type:'Feature', properties:{b:bearing(at(b - 6).p, end) - 90}, geometry:{type:'Point', coordinates:[end[1], end[0]]}});
  }
  function drawSlow() { map?.getSource('slow')?.setData({type:'FeatureCollection', features:(opts.slow || []).map(s => ({type:'Feature', properties:{c:s.color}, geometry:{type:'LineString', coordinates:flip(s.pts)}}))}); }
  function drawPins() {
    pins.forEach(m => m.remove());
    pins = (opts.pins || []).map(p => { const d = document.createElement('div'); d.className = 'n3pin' + (p.small ? ' small' : ''); d.innerHTML = p.html; return new maplibregl.Marker({element:d, anchor:'bottom'}).setLngLat([p.x, p.y]).addTo(map); });
  }

  // ---- the moving view ----
  function frame(t) {
    raf = requestAnimationFrame(frame);
    if (!ready || !R) return;
    const dt = Math.min(.1, (t - last) / 1000 || 0); last = t;
    let p, want;
    if (free) { p = free.p = [free.p[0] + (free.q[0] - free.p[0]) * Math.min(1, dt * 4), free.p[1] + (free.q[1] - free.p[1]) * Math.min(1, dt * 4)]; want = free.h ?? heading; }
    else { // keep rolling at the last known speed, and ease towards where GPS says we are
      target = Math.min(target + speed * dt, R.cum[R.cum.length - 1]);
      const gap = target - cur;
      cur = Math.abs(gap) > 150 ? target : cur + gap * Math.min(1, dt * 2.5);
      p = at(cur).p; const ahead = at(cur + (opts.foot ? 12 : 22)).p;
      want = cur + 3 < R.cum[R.cum.length - 1] ? bearing(at(Math.max(0, cur - 2)).p, ahead) : heading;
      if (Math.abs(cur - drawn) > 4) { drawn = cur; map.getSource('route')?.setData(line(slice(cur, R.cum[R.cum.length - 1]))); }
    }
    heading = (heading + turnTo(heading, want) * Math.min(1, dt * 3.2) + 360) % 360;
    const kmh = speed * 3.6, z = opts.foot ? 18 : dNext < 220 ? 17.7 : kmh > 75 ? 16.1 : kmh > 45 ? 16.8 : 17.3;
    zoom += ((flat ? Math.min(z, 16.2) : z) - zoom) * Math.min(1, dt * 1.1);
    pitch += ((flat ? 0 : opts.foot ? 45 : 60) - pitch) * Math.min(1, dt * 3);
    puck.setLngLat([p[1], p[0]]).setRotation(heading);
    if (performance.now() < freeUntil) return; // the user is looking around
    if (freeUntil) { freeUntil = 0; el.classList.remove('look', 'all'); zoom = map.getZoom(); }
    const h = el.clientHeight;
    map.jumpTo({center:[p[1], p[0]], bearing:flat ? 0 : heading, zoom, pitch, padding:{top:flat ? h * .12 : h * .42, bottom:flat ? 0 : 60, left:0, right:0}});
  }
  function recentre() { freeUntil = 1; }
  function overview() { // the rest of the route on one screen, then back to following by itself
    if (!ready) return; const b = new maplibregl.LngLatBounds(); for (const q of slice(cur, R.cum[R.cum.length - 1])) b.extend(q);
    freeUntil = performance.now() + 9000; el.classList.add('look', 'all');
    map.setPadding({top:0, bottom:0, left:0, right:0}); // the driving view keeps the car low on the screen
    map.fitBounds(b, {pitch:0, bearing:0, padding:{top:190, bottom:120, left:40, right:70}, duration:900}); pitch = 0;
  }

  async function start(o) {
    stop(); const my = gen;
    opts = o; R = o; turnAt = null; free = null; cur = target = o.pos || 0; speed = 0; dNext = 1e9; flat = false; zoom = o.foot ? 18 : 17; pitch = 45;
    heading = bearing(at(cur).p, at(cur + 25).p);
    await Promise.race([load(), new Promise((_, no) => setTimeout(() => no(new Error('slow network')), 12000))]);
    if (my !== gen) throw new Error('stopped');
    el = document.createElement('div'); el.id = 'n3'; document.body.append(el);
    const box = document.createElement('div'); box.className = 'n3map'; el.append(box);
    const p = at(cur).p;
    map = new maplibregl.Map({container:box, style:style(pal(), o.lang), center:[p[1], p[0]], zoom, pitch, bearing:heading, maxPitch:70, attributionControl:false, fadeDuration:120, pixelRatio:Math.min(devicePixelRatio || 1, 2),
      localIdeographFontFamily:font});
    map.addControl(new maplibregl.AttributionControl({compact:true}), 'bottom-left');
    const me = map;
    icons(map, o.night);
    box.addEventListener('pointerdown', () => { freeUntil = Math.max(freeUntil, performance.now() + 1200); }, {capture:true}); // pause following so the drag can begin
    await new Promise((ok, no) => { const t = setTimeout(() => no(new Error('map did not load')), 15000); me.once('load', () => { clearTimeout(t); ok(); }); });
    if (my !== gen) throw new Error('stopped');
    addRoute(); drawPins();
    const credit = box.querySelector('.maplibregl-ctrl-attrib'); credit?.classList.remove('maplibregl-compact-show'); credit?.removeAttribute('open'); // folded to the (i) button
    const d = document.createElement('div'); d.className = 'n3car' + (o.foot ? ' foot' : '');
    d.innerHTML = '<svg viewBox="0 0 64 64"><circle cx="32" cy="32" r="30" fill="#fff" fill-opacity=".35"/><path d="M32 7 L53 53 L32 43 L11 53 Z" fill="#fff" stroke="#fff" stroke-width="7" stroke-linejoin="round"/><path d="M32 9 L51 51 L32 41.5 Z" fill="#0b57e3"/><path d="M32 9 L13 51 L32 41.5 Z" fill="#4c93ff"/></svg>';
    puck = new maplibregl.Marker({element:d, rotationAlignment:'map', pitchAlignment:'map'}).setLngLat([p[1], p[0]]).addTo(map);
    const look = e => { if (e.originalEvent) { freeUntil = performance.now() + 9000; el.classList.add('look'); } };
    for (const ev of ['dragstart', 'zoomstart', 'rotatestart', 'pitchstart', 'move']) map.on(ev, look);
    const btns = document.createElement('div'); btns.className = 'n3btn';
    btns.innerHTML = `<button data-k="flat" aria-label="${o.txt.view}" title="${o.txt.view}">2D</button><button data-k="me" aria-label="${o.txt.back}" title="${o.txt.back}">🎯</button><button data-k="all" aria-label="${o.txt.whole}" title="${o.txt.whole}">🛣️</button>`;
    btns.onclick = e => { const b = e.target.closest('button'); if (!b) return; if (b.dataset.k === 'all') return overview(); if (b.dataset.k === 'flat') { flat = !flat; b.textContent = flat ? '3D' : '2D'; } recentre(); };
    el.append(btns);
    ready = true; el.classList.add('on'); last = performance.now(); cancelAnimationFrame(raf); raf = requestAnimationFrame(frame);
  }
  function setRoute(o) { opts = {...opts, ...o}; R = opts; free = null; cur = target = 0; drawn = -99; turnAt = null; if (ready) { drawTurn(); drawSlow(); drawPins(); } }
  function fix(f) {
    speed = Math.max(0, (f.kmh || 0) / 3.6); dNext = f.dNext;
    if (f.on) { free = null; target = f.pos; }
    else { const p = free ? free.p : R ? at(cur).p : f.q; const moved = free && (free.q[0] !== f.q[0] || free.q[1] !== f.q[1]); free = {p, q:f.q, h:f.heading ?? (moved ? bearing(free.q, f.q) : free?.h)}; }
  }
  function turn(a) { if (a !== turnAt) { turnAt = a; if (ready) drawTurn(); } }
  function night(on) { if (!map || !!opts.night === !!on) return; opts.night = on; map._night = on; map.setStyle(style(pal(), opts.lang), {diff:false}); map.once('style.load', () => { for (const i of ['chev', 'flow', 'head']) if (map.hasImage(i)) map.removeImage(i); addRoute(); }); }
  function setSlow(slow) { opts.slow = slow; if (ready) drawSlow(); }
  function stop() { gen++; cancelAnimationFrame(raf); ready = false; pins = []; if (map) { map.remove(); map = null; } el?.remove(); el = null; }
  return {load, icons, font, style:(night, lang, mode) => style(night ? NIGHT : DAY, lang, mode), start, setRoute, setSlow, turn, fix, night, stop, get on() { return ready; }, get state() { return {cur, target, heading, zoom, pitch, free:!!free}; }, get map() { return map; }};
})();
