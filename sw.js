/* SOTO WAS HERE — service worker.
   Tiene sul dispositivo cio che non cambia (librerie, codice e dati con la versione nel nome, caratteri),
   cosi le visite successive partono subito. La pagina e l'elenco dei punti si chiedono sempre prima alla rete. */
const CACHE = 'soto-v1';
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (e) => e.waitUntil(self.clients.claim()));

async function cacheFirst(req, url) {
  const c = await caches.open(CACHE), hit = await c.match(req);
  if (hit) return hit;
  const res = await fetch(req);
  if (res.ok || res.type === 'opaque') {
    // tolgo le versioni vecchie dello stesso file
    if (url.search) for (const k of await c.keys()) { const u = new URL(k.url); if (u.pathname === url.pathname && u.search !== url.search) c.delete(k); }
    c.put(req, res.clone());
  }
  return res;
}
async function networkFirst(req, key) {
  const c = await caches.open(CACHE);
  try {
    const res = await fetch(req);
    if (res.ok) c.put(key || req, res.clone());
    return res;
  } catch (err) {
    const hit = await c.match(key || req, { ignoreSearch: true });
    if (hit) return hit;
    throw err;
  }
}
async function staleRevalidate(req) {
  const c = await caches.open(CACHE), hit = await c.match(req);
  const net = fetch(req).then((res) => { if (res.ok || res.type === 'opaque') c.put(req, res.clone()); return res; });
  if (hit) { net.catch(() => {}); return hit; }
  return net;
}

self.addEventListener('fetch', (e) => {
  const req = e.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url), same = url.origin === self.location.origin, p = url.pathname;
  if (same && req.mode === 'navigate') return e.respondWith(networkFirst(req, new URL('./', self.registration.scope).href));
  if (same && (/\/vendor\//.test(p) || (url.searchParams.has('v') && (/\/app\.js$/.test(p) || /\/data\/[^/]+\.(bin|txt|json)$/.test(p))))) return e.respondWith(cacheFirst(req, url));
  if (same && /\/data\/photos\//.test(p)) return e.respondWith(staleRevalidate(req));
  if (same && /\/data\/points\.json$/.test(p)) return e.respondWith(networkFirst(req));
  if (url.hostname === 'fonts.gstatic.com') return e.respondWith(cacheFirst(req, url));
  if (url.hostname === 'fonts.googleapis.com') return e.respondWith(staleRevalidate(req));
});
