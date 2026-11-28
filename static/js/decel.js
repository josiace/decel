/**
 * DECEL — Scripts UI globaux
 */
(function () {
  'use strict';

  function getCookie(name) {
    var match = document.cookie.match(new RegExp('(^| )' + name + '=([^;]+)'));
    return match ? decodeURIComponent(match[2]) : null;
  }

  window.getCookie = getCookie;

  window.toggleTheme = function () {
    var html = document.documentElement;
    var icon = document.getElementById('theme-icon');
    var next = html.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
    html.setAttribute('data-theme', next);
    localStorage.setItem('decel-theme', next);
    if (icon) {
      icon.className = next === 'dark' ? 'fas fa-sun' : 'fas fa-moon';
    }
  };

  document.addEventListener('DOMContentLoaded', function () {
    var saved = localStorage.getItem('decel-theme');
    var icon = document.getElementById('theme-icon');
    if (saved !== 'light') {
      document.documentElement.setAttribute('data-theme', 'dark');
      if (icon) icon.className = 'fas fa-sun';
    }

    // Formulaires de contenu / d'examen : la liste des chapitres suit la matière et la classe choisies
    var chapterList = document.getElementById('chapters');
    var subjectSel = document.getElementById('id_subject');
    var gradeSel = document.getElementById('id_grade_level');
    if (chapterList && chapterList.dataset.chaptersUrl && subjectSel && gradeSel) {
      var refreshChapters = function () {
        var url = chapterList.dataset.chaptersUrl + '?matiere=' + encodeURIComponent(subjectSel.value) + '&classe=' + encodeURIComponent(gradeSel.value);
        fetch(url, { credentials: 'same-origin' }).then(function (r) { return r.ok ? r.json() : null; }).then(function (data) {
          if (!data) return;
          chapterList.textContent = '';
          data.chapters.forEach(function (name) { var o = document.createElement('option'); o.value = name; chapterList.appendChild(o); });
        }).catch(function () {});
      };
      subjectSel.addEventListener('change', refreshChapters);
      gradeSel.addEventListener('change', refreshChapters);
    }

    var trackUrl = document.body.dataset.trackClick;
    if (trackUrl) {
      document.addEventListener('click', function (event) {
        var el = event.target.closest('a, button, input[type="submit"], [onclick]');
        if (!el) return;
        fetch(trackUrl, {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': getCookie('csrftoken')
          },
          body: JSON.stringify({
            page_url: window.location.pathname,
            element_id: el.id || '',
            element_class: el.className || '',
            element_tag: el.tagName.toLowerCase(),
            element_text: (el.textContent || '').trim().substring(0, 255),
            href: el.href || '',
            x: event.clientX,
            y: event.clientY
          })
        }).catch(function () {});
      });
    }

    var sessionEndUrl = document.body.dataset.trackSessionEnd;
    if (sessionEndUrl) {
      window.addEventListener('beforeunload', function () {
        navigator.sendBeacon(sessionEndUrl, JSON.stringify({}));
      });
    }
  });

  // Vidéos YouTube : rien n'est chargé tant que l'élève n'a pas cliqué (économise ses données)
  document.querySelectorAll('.video-box').forEach(function (box) {
    var link = box.querySelector('.video-play');
    if (!link) return;
    link.addEventListener('click', function (e) {
      e.preventDefault();
      var f = document.createElement('iframe');
      f.src = box.getAttribute('data-embed');
      f.title = box.getAttribute('data-title') || 'Vidéo';
      f.allow = 'accelerometer; autoplay; encrypted-media; gyroscope; picture-in-picture; fullscreen';
      f.setAttribute('allowfullscreen', '');
      f.setAttribute('referrerpolicy', 'strict-origin-when-cross-origin');
      box.innerHTML = '';
      box.appendChild(f);
    });
  });
})();
