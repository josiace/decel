/* Passage d'un examen : sauvegarde automatique, compte à rebours, reprise après coupure. */
(function () {
  var form = document.getElementById('exam-form');
  if (!form) return;
  var url = form.getAttribute('data-autosave');
  var state = document.getElementById('save-state');
  var counter = document.getElementById('answered-count');
  var csrf = (form.querySelector('[name=csrfmiddlewaretoken]') || {}).value;
  var pending = {}, busy = false, submitting = false;

  function say(t) { if (state) state.textContent = t; }
  function recount() {
    var n = 0;
    form.querySelectorAll('.question').forEach(function (f) { if (f.querySelector('input[type=checkbox]:checked')) n++; });
    if (counter) counter.textContent = n;
  }
  function collect(fieldset) {
    var ids = [];
    fieldset.querySelectorAll('input[type=checkbox]:checked').forEach(function (c) { ids.push(parseInt(c.value, 10)); });
    return ids;
  }
  function flush() {
    if (busy || submitting) return;
    var keys = Object.keys(pending);
    if (!keys.length) return;
    var q = keys[0], choices = pending[q];
    busy = true;
    fetch(url, { method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf },
      body: JSON.stringify({ question: parseInt(q, 10), choices: choices }) })
      .then(function (r) { return r.json().then(function (j) { return { s: r.status, j: j }; }); })
      .then(function (res) {
        busy = false;
        if (res.j && res.j.ok) { if (pending[q] === choices) delete pending[q]; say(Object.keys(pending).length ? 'Sauvegarde…' : 'Enregistré ✓'); }
        else if (res.s === 409) { delete pending[q]; say(res.j.error || 'Impossible de sauvegarder'); }
        else { say('Nouvel essai…'); setTimeout(flush, 4000); return; }
        flush();
      })
      .catch(function () { busy = false; say('Hors ligne : sauvegarde dès que le réseau revient'); });
  }
  form.addEventListener('change', function (e) {
    var fs = e.target.closest('.question');
    if (!fs) return;
    pending[fs.getAttribute('data-question')] = collect(fs);
    recount(); say('Sauvegarde…'); flush();
  });
  window.addEventListener('online', flush);
  // La remise envoie l'état exact des cases : rien ne se perd, même hors ligne avant le clic.
  form.addEventListener('submit', function () { submitting = true; });

  /* Une question à la fois (sans JavaScript, toutes les questions restent affichées) */
  (function stepper() {
    var qs = [].slice.call(form.querySelectorAll('.question'));
    var wrap = document.getElementById('qprog-wrap'), nav = document.getElementById('qnav');
    var prev = document.getElementById('qprev'), next = document.getElementById('qnext'), sub = document.getElementById('qsubmit');
    var bar = document.getElementById('qprog-bar'), label = document.getElementById('qprog-label');
    if (qs.length < 2 || !wrap || !nav) return;
    var i = 0;
    document.documentElement.classList.add('exam-step');
    wrap.hidden = false; nav.hidden = false;
    function show(n) {
      i = Math.max(0, Math.min(qs.length - 1, n));
      qs.forEach(function (q, k) { q.hidden = k !== i; });
      label.textContent = 'Question ' + (i + 1) + ' / ' + qs.length;
      bar.style.width = ((i + 1) / qs.length * 100) + '%';
      wrap.querySelector('.qprog').setAttribute('aria-valuenow', i + 1);
      prev.disabled = i === 0;
      var last = i === qs.length - 1;
      next.hidden = last; sub.hidden = !last;
      window.scrollTo({ top: 0 });
    }
    prev.addEventListener('click', function () { show(i - 1); });
    next.addEventListener('click', function () { show(i + 1); });
    show(0);
  })();

  var timer = document.getElementById('timer');
  if (timer) {
    var end = new Date(timer.getAttribute('data-deadline')).getTime();
    (function tick() {
      var left = Math.max(0, Math.floor((end - Date.now()) / 1000));
      var m = Math.floor(left / 60), s = left % 60;
      timer.textContent = m + ':' + (s < 10 ? '0' : '') + s;
      var tt = document.getElementById('timer-top'); if (tt) tt.textContent = timer.textContent;
      if (left <= 0) { submitting = true; form.submit(); return; }
      setTimeout(tick, 1000);
    })();
  }
})();
