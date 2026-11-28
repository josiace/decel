{% load static %}/* DECEL — Service worker (hors ligne). la version change à chaque mise à jour du site */
const VERSION = 'decel-{{ asset_version }}';
const STATIC = VERSION + '-static';
const PAGES = VERSION + '-pages';
const SAVED = 'decel-saved-v1'; // contenus enregistrés par l'utilisateur : jamais purgés automatiquement
const OFFLINE_URL = '/hors-ligne/';
const PRECACHE = [
  OFFLINE_URL,
  "{% static 'css/decel.css' %}",
  "{% static 'css/app.css' %}",
  "{% static 'css/icons.css' %}",
  "{% static 'js/decel.js' %}",
  "{% static 'js/offline.js' %}",
  "{% static 'js/pdfreader.js' %}",
  "{% static 'js/lightbox.js' %}",
  "{% static 'fonts/plus-jakarta-sans-latin-500-normal.woff2' %}",
  "{% static 'fonts/plus-jakarta-sans-latin-700-normal.woff2' %}",
  "{% static 'fonts/plus-jakarta-sans-latin-800-normal.woff2' %}",
  "{% static 'icons/icon-192.png' %}"
];
const NETWORK_ONLY = [/^\/admin\//, /^\/api\//, /^\/paiements\//, /^\/portefeuille\//, /^\/deconnexion\//, /^\/connexion\//, /^\/inscription\//];
const NAV_TIMEOUT = 5000; // connexion lente : on bascule sur la copie locale après 5 s

self.addEventListener('install', (event) => {
  event.waitUntil((async () => {
    const cache = await caches.open(STATIC);
    await Promise.all(PRECACHE.map((u) => cache.add(u).catch(() => null)));
    await self.skipWaiting();
  })());
});

self.addEventListener('activate', (event) => {
  event.waitUntil((async () => {
    const keep = [STATIC, PAGES, SAVED];
    const names = await caches.keys();
    await Promise.all(names.filter((n) => !keep.includes(n)).map((n) => caches.delete(n)));
    await self.clients.claim();
  })());
});

function withTimeout(promise, ms) {
  return new Promise((resolve, reject) => {
    const t = setTimeout(() => reject(new Error('timeout')), ms);
    promise.then((r) => { clearTimeout(t); resolve(r); }, (e) => { clearTimeout(t); reject(e); });
  });
}

async function trim(cacheName, max) {
  const cache = await caches.open(cacheName);
  const keys = await cache.keys();
  if (keys.length > max) await Promise.all(keys.slice(0, keys.length - max).map((k) => cache.delete(k)));
}

self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  const sameOrigin = url.origin === self.location.origin;

  // Contenu enregistré (y compris fichiers hébergés ailleurs, ex. stockage) : toujours prioritaire hors ligne
  if (!sameOrigin) {
    event.respondWith((async () => {
      try { return await fetch(req); }
      catch (e) {
        const saved = await caches.match(req, { cacheName: SAVED, ignoreVary: true });
        return saved || Response.error();
      }
    })());
    return;
  }

  if (NETWORK_ONLY.some((re) => re.test(url.pathname))) return;

  // Fichiers statiques : cache d'abord (rapide, utile sur connexion lente)
  if (url.pathname.startsWith('/static/')) {
    event.respondWith((async () => {
      const hit = await caches.match(req, { cacheName: STATIC });
      if (hit) return hit;
      const res = await fetch(req);
      if (res.ok) (await caches.open(STATIC)).put(req, res.clone());
      return res;
    })());
    return;
  }

  // Pages : réseau (avec délai), sinon copie enregistrée, sinon page récente, sinon bibliothèque hors ligne
  if (req.mode === 'navigate') {
    event.respondWith((async () => {
      try {
        const res = await withTimeout(fetch(req), NAV_TIMEOUT);
        if (res.ok && res.type === 'basic') {
          const copy = res.clone();
          caches.open(PAGES).then((c) => c.put(req, copy)).then(() => trim(PAGES, 40));
        }
        return res;
      } catch (e) {
        return (await caches.match(req, { cacheName: SAVED, ignoreSearch: false }))
          || (await caches.match(req, { cacheName: PAGES }))
          || (await caches.match(OFFLINE_URL, { cacheName: STATIC }))
          || Response.error();
      }
    })());
    return;
  }

  // Fichiers de contenu (PDF, images, téléchargements) : copie enregistrée d'abord
  event.respondWith((async () => {
    const saved = await caches.match(req, { cacheName: SAVED, ignoreVary: true });
    if (saved) return saved;
    try { return await fetch(req); }
    catch (e) { return (await caches.match(req, { cacheName: PAGES })) || Response.error(); }
  })());
});
