/* Graphiques des analyses. Les données arrivent via json_script (aucun appel réseau). */
(function () {
  var el = document.getElementById('insights-data');
  if (!el || typeof Chart === 'undefined') return;
  var d = JSON.parse(el.textContent);
  var css = getComputedStyle(document.documentElement);
  function v(name, fallback) { return (css.getPropertyValue(name) || '').trim() || fallback; }
  // couleurs du thème (clair ou sombre), pour que les graphiques restent lisibles sur le fond
  var ACCENT = v('--accent-color', '#3A6FEA'), WARN = v('--warning', '#B45309');
  var TEXT = v('--text-secondary', '#566190'), GRID = v('--border-light', '#DCE2F5');
  Chart.defaults.color = TEXT;
  Chart.defaults.borderColor = GRID;
  Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
  var common = { responsive: true, maintainAspectRatio: false, animation: false };
  function bar(id, labels, values) {
    var c = document.getElementById(id); if (!c) return;
    new Chart(c, { type: 'bar', data: { labels: labels, datasets: [{ data: values,
      backgroundColor: values.map(function (x) { return x < d.weakBelow ? WARN : ACCENT; }), borderRadius: 6 }] },
      options: Object.assign({ indexAxis: 'y', plugins: { legend: { display: false } },
        scales: { x: { min: 0, max: 100, ticks: { callback: function (v) { return v + ' %'; } } } } }, common) });
  }
  var t = document.getElementById('chart-trend');
  if (t) new Chart(t, { type: 'line', data: { labels: d.trend.map(function (p) { return p.date; }),
    datasets: [{ data: d.trend.map(function (p) { return p.pct; }), borderColor: ACCENT, backgroundColor: ACCENT, tension: .25, pointRadius: 3 }] },
    options: Object.assign({ plugins: { legend: { display: false }, tooltip: { callbacks: {
      label: function (i) { var p = d.trend[i.dataIndex]; return p.pct + ' % — ' + p.subject + ' : ' + p.exam; } } } },
      scales: { y: { min: 0, max: 100, ticks: { callback: function (v) { return v + ' %'; } } } } }, common) });
  bar('chart-subjects', d.subjects.map(function (s) { return s.subject; }), d.subjects.map(function (s) { return s.pct; }));
  bar('chart-chapters', d.chapters.map(function (c) { return c.chapter; }), d.chapters.map(function (c) { return c.pct; }));
})();
