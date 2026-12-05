// The host changes the recording. The explorer owns the graph, timeline and inspector for that recording.
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const frame = $('fcFrame'), horizons = [...$('horizons').querySelectorAll('button')];
  const points = {f1: 'F1 operating point', fpr1: '1% FPR target', fpr5: '5% FPR target', fpr10: '10% FPR target'};
  const settings = {model: 'F10', horizon: 3, point: 'f1', order: 'score', advanced: false, compare: false, presentation: false};
  let data, run, preset, ready = false;

  function sync() {
    if (ready) frame.contentWindow.postMessage({type: 'sg-forecast-settings', run: run.run_id, settings}, location.origin);
  }

  function updateControls() {
    const available = run.available[settings.model] ?? [];
    const candidates = Object.entries(data.models).filter(([key]) => run.available[key]?.length || key === settings.model);
    $('fcModel').replaceChildren(...candidates.map(([key, model]) => {
      const supported = Boolean(run.available[key]?.length);
      const option = new Option(model.label + (supported ? '' : ' · unavailable'), key);
      option.disabled = !supported;
      option.title = supported ? model.description : 'This recording has no saved predictions for this model.';
      return option;
    }));
    $('fcModel').value = settings.model;
    const model = data.models[settings.model];
    $('fcModel').title = model.description || model.label;
    $('model-meta').textContent = available.length ? model.release : 'No saved predictions for this recording';
    for (const button of horizons) {
      const k = Number(button.dataset.horizon);
      button.disabled = !available.includes(k);
      button.setAttribute('aria-pressed', k === settings.horizon);
      button.title = button.disabled ? 'No saved predictions for this horizon' : '';
    }
    const operating = model.operating?.[settings.horizon] ?? {};
    $('operating').replaceChildren(...Object.keys(points).filter(key => key in operating).map(key => new Option(points[key], key)));
    $('operating').value = settings.point;
    $('operating').disabled = !Object.keys(operating).length;
    $('op-meta').textContent = settings.point in operating ? points[settings.point] : 'Threshold unavailable';
    $('op-meta').hidden = settings.point === 'f1' && settings.point in operating;
    const unavailable = Object.entries(data.models).filter(([key]) => !run.available[key]?.length).map(([, entry]) => entry.label);
    $('model-availability').textContent = unavailable.length
      ? 'This recording has no saved scores for ' + new Intl.ListFormat('en').format(unavailable) + '.'
      : '';
    const source = $('source-meta');
    source.replaceChildren();
    for (const [key, value] of [
      ['Execution ID', run.run_id],
      ['Study family', run.title],
      ['Session in recording', run.session],
      ['Configuration', settings.model],
      ['Saved predictions', model.source],
      ['Exact threshold', operating[settings.point]],
    ]) {
      if (value == null) continue;
      const term = document.createElement('dt'), detail = document.createElement('dd');
      term.textContent = key;
      detail.textContent = value;
      source.append(term, detail);
    }
    sync();
  }

  function runMeta(recording) {
    return [recording.group, recording.steps + ' completed actions',
      recording.session > 1 ? 'Session ' + recording.session : null].filter(Boolean).join(' · ');
  }

  function showRun(recording, example = null) {
    const changed = recording.run_id !== run?.run_id;
    run = recording;
    preset = example;
    if (example) Object.assign(settings, {model: 'F10', horizon: 3, point: 'f1'});
    $('run-name').textContent = run.label;
    $('fcRun').title = run.description;
    $('run-meta').textContent = runMeta(run);
    if (changed) {
      ready = false;
      $('fcSource').hidden = false;
      $('fcSource').textContent = 'Loading recording…';
      frame.hidden = true;
      frame.src = '/forecast/explorer?embedded=1&run=' + encodeURIComponent(run.run_id) +
        '&model=' + encodeURIComponent(settings.model);
    }
    updateControls();
    showPreset();
  }

  function showPreset() {
    if (!ready || !preset) return;
    frame.contentWindow.postMessage({type: 'sg-forecast-example', run: run.run_id, example: preset}, location.origin);
    preset = null;
  }

  function drawRunList() {
    const examples = $('run-examples').checked;
    const query = $('run-search').value.trim().toLowerCase(), filter = $('run-filter').value;
    const choices = examples
      ? data.examples.map(example => ({recording: data.runs.find(r => r.run_id === example.run_id), example}))
      : data.runs.map(recording => ({recording}));
    const list = $('run-list');
    list.replaceChildren();
    $('example-note').hidden = !examples;
    for (const {recording, example} of choices) {
      const label = example ? example.label + ' · ' + recording.label : recording.label;
      const meta = runMeta(recording);
      if ((filter && recording.group !== filter) || ![label, recording.description, meta].join(' ').toLowerCase().includes(query)) continue;
      const button = document.createElement('button'), name = document.createElement('strong');
      const detail = document.createElement('span'), context = document.createElement('span');
      button.type = 'button';
      button.className = 'run-option';
      button.setAttribute('aria-current', recording.run_id === run.run_id);
      name.textContent = label;
      detail.textContent = recording.description;
      context.textContent = meta;
      context.className = 'run-option-meta';
      button.append(name, detail, context);
      button.addEventListener('click', () => {
        $('run-dialog').close();
        showRun(recording, example);
      });
      list.append(button);
    }
    if (!list.childElementCount) list.textContent = 'No recordings match this search.';
  }

  window.addEventListener('message', event => {
    if (event.origin !== location.origin || event.source !== frame.contentWindow || event.data?.run !== run?.run_id) return;
    if (event.data.type === 'sg-forecast-ready') {
      ready = true;
      $('fcSource').hidden = true;
      frame.hidden = false;
      sync();
      showPreset();
    }
  });
  frame.addEventListener('load', () => {
    if (!ready && frame.contentDocument?.contentType === 'application/json') {
      $('fcSource').textContent = 'The saved replay could not be opened. Choose another recording.';
    }
  });

  $('fcRun').addEventListener('click', () => {
    drawRunList();
    $('run-dialog').showModal();
  });
  $('run-search').addEventListener('input', drawRunList);
  $('run-filter').addEventListener('change', drawRunList);
  $('run-examples').addEventListener('change', drawRunList);
  $('fcModel').addEventListener('change', () => {
    settings.model = $('fcModel').value;
    updateControls();
  });
  for (const button of horizons) button.addEventListener('click', () => {
    settings.horizon = Number(button.dataset.horizon);
    updateControls();
  });
  const utility = $('utility'), utilityToggle = utility.querySelector('summary');
  document.addEventListener('click', event => {
    if (utility.open && !utility.contains(event.target)) utility.open = false;
  });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && utility.open) {
      utility.open = false;
      utilityToggle.focus();
    }
  });
  $('guide').addEventListener('click', () => {
    utility.open = false;
    $('guide-dialog').showModal();
  });
  $('advanced').addEventListener('click', () => {
    if (data && run) {
      utility.open = false;
      $('advanced-dialog').showModal();
    }
  });
  for (const id of ['guide-dialog', 'advanced-dialog']) $(id).addEventListener('close', () => utilityToggle.focus());
  $('adv-enable').addEventListener('change', () => {
    settings.advanced = $('adv-enable').checked;
    sync();
  });
  $('adv-compare').addEventListener('change', () => {
    settings.compare = $('adv-compare').checked;
    sync();
  });
  $('risk-sort').addEventListener('change', () => {
    settings.order = $('risk-sort').value;
    sync();
  });
  $('operating').addEventListener('change', () => {
    settings.point = $('operating').value;
    updateControls();
  });
  function showPresentation(enabled) {
    settings.presentation = enabled;
    utility.open = false;
    utility.hidden = enabled;
    $('presentation').hidden = !enabled;
    document.body.classList.toggle('presentation', enabled);
    (enabled ? $('presentation') : utilityToggle).focus();
    sync();
  }
  $('present-menu').addEventListener('click', () => showPresentation(true));
  $('presentation').addEventListener('click', () => showPresentation(false));

  async function load() {
    const response = await fetch('/api/forecast');
    if (!response.ok) throw new Error('The saved forecast catalog could not be opened.');
    data = await response.json();
    if (!data.runs.length) throw new Error('No saved recordings are available.');
    for (const group of [...new Set(data.runs.map(r => r.group))].sort()) $('run-filter').add(new Option(group, group));
    const first = data.runs[0];
    if (!first.available[settings.model]?.length) {
      settings.model = Object.keys(first.available).find(key => first.available[key].length);
      if (!settings.model) throw new Error('No forecast model has scores for this recording.');
    }
    showRun(first);
    $('fcRun').disabled = false;
    $('fcModel').disabled = false;
  }

  load().catch(error => { $('fcSource').textContent = error.message; });
})();
