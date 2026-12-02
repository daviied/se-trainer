// App-shell cache. API calls always go to the network.
const CACHE = 'se-trainer-v1';
const SHELL = ['/', '/index.html', '/styles.css', '/app.js', '/manifest.webmanifest', '/icons/icon-192.png',
  '/vendor/chart.umd.js', '/vendor/jsuites.js', '/vendor/jsuites.css', '/vendor/jspreadsheet.js', '/vendor/jspreadsheet.css',
  '/vendor/jodit.min.js', '/vendor/jodit.min.css', '/vendor/marked.min.js', '/vendor/purify.min.js',
  '/vendor/xlsx.full.min.js', '/vendor/mammoth.browser.min.js'];
self.addEventListener('install', (e) => { e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting())); });
self.addEventListener('activate', (e) => {
  e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== CACHE).map((k) => caches.delete(k)))).then(() => self.clients.claim()));
});
self.addEventListener('fetch', (e) => {
  const u = new URL(e.request.url);
  if (e.request.method !== 'GET' || u.origin !== location.origin || u.pathname.startsWith('/api/')) return;
  // Network first so updates appear at once; cache as offline fallback.
  e.respondWith(fetch(e.request).then((r) => {
    if (r.ok) { const copy = r.clone(); caches.open(CACHE).then((c) => c.put(e.request, copy)); }
    return r;
  }).catch(() => caches.match(e.request).then((m) => m || caches.match('/index.html'))));
});
