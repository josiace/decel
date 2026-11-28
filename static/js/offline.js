/**
 * DECEL — PWA : installation, mode hors ligne, contenus enregistrés.
 * Aucune dépendance externe.
 */
(function () {
  'use strict';
  var SAVED = 'decel-saved-v1';
  var INDEX_KEY = 'decel-saved-index';
  var hasCache = 'caches' in window;

  /* ── Index local des contenus enregistrés ── */
  function readIndex() {
    try { return JSON.parse(localStorage.getItem(INDEX_KEY) || '[]'); } catch (e) { return []; }
  }
  function writeIndex(list) {
    try { localStorage.setItem(INDEX_KEY, JSON.stringify(list)); } catch (e) {}
  }
  function currentKey() { return location.pathname + location.search; }
  function findItem(key) { return readIndex().filter(function (i) { return i.url === key; })[0]; }

  /* ── Service worker ── */
  if ('serviceWorker' in navigator) {
    window.addEventListener('load', function () {
      navigator.serviceWorker.register('/sw.js', { scope: '/' }).catch(function () {});
    });
  }

  /* État du réseau : simple classe sur <body>, aucun bandeau (les annonces se gèrent dans l'admin). */
  function updateOnline() { document.body.classList.toggle('is-offline', !navigator.onLine); }
  window.addEventListener('online', updateOnline);
  window.addEventListener('offline', updateOnline);

  /* ── Installation de l'app ── */
  var deferredPrompt = null;
  var standalone = window.matchMedia('(display-mode: standalone)').matches || window.navigator.standalone === true;
  window.addEventListener('beforeinstallprompt', function (e) {
    e.preventDefault();
    deferredPrompt = e;
    document.querySelectorAll('[data-install]').forEach(function (el) { el.hidden = false; });
  });
  window.addEventListener('appinstalled', function () {
    deferredPrompt = null;
    document.querySelectorAll('[data-install],[data-install-hint]').forEach(function (el) { el.hidden = true; });
  });
  /* Cookie « app installée » : permet de masquer les annonces « Installe l'application » (option de l'annonce). */
  function markInstalled() {
    try { document.cookie = 'decel_installed=1; max-age=31536000; path=/; samesite=lax'; } catch (e) {}
  }
  window.addEventListener('appinstalled', markInstalled);
  function setupInstall() {
    if (standalone) markInstalled();
    document.querySelectorAll('[data-install]').forEach(function (el) {
      el.addEventListener('click', function () {
        if (!deferredPrompt) return;
        deferredPrompt.prompt();
        deferredPrompt.userChoice.finally(function () { deferredPrompt = null; el.hidden = true; });
      });
    });
    var isIOS = /iphone|ipad|ipod/i.test(navigator.userAgent);
    document.querySelectorAll('[data-install-hint]').forEach(function (el) {
      el.hidden = standalone || !isIOS;
    });
    if (standalone) document.querySelectorAll('[data-install]').forEach(function (el) { el.hidden = true; });
  }

  /* ── Enregistrer un contenu pour le lire hors ligne ── */
  function collectFiles(doc) {
    var urls = {};
    doc.querySelectorAll('iframe[src], embed[src], object[data], img[src], a[download], a[href*="download_file"], a[href*="/media/"]').forEach(function (el) {
      var raw = el.getAttribute('src') || el.getAttribute('data') || el.getAttribute('href');
      if (!raw || raw.charAt(0) === '#' || raw.indexOf('data:') === 0) return;
      var abs;
      try { abs = new URL(raw, location.href); } catch (e) { return; }
      if (abs.pathname.indexOf('/static/') === 0) return;      // déjà gérés par l'app
      if (abs.origin === location.origin && abs.pathname.indexOf('/media/') !== 0 && abs.pathname.indexOf('download_file') === -1 && abs.pathname.indexOf('/learning/download/') !== 0 && abs.pathname.indexOf('/fichiers/') !== 0) {
        if (el.tagName !== 'IFRAME' && el.tagName !== 'EMBED') return; // images décoratives du site
      }
      abs.hash = '';
      urls[abs.href] = true;
    });
    return Object.keys(urls);
  }

  async function saveCurrent(btn) {
    if (!hasCache) { setLabel(btn, 'Non disponible sur ce navigateur'); return; }
    var key = currentKey();
    var title = btn.getAttribute('data-title') || document.title.replace(/\s*[—-]\s*DECEL.*$/, '');
    var kind = btn.getAttribute('data-kind') || 'Contenu';
    btn.disabled = true; setLabel(btn, 'Enregistrement…');
    try {
      var cache = await caches.open(SAVED);
      var pageRes = await fetch(location.href, { credentials: 'same-origin' });
      if (!pageRes.ok) throw new Error('page');
      var html = await pageRes.clone().text();
      await cache.put(key, pageRes);
      var doc = new DOMParser().parseFromString(html, 'text/html');
      var files = collectFiles(doc);
      var done = [];
      for (var i = 0; i < files.length; i++) {
        try {
          var r = await fetch(files[i], { credentials: 'same-origin' });
          if (r.ok) { await cache.put(files[i], r); done.push(files[i]); }
        } catch (e) { /* un fichier manquant n'empêche pas d'enregistrer la page */ }
      }
      if (doc.querySelector('.pdf-embed-wrapper') && window.decelPdfAssets) {
        // le lecteur PDF doit aussi être disponible hors ligne
        await Promise.all(window.decelPdfAssets.map(function (u) { return fetch(u).catch(function () {}); }));
      }
      var list = readIndex().filter(function (i) { return i.url !== key; });
      list.unshift({ url: key, title: title, kind: kind, files: done, savedAt: Date.now() });
      writeIndex(list);
      if (navigator.storage && navigator.storage.persist) navigator.storage.persist().catch(function () {});
      refreshButton(btn);
    } catch (e) {
      btn.disabled = false;
      setLabel(btn, 'Échec : réessaie avec une meilleure connexion');
    }
  }

  async function removeItem(key) {
    var item = findItem(key);
    if (hasCache) {
      var cache = await caches.open(SAVED);
      await cache.delete(key);
      if (item) await Promise.all(item.files.map(function (f) { return cache.delete(f); }));
    }
    writeIndex(readIndex().filter(function (i) { return i.url !== key; }));
  }
  window.decelRemoveSaved = removeItem;
  window.decelReadSaved = readIndex;

  function setLabel(btn, text) {
    var s = btn.querySelector('[data-label]');
    if (s) s.textContent = text; else btn.textContent = text;
  }
  function refreshButton(btn) {
    btn.disabled = false;
    var saved = !!findItem(currentKey());
    btn.setAttribute('aria-pressed', saved ? 'true' : 'false');
    btn.classList.toggle('is-saved', saved);
    setLabel(btn, saved ? 'Disponible hors ligne — retirer' : 'Enregistrer pour lire hors ligne');
  }
  function setupSaveButtons() {
    document.querySelectorAll('[data-save-offline]').forEach(function (btn) {
      refreshButton(btn);
      btn.addEventListener('click', async function () {
        if (findItem(currentKey())) { await removeItem(currentKey()); refreshButton(btn); }
        else saveCurrent(btn);
      });
    });
  }

  /* ── Déconnexion : on efface les pages récentes (les contenus enregistrés restent) ── */
  function setupLogout() {
    document.querySelectorAll('form[action*="logout"]').forEach(function (f) {
      f.addEventListener('submit', function () {
        if (!hasCache) return;
        caches.keys().then(function (names) {
          names.filter(function (n) { return n.indexOf('-pages') !== -1; }).forEach(function (n) { caches.delete(n); });
        });
      });
    });
  }

  document.addEventListener('DOMContentLoaded', function () {
    updateOnline(); setupInstall(); setupSaveButtons(); setupLogout();
  });
})();
