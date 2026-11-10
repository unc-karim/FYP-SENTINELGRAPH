'use strict';
let pipelineCatalog = [], pipelineResult = null, pipelineRequest = 0;
let pipelineDiagram = null, pipelineZoom = 1;
const pipelineGraphControls = ['pipelineZoomOut', 'pipelineZoomIn', 'pipelineFit', 'pipelineActualSize', 'pipelineSVG'];

function zoomPipelineGraph(scale) {
  if (!pipelineDiagram) return;
  pipelineZoom = Math.max(0.1, Math.min(3, scale));
  const svg = $('pipelineFullGraph').querySelector('svg');
  svg.setAttribute('width', pipelineDiagram.width * pipelineZoom);
  svg.setAttribute('height', pipelineDiagram.height * pipelineZoom);
  $('pipelineZoomLabel').textContent = Math.round(pipelineZoom * 100) + '%';
}

function inspectHistoryNode(id) {
  if (!pipelineResult) return;
  const graph = pipelineResult.graph, node = graph.nodes.find(n => n.id === id);
  if (!node) return;
  const connections = graph.edges.filter(e => e.source === id || e.target === id);
  $('pipelineFullGraph').querySelectorAll('[data-history-node]').forEach(el => el.classList.toggle('history-selected', el.dataset.historyNode === id));
  $('pipelineNodeHint').textContent = `${node.type}: ${node.label} · ${connections.length} connected relationships. Evidence below.`;
  $('pipelineNodeDetail').hidden = false;
  $('pipelineNodeDetail').textContent = JSON.stringify({node, connections}, null, 2);
  if (node.type === 'Activity') inspectPipelineEvent(node.attrs.event_id);
}

function renderHistoryGraph() {
  pipelineDiagram = historyGraphSVG(pipelineResult.graph);
  const area = $('pipelineFullGraph');
  area.innerHTML = pipelineDiagram.svg;
  area.scrollTop = 0; area.scrollLeft = 0;
  $('pipelineFullCount').textContent = `Showing all ${pipelineResult.graph.nodes.length} nodes and ${pipelineResult.graph.edges.length} relationships; none hidden.`;
  $('pipelineNodeHint').textContent = 'Select a node to inspect it. Hover over an arrow to see its relation and support.';
  $('pipelineNodeDetail').hidden = true;
  $('pipelineNodeDetail').replaceChildren();
  pipelineGraphControls.forEach(id => { $(id).disabled = false; });
  zoomPipelineGraph(1);
}

function pipelineTable(headings, rows) {
  return '<table><thead><tr>' + headings.map(h => `<th>${esc(h)}</th>`).join('') +
    '</tr></thead><tbody>' + rows.map(row => '<tr>' + row.map(cell => `<td>${esc(cell)}</td>`).join('') + '</tr>').join('') + '</tbody></table>';
}

function inspectPipelineEvent(id) {
  const result = pipelineResult, graph = result.graph;
  const mapping = graph.event_mapping.find(m => m.event_id === id);
  const nodes = graph.nodes.filter(n => mapping.nodes.includes(n.id));
  const edges = graph.edges.filter(e => mapping.edges.includes(e.id));
  draw(nodes, edges, mapping.activity_id, 'pipelineGraphArea');
  $('pipelineEventDetail').textContent = JSON.stringify({event: result.events.find(e => e.event_id === id), mapping, nodes, edges}, null, 2);
}

