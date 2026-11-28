/**
 * DECEL — Lecteur PDF intégré (pdf.js hébergé localement, aucune dépendance à Internet).
 * Remplace les <iframe> de PDF par un lecteur qui marche aussi sur téléphone.
 * Si pdf.js ne peut pas lire le fichier, l'iframe d'origine est conservée (repli).
 */
(function () {
  'use strict';
  var BASE = '/static/js/vendor/pdfjs/';
  var loading = null;

  function loadPdfJs() {
    if (window.pdfjsLib) return Promise.resolve(window.pdfjsLib);
    if (loading) return loading;
    loading = new Promise(function (resolve, reject) {
      var s = document.createElement('script');
      s.src = BASE + 'pdf.min.js';
      s.onload = function () {
        window.pdfjsLib.GlobalWorkerOptions.workerSrc = BASE + 'pdf.worker.min.js';
        resolve(window.pdfjsLib);
      };
      s.onerror = reject;
      document.head.appendChild(s);
    });
    return loading;
  }
  window.decelPdfAssets = [BASE + 'pdf.min.js', BASE + 'pdf.worker.min.js'];

  function el(tag, cls, html) {
    var e = document.createElement(tag); if (cls) e.className = cls; if (html != null) e.innerHTML = html; return e;
  }

  function mount(wrapper) {
    var iframe = wrapper.querySelector('iframe');
    if (!iframe || wrapper.getAttribute('data-pdf-ready')) return;
    var src = (iframe.getAttribute('src') || '').split('#')[0];
    if (!src) return;
    wrapper.setAttribute('data-pdf-ready', '1');

    var box = el('div', 'pdfv');
    var bar = el('div', 'pdfv-bar');
    var info = el('span', 'pdfv-info', 'Chargement…');
    var btnOut = el('button', 'pdfv-btn', '−'); btnOut.type = 'button'; btnOut.setAttribute('aria-label', 'Réduire');
    var btnIn = el('button', 'pdfv-btn', '+'); btnIn.type = 'button'; btnIn.setAttribute('aria-label', 'Agrandir');
    var open = el('a', 'pdfv-btn pdfv-link', 'Ouvrir'); open.href = src; open.target = '_blank'; open.rel = 'noopener';
    bar.appendChild(info); bar.appendChild(btnOut); bar.appendChild(btnIn); bar.appendChild(open);
    var pagesBox = el('div', 'pdfv-pages');
    box.appendChild(bar); box.appendChild(pagesBox);

    loadPdfJs().then(function (pdfjs) {
      return pdfjs.getDocument({ url: src, withCredentials: true, disableRange: true, disableStream: true }).promise;
    }).then(function (pdf) {
      iframe.style.display = 'none';
      wrapper.style.height = 'auto';
      wrapper.appendChild(box);
      var zoom = 1, pages = [], total = pdf.numPages;
      var dpr = Math.min(window.devicePixelRatio || 1, 2);
      info.textContent = 'Page 1 / ' + total;

      function width() { return Math.max(240, pagesBox.clientWidth - 16); }

      function layout() {
        pagesBox.innerHTML = ''; pages = [];
        var chain = Promise.resolve();
        for (var n = 1; n <= total; n++) (function (num) {
          var holder = el('div', 'pdfv-page'); holder.setAttribute('data-n', num);
          holder.style.minHeight = '320px';
          pagesBox.appendChild(holder);
          var rec = { holder: holder, num: num, rendered: false };
          pages.push(rec);
          chain = chain.then(function () { return pdf.getPage(num); }).then(function (page) {
            var base = page.getViewport({ scale: 1 });
            var scale = (width() / base.width) * zoom;
            var vp = page.getViewport({ scale: scale });
            holder.style.width = Math.floor(vp.width) + 'px';
            holder.style.height = Math.floor(vp.height) + 'px';
            holder.style.minHeight = '';
            rec.page = page; rec.vp = vp;
            observer.observe(holder);
          });
        })(n);
      }

      function render(rec) {
        if (rec.rendered || !rec.page) return;
        rec.rendered = true;
        var canvas = document.createElement('canvas');
        canvas.width = Math.floor(rec.vp.width * dpr); canvas.height = Math.floor(rec.vp.height * dpr);
        canvas.style.width = Math.floor(rec.vp.width) + 'px'; canvas.style.height = Math.floor(rec.vp.height) + 'px';
        rec.holder.appendChild(canvas);
        rec.page.render({ canvasContext: canvas.getContext('2d'), viewport: rec.page.getViewport({ scale: rec.vp.scale * dpr }), transform: null }).promise.catch(function () {});
      }

      var observer = new IntersectionObserver(function (entries) {
        entries.forEach(function (e) {
          if (!e.isIntersecting) return;
          var n = parseInt(e.target.getAttribute('data-n'), 10);
          if (pages[n - 1]) render(pages[n - 1]);
        });
      }, { root: pagesBox, rootMargin: '300px 0px', threshold: 0.01 });

      function setZoom(z) { zoom = Math.min(3, Math.max(0.6, z)); observer.disconnect(); layout(); }
      function updateInfo() {
        var top = pagesBox.scrollTop + pagesBox.clientHeight / 3, cur = 1;
        for (var i = 0; i < pages.length; i++) { if (pages[i].holder.offsetTop <= top) cur = i + 1; else break; }
        info.textContent = 'Page ' + cur + ' / ' + total;
      }
      pagesBox.addEventListener('scroll', updateInfo, { passive: true });
      btnIn.addEventListener('click', function () { setZoom(zoom + 0.25); });
      btnOut.addEventListener('click', function () { setZoom(zoom - 0.25); });
      var t; window.addEventListener('resize', function () { clearTimeout(t); t = setTimeout(function () { setZoom(zoom); }, 250); });
      layout();
    }).catch(function () {
      // Repli : on garde l'iframe et on ajoute un lien d'ouverture
      wrapper.removeAttribute('data-pdf-ready');
      iframe.style.display = '';
      if (!wrapper.querySelector('.pdfv-fallback')) {
        var a = el('a', 'btn btn-sm btn-secondary pdfv-fallback', 'Ouvrir le PDF dans un nouvel onglet');
        a.href = src; a.target = '_blank'; a.rel = 'noopener';
        wrapper.parentNode.insertBefore(a, wrapper.nextSibling);
      }
    });
  }

  document.addEventListener('DOMContentLoaded', function () {
    document.querySelectorAll('.pdf-embed-wrapper').forEach(mount);
  });
})();
