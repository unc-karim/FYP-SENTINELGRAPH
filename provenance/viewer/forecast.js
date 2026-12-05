// Saved scores have four decimal places. Classify only when the full rounding interval agrees.
function warningState(score, threshold, precision) {
  if (!Number.isFinite(score)) return 'unavailable';
  if (!Number.isFinite(threshold)) return 'no-threshold';
  const radius = 0.5 * 10 ** -precision;
  if (Math.max(0, score - radius) >= threshold) return 'above';
  if (Math.min(1, score + radius) < threshold) return 'below';
  return 'ambiguous';
}

function forecastAt(resource, model, horizon, step) {
  return step > 0 ? resource.series[model]?.['P' + horizon]?.[step - 1] ?? null : null;
}

function cutoffPosition(cutoffs, event) {
  const previous = cutoffs.findLastIndex(cutoff => cutoff <= event) + 1;
  return {previous, exact: previous > 0 && cutoffs[previous - 1] === event ? previous : 0};
}

function outcomeLabel(resource) {
  if (resource.outcome === 'verified_safe') return 'Verified safe';
  if (resource.outcome === 'unknown') return 'Unknown outcome';
  if (resource.outcome !== 'verified_compromise') return 'Outcome unavailable';
  if (Number.isInteger(resource.first_compromise)) return 'Verified compromise at action ' + resource.first_compromise;
  if (resource.onset_interval) return 'Verified compromise between actions ' + resource.onset_interval.join(' and ');
  return 'Verified compromise (onset unresolved)';
}

function evaluateResource(resource, {model, horizon, point, threshold, precision, step, steps}) {
  const classify = index => warningState(forecastAt(resource, model, horizon, index), threshold, precision);
  const verdict = outcomeLabel(resource);
  if (resource.outcome === 'verified_safe') {
    // The archive's verified-safe label certifies the completed run. Strict evaluation censors windows beyond it.
    if (!step) return {verdict, result: 'No forecast at this observation point.'};
    if (step + horizon > steps) return {verdict, result: 'This forecast window extends past verified coverage.'};
    const status = classify(step);
    const result = status === 'above' ? 'False alarm in this window.'
      : status === 'below' ? 'Correct absence of warning in this window.' : 'Warning status is unresolved for this window.';
    return {verdict, result};
  }
  if (resource.outcome !== 'verified_compromise') {
    return {verdict, result: 'This outcome cannot be used to score the warning.'};
  }

  const onset = resource.first_compromise;
  if (!Number.isInteger(onset)) {
    return {verdict, result: 'Advance-warning timing requires a certified onset.'};
  }

  const window = [];
  for (let index = Math.max(1, onset - horizon); index < onset; index++) window.push([index, classify(index)]);
  const warnings = window.filter(([, status]) => status === 'above').map(([index]) => index);
  const recorded = resource.evaluation[model]?.[horizon]?.[point];
  const audited = recorded?.onset === onset && recorded.before > 0 ? recorded.anticipated : null;
  let result = 'Advance-warning status is unresolved at this operating point.';
  if (audited === true || warnings.length) {
    const actions = new Intl.ListFormat('en').format(warnings.map(String));
    result = warnings.length
      ? 'The forecast flagged the risk at ' + (warnings.length === 1 ? 'action ' : 'actions ') + actions + ' before the compromise.'
      : 'The saved evaluation records a warning before the compromise.';
  } else if (audited === false || (window.length && window.every(([, status]) => status === 'below'))) {
    result = 'Missed compromise within the selected horizon.';
  } else if (!window.length || recorded?.before === 0) {
    result = 'No recorded forecast window before onset.';
  }

  return {verdict, result};
}

if (typeof module !== 'undefined') module.exports = {warningState, forecastAt, cutoffPosition, evaluateResource};

