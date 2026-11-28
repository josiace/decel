/**
 * DECEL — Visionneuse d'image (zoom) pour les photos d'examens et de cours.
 * Utilisation : <img data-zoom ...>  ou  <button data-open-zoom="#id-de-l-image">.
 * Aucune dépendance. Boutons + / − / fermer, défilement pour se déplacer, Échap pour quitter.
 */
(function () {
  'use strict';
  var overlay, stage, img, scale = 1, lastFocus;

  function build() {
    overlay = document.createElement('div');
    overlay.className = 'lb'; overlay.hidden = true;
    overlay.setAttribute('role', 'dialog'); overlay.setAttribute('aria-modal', 'true'); overlay.setAttribute('aria-label', 'Image agrandie');
    overlay.innerHTML =
      '<div class="lb-bar"><button type="button" class="lb-btn" data-lb="out" aria-label="Réduire">−</button>' +
      '<button type="button" class="lb-btn" data-lb="in" aria-label="Agrandir">+</button>' +
      '<button type="button" class="lb-btn" data-lb="fit">Ajuster</button>' +
      '<button type="button" class="lb-btn lb-close" data-lb="close" aria-label="Fermer">✕</button></div>' +
      '<div class="lb-stage"><img alt=""></div>';
    document.body.appendChild(overlay);
    stage = overlay.querySelector('.lb-stage');
    img = stage.querySelector('img');
    overlay.addEventListener('click', function (e) {
      var a = e.target.getAttribute && e.target.getAttribute('data-lb');
      if (a === 'close' || e.target === stage) close();
      else if (a === 'in') zoom(scale + 0.5);
      else if (a === 'out') zoom(scale - 0.5);
      else if (a === 'fit') zoom(1);
    });
    document.addEventListener('keydown', function (e) { if (!overlay.hidden && e.key === 'Escape') close(); });
  }

  function zoom(s) {
    scale = Math.min(4, Math.max(1, s));
    img.style.width = (scale * 100) + '%';
    img.style.maxWidth = scale === 1 ? '100%' : 'none';
    img.style.maxHeight = scale === 1 ? '100%' : 'none';
  }

  function open(src, alt) {
    if (!overlay) build();
    lastFocus = document.activeElement;
    img.src = src; img.alt = alt || '';
    zoom(1);
    overlay.hidden = false;
    document.documentElement.classList.add('lb-open');
    overlay.querySelector('.lb-close').focus();
  }
  function close() {
    overlay.hidden = true;
    document.documentElement.classList.remove('lb-open');
    if (lastFocus && lastFocus.focus) lastFocus.focus();
  }

  document.addEventListener('click', function (e) {
    var t = e.target.closest ? e.target.closest('img[data-zoom], [data-open-zoom]') : null;
    if (!t) return;
    if (t.tagName === 'IMG') { e.preventDefault(); open(t.currentSrc || t.src, t.alt); return; }
    var target = document.querySelector(t.getAttribute('data-open-zoom'));
    if (target) { e.preventDefault(); open(target.currentSrc || target.src, target.alt); }
  });
})();
