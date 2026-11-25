// Cache only this release's exact public files, within this installation's URL directory.
const files = /*FILES*/null;
const version = /*VERSION*/'';
const scope = self.registration.scope;
const prefix = 'nianqing-mobile-v3/' + scope + '|';
const cacheName = prefix + version;
const assets = new Map(Object.keys(files).map(name => [new URL(name, scope).href, name]));

self.addEventListener('install', event => event.waitUntil((async () => {
  const cache = await caches.open(cacheName);
  for (const [url, name] of assets) {
    const response = await fetch(url, {cache: 'reload', credentials: 'omit', redirect: 'error'});
    if (!response.ok) throw new Error('Offline asset unavailable');
    const digest = await crypto.subtle.digest('SHA-256', await response.clone().arrayBuffer());
    const hex = Array.from(new Uint8Array(digest), n => n.toString(16).padStart(2, '0')).join('');
    if (hex !== files[name]) throw new Error('Offline asset version mismatch');
    await cache.put(url, response);
  }
  // An existing tab keeps its coherent release until closed.
})()));
self.addEventListener('activate', event => event.waitUntil((async () => {
  for (const key of await caches.keys()) {
    if (key.startsWith(prefix) && key !== cacheName) await caches.delete(key);
  }
  await self.clients.claim();
})()));
self.addEventListener('fetch', event => {
  if (event.request.method !== 'GET') return;
  let url = event.request.url;
  if (event.request.mode === 'navigate') {
    // Chat apps may add tracking parameters. Never store them in a cache key.
    const navigation = new URL(url);
    navigation.search = '';
    const home = new URL('index.html', scope).href;
    if (navigation.href === scope || navigation.href === home) url = home;
  }
  if (!assets.has(url)) return;
  event.respondWith(caches.open(cacheName).then(cache => cache.match(url)).then(response =>
    response || Response.error()));
});