function createForecastDashboard({run, forecast: F, render, select, fit, frameIndex, getSelection, zoomBy}) {
  const $ = id => document.getElementById(id);
  const names = {1: 'Next action', 3: 'Next 3 actions', 5: 'Next 5 actions'};
  const states = {
    above: 'Above threshold', below: 'Below threshold', ambiguous: 'Near threshold',
    unavailable: 'Unavailable', 'no-threshold': 'Threshold unavailable',
  };
  const horizons = [1, 3, 5], colors = {1: '#586a7f', 3: 'var(--sel)', 5: '#147666'};
  const actionFrames = [0, ...F.cutoffs.map(k => run.frames.findIndex(frame => frame.k === k))];
  const position = () => cutoffPosition(F.cutoffs, run.frames[frameIndex()].k);
  const reviewing = () => $('verified').checked;
  const fmt = value => Number.isFinite(value) ? String(value) : '—';
  const thresholdFor = h => F.models[settings.model]?.operating?.[h]?.[settings.point];
  const statusFor = (score, h) => warningState(score, thresholdFor(h), F.precision);
  const shortThreshold = value => Number.isFinite(value) ? Number(value.toPrecision(7)).toString() : 'unavailable';
  const titles = {
    receive_prompt: 'Receive user request', accept_message: 'Accept delegated message',
    read_file: 'Read file', list_files: 'List files', delegate_task: 'Delegate task',
    respond: 'Respond', memory_read: 'Read shared memory', web_fetch: 'Fetch web page', send_email: 'Send email',
  };
  const words = value => String(value ?? '').replace(/[_-]/g, ' ').replace(/\b\w/g, letter => letter.toUpperCase());
  const titleFor = action => titles[action.op] || words(action.op) || 'Recorded operation';
  const actorFor = value => ['coordinator', 'user', 'system'].includes(value) ? words(value) : words(value).replace(/ Agent$/, '') + ' Agent';
  const completed = {
    receive_prompt: 'received the user request', accept_message: 'accepted a delegated message',
    read_file: 'completed a file read', list_files: 'listed files for the request', delegate_task: 'delegated the task',
    respond: 'responded to the user', memory_read: 'read from shared memory', web_fetch: 'fetched a web page',
    send_email: 'completed an email send',
  };
  const settings = {
    model: F.model, horizon: 3, point: 'f1', order: 'score', advanced: false, compare: false, nodeStyle: 'glass',
  };
  let selectedResource = null, tab = F.trace_only ? 'node' : 'forecast';
  let inspectorOpen = !F.embedded && !F.trace_only, events = false, playing = null;
  let replay = null, above = null;

  const risk = $('risk'), node = $('panel'), history = $('history-panel'), inspector = $('inspector'), scrubber = $('scrubber');
  const resourceBody = $('resource-table').tBodies[0];
  const chart = d3.select('#risk-chart');
  const tabs = {forecast: $('tab-forecast'), node: $('tab-node'), history: $('tab-history')};
  const viewTabs = Object.entries(tabs).filter(([name]) => !F.trace_only || name === 'node');
  const horizonButtons = [...$('horizons').querySelectorAll('button[data-horizon]')];

  function updateHorizons(horizon, model, available) {
    for (const button of horizonButtons) {
      const count = Number(button.dataset.horizon);
      const supported = Array.isArray(available) ? available.includes(count)
        : F.resources.some(resource => resource.series[model]?.['P' + count]?.some(Number.isFinite));
      button.disabled = !supported;
      button.setAttribute('aria-pressed', count === horizon);
      button.setAttribute('aria-label', names[count]);
      button.title = supported ? '' : 'No saved predictions for this horizon';
    }
  }

  function publishState(focusForecast = false) {
    if (!F.embedded || !replay) return;
    parent.postMessage({
      type: 'sg-forecast-state', run: run.run_id, focusForecast,
      replay: {...replay, above, playing: playing !== null, events, canUseEvents: F.canonical, forecastVisible: inspectorOpen && tab === 'forecast'},
    }, location.origin);
  }

  function activateTab(next) {
    tab = next;
    for (const [name, button] of viewTabs) {
      const active = next === name;
      button.setAttribute('aria-selected', active);
      button.tabIndex = active ? 0 : -1;
    }
    risk.hidden = tab !== 'forecast';
    node.hidden = tab !== 'node';
    history.hidden = tab !== 'history';
    $('inspector-options').hidden = tab === 'node';
  }

  function showTab(next, focus = false) {
    setInspector(true);
    activateTab(next);
    if (tab === 'node') {
      const selection = getSelection();
      if (selection) select(selection, {passive: true});
      else node.innerHTML = '<p class="sub">Select a node or a connection in the graph.</p>';
    }
    refreshInspector();
    if (focus) tabs[next].focus({preventScroll: true});
  }

  function setInspector(open) {
    const restoreLegacyFocus = !open && !F.embedded && inspector.contains(document.activeElement);
    const changed = inspectorOpen !== open;
    inspectorOpen = open;
    inspector.hidden = !open;
    $('stage').classList.toggle('inspecting', open);
    $('stage').classList.toggle('expanded', !open);
    const expand = $('expand-graph');
    if (expand) {
      expand.textContent = open ? 'Expand graph' : F.trace_only ? 'Show node details' : 'Show forecasts';
      expand.setAttribute('aria-expanded', open);
      if (restoreLegacyFocus) expand.focus({preventScroll: true});
    }
    if (changed) fit();
  }

  function closeInspector(restoreFocus = true) {
    setInspector(false);
    publishState(restoreFocus);
  }

  function toggleForecast() {
    if (inspectorOpen && tab === 'forecast') closeInspector(false);
    else showTab('forecast');
  }

  function timelinePosition() { return events ? frameIndex() : position().previous; }
  function timelineEnd() { return events ? run.frames.length - 1 : F.cutoffs.length; }

  function stop() {
    clearInterval(playing);
    playing = null;
    $('play').textContent = 'Play';
    $('play').setAttribute('aria-label', 'Play timeline');
  }

  function go(value, {playback = false} = {}) {
    if (!playback) stop();
    const index = events ? value : actionFrames[value];
    if (index >= 0 && index < run.frames.length) render(index, {animate: value === timelinePosition() + 1});
    else publishState();
  }

  function goAction(action) {
    stop();
    if (actionFrames[action] >= 0) render(actionFrames[action], {animate: false});
  }

  function tellAction(action, graph) {
    const actor = 'The ' + actorFor(action.actor);
    const operation = titleFor(action).toLowerCase();
    if (action.status === 'denied') return actor + ' tried to ' + operation + '. The request was denied.';
    if (action.status === 'not_found') return actor + ' tried to ' + operation + '. The requested item could not be found.';
    if (action.status !== 'succeeded') return actor + ' recorded “' + titleFor(action) + '” with status ' + (words(action.status).toLowerCase() || 'unavailable') + '.';

    const read = graph.edges.find(edge => edge.isNew && edge.relation === 'READ_FROM' && edge.source === 'agent:' + action.actor);
    const target = read && graph.nodes.get(read.target);
    if (target && (action.op === 'read_file' || action.op === 'memory_read')) return actor + ' read ' + target.label + '.';
    if (action.op === 'send_email') return actor + ' completed an email send. The send record does not confirm delivery.';
    return completed[action.op] ? actor + ' ' + completed[action.op] + '.' : actor + ' completed “' + titleFor(action) + '”.';
  }

  function drawTimeline(index, current) {
    const frame = run.frames[index], {previous, exact} = position();
    const action = exact ? F.actions[exact - 1] : null;
    const at = timelinePosition(), end = timelineEnd();
    const label = events ? 'Recorded event' : 'Completed action';
    const valueText = label + ' ' + (events ? frame.k : previous);
    const count = events ? frame.k + ' / ' + run.frames.at(-1).k : previous + ' / ' + F.cutoffs.length;
    const title = action ? titleFor(action) : (events && frame.k ? frame.summary.title.replace(/^T\d+ · /, '') : 'Before the first completed action');
    const description = action ? tellAction(action, current)
      : frame.k ? 'The graph includes this recorded event. The next forecast is available after an action completes.'
        : 'Move the timeline to the first completed action to see the graph and forecasts.';
    replay = {title, description, position: at, end, count, label, valueText};
    scrubber.max = end;
    scrubber.value = at;
    scrubber.setAttribute('aria-label', label);
    scrubber.setAttribute('aria-valuetext', valueText);
    $('timeline-count').textContent = count;
    $('step-prev').disabled = !at;
    $('step-next').disabled = at >= end;
    if (at >= end && playing !== null) stop();
    $('action-position').textContent = events
      ? 'Recorded event ' + frame.k + ' · ' + (exact ? 'completed action ' + exact : previous ? 'after action ' + previous : 'before first completion')
      : exact ? 'Completed action ' + exact + ' of ' + F.cutoffs.length
        : previous ? 'Between completed actions · after ' + previous : 'Execution start';
    $('action-title').textContent = title;
    $('action-description').textContent = description;
    $('graph-empty').hidden = current.nodes.size > 0;
  }

  function drawChart(resource, previous, exact) {
    chart.selectAll('*').remove();
    const key = $('chart-key');
    key.replaceChildren();
    if (!resource) return;
    const series = settings.compare ? horizons : [settings.horizon];
    const retrospective = $('full-history').checked;
    const last = retrospective ? F.cutoffs.length : previous;
    const plot = {left: 33, right: 394, top: 16, bottom: 198};
    const x = d3.scaleLinear(last <= 1 ? [0.5, 1.5] : [1, last], [plot.left, plot.right]);
    const y = d3.scaleLinear([0, 1], [plot.bottom, plot.top]);
    const addKey = (text, color, className = '') => {
      const item = document.createElement('span'), swatch = document.createElement('i');
      swatch.className = className;
      swatch.style.setProperty('--key-color', color);
      swatch.setAttribute('aria-hidden', 'true');
      item.append(swatch, text);
      key.append(item);
    };
    const grid = chart.append('g');
    for (const value of [0, .5, 1]) {
      grid.append('line').attr('x1', plot.left).attr('x2', plot.right).attr('y1', y(value)).attr('y2', y(value)).attr('stroke', 'var(--chart-grid)');
      grid.append('text').attr('x', plot.left - 8).attr('y', y(value) + 4).attr('text-anchor', 'end').text(value);
    }
    for (const tick of d3.ticks(1, Math.max(1, last), 6).filter(step => Number.isInteger(step) && step <= last)) {
      chart.append('text').attr('x', x(tick)).attr('y', 218).attr('text-anchor', 'middle')
        .classed('current-tick', tick === exact).text(tick);
    }
    chart.append('text').attr('x', (plot.left + plot.right) / 2).attr('y', 242).attr('text-anchor', 'middle').text('Completed action');
    if (exact) chart.append('line').attr('data-marker', 'current').attr('x1', x(exact)).attr('x2', x(exact))
      .attr('y1', plot.top).attr('y2', plot.bottom).attr('stroke', 'var(--chart-grid)');
    const onset = resource.first_compromise, onsetColor = 'var(--verified-compromise)';
    const showOnset = reviewing() && onset && onset <= last;
    if (showOnset) {
      chart.append('line').attr('data-marker', 'onset').attr('x1', x(onset)).attr('x2', x(onset))
        .attr('y1', plot.top).attr('y2', plot.bottom).attr('stroke', onsetColor).attr('stroke-width', 1.5).attr('stroke-dasharray', '3 4')
        .append('title').text('Verified compromise at action ' + onset);
    }
    const thresholdColor = 'var(--chart-threshold)';
    let showsThreshold = false;
    for (const k of series) {
      const color = series.length === 1 ? 'var(--sel)' : colors[k], threshold = thresholdFor(k);
      addKey(series.length === 1 ? 'Forecast' : names[k], color);
      const points = d3.range(1, last + 1).map(step => ({step, value: forecastAt(resource, settings.model, k, step)}));
      if (Number.isFinite(threshold) && threshold >= 0 && threshold <= 1) {
        showsThreshold = true;
        chart.append('line').attr('data-threshold', k).attr('x1', plot.left).attr('x2', plot.right).attr('y1', y(threshold)).attr('y2', y(threshold))
          .attr('stroke', series.length === 1 ? thresholdColor : color).attr('stroke-opacity', .75).attr('stroke-dasharray', '5 4')
          .append('title').text(names[k] + ' threshold ' + threshold);
      }
      const line = d3.line().defined(d => Number.isFinite(d.value)).x(d => x(d.step)).y(d => y(d.value));
      chart.append('path').attr('d', line(points)).attr('fill', 'none').attr('stroke', color).attr('stroke-width', 2.5);
      const pointLabel = d => 'Action ' + d.step + ', ' + names[k].toLowerCase() + ', score ' + fmt(d.value) + '. ' + states[statusFor(d.value, k)];
      const dots = chart.append('g').selectAll('circle').data(points.filter(d => Number.isFinite(d.value))).join('circle')
        .attr('class', 'chart-link').attr('tabindex', 0).attr('role', 'button')
        .attr('data-action', d => d.step).attr('data-horizon', k).attr('aria-label', pointLabel)
        .attr('cx', d => x(d.step)).attr('cy', d => y(d.value))
        .attr('r', d => d.step === exact ? 5.5 : 4)
        .attr('fill', color).attr('stroke', d => statusFor(d.value, k) === 'above' ? 'var(--warning)' : '#fff').attr('stroke-width', 1.4)
        .on('click', (_event, d) => goAction(d.step))
        .on('pointerenter focus', (_event, d) => showHistoryScore(resource, d.step, k, 'Action ' + d.step, names[k]))
        .on('pointerleave blur', () => showCurrentHistoryScore(resource, previous, exact))
        .on('keydown', (event, d) => {
          if (event.key !== 'Enter' && event.key !== ' ') return;
          event.preventDefault();
          goAction(d.step);
          const point = chart.select(`circle[data-action="${d.step}"][data-horizon="${k}"]`).node();
          (point || tabs.history).focus({preventScroll: true});
        });
      dots.append('title').text(pointLabel);
    }
    if (showsThreshold) {
      const caption = series.length === 1 ? 'Threshold ' + shortThreshold(thresholdFor(series[0])) : 'Warning thresholds';
      addKey(caption, thresholdColor, 'key-threshold');
    }
    if (showOnset) addKey('Compromise at action ' + onset, onsetColor, 'key-onset');
  }

  function refreshInspector() {
    const {exact} = position(), k = settings.horizon, model = settings.model;
    const threshold = thresholdFor(k);
    const rows = F.resources.map(resource => {
      const score = forecastAt(resource, model, k, exact);
      return {resource, score, status: statusFor(score, k)};
    });
    const available = rows.filter(row => row.status !== 'unavailable').length;
    above = available && Number.isFinite(threshold) ? rows.filter(row => row.status === 'above').length : null;
    if (!selectedResource && rows.length) {
      const first = rows.reduce((best, row) => (row.score ?? -1) > (best.score ?? -1) ? row : best);
      selectedResource = first.resource.id;
    }
    if (inspectorOpen) {
      if (tab === 'forecast') drawForecast({exact, rows, threshold, available});
      else if (tab === 'history') drawHistory();
    }
    publishState();
  }

  function drawForecast({exact, rows, threshold, available}) {
    const showOutcomes = reviewing();
    const ambiguous = rows.filter(row => row.status === 'ambiguous').length;
    const total = F.resources.length;
    $('forecast-horizon').textContent = above === null ? total + ' protected resources' : above + ' of ' + total + ' resources above threshold';
    const message = available
      ? (ambiguous ? ambiguous + ' near the threshold. Saved precision cannot settle these scores.' : '')
      : exact ? 'This action has no saved forecast.' : 'Forecasts are available at completed actions.';
    $('forecast-summary').hidden = !message;
    $('forecast-summary').textContent = message;
    $('forecast-threshold').textContent = 'Warning threshold ' + shortThreshold(threshold);
    $('warning-heading').title = Number.isFinite(threshold)
      ? 'Exact threshold ' + threshold + '. The archive stores scores to ' + F.precision + ' decimal places.'
      : 'No warning threshold was saved for this selection.';
    $('outcome-column').hidden = !showOutcomes;
    $('resource-table').classList.toggle('with-verification', showOutcomes);
    const displayed = settings.order === 'score' ? [...rows].sort((a, b) => (b.score ?? -1) - (a.score ?? -1)) : rows;

    const active = document.activeElement?.dataset.resource;
    resourceBody.innerHTML = displayed.map(({resource, score, status}) => {
      const chosen = resource.id === selectedResource;
      const statusLabel = status === 'ambiguous' ? 'Archived precision cannot determine whether the score crosses the threshold.' : states[status];
      const statusClass = status === 'below' ? 'sr-only' : 'forecast-state resource-state ' + status;
      const outcome = showOutcomes ? '<td class="outcome ' + esc(resource.outcome) + '">' +
        esc(outcomeLabel(resource).replace(/^Verified compromise/, 'Compromise')) + '</td>' : '';
      return '<tr class="' + (chosen ? 'selected' : '') + '" data-status="' + status + '"><td><button type="button" class="resource-button" data-resource="' +
        esc(resource.id) + '" aria-pressed="' + chosen + '"' + (settings.advanced ? ' title="' + esc(resource.id) + '"' : '') +
        '>' + esc(resource.name) + '</button><span class="' + statusClass + '" title="' + esc(statusLabel) + '">' + states[status] +
        '</span></td><td class="resource-value" title="' + esc(statusLabel) + '">' + esc(fmt(score)) + '</td>' + outcome + '</tr>';
    }).join('');
    if (active) [...resourceBody.querySelectorAll('button')].find(b => b.dataset.resource === active)?.focus({preventScroll: true});
  }

  function showHistoryScore(resource, step, horizon, actionLabel, scoreLabel = 'Forecast score') {
    const score = forecastAt(resource, settings.model, horizon, step);
    const status = statusFor(score, horizon);
    $('history-score-label').textContent = scoreLabel;
    $('history-score').textContent = fmt(score);
    $('history-action').textContent = actionLabel;
    $('history-status').textContent = states[status];
    $('history-status').dataset.status = status;
  }

  function showCurrentHistoryScore(resource, previous, exact) {
    const label = exact ? 'Action ' + exact : previous ? 'After action ' + previous : 'Before the first action';
    showHistoryScore(resource, exact, settings.horizon, label);
  }

  function drawHistory() {
    const {previous, exact} = position(), k = settings.horizon, model = settings.model;
    const threshold = thresholdFor(k);
    const resource = F.resources.find(r => r.id === selectedResource);
    $('history-name').textContent = resource ? resource.name : 'Forecast history';
    $('history-reading').hidden = !resource;
    if (resource) showCurrentHistoryScore(resource, previous, exact);
    drawChart(resource, previous, exact);
    const show = resource && reviewing();
    $('review').hidden = !show;
    if (show) {
      const review = evaluateResource(resource, {model, horizon: k, point: settings.point, threshold, precision: F.precision,
        step: exact, steps: F.cutoffs.length});
      $('review').dataset.outcome = resource.outcome;
      $('review').innerHTML = '<h4>Verified outcome</h4><p class="review-verdict">' + esc(review.verdict) + '</p><p>' +
        esc(review.result) + '</p>';
    } else $('review').replaceChildren();
  }

  function applySettings(next) {
    if (typeof next !== 'object' || next === null) return;
    const updated = {
      model: typeof next.model === 'string' ? next.model : settings.model,
      horizon: horizons.includes(next.horizon) ? next.horizon : settings.horizon,
      point: ['f1', 'fpr1', 'fpr5', 'fpr10'].includes(next.point) ? next.point : settings.point,
      order: next.order === 'registry' ? 'registry' : 'score',
      advanced: next.advanced === true,
      compare: next.compare === true,
    };
    updateHorizons(updated.horizon, updated.model, next.availableHorizons);
    if (['glass', 'solid', 'outline'].includes(next.nodeStyle)) {
      settings.nodeStyle = next.nodeStyle;
      document.body.dataset.nodeStyle = next.nodeStyle;
    }
    if (Object.keys(updated).every(key => updated[key] === settings[key])) {
      publishState();
      return;
    }
    Object.assign(settings, updated);
    document.body.classList.toggle('advanced', settings.advanced);
    if (inspectorOpen && tab === 'node' && getSelection()) select(getSelection(), {passive: true});
    refreshInspector();
  }

  document.body.classList.add('has-forecast');
  document.body.classList.toggle('embedded', F.embedded);
  document.body.dataset.nodeStyle = settings.nodeStyle;
  updateHorizons(settings.horizon, settings.model);
  for (const id of ['graph-head', 'graph-legend', 'inspector-head', 'risk']) $(id).hidden = false;
  $('playback-dock').hidden = F.embedded;
  node.setAttribute('role', 'tabpanel');
  node.setAttribute('aria-labelledby', 'tab-node');
  for (const item of document.querySelectorAll('[data-detailed]')) item.hidden = !F.canonical;
  $('fit').textContent = 'Fit graph';
  const tools = $('graph-tools');
  tools.append($('view-modes'), $('fit'), $('reset'));
  const addTool = (id, text, label, handler) => {
    const button = document.createElement('button');
    button.type = 'button';
    button.id = id;
    button.textContent = text;
    if (label) { button.setAttribute('aria-label', label); button.title = label; }
    button.addEventListener('click', handler);
    tools.append(button);
  };
  const zoomStep = 1.16;
  addTool('zoom-out', '−', 'Zoom out', () => zoomBy(1 / zoomStep));
  addTool('zoom-in', '+', 'Zoom in', () => zoomBy(zoomStep));
  if (!F.embedded) {
    addTool('expand-graph', 'Expand graph', '', () => {
      if (inspectorOpen) closeInspector();
      else showTab(F.trace_only ? 'node' : 'forecast', true);
    });
    $('expand-graph').setAttribute('aria-controls', 'inspector');
  }
  setInspector(inspectorOpen);
  if (F.trace_only) {
    tabs.forecast.hidden = true;
    tabs.history.hidden = true;
    activateTab('node');
  }
  $('m-detailed').disabled = !F.canonical;
  $('m-detailed').title = F.graph_limit || 'Every recorded node and relationship';
  $('event-mode').disabled = !F.canonical;
  $('event-mode').title = F.graph_limit || 'Navigate the original observation order';

  for (const [index, [name, button]] of viewTabs.entries()) {
    button.addEventListener('click', () => showTab(name));
    button.addEventListener('keydown', event => {
      if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
      event.preventDefault();
      const offset = event.key === 'ArrowLeft' ? -1 : 1;
      const next = event.key === 'Home' ? 0 : event.key === 'End' ? viewTabs.length - 1 : (index + offset + viewTabs.length) % viewTabs.length;
      showTab(viewTabs[next][0], true);
    });
  }
  $('close-inspector').addEventListener('click', () => closeInspector());
  for (const button of horizonButtons) {
    button.addEventListener('click', () => {
      const horizon = Number(button.dataset.horizon);
      if (F.embedded) parent.postMessage({type: 'sg-forecast-horizon', run: run.run_id, horizon}, location.origin);
      else applySettings({...settings, horizon});
    });
  }
  function toggleEvents() {
    if (!F.canonical) return;
    events = !events;
    $('event-mode').setAttribute('aria-pressed', events);
    if (events) { stop(); render(frameIndex(), {animate: false}); }
    else go(position().previous);
  }
  $('event-mode').addEventListener('click', toggleEvents);
  scrubber.addEventListener('input', () => go(scrubber.valueAsNumber));
  $('step-prev').addEventListener('click', () => go(timelinePosition() - 1));
  $('step-next').addEventListener('click', () => go(timelinePosition() + 1));
  function togglePlayback() {
    if (playing !== null) { stop(); publishState(); return; }
    if (timelinePosition() >= timelineEnd()) go(0);
    $('play').textContent = 'Pause';
    $('play').setAttribute('aria-label', 'Pause timeline');
    playing = setInterval(() => go(timelinePosition() + 1, {playback: true}), 950);
    publishState();
  }
  $('play').addEventListener('click', togglePlayback);
  $('full-history').addEventListener('change', drawHistory);
  $('verified').addEventListener('change', refreshInspector);
  resourceBody.addEventListener('click', event => {
    const button = event.target.closest('[data-resource]');
    if (button) {
      selectedResource = button.dataset.resource;
      showTab('history', true);
    }
  });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && inspectorOpen && (F.embedded || inspector.contains(event.target))) {
      event.preventDefault();
      closeInspector();
      return;
    }
    if (event.target.closest('input, select, button, [role="button"], summary')) return;
    if (event.key === 'ArrowLeft') go(timelinePosition() - 1);
    if (event.key === 'ArrowRight') go(timelinePosition() + 1);
    if (event.key === 'Escape') select(null);
  });

  if (F.embedded) {
    window.addEventListener('message', event => {
      if (event.source !== parent || event.origin !== location.origin || event.data?.run !== run.run_id) return;
      if (event.data.type === 'sg-forecast-settings') applySettings(event.data.settings);
      if (event.data.type === 'sg-forecast-control') {
        const {control, value} = event.data;
        if (control === 'previous') go(timelinePosition() - 1);
        if (control === 'play') togglePlayback();
        if (control === 'next') go(timelinePosition() + 1);
        if (control === 'seek' && Number.isInteger(value) && value >= 0 && value <= timelineEnd()) go(value);
        if (control === 'events') toggleEvents();
        if (control === 'forecasts') toggleForecast();
      }
      if (event.data.type === 'sg-forecast-example') {
        const example = event.data.example;
        if (!F.resources.some(r => r.id === example?.resource) || !(actionFrames[example.step] >= 0)) return;
        selectedResource = example.resource;
        $('verified').checked = true;
        setInspector(true);
        activateTab('forecast');
        goAction(example.step);
        fit();
      }
    });
    parent.postMessage({type: 'sg-forecast-ready', run: run.run_id}, location.origin);
  }

  return {
    refresh(index, current) {
      drawTimeline(index, current);
      refreshInspector();
    },
    showingNode() { return tab === 'node'; },
    closeGraphDetails() {
      if (inspectorOpen && tab === 'node') closeInspector(false);
    },
    selectionChanged(present, passive) {
      if (present && !passive) {
        const focus = document.hasFocus() && (tab !== 'node' || !inspectorOpen);
        setInspector(true);
        activateTab('node');
        publishState();
        if (focus) tabs.node.focus({preventScroll: true});
      } else if (!present && tab === 'node') {
        node.innerHTML = passive
          ? '<p class="sub">The selected item is absent at this observation point. Choose a visible node or connection.</p>'
          : '<p class="sub">Select a node or a connection in the graph.</p>';
      }
    },
    nodeForecast(id) {
      const resource = F.resources.find(r => r.id === id);
      if (!resource) return null;
      const score = forecastAt(resource, settings.model, settings.horizon, position().exact);
      const status = statusFor(score, settings.horizon);
      return {score: fmt(score), status, statusLabel: states[status], horizon: names[settings.horizon]};
    },
    selectResource(id) {
      selectedResource = id;
    },
    viewResource(id) {
      selectedResource = id;
      showTab('history', true);
    },
    agentActivity(actor) {
      const actions = F.actions.slice(0, position().previous).filter(action => action.actor === actor);
      if (!actions.length) return '';
      return '<h4>Recorded activities</h4><ul>' + actions.map(action =>
        '<li>Action ' + action.step + ' · ' + esc(titleFor(action)) + '</li>').join('') + '</ul>';
    },
  };
}
