const CACHE_NAME = 'tedx-offline-scanner-v1';

self.addEventListener('install', (event) => {
  event.waitUntil((async () => {
    const cache = await caches.open(CACHE_NAME);
    const response = await fetch('/asset-manifest.json');
    if (!response.ok) throw new Error('Could not load the application asset manifest.');
    const manifest = await response.json();
    const assets = Object.values(manifest.files || {})
      .filter((file) => typeof file === 'string' && !file.endsWith('.map'))
      .map((file) => new URL(file, self.location.origin).href)
      .filter((file) => new URL(file).origin === self.location.origin);
    await cache.addAll([...new Set(['/', '/index.html', '/manifest.json', ...assets])]);
    await self.skipWaiting();
  })());
});

self.addEventListener('activate', (event) => {
  event.waitUntil((async () => {
    const cacheNames = await caches.keys();
    await Promise.all(cacheNames
      .filter((name) => name.startsWith('tedx-offline-scanner-') && name !== CACHE_NAME)
      .map((name) => caches.delete(name)));
    await self.clients.claim();
  })());
});

self.addEventListener('fetch', (event) => {
  const requestUrl = new URL(event.request.url);
  if (event.request.method !== 'GET' || requestUrl.origin !== self.location.origin) return;

  if (event.request.mode === 'navigate') {
    event.respondWith((async () => {
      try {
        const response = await fetch(event.request);
        const cache = await caches.open(CACHE_NAME);
        await cache.put(event.request, response.clone());
        return response;
      } catch {
        const cachedPage = await caches.match(event.request);
        return cachedPage || caches.match('/index.html');
      }
    })());
    return;
  }

  if (requestUrl.pathname.startsWith('/static/')) {
    event.respondWith((async () => {
      const cachedAsset = await caches.match(event.request);
      if (cachedAsset) return cachedAsset;
      const response = await fetch(event.request);
      if (response.ok) {
        const cache = await caches.open(CACHE_NAME);
        await cache.put(event.request, response.clone());
      }
      return response;
    })());
  }
});
