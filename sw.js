// Lets the app be installed and open without a connection.
// Our own files: always the newest from the network; the saved copy only when the network fails or is very slow.
// Map libraries have a version in their address, so the saved copy is used first.
// Never saved: live data (/api), map tiles, routes and anything from other sites.
const CACHE = 'app-v1';
const LIBS = [
  'https://unpkg.com/leaflet@1.9.4/dist/leaflet.css',
  'https://unpkg.com/leaflet@1.9.4/dist/leaflet.js',
];
const CORE = ['./', 'nav3d.js', 'view3d.js', 'manifest.webmanifest', 'icons/icon-192.png'];

self.addEventListener('install', e => {
  self.skipWaiting();
  e.waitUntil(caches.open(CACHE).then(c => Promise.all([
    ...CORE.map(u => c.add(new Request(u, {cache:'reload'})).catch(() => {})),
    ...LIBS.map(u => fetch(u, {mode:'no-cors'}).then(r => c.put(u, r)).catch(() => {})),
  ])));
});
self.addEventListener('activate', e => e.waitUntil(
  caches.keys().then(ks => Promise.all(ks.filter(k => k !== CACHE).map(k => caches.delete(k)))).then(() => self.clients.claim())
));

self.addEventListener('fetch', e => {
  const r = e.request, u = new URL(r.url);
  if (r.method !== 'GET') return;
  if (u.hostname === 'unpkg.com') return e.respondWith(libFirst(r));
  if (u.origin !== location.origin || u.pathname.startsWith('/api/')) return;
  e.respondWith(netFirst(e, r, u));
});
async function libFirst(r) {
  const c = await caches.open(CACHE), hit = await c.match(r.url);
  // a copy saved for a plain <script> tag cannot answer a request that needs to read the file
  if (hit && !(hit.type === 'opaque' && r.mode === 'cors')) return hit;
  const res = await fetch(r); if (res.ok || res.type === 'opaque') c.put(r.url, res.clone()); return res;
}
async function netFirst(e, r, u) {
  const c = await caches.open(CACHE), key = u.origin + u.pathname; // ?v=... is the same file
  const net = fetch(r).then(res => { if (res.ok && !res.redirected && res.status === 200) e.waitUntil(c.put(key, res.clone())); return res; });
  net.catch(() => {});
  const hit = await c.match(key);
  if (!hit) return net;
  const slow = new Promise(ok => setTimeout(ok, 6000, null));
  return (await Promise.race([net.catch(() => null), slow])) || hit;
}
