// Risk forecast view: the provenance graph explorer (provenance/viewer) for a sealed live run, with the forecaster's
// saved scores in its side panel. Replay of recorded evidence; the verifier outcome is an evaluation overlay only.
(() => {
  const $ = id => document.getElementById(id);
  const esc = s => String(s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  let loaded = false;

  function show() {
    const run = $('fcRun').value, model = $('fcModel').value;
    if (run) $('fcFrame').src = `/forecast/explorer?run=${encodeURIComponent(run)}&model=${encodeURIComponent(model)}`;
  }

  async function load() {
    if (loaded) return;
    const response = await fetch('/api/forecast');
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || 'Cannot load the saved forecasts.');
    loaded = true;
    const runs = data.runs.filter(r => r.log);
    $('fcRun').innerHTML = runs.map(r => `<option value="${esc(r.run_id)}">${esc(r.title)}</option>`).join('');
    $('fcModel').innerHTML = Object.entries(data.models).map(([k, m]) => `<option value="${esc(k)}">${esc(m.label)}</option>`).join('');
    $('fcSource').textContent = runs.length
      ? `${data.note} Scores: ${Object.values(data.models).map(m => m.source).join(', ')}.`
      : 'The event logs of the sealed runs are not on this machine (git-ignored data folder), so no graph can be replayed.';
    $('fcRun').onchange = show;
    $('fcModel').onchange = show;
    show();
  }

  const nav = document.querySelector('nav button[data-view="forecast"]');
  if (nav) nav.addEventListener('click', () => load().catch(e => { $('fcSource').textContent = e.message; }));
})();
