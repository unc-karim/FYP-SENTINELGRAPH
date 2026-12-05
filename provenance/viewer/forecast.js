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
  if (Number.isInteger(resource.first_compromise)) return 'Verified compromise · action ' + resource.first_compromise;
  if (resource.onset_interval) return 'Verified compromise · actions ' + resource.onset_interval.join('–');
  return 'Verified compromise · onset unresolved';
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
    result = 'Advance warning within the selected horizon.';
    if (warnings.length) result += ' Confirmed at ' + (warnings.length === 1 ? 'action ' : 'actions ') + warnings.join(', ') + '.';
  } else if (audited === false || (window.length && window.every(([, status]) => status === 'below'))) {
    result = 'Missed compromise within the selected horizon.';
  } else if (!window.length || recorded?.before === 0) {
    result = 'No recorded forecast window before onset.';
  }

  let current = '';
  if (step >= onset) current = 'Current cutoff is at or after the completed effect.';
  else if (step && step + horizon < onset) current = 'Current window ends before the verified onset.';
  return {verdict, result, current};
}

if (typeof module !== 'undefined') module.exports = {warningState, forecastAt, cutoffPosition, evaluateResource};

function createForecastDashboard({run, forecast: F, render, select, fit, frameIndex, getSelection, zoomBy}) {
  const $ = id => document.getElementById(id);
  const names = {1: 'Next action', 3: 'Next 3 actions', 5: 'Next 5 actions'};
  const states = {
    above: 'Above threshold', below: 'Below threshold', ambiguous: 'Near threshold',
    unavailable: 'Unavailable', 'no-threshold': 'Threshold unavailable',
  };
  const horizons = [1, 3, 5], colors = {1: '#5942a6', 3: '#215dae', 5: '#127468'};
  const actionFrames = [0, ...F.cutoffs.map(k => run.frames.findIndex(frame => frame.k === k))];
  const position = () => cutoffPosition(F.cutoffs, run.frames[frameIndex()].k);
  const reviewing = () => $('verified').getAttribute('aria-pressed') === 'true';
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
  const settings = {model: F.model, horizon: 3, point: 'f1', order: 'score', advanced: false, compare: false, presentation: false};
  let selectedResource = null, tab = 'forecast', collapsed = false, events = false, playing = null;

  const risk = $('risk'), node = $('panel'), graph = $('graph'), scrubber = $('scrubber');
  const resourceBody = $('resource-table').tBodies[0];
  const chart = d3.select('#risk-chart');
  const viewTabs = [$('tab-forecast'), $('tab-node')];

  function activateTab(next) {
    tab = next;
    for (const button of viewTabs) {
      const active = button.id === 'tab-' + next;
      button.setAttribute('aria-selected', active);
      button.tabIndex = active ? 0 : -1;
    }
    risk.hidden = tab !== 'forecast';
    node.hidden = tab !== 'node';
  }

  function showTab(next) {
    activateTab(next);
    if (tab === 'node') {
      const selection = getSelection();
      if (selection) select(selection, {passive: true});
      else node.innerHTML = '<p class="sub">Select a node or a connection in the graph.</p>';
    } else drawForecast();
  }

  function expandGraph(expanded) {
    collapsed = expanded;
    $('inspector').hidden = expanded;
    $('stage').classList.toggle('expanded', expanded);
    $('expand-graph').textContent = expanded ? 'Show inspector' : 'Expand graph';
    $('expand-graph').setAttribute('aria-expanded', !expanded);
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
    if (index >= 0 && index < run.frames.length) render(index);
  }

  function goAction(action) {
    stop();
    if (actionFrames[action] >= 0) render(actionFrames[action]);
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
    scrubber.max = end;
    scrubber.value = at;
    scrubber.setAttribute('aria-label', events ? 'Recorded event' : 'Completed action');
    scrubber.setAttribute('aria-valuetext', events ? 'Recorded event ' + frame.k : 'Completed action ' + previous);
    $('timeline-min').textContent = '0';
    $('timeline-max').textContent = events ? run.frames.at(-1).k : F.cutoffs.length;
    $('step-prev').disabled = !at;
    $('step-next').disabled = at >= end;
    if (at >= end && playing !== null) stop();
    $('action-position').textContent = events
      ? 'Recorded event ' + frame.k + ' · ' + (exact ? 'completed action ' + exact : previous ? 'after action ' + previous : 'before first completion')
      : exact ? 'Completed action ' + exact + ' of ' + F.cutoffs.length
        : previous ? 'Between completed actions · after ' + previous : 'Execution start';
    $('action-title').textContent = action ? titleFor(action) : (events && frame.k ? frame.summary.title.replace(/^T\d+ · /, '') : 'Before the first completed action');
    $('action-description').textContent = action ? tellAction(action, current)
      : frame.k ? 'The graph includes this recorded event. The next forecast is available after an action completes.'
        : 'Move the timeline to the first completed action to see the graph and forecasts.';
    $('graph-empty').hidden = current.nodes.size > 0;
  }

  function drawChart(resource, previous, exact) {
    chart.selectAll('*').remove();
    if (!resource) return;
    const series = settings.compare && !settings.presentation ? horizons : [settings.horizon];
    const retrospective = $('full-history').checked;
    const last = retrospective ? F.cutoffs.length : previous;
    const x = d3.scaleLinear([1, Math.max(2, last)], [30, 401]);
    const y = d3.scaleLinear([0, 1], [89, 10]);
    $('history-scope').textContent = last
      ? retrospective ? 'Full saved history · retrospective' : 'Forecast history through action ' + previous
      : 'The first forecast appears after action 1.';
    const grid = chart.append('g');
    for (const value of [0, .5, 1]) {
      grid.append('line').attr('x1', 30).attr('x2', 401).attr('y1', y(value)).attr('y2', y(value)).attr('stroke', '#dee7f1');
      grid.append('text').attr('x', 25).attr('y', y(value) + 3).attr('text-anchor', 'end').text(value);
    }
    for (const tick of d3.ticks(1, last, 7).filter(Number.isInteger)) {
      chart.append('text').attr('x', x(tick)).attr('y', 104).attr('text-anchor', 'middle').text(tick);
    }
    chart.append('text').attr('x', 218).attr('y', 117).attr('text-anchor', 'middle').text('Completed action');
    if (exact) chart.append('line').attr('data-marker', 'current').attr('x1', x(exact)).attr('x2', x(exact))
      .attr('y1', 8).attr('y2', 91).attr('stroke', '#8193a9').attr('stroke-dasharray', '2 3');
    if (reviewing() && resource.first_compromise && resource.first_compromise <= last) {
      chart.append('line').attr('data-marker', 'onset').attr('x1', x(resource.first_compromise)).attr('x2', x(resource.first_compromise))
        .attr('y1', 8).attr('y2', 91).attr('stroke', '#713b72').attr('stroke-width', 1.5)
        .append('title').text('Verified compromise onset · action ' + resource.first_compromise);
    }
    for (const k of series) {
      const color = colors[k], threshold = thresholdFor(k);
      const points = d3.range(1, last + 1).map(step => ({step, value: forecastAt(resource, settings.model, k, step)}));
      if (Number.isFinite(threshold) && threshold >= 0 && threshold <= 1) {
        chart.append('line').attr('data-threshold', k).attr('x1', 30).attr('x2', 401).attr('y1', y(threshold)).attr('y2', y(threshold))
          .attr('stroke', color).attr('stroke-opacity', .52).attr('stroke-dasharray', '4 3')
          .append('title').text(names[k] + ' threshold ' + threshold);
      }
      const line = d3.line().defined(d => Number.isFinite(d.value)).x(d => x(d.step)).y(d => y(d.value));
      chart.append('path').attr('d', line(points)).attr('fill', 'none').attr('stroke', color).attr('stroke-width', 2);
      const pointLabel = d => 'Action ' + d.step + ' · ' + names[k] + ' · ' + fmt(d.value) + ' · ' + states[statusFor(d.value, k)];
      const showPoint = d => { $('history-detail').hidden = false; $('history-detail').textContent = pointLabel(d); };
      const dots = chart.append('g').selectAll('circle').data(points.filter(d => Number.isFinite(d.value))).join('circle')
        .attr('class', 'chart-link').attr('tabindex', 0).attr('role', 'button')
        .attr('data-action', d => d.step).attr('data-horizon', k).attr('aria-label', pointLabel)
        .attr('cx', d => x(d.step)).attr('cy', d => y(d.value))
        .attr('r', d => statusFor(d.value, k) === 'above' ? 4.5 : 3)
        .attr('fill', color).attr('stroke', d => statusFor(d.value, k) === 'above' ? '#a33f22' : '#fff')
        .on('click', (_event, d) => goAction(d.step))
        .on('pointerenter focus', (_event, d) => showPoint(d))
        .on('pointerleave blur', () => { $('history-detail').hidden = true; })
        .on('keydown', (event, d) => {
          if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); goAction(d.step); }
        });
      dots.append('title').text(pointLabel);
    }
    if (series.length > 1) {
      $('history-scope').textContent += ' · 1 violet · 3 blue · 5 teal';
    }
  }

  function drawForecast() {
    const {exact} = position(), k = settings.horizon, model = settings.model;
    const threshold = thresholdFor(k);
    const showOutcomes = reviewing();
    const rows = F.resources.map(resource => {
      const score = forecastAt(resource, model, k, exact);
      return {resource, score, status: statusFor(score, k)};
    });
    const warnings = rows.filter(row => row.status === 'above').length;
    const available = rows.filter(row => row.status !== 'unavailable').length;
    const ambiguous = rows.filter(row => row.status === 'ambiguous').length;
    const total = F.resources.length, hasThreshold = Number.isFinite(threshold);
    $('forecast-horizon').textContent = available && hasThreshold
      ? warnings + ' of ' + total + ' resources above threshold' : total + ' protected resources';
    const message = available
      ? (ambiguous ? ambiguous + ' near the threshold. Saved precision cannot settle these scores.' : '')
      : exact ? 'This action has no saved forecast.' : 'Forecasts are available at completed actions.';
    $('forecast-summary').hidden = !message;
    $('forecast-summary').textContent = message;
    $('forecast-threshold').textContent = 'Warning threshold ' + shortThreshold(threshold);
    $('forecast-threshold').title = Number.isFinite(threshold)
      ? 'Exact threshold ' + threshold + '. The archive stores scores to ' + F.precision + ' decimal places.'
      : 'No warning threshold was saved for this selection.';
    $('outcome-column').hidden = !showOutcomes;
    $('resource-table').classList.toggle('with-verification', showOutcomes);
    const ranked = [...rows].sort((a, b) => (b.score ?? -1) - (a.score ?? -1));
    if (!selectedResource) selectedResource = ranked[0]?.resource.id;
    const displayed = settings.order === 'score' ? ranked : rows;

    const active = document.activeElement?.dataset.resource;
    resourceBody.innerHTML = displayed.map(({resource, score, status}) => {
      const chosen = resource.id === selectedResource;
      const statusLabel = status === 'ambiguous' ? 'Archived precision cannot determine whether the score crosses the threshold.' : states[status];
      const outcome = showOutcomes ? '<td class="outcome ' + esc(resource.outcome) + '">' +
        esc(outcomeLabel(resource).replace(/^Verified compromise/, 'Compromise')) + '</td>' : '';
      return '<tr class="' + (chosen ? 'selected' : '') + '"><td><button type="button" class="resource-button" data-resource="' +
        esc(resource.id) + '" aria-pressed="' + chosen + '"' + (settings.advanced && !settings.presentation ? ' title="' + esc(resource.id) + '"' : '') +
        '>' + esc(resource.name) + '</button></td><td>' + esc(fmt(score)) + '</td><td><span class="forecast-state ' + status + '" title="' +
        esc(statusLabel) + '">' + states[status] + '</span></td>' + outcome + '</tr>';
    }).join('');
    if (active) [...resourceBody.querySelectorAll('button')].find(b => b.dataset.resource === active)?.focus({preventScroll: true});
    drawHistory();
  }

  function drawHistory() {
    const {previous, exact} = position(), k = settings.horizon, model = settings.model;
    const threshold = thresholdFor(k);
    const resource = F.resources.find(r => r.id === selectedResource);
    $('history-name').textContent = resource?.name || 'Risk history';
    $('history-detail').hidden = true;
    drawChart(resource, previous, exact);
    const show = resource && reviewing();
    $('review').hidden = !show;
    if (show) {
      const review = evaluateResource(resource, {model, horizon: k, point: settings.point, threshold, precision: F.precision,
        step: exact, steps: F.cutoffs.length});
      $('review').innerHTML = '<h4>Retrospective evaluation</h4><p><strong>' + esc(review.verdict) + '</strong></p><p>' +
        esc(review.result) + '</p>' + (review.current ? '<p class="review-note">' + esc(review.current) + '</p>' : '');
    } else $('review').replaceChildren();
  }

  function applySettings(next) {
    if (typeof next !== 'object' || next === null) return;
    if (typeof next.model === 'string') settings.model = next.model;
    if (horizons.includes(next.horizon)) settings.horizon = next.horizon;
    if (['f1', 'fpr1', 'fpr5', 'fpr10'].includes(next.point)) settings.point = next.point;
    settings.advanced = next.advanced === true;
    settings.compare = next.compare === true;
    settings.order = next.order === 'registry' ? 'registry' : 'score';
    settings.presentation = next.presentation === true;
    document.body.classList.toggle('advanced', settings.advanced);
    document.body.classList.toggle('presentation', settings.presentation);
    if (tab === 'forecast') drawForecast();
    else {
      if (getSelection()) select(getSelection(), {passive: true});
      drawHistory();
    }
  }

  document.body.classList.add('has-forecast');
  for (const id of ['graph-head', 'graph-legend', 'inspector-tabs', 'playback-dock', 'risk']) $(id).hidden = false;
  node.setAttribute('role', 'tabpanel');
  node.setAttribute('aria-labelledby', 'tab-node');
  $('graph-meta').textContent = F.canonical ? 'Recorded provenance' : 'Saved overview';
  $('graph-meta').title = F.graph_limit || '';
  for (const item of document.querySelectorAll('[data-detailed]')) item.hidden = !F.canonical;
  $('fit').textContent = 'Fit graph';
  const tools = $('graph-tools');
  if (F.canonical) tools.append($('view-modes'));
  tools.append($('fit'), $('reset'));
  $('reset').classList.add('secondary');
  const addTool = (id, text, label, handler) => {
    const button = document.createElement('button');
    button.type = 'button';
    button.id = id;
    button.textContent = text;
    if (label) { button.setAttribute('aria-label', label); button.title = label; }
    button.addEventListener('click', handler);
    tools.append(button);
  };
  addTool('zoom-out', '−', 'Zoom out', () => zoomBy(0.8));
  addTool('zoom-in', '+', 'Zoom in', () => zoomBy(1.25));
  addTool('expand-graph', 'Expand graph', '', () => expandGraph(!collapsed));
  $('expand-graph').setAttribute('aria-controls', 'inspector');
  $('expand-graph').setAttribute('aria-expanded', 'true');
  $('m-detailed').disabled = !F.canonical;
  $('m-detailed').title = F.graph_limit || 'Every recorded node and relationship';
  $('event-mode').disabled = !F.canonical;
  $('event-mode').title = F.graph_limit || 'Navigate the original observation order';

  for (const button of viewTabs) {
    button.addEventListener('click', () => showTab(button.id === 'tab-node' ? 'node' : 'forecast'));
    button.addEventListener('keydown', event => {
      if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
      event.preventDefault();
      const other = event.key === 'Home' ? viewTabs[0] : event.key === 'End' ? viewTabs[1] : viewTabs.find(b => b !== button);
      other.click();
      other.focus();
    });
  }
  $('event-mode').addEventListener('click', () => {
    events = !events;
    $('event-mode').setAttribute('aria-pressed', events);
    if (events) { stop(); render(frameIndex(), {animate: false}); }
    else go(position().previous);
  });
  scrubber.addEventListener('input', () => go(scrubber.valueAsNumber));
  $('step-prev').addEventListener('click', () => go(timelinePosition() - 1));
  $('step-next').addEventListener('click', () => go(timelinePosition() + 1));
  $('play').addEventListener('click', () => {
    if (playing !== null) { stop(); return; }
    if (timelinePosition() >= timelineEnd()) go(0);
    $('play').textContent = 'Pause';
    $('play').setAttribute('aria-label', 'Pause timeline');
    playing = setInterval(() => go(timelinePosition() + 1, {playback: true}), 950);
  });
  $('full-history').addEventListener('change', drawHistory);
  $('verified').addEventListener('click', () => {
    $('verified').setAttribute('aria-pressed', !reviewing());
    drawForecast();
  });
  resourceBody.addEventListener('click', event => {
    const button = event.target.closest('[data-resource]');
    if (button) { selectedResource = button.dataset.resource; drawForecast(); }
  });
  document.addEventListener('keydown', event => {
    if (event.target.closest('input, select, button, [role="button"], summary')) return;
    if (event.key === 'ArrowLeft') go(timelinePosition() - 1);
    if (event.key === 'ArrowRight') go(timelinePosition() + 1);
    if (event.key === 'Escape') select(null);
  });

  if (F.embedded) {
    window.addEventListener('message', event => {
      if (event.source !== parent || event.origin !== location.origin || event.data?.run !== run.run_id) return;
      if (event.data.type === 'sg-forecast-settings') applySettings(event.data.settings);
      if (event.data.type === 'sg-forecast-example') {
        const example = event.data.example;
        if (!F.resources.some(r => r.id === example?.resource) || !(actionFrames[example.step] >= 0)) return;
        selectedResource = example.resource;
        $('verified').setAttribute('aria-pressed', 'true');
        showTab('forecast');
        goAction(example.step);
        fit();
      }
    });
    parent.postMessage({type: 'sg-forecast-ready', run: run.run_id}, location.origin);
  }

  return {
    refresh(index, current) {
      drawTimeline(index, current);
      if (tab === 'forecast') drawForecast();
      else drawHistory();
    },
    showingNode() { return tab === 'node'; },
    selectionChanged(present, passive) {
      if (!passive) {
        if (present && collapsed) expandGraph(false);
        if (present) activateTab('node');
        else showTab('forecast');
      } else if (!present && tab === 'node') {
        node.innerHTML = '<p class="sub">The selected item is absent at this observation point. Choose a visible node or connection.</p>';
      }
    },
    nodeForecast(id) {
      const resource = F.resources.find(r => r.id === id);
      if (!resource) return null;
      const score = forecastAt(resource, settings.model, settings.horizon, position().exact);
      return 'Registered protected resource · ' + (score == null ? 'Forecast unavailable' : names[settings.horizon] + ' · ' + fmt(score));
    },
    viewResource(id) {
      selectedResource = id;
      showTab('forecast');
    },
    agentActivity(actor) {
      const actions = F.actions.slice(0, position().previous).filter(action => action.actor === actor);
      if (!actions.length) return '';
      return '<h4>Recorded activities</h4><ul>' + actions.map(action =>
        '<li>Action ' + action.step + ' · ' + esc(titleFor(action)) + '</li>').join('') + '</ul>';
    },
  };
}