async function buildPipeline() {
  const request = ++pipelineRequest;
  $('pipelineStatus').textContent = 'Validating and reconstructing the prefix…';
  $('pipelineDownload').disabled = true;
  pipelineGraphControls.forEach(id => { $(id).disabled = true; });
  try {
    const result = await api('/api/pipeline?source=' + encodeURIComponent($('pipelineSource').value) + '&cutoff=' + encodeURIComponent($('pipelineCutoff').value));
    if (request !== pipelineRequest) return;
    pipelineResult = result;
    renderHistoryGraph();
    const completed = result.actions.filter(a => a.completion_index !== null).length;
    const pending = result.actions.filter(a => a.status === 'pending').length;
    $('pipelineMetrics').innerHTML = metric(result.events.length, 'NORMALIZED RECORDS') + metric(completed, 'COMPLETED OPERATIONS') + metric(pending, 'PENDING OPERATIONS') + metric(result.memory.versions.length, 'MEMORY VERSIONS');
    $('pipelineEvents').innerHTML = '<div class="events">' + result.events.map(e => `<button class="event" data-pipeline-event="${esc(e.event_id)}"><span class="seq">${e.available_seq}</span><span><strong>${esc(e.event_type)}</strong><small>${esc(e.actor_id)} · ${esc(e.status)} · ${esc(e.evidence.pointer)}</small></span></button>`).join('') + '</div>';
    document.querySelectorAll('[data-pipeline-event]').forEach(button => button.onclick = () => inspectPipelineEvent(button.dataset.pipelineEvent));
    $('pipelineActions').innerHTML = pipelineTable(['Operation', 'Actor', 'First seen', 'Completed at observation', 'Completion index', 'Status', 'Records'], result.actions.map(a => [a.operation, a.actor_id, a.first_available_seq, a.completed_at_seq, a.completion_index, a.status, a.event_ids.length]));
    $('pipelineMemory').innerHTML = result.memory.versions.length ? pipelineTable(['Resource', 'Observed version', 'Version ID', 'Previous version', 'Available at'], result.memory.versions.map(v => [v.resource_id, v.observed_version_number, v.version_id, v.previous_version_id, v.available_seq])) : '<p>No supported committed memory versions in this prefix.</p>';
    $('pipelineMemory').innerHTML += '<details><summary>Read-version matches and full snapshots</summary><pre>' + pretty(result.memory) + '</pre></details>';
    $('pipelineCoverage').textContent = JSON.stringify({clock_basis: result.clock_basis, ...result.coverage}, null, 2);
    $('pipelineGaps').textContent = result.gaps.join('\n') || 'No recorded gaps.';
    $('pipelineDownload').disabled = false;
    $('pipelineStatus').textContent = `${result.graph.nodes.length} graph nodes / ${result.graph.edges.length} edges. Prefix validation passed.`;
    if (result.events.length) inspectPipelineEvent(result.events.at(-1).event_id);
    else { $('pipelineGraphArea').replaceChildren(); $('pipelineEventDetail').textContent = 'No observations at this cutoff.'; }
  } catch (error) {
    if (request !== pipelineRequest) return;
    pipelineResult = null;
    pipelineDiagram = null;
    $('pipelineNodeDetail').hidden = true;
    pipelineGraphControls.forEach(id => { $(id).disabled = true; });
    for (const id of ['pipelineMetrics','pipelineEvents','pipelineActions','pipelineMemory','pipelineGraphArea','pipelineEventDetail','pipelineCoverage','pipelineGaps','pipelineFullGraph','pipelineFullCount','pipelineNodeHint','pipelineNodeDetail']) $(id).replaceChildren();
    $('pipelineStatus').textContent = error.message;
  }
}

$('pipelineZoomOut').onclick = () => zoomPipelineGraph(pipelineZoom / 1.25);
$('pipelineZoomIn').onclick = () => zoomPipelineGraph(pipelineZoom * 1.25);
$('pipelineActualSize').onclick = () => zoomPipelineGraph(1);
$('pipelineFit').onclick = () => pipelineDiagram && zoomPipelineGraph(($('pipelineFullGraph').clientWidth - 20) / pipelineDiagram.width);
$('pipelineFullGraph').onclick = event => {
  const node = event.target.closest('[data-history-node]');
  if (node) inspectHistoryNode(node.dataset.historyNode);
};
$('pipelineFullGraph').onkeydown = event => {
  const node = event.target.closest('[data-history-node]');
  if (node && ['Enter', ' '].includes(event.key)) { event.preventDefault(); inspectHistoryNode(node.dataset.historyNode); }
};
$('pipelineSVG').onclick = () => {
  if (!pipelineDiagram || !pipelineResult) return;
  const url = URL.createObjectURL(new Blob([pipelineDiagram.svg], {type: 'image/svg+xml;charset=utf-8'}));
  const link = document.createElement('a');
  link.href = url; link.download = `sentinelgraph-prefix-${pipelineResult.cutoff}.svg`;
  document.body.appendChild(link); link.click(); link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
};
$('pipelineBuild').onclick = buildPipeline;
$('pipelineDownload').onclick = () => pipelineResult && download(pipelineResult, 'sentinelgraph-prefix-' + pipelineResult.cutoff + '.json');
$('pipelineSource').onchange = () => {
  const source = pipelineCatalog.find(s => s.id === $('pipelineSource').value);
  $('pipelineCutoff').value = source.observations;
  $('pipelineCutoff').max = source.observations;
  $('pipelineSourceNote').textContent = `${source.kind} · ${source.observations} available records in the complete source`;
  buildPipeline();
};
api('/api/pipeline/catalog').then(data => {
  pipelineCatalog = data.sources;
  $('pipelineSource').innerHTML = data.sources.map(s => `<option value="${esc(s.id)}">${esc(s.kind + ' · ' + s.name)}</option>`).join('');
  $('pipelineSource').onchange();
}).catch(error => { $('pipelineStatus').textContent = error.message; });
