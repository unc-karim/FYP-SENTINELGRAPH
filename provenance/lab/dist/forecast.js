// The host owns the replay controls. The explorer owns the action cursor, graph and forecast evidence.
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const frame = $('fcFrame');
  const points = {f1: 'F1 operating point', fpr1: '1% FPR target', fpr5: '5% FPR target', fpr10: '10% FPR target'};
  const settings = {model: 'F10', horizon: 3, point: 'f1', order: 'score', advanced: false,
    compare: false, presentation: false, nodeStyle: 'glass'};
  const scrubber = $('scrubber'), opener = $('open-forecasts'), indicator = $('forecast-indicator');
  let data, run, preset, ready = false, requestedPosition = null;

  function send(type, payload) {
    if (ready) frame.contentWindow.postMessage({type, run: run.run_id, ...payload}, location.origin);
  }
  function sync() {
    send('sg-forecast-settings', {settings: {...settings, availableHorizons: run?.available[settings.model] ?? []}});
  }

  function control(name, value) {
    requestedPosition = name === 'seek' ? value : null;
    send('sg-forecast-control', {control: name, value});
  }

  function drawReplay(replay) {
    $('replay-controls').hidden = false;
    $('action-title').textContent = replay.title;
    $('action-description').textContent = replay.description;
    $('timeline-count').textContent = replay.count;
    scrubber.max = replay.end;
    // An acknowledgement from a previous slider input should not move the thumb backwards.
    if (requestedPosition === null || requestedPosition === replay.position || requestedPosition > replay.end) {
      scrubber.value = replay.position;
      requestedPosition = null;
    }
    scrubber.setAttribute('aria-label', replay.label);
    scrubber.setAttribute('aria-valuetext', replay.valueText);
    $('step-prev').disabled = replay.position === 0;
    $('step-next').disabled = replay.position >= replay.end;
    $('play').disabled = !replay.end;
    $('play').textContent = replay.playing ? 'Pause' : 'Play';
    $('play').setAttribute('aria-label', replay.playing ? 'Pause timeline' : 'Play timeline');
    $('event-mode').hidden = !settings.advanced || settings.presentation || !replay.canUseEvents;
    $('event-mode').setAttribute('aria-pressed', replay.events);
    opener.disabled = false;
    opener.setAttribute('aria-expanded', replay.forecastVisible);
    const warnings = replay.above > 0 ? replay.above + ' above threshold' : '';
    indicator.textContent = warnings ? replay.above + (replay.above === 1 ? ' warning' : ' warnings') : '';
    indicator.hidden = !warnings;
    const windowLabel = settings.horizon === 1 ? 'Next action' : 'Next ' + settings.horizon + ' actions';
    opener.title = warnings ? windowLabel + ', ' + warnings : windowLabel;
    opener.setAttribute('aria-label', warnings ? 'Forecasts, ' + warnings : 'Forecasts');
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
    $('model-meta').hidden = Boolean(available.length);
    $('model-meta').textContent = available.length ? '' : 'No saved predictions for this recording';
    const operating = model.operating?.[settings.horizon] ?? {};
    $('operating').replaceChildren(...Object.keys(points).filter(key => key in operating).map(key => new Option(points[key], key)));
    $('operating').value = settings.point;
    $('operating').disabled = !Object.keys(operating).length;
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
      ['Completed actions', run.steps],
      ['Configuration', settings.model],
      ['Model status', model.release],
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
    if (changed) {
      ready = false;
      requestedPosition = null;
      $('replay-controls').hidden = true;
      opener.disabled = true;
      opener.setAttribute('aria-expanded', 'false');
      opener.setAttribute('aria-label', 'Forecasts');
      opener.title = '';
      indicator.hidden = true;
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
    send('sg-forecast-example', {example: preset});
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
    } else if (ready && event.data.type === 'sg-forecast-state' && event.data.replay) {
      drawReplay(event.data.replay);
      if (event.data.focusForecast && !settings.presentation) opener.focus();
    } else if (ready && event.data.type === 'sg-forecast-horizon' &&
      (run.available[settings.model] ?? []).includes(event.data.horizon)) {
      settings.horizon = event.data.horizon;
      updateControls();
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
  for (const [id, action] of Object.entries({
    'step-prev': 'previous', play: 'play', 'step-next': 'next', 'event-mode': 'events',
    'open-forecasts': 'forecasts',
  })) $(id).addEventListener('click', () => control(action));
  scrubber.addEventListener('input', () => control('seek', scrubber.valueAsNumber));

  const rail = $('replay-rail'), separator = $('rail-resize');
  let railDrag = null;

  function railLimits() {
    const style = getComputedStyle(document.body);
    const size = name => parseFloat(style.getPropertyValue(name));
    const min = size('--rail-min');
    const max = Math.min(size('--rail-max'), document.body.clientWidth - size('--workspace-min') - size('--splitter-size'));
    return {min, max};
  }

  function reportRailWidth(width, {min, max}) {
    separator.setAttribute('aria-valuemin', min);
    separator.setAttribute('aria-valuemax', max);
    separator.setAttribute('aria-valuenow', width);
    separator.setAttribute('aria-valuetext', width + ' pixels');
  }

  function updateRailWidth() {
    if (separator.getClientRects().length) reportRailWidth(Math.round(rail.getBoundingClientRect().width), railLimits());
  }

  function setRailWidth(width) {
    const limits = railLimits();
    const next = Math.max(limits.min, Math.min(limits.max, Math.round(width)));
    document.body.style.setProperty('--rail-width', next + 'px');
    reportRailWidth(next, limits);
  }

  separator.addEventListener('pointerdown', event => {
    if (!event.isPrimary || event.button !== 0) return;
    event.preventDefault();
    separator.focus();
    separator.setPointerCapture(event.pointerId);
    railDrag = {id: event.pointerId, x: event.clientX, width: rail.getBoundingClientRect().width};
    document.body.classList.add('rail-resizing');
  });
  separator.addEventListener('pointermove', event => {
    if (railDrag?.id === event.pointerId && separator.getClientRects().length) {
      setRailWidth(railDrag.width + event.clientX - railDrag.x);
    }
  });
  function endRailDrag(event) {
    if (railDrag?.id !== event.pointerId) return;
    railDrag = null;
    document.body.classList.remove('rail-resizing');
  }
  for (const event of ['pointerup', 'pointercancel', 'lostpointercapture']) separator.addEventListener(event, endRailDrag);
  separator.addEventListener('keydown', event => {
    if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
    event.preventDefault();
    const {min, max} = railLimits();
    const current = rail.getBoundingClientRect().width;
    const step = event.shiftKey ? 40 : 16;
    const widths = {ArrowLeft: current - step, ArrowRight: current + step, Home: min, End: max};
    setRailWidth(widths[event.key]);
  });
  window.addEventListener('resize', updateRailWidth);
  updateRailWidth();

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
  $('node-style').addEventListener('change', () => {
    settings.nodeStyle = $('node-style').value;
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
    updateRailWidth();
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
