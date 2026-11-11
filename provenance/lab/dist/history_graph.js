'use strict';

// Render every node and edge supplied by the prefix API. Layout is only a
// presentation: vertical placement does not add causal relationships.
function historyGraphSVG(graph) {
  const escape = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const types = ['Agent', 'Activity', 'Entity', 'Resource'];
  const colors = ['#dbeae1', '#b6dbcb', '#e9eddf', '#f2e5cc'];
  const positions = new Map();
  const sequence = n => n.time?.available_seq ?? n.attrs?.available_seq ?? 0;
  let height = 180;
  for (const [column, type] of types.entries()) {
    const nodes = graph.nodes.filter(n => n.type === type).sort((a, b) => sequence(a) - sequence(b) || a.id.localeCompare(b.id));
    let lastY = 20;
    for (const node of nodes) {
      const y = Math.max(80 + (Math.max(1, sequence(node)) - 1) * 70, lastY + 70);
      positions.set(node.id, {x: 48 + column * 310, y, color: colors[column]});
      lastY = y;
      height = Math.max(height, y + 100);
    }
  }
  if (positions.size !== graph.nodes.length) throw Error('The graph contains an unsupported or duplicate node.');
  const edges = graph.edges.map((edge, i) => {
    const a = positions.get(edge.source), b = positions.get(edge.target);
    if (!a || !b) throw Error('A graph edge has a missing endpoint.');
    let d;
    if (a.x === b.x) {
      const bend = a.x - 22 - (i % 4) * 6;
      d = `M ${a.x} ${a.y + 24} C ${bend} ${a.y - 8}, ${bend} ${b.y + 58}, ${b.x} ${b.y + 24}`;
    } else {
      const right = b.x > a.x, start = a.x + (right ? 240 : 0), end = b.x + (right ? 0 : 240);
      const middle = (start + end) / 2;
      d = `M ${start} ${a.y + 24} C ${middle} ${a.y + 24}, ${middle} ${b.y + 24}, ${end} ${b.y + 24}`;
    }
    const inferred = edge.support === 'inferred';
    return `<path data-history-edge="${escape(edge.id)}" d="${d}" fill="none" stroke="${inferred ? '#a87931' : '#78958a'}" stroke-width="1.5" ${inferred ? 'stroke-dasharray="5 4"' : ''} marker-end="url(#historyArrow)"><title>${escape(edge.type + ' · ' + (edge.attrs?.role || '') + ' · ' + edge.support + '\n' + edge.source + ' → ' + edge.target)}</title></path>`;
  }).join('');
  const boxes = graph.nodes.map(node => {
    const p = positions.get(node.id), attrs = node.attrs || {};
    const memory = attrs.kind === 'memory_version';
    const label = node.type === 'Activity' ? `#${sequence(node)} ${attrs.event_type || node.label}` : memory ? `Memory version ${attrs.observed_version_number}` : attrs.agent_id || attrs.resource_id || node.label || node.id;
    const subtitle = memory ? attrs.resource_id : node.type === 'Activity' ? (attrs.operation || attrs.actor_id) : node.type;
    const short = value => { const s = String(value || ''); return escape(s.length > 31 ? s.slice(0, 30) + '…' : s); };
    return `<g data-history-node="${escape(node.id)}" role="button" tabindex="0" aria-label="${escape(node.type + ': ' + label)}"><title>${escape(label + '\n' + node.id + '\nSelect to inspect evidence and connections.')}</title><rect x="${p.x}" y="${p.y}" width="240" height="48" rx="${node.type === 'Activity' ? 4 : 14}" fill="${p.color}" stroke="${memory ? '#956b22' : '#7b9c8c'}" stroke-width="${memory ? 2 : 1}"/><text x="${p.x + 10}" y="${p.y + 20}" fill="#172e34" font-size="12">${short(label)}</text><text x="${p.x + 10}" y="${p.y + 37}" fill="#4d665d" font-size="10">${short(subtitle)}</text></g>`;
  }).join('');
  const headings = types.map((type, i) => `<text x="${48 + i * 310}" y="40" font-size="16" fill="#172e34">${type === 'Entity' ? 'Entities / memory versions' : type + 's'}</text>`).join('');
  const empty = graph.nodes.length ? '' : '<text x="48" y="100" fill="#172e34">No observations at this cutoff.</text>';
  const width = 1260;
  return {width, height, svg: `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${width} ${height}" width="${width}" height="${height}" role="group" aria-label="Complete historical prefix: ${graph.nodes.length} nodes and ${graph.edges.length} edges" font-family="system-ui, sans-serif"><rect width="100%" height="100%" fill="#f8faf9"/><defs><marker id="historyArrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M 0 0 L 10 5 L 0 10 z" fill="#78958a"/></marker></defs>${headings}${edges}${boxes}${empty}</svg>`};
}

if (typeof module !== 'undefined') module.exports = {historyGraphSVG};
