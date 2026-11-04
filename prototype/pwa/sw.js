/* Pipstock service worker: the app opens offline with the last data it saw.
   - The page (index.html, which carries the data) is network-first: fresh when online,
     the last copy when offline.
   - The data (data.json), company files (dse/*.json) and chart candles (candles.json) are
     network-first too,
     falling back to the last copy.
   - Icons and the manifest are cache-first.
   Other sites (fonts, chart library) are left to the browser. VERSION is set by build_live.py. */
const VERSION = 'pipstock-__VERSION__';
const SHELL = ['./', './index.html', './data.json', './manifest.webmanifest', './icons/icon-192.png', './icons/icon-512.png'];

self.addEventListener('install', e => {
  e.waitUntil(caches.open(VERSION).then(c => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', e => {
  e.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(k => k.startsWith('pipstock-') && k !== VERSION).map(k => caches.delete(k))))
    .then(() => self.clients.claim()));
});

async function networkFirst(req) {
  const cache = await caches.open(VERSION);
  try {
    const res = await fetch(req);
    if (res && res.ok) cache.put(req, res.clone());
    return res;
  } catch (err) {
    const hit = await cache.match(req, {ignoreSearch: true}) || (req.mode === 'navigate' ? await cache.match('./index.html') || await cache.match('./') : null);
    if (hit) return hit;
    throw err;
  }
}

async function cacheFirst(req) {
  const hit = await caches.match(req);
  if (hit) return hit;
  const res = await fetch(req);
  if (res && res.ok) (await caches.open(VERSION)).put(req, res.clone());
  return res;
}

self.addEventListener('fetch', e => {
  const req = e.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  if (req.mode === 'navigate' || url.pathname.endsWith('/index.html') || url.pathname.endsWith('/') || /\/dse\/[^/]+\.json$/.test(url.pathname) || url.pathname.endsWith('/candles.json') || url.pathname.endsWith('/data.json')) {
    e.respondWith(networkFirst(req));
  } else if (/\/icons\/|manifest\.webmanifest$/.test(url.pathname)) {
    e.respondWith(cacheFirst(req));
  }
});

/* Web push: alerts sent after each data update (see functions/api/push and engine/pipstock/webpush.py).
   The message is encrypted end to end between the sender and this browser. */
self.addEventListener('push', e => {
  let d = {};
  try { d = e.data ? e.data.json() : {}; } catch (err) { d = {body: e.data ? e.data.text() : ''}; }
  const title = String(d.title || 'Pipstock').slice(0, 80);
  const url = /^#[\w-]{0,40}$/.test(d.url || '') ? './' + d.url : './#alerts';
  e.waitUntil(self.registration.showNotification(title, {
    body: String(d.body || '').slice(0, 400), tag: String(d.tag || 'pipstock').slice(0, 64), renotify: true,
    icon: './icons/icon-192.png', badge: './icons/icon-192.png', data: {url}, lang: d.lang === 'bn' ? 'bn' : 'en'}));
});

self.addEventListener('notificationclick', e => {
  e.notification.close();
  const url = new URL((e.notification.data && e.notification.data.url) || './', self.registration.scope).href;
  e.waitUntil(self.clients.matchAll({type: 'window', includeUncontrolled: true}).then(list => {
    for (const c of list) if (c.url.startsWith(self.registration.scope) && 'focus' in c) { c.navigate(url).catch(() => {}); return c.focus(); }
    return self.clients.openWindow(url);
  }));
});
