'use strict';
// "What goes in the graph": renders /api/inventory. All strings are escaped; no external scripts or inline styles.
(function () {
  const byId = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const TABS = [
    ['overview', 'Overview'], ['nodes', 'Node types'], ['edges', 'Edges'], ['time', 'Timestamps'], ['attributes', 'Attributes & provenance'],
    ['attacks', 'The nine attacks'], ['runtime', 'Runtime collection'], ['literature', 'Foundations'],
  ];
  const LANES = [
    ['Origin', ['ExternalSource', 'Agent']], ['Agent state', ['AgentState']], ['Messages and queries', ['Message', 'RetrievalQuery']], ['Memory', ['MemoryEntry']],
    ['Artifacts and claims', ['ArtifactVersion', 'Claim', 'AuthorizationRecord']], ['Actions', ['ToolCall', 'Tool']], ['Resources', ['Resource']],
  ];
  const CAT_CLASS = { communication: 'c1', memory: 'c2', external: 'c3', tool: 'c4', lineage: 'c5', claims: 'c6', lifecycle: 'c7' };
  const state = { tab: 'overview', attack: 'agentpoison', nodeTier: 'all', edgeTier: 'all', cats: new Set(), focus: null, clock: 'all', loaded: false };
  let D = null, srcMap = new Map();

  // ---------- small helpers ----------
  const chip = (cls, attrs, text, title) => `<button class="chip ${cls}" ${attrs} ${title ? `title="${esc(title)}"` : ''}>${esc(text)}</button>`;
  const srcChips = ids => (ids || []).map(i => chip('src', `data-src="${esc(i)}"`, i, srcMap.get(i)?.title)).join('');
  const attackChips = ids => (ids || []).map(i => chip('atk', `data-attack="${esc(i)}"`, i)).join('') || '<span class="muted">none of the nine</span>';
  const nodeChips = ids => (ids || []).map(i => chip('nod', `data-node="${esc(i)}"`, i)).join('');
  const plainChips = (ids, cls = '') => (ids || []).map(i => `<span class="chip static ${cls}">${esc(i)}</span>`).join('');
  const tag = (kind, text) => `<span class="tag ${esc(kind)}">${esc(text ?? kind)}</span>`;
  const safeUrl = u => (/^https:\/\//.test(u) ? esc(u) : '#');
  const table = (head, rows, cls = '') => `<div class="tablewrap"><table class="${cls}"><thead><tr>${head.map(h => `<th>${esc(h)}</th>`).join('')}</tr></thead><tbody>${rows.join('')}</tbody></table></div>`;
  const row = cells => `<tr>${cells.map(c => `<td>${c}</td>`).join('')}</tr>`;
  const card = (inner, id = '', cls = '') => `<article class="card ${cls}" ${id ? `id="${esc(id)}"` : ''}>${inner}</article>`;
  const toggleChips = (items, current, attr) => `<div class="filters">${items.map(([v, l]) => `<button class="chip filter ${current === v ? 'on' : ''}" ${attr}="${esc(v)}">${esc(l)}</button>`).join('')}</div>`;
  const stat = (v, l) => `<div class="metric"><b>${esc(v)}</b><span>${esc(l)}</span></div>`;
  const nodeById = id => D.nodes.find(n => n.id === id);

  // ---------- Overview ----------
  function heatmap() {
    const cols = D.attacks.map(a => a.id);
    const head = `<tr><th>Needed for</th><th class="tier">tier</th>${cols.map(c => `<th class="rot"><span>${esc(c)}</span></th>`).join('')}<th class="num">rows</th></tr>`;
    const line = (label, tier, who, kind) => `<tr><th scope="row" class="${kind}">${esc(label)}</th><td>${tag(tier)}</td>${cols.map(c => `<td class="hm ${who.includes(c) ? 'on' : ''}" title="${esc(label + ' / ' + c + ': ' + (who.includes(c) ? 'needed' : 'not needed'))}">${who.includes(c) ? '●' : ''}</td>`).join('')}<td class="num">${who.length}</td></tr>`;
    const nodes = D.nodes.map(n => line(n.id, n.tier, D.heatmap.nodes[n.id] || [], 'n'));
    const relTier = r => (D.edges.some(e => e.relation === r && e.tier === 'core') ? 'core' : 'proposed');
    const rels = Object.keys(D.heatmap.edges).map(r => line(r, relTier(r), D.heatmap.edges[r], 'r'));
    return `<div class="tablewrap"><table class="heat"><thead>${head}</thead><tbody><tr class="sep"><td colspan="${cols.length + 3}">NODE TYPES</td></tr>${nodes.join('')}<tr class="sep"><td colspan="${cols.length + 3}">RELATIONS (a relation counts when any of its endpoint pairs is used)</td></tr>${rels.join('')}</tbody></table></div>`;
  }
  function overview() {
    const layers = D.layers.map((l, i) => card(`<div class="step">${i + 1}</div><h3>${esc(l.title)}</h3><p class="strong">${esc(l.plain)}</p><p>${esc(l.text)}</p>`, '', 'layer')).join('<div class="arrow" aria-hidden="true">→</div>');
    const reqs = D.requirements.map(r => card(`<h3><span class="rid">${esc(r.id)}</span> ${esc(r.title)}</h3><p>${esc(r.text)}</p><div class="meta"><span class="label">driven by</span>${attackChips(r.driven_by)}</div><div class="meta"><span class="label">supported by</span>${srcChips(r.support)}</div>`)).join('');
    return `<p class="prose-p">${esc(D.conclusion)}</p>
      <h2>The graph is three layers, not one</h2><div class="layers">${layers}</div>
      <h2>Fifteen requirements the graph must meet</h2><p class="muted">Each requirement is traced to the attack rows that force it and to the sources that support it.</p><div class="cards two">${reqs}</div>
      <h2>Which attack needs which piece</h2><p class="muted">Derived from the sketches and the declared requirements, not hand-drawn. Proposed pieces are marked; every empty cell means that attack does not need that piece.</p>${heatmap()}
      <h2>Limits of this specification</h2><ul class="plain">${D.limits.map(x => `<li>${esc(x)}</li>`).join('')}</ul>
      <h2>Decisions needed from the supervisor</h2><ol class="plain">${D.decisions.map(x => `<li>${esc(x)}</li>`).join('')}</ol>`;
  }

  // ---------- Nodes ----------
  function nodes() {
    const list = D.nodes.filter(n => state.nodeTier === 'all' || n.tier === state.nodeTier);
    const cards = list.map(n => card(`<header><h3>${esc(n.id)}</h3>${tag(n.tier, n.tier === 'core' ? 'frozen contract' : 'proposed')}</header>
      <p class="strong">${esc(n.question)}</p><p>${esc(n.meaning)}</p>
      <dl><dt>Example</dt><dd>${esc(n.example)}</dd><dt>Identity</dt><dd>${esc(n.identity)}</dd><dt>Captured today</dt><dd>${esc(n.evidence)}</dd><dt>Why it is needed</dt><dd>${esc(n.why)}</dd><dt>Status</dt><dd>${esc(n.status)}</dd></dl>
      <div class="meta"><span class="label">attributes</span>${plainChips(n.fields)}${plainChips(n.field_additions, 'add')}</div>
      ${n.field_additions.length ? '<p class="muted">Amber attributes are proposed additions to an existing node type.</p>' : ''}
      <div class="meta"><span class="label">needed by</span>${attackChips(n.needed_by)}</div><div class="meta"><span class="label">sources</span>${srcChips(n.refs)}</div>`, 'gs-node-' + n.id, n.tier)).join('');
    return `<p class="prose-p">Nine types come from the frozen contract; three are proposed because some documented attacks cannot be drawn without them. Nothing is added to a contract here.</p>
      ${toggleChips([['all', 'All 12'], ['core', 'Frozen contract (9)'], ['proposed', 'Proposed (3)']], state.nodeTier, 'data-nodetier')}<div class="cards two">${cards}</div>
      <h2>Notes on extensions</h2><div class="cards two">${D.extensions.map(x => card(`<h3>${esc(x.title)}</h3><p class="muted">${esc(x.status)}</p><p>${esc(x.reason)}</p><p>${esc(x.mapping)}</p><div class="meta"><span class="label">fields</span>${plainChips(x.fields)}</div>`)).join('')}</div>`;
  }

  // ---------- Edges ----------
  function schemaMap() {
    const W = 760, H = 640, cx = W / 2, cy = H / 2, R = 245, bw = 124, bh = 30;
    const ids = D.nodes.map(n => n.id), pos = {};
    ids.forEach((id, i) => { const a = -Math.PI / 2 + (2 * Math.PI * i) / ids.length; pos[id] = { x: cx + R * Math.cos(a), y: cy + R * Math.sin(a) }; });
    const shown = D.edges.filter(e => (state.edgeTier === 'all' || e.tier === state.edgeTier) && (!state.cats.size || state.cats.has(e.cat)));
    const pairCount = {};
    const paths = shown.map(e => {
      const k = [e.source, e.target].sort().join('|'); pairCount[k] = (pairCount[k] || 0) + 1; const n = pairCount[k];
      const a = pos[e.source], b = pos[e.target];
      const incident = state.focus && (e.source === state.focus || e.target === state.focus);
      const cls = `edge ${CAT_CLASS[e.cat]} ${e.tier} ${state.focus ? (incident ? 'hot' : 'dim') : ''}`;
      const title = `${e.source} ${e.relation} ${e.target} (${e.tier})`;
      if (e.source === e.target) {
        const x = a.x, y = a.y - bh / 2, lx = Math.cos(Math.atan2(a.y - cy, a.x - cx)) * 30, ly = Math.sin(Math.atan2(a.y - cy, a.x - cx)) * 30;
        const d = `M ${x - 12} ${y} C ${x - 40 + lx} ${y - 40 + ly - n * 6}, ${x + 40 + lx} ${y - 40 + ly - n * 6}, ${x + 12} ${y}`;
        return `<path class="${cls}" d="${d}" marker-end="url(#gsArrow)"><title>${esc(title)}</title></path>`;
      }
      const mx = (a.x + b.x) / 2, my = (a.y + b.y) / 2, dx = b.x - a.x, dy = b.y - a.y, len = Math.hypot(dx, dy) || 1;
      const sign = e.source < e.target ? 1 : -1, bow = (18 + n * 14) * sign;
      const qx = mx - (dy / len) * bow, qy = my + (dx / len) * bow;
      const edgePoint = (p, tx, ty) => { const vx = tx - p.x, vy = ty - p.y, k = Math.min((bw / 2 + 3) / (Math.abs(vx) || 1e-6), (bh / 2 + 3) / (Math.abs(vy) || 1e-6)); return { x: p.x + vx * k, y: p.y + vy * k }; };
      const s = edgePoint(a, qx, qy), t = edgePoint(b, qx, qy);
      return `<path class="${cls}" d="M ${s.x.toFixed(1)} ${s.y.toFixed(1)} Q ${qx.toFixed(1)} ${qy.toFixed(1)} ${t.x.toFixed(1)} ${t.y.toFixed(1)}" marker-end="url(#gsArrow)"><title>${esc(title)}</title></path>`;
    }).join('');
    const boxes = D.nodes.map(n => { const p = pos[n.id]; return `<g class="smnode ${n.tier} ${state.focus === n.id ? 'focus' : ''}" data-focus="${esc(n.id)}" tabindex="0" role="button" aria-label="Highlight relations of ${esc(n.id)}"><rect x="${(p.x - bw / 2).toFixed(1)}" y="${(p.y - bh / 2).toFixed(1)}" width="${bw}" height="${bh}" rx="${n.tier === 'core' ? 6 : 15}"/><text x="${p.x.toFixed(1)}" y="${(p.y + 4).toFixed(1)}" text-anchor="middle">${esc(n.id)}</text></g>`; }).join('');
    const legend = Object.entries(CAT_CLASS).map(([c, k]) => `<button class="chip filter ${state.cats.has(c) ? 'on' : ''} ${k}" data-cat="${esc(c)}">${esc(c)}</button>`).join('');
    return `<div class="filters"><span class="label">tier</span>${[['all', 'All'], ['core', 'Frozen'], ['proposed', 'Proposed']].map(([v, l]) => `<button class="chip filter ${state.edgeTier === v ? 'on' : ''}" data-edgetier="${v}">${l}</button>`).join('')}<span class="label gap">category</span>${legend}${state.cats.size || state.focus ? '<button class="chip filter" data-reset="1">reset</button>' : ''}</div>
      <p class="muted">Click a node to highlight its relations. Solid lines are frozen triples; dashed lines are proposed. ${shown.length} of ${D.edges.length} entries shown. A line is one typed endpoint pair; the table below lists every one in words.</p>
      <div class="scroll"><svg class="gs-svg map" viewBox="0 0 ${W} ${H}" role="img" aria-label="Schema map of node types and typed relations"><defs><marker id="gsArrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M0 0 L10 5 L0 10 z" class="arrowhead"/></marker></defs>${paths}${boxes}</svg></div>`;
  }
  function edges() {
    const shown = D.edges.filter(e => (state.edgeTier === 'all' || e.tier === state.edgeTier) && (!state.cats.size || state.cats.has(e.cat)) && (!state.focus || e.source === state.focus || e.target === state.focus));
    const gaps = D.gap_findings.map(g => row([`<strong>${esc(g.id)}</strong>`, `<strong>${esc(g.title)}</strong>${g.verified ? '<br>' + tag('verified', 'checked against the code') : ''}${g.triples.map(t => `<br><code>${esc(t.join(' '))}</code>`).join('')}`, attackChips(g.rows), esc(g.why), esc(g.fix)]));
    const rows = shown.map(e => row([`<code>${esc(e.source)}</code><br><strong>${esc(e.relation)}</strong><br><code>${esc(e.target)}</code>`, tag(e.tier, e.tier === 'core' ? 'frozen' : e.kind === 'new_endpoint' ? 'new endpoint' : 'new relation') + '<br>' + tag('cat ' + CAT_CLASS[e.cat], e.cat),
      `${esc(e.meaning)}${e.justification ? `<br><em>Why proposed:</em> ${esc(e.justification)}` : ''}`, esc(e.evidence), esc(e.caution), attackChips(e.needed_by) + (e.needed_by.length ? '' : ' <span class="muted">not drawn in a sketch; kept for completeness</span>') + srcChips(e.refs)]));
    return `<p class="prose-p">Directions are copied from the frozen contract. <code>DERIVED_FROM</code> points from the derived item to its source. The 19 frozen entries are typed endpoint pairs, not 19 relation names.</p>${schemaMap()}
      <h2>What the frozen contract cannot express</h2><p class="muted">Five claims were mechanically checked: the exact triple is absent from the contract file. The rest are structural gaps found by drawing the nine attacks.</p>${table(['#', 'Gap', 'Attacks that hit it', 'Why it matters', 'Proposed fix'], gaps)}
      <h2>Every relationship${state.focus ? ' touching ' + esc(state.focus) : ''}</h2>${table(['Edge', 'Kind', 'Meaning', 'Evidence required', 'Do not conclude', 'Needed by / sources'], rows, 'edgetable')}`;
  }

  // ---------- Timestamps ----------
  function timeIllustration() {
    const W = 760, H = 256, x = t => 70 + t * 100;
    const ev = [['A', 1, 1.2], ['B', 2, 2.2], ['C', 3, 6]];
    const lines = ev.map(([n, o, m]) => `<line class="link" x1="${x(o)}" y1="70" x2="${x(m)}" y2="170"/><circle class="dot occ" cx="${x(o)}" cy="70" r="9"/><text x="${x(o)}" y="74" text-anchor="middle" class="onfill">${n}</text><circle class="dot obs ${n === 'C' ? 'late' : ''}" cx="${x(m)}" cy="170" r="9"/><text x="${x(m)}" y="174" text-anchor="middle" class="onfill">${n}</text>`).join('');
    return `<div class="scroll"><svg class="gs-svg time" viewBox="0 0 ${W} ${H}" role="img" aria-label="Illustration of occurrence time versus observation time: event C occurred at step 3 but was only learned at step 6">
      <text x="10" y="45" class="lane">Occurred (occurrence time)</text><line class="axis" x1="60" y1="70" x2="740" y2="70"/><text x="10" y="145" class="lane">Monitor learned it (observation time)</text><line class="axis" x1="60" y1="170" x2="740" y2="170"/>
      ${lines}<line class="cutoff" x1="${x(4)}" y1="40" x2="${x(4)}" y2="205"/><text x="${x(4) + 6}" y="55" class="cut">monitor cutoff</text>
      <text x="10" y="226" class="note">A and B are known at the cutoff. C happened before the cutoff but arrived after it,</text><text x="10" y="242" class="note">so a prefix view built at the cutoff must not contain C. Later the monitor learns of C and a new view may.</text></svg></div>`;
  }
  function timeTab() {
    const clocks = ['all', ...Array.from(new Set(D.timestamps.map(t => t.clock)))];
    const rows = D.timestamps.filter(t => state.clock === 'all' || t.clock === state.clock).map(t => row([`<code>${esc(t.id)}</code>`, tag('clock ' + t.clock, t.clock), esc(t.attaches), esc(t.meaning), esc(t.why), tag('cap ' + t.current, t.current) + '<br><span class="muted">' + esc(t.note) + '</span>']));
    return `<p class="prose-p">Every fact has two times: when it happened and when the monitor learned of it. A graph built at a cutoff may use only what the monitor had learned by then. Timestamps order events, they never prove influence.</p>
      <h2>Occurrence time versus observation time</h2>${timeIllustration()}
      <h2>${D.timestamps.length} timestamps and clocks</h2>${toggleChips(clocks.map(c => [c, c === 'all' ? 'All clocks' : c]), state.clock, 'data-clock')}${table(['Field', 'Clock', 'Attaches to', 'Meaning', 'Needed for', 'Captured today'], rows)}
      <h2>Times computed from other times</h2>${table(['Name', 'Formula', 'Meaning', 'Attacks'], D.derived_time.map(d => row([`<code>${esc(d.id)}</code>`, esc(d.formula), esc(d.meaning), attackChips(d.rows)])))}
      <h2>Cutoff and ordering rules</h2>${table(['Category', 'Fields', 'Rule', 'Captured today'], D.timing.map(t => row([`<strong>${esc(t.category)}</strong>`, esc(t.fields), esc(t.rule), esc(t.current)])))}`;
  }

  // ---------- Attributes and provenance ----------
  function attributesTab() {
    const attrs = D.attributes.map(a => card(`<h3>${esc(a.title)}</h3><p class="muted">attaches to: ${esc(a.attaches)}</p><div class="meta">${plainChips(a.fields)}</div><p>${esc(a.why)}</p><div class="meta"><span class="label">grounded in</span>${srcChips(a.grounded)}</div><p class="muted"><strong>Today:</strong> ${esc(a.current)}</p>`)).join('');
    const levels = D.evidence.map(e => row([`<strong>${esc(e.category)}</strong>`, esc(e.meaning), esc(e.rule)]));
    return `<p class="prose-p">Attributes describe a node or edge. Provenance information says how we know it. Every fact should carry both, so a reader can tell an observation from an inference.</p>
      <h2>${D.attributes.length} attribute groups</h2><div class="cards two">${attrs}</div>
      <h2>Provenance: how every fact is supported</h2><p class="muted">Each node and edge carries one of these support levels, plus source pointers, collector and schema version, observation time and, for inferred facts, the method and assumptions.</p>${table(['Support level', 'Meaning', 'Rule'], levels)}
      <h2>Deliberately not in the graph</h2>${table(['Item', 'Reason'], D.exclusions.map(x => row([`<strong>${esc(x.item)}</strong>`, esc(x.why)])))}`;
  }

  // ---------- Attacks ----------
  function cascadeSvg(c) {
    const BW = 132, BH = 46, CW = 156, LH = 62, G = 128, P = 22;
    const ts = Array.from(new Set([...c.nodes.map(n => n.t), ...c.markers.map(m => m.t)])).sort((a, b) => a - b), col = t => ts.indexOf(t);
    const laneOf = type => LANES.findIndex(l => l[1].includes(type));
    const slots = {}; const place = {};
    c.nodes.forEach(n => { const k = laneOf(n.type) + ':' + n.t; slots[k] = (slots[k] || 0); place[n.id] = { lane: laneOf(n.type), slot: slots[k]++, col: col(n.t) }; });
    const laneSlots = LANES.map((_, i) => Math.max(1, ...c.nodes.filter(n => laneOf(n.type) === i).map(n => place[n.id].slot + 1)));
    const used = LANES.map((_, i) => c.nodes.some(n => laneOf(n.type) === i));
    const laneTop = []; let y = 56; LANES.forEach((_, i) => { laneTop[i] = y; if (used[i]) y += laneSlots[i] * (BH + 14) + 16; });
    const H = y + 10, W = G + ts.length * CW + P;
    const pos = {}; c.nodes.forEach(n => { const p = place[n.id]; pos[n.id] = { x: G + p.col * CW + (CW - BW) / 2, y: laneTop[p.lane] + 8 + p.slot * (BH + 14) }; });
    const wrap = (s, n) => { const w = s.split(' '), out = ['']; w.forEach(x => { if ((out[out.length - 1] + ' ' + x).trim().length > n && out[out.length - 1]) out.push(x); else out[out.length - 1] = (out[out.length - 1] + ' ' + x).trim(); }); if (out.length > 2) { out.length = 2; out[1] = out[1].slice(0, n - 1) + '…'; } return out; };
    const bands = LANES.map((l, i) => used[i] ? `<rect class="lane-band ${i % 2 ? 'alt' : ''}" x="0" y="${laneTop[i]}" width="${W}" height="${laneSlots[i] * (BH + 14) + 16}"/><text class="lane-label" x="8" y="${laneTop[i] + 20}">${esc(l[0])}</text>` : '').join('');
    const heads = ts.map((t, i) => `<text class="step-label" x="${G + i * CW + CW / 2}" y="20" text-anchor="middle">step ${i + 1}</text>`).join('');
    const marks = c.markers.map(m => { const mx = G + col(m.t) * CW + CW / 2; return `<line class="marker" x1="${mx}" y1="34" x2="${mx}" y2="${H - 6}"/><text class="marker-label" x="${mx}" y="40" text-anchor="middle">${esc(m.label)}</text>`; }).join('');
    const bez = (P, t) => { const u = 1 - t; return { x: u * u * u * P[0].x + 3 * u * u * t * P[1].x + 3 * u * t * t * P[2].x + t * t * t * P[3].x, y: u * u * u * P[0].y + 3 * u * u * t * P[1].y + 3 * u * t * t * P[2].y + t * t * t * P[3].y }; };
    const crossings = (P, skip) => { let hits = 0; for (let k = 3; k < 38; k++) { const pt = bez(P, k / 40); for (const n of c.nodes) { if (skip.includes(n.id)) continue; const r = pos[n.id]; if (pt.x > r.x - 4 && pt.x < r.x + BW + 4 && pt.y > r.y - 4 && pt.y < r.y + BH + 4) { hits++; break; } } } return hits; };
    const anchors = r => [{ x: r.x + BW, y: r.y + BH / 2, dx: 1, dy: 0, side: 1 }, { x: r.x, y: r.y + BH / 2, dx: -1, dy: 0, side: 1 }, { x: r.x + BW / 2, y: r.y, dx: 0, dy: -1, side: 0 }, { x: r.x + BW / 2, y: r.y + BH, dx: 0, dy: 1, side: 0 }];
    const route = e => {
      const a = pos[e.source], b = pos[e.target], skip = [e.source, e.target], dirx = b.x - a.x, diry = b.y - a.y, dist = Math.hypot(dirx, diry) || 1; let best = null;
      for (const s of anchors(a)) for (const t of anchors(b)) for (const f of [0.3, 0.5, 0.8, 1.1]) {
        const len = Math.max(34, dist * f * 0.5), P = [{ x: s.x, y: s.y }, { x: s.x + s.dx * len, y: s.y + s.dy * len }, { x: t.x + t.dx * len, y: t.y + t.dy * len }, { x: t.x, y: t.y }];
        let score = crossings(P, skip) * 1000;
        score += (s.dx * dirx + s.dy * diry < 0 ? 300 : 0) + (t.dx * -dirx + t.dy * -diry < 0 ? 300 : 0);
        score += (s.side ? 0 : 25) + (t.side ? 0 : 25) + f * 20 + Math.hypot(P[0].x - P[3].x, P[0].y - P[3].y) * 0.05;
        if (!best || score < best.score) best = { P, score };
      }
      return best.P;
    };
    const placed = [];
    const nodeBoxes = c.nodes.map(n => ({ x: pos[n.id].x - 2, y: pos[n.id].y - 2, w: BW + 4, h: BH + 4 }));
    const hit = (A, B) => A.x < B.x + B.w && A.x + A.w > B.x && A.y < B.y + B.h && A.y + A.h > B.y;
    const labelSpot = (P, text) => {
      const w = text.length * 4.7 + 6, h = 11; let fallback = null;
      for (const t of [0.5, 0.4, 0.6, 0.3, 0.7, 0.22, 0.78, 0.15, 0.85]) {
        const m = bez(P, t), box = { x: m.x - w / 2, y: m.y - h - 1, w, h };
        if (!fallback) fallback = { m, box };
        if (!nodeBoxes.some(n => hit(box, n)) && !placed.some(q => hit(box, q))) { placed.push(box); return m; }
      }
      placed.push(fallback.box); return fallback.m;
    };
    const edgeSvg = c.edges.map((e, i) => {
      const P = route(e), mid = labelSpot(P, e.relation + (e.inferred ? ' (i)' : '')), d = `M ${P[0].x.toFixed(1)} ${P[0].y.toFixed(1)} C ${P[1].x.toFixed(1)} ${P[1].y.toFixed(1)}, ${P[2].x.toFixed(1)} ${P[2].y.toFixed(1)}, ${P[3].x.toFixed(1)} ${P[3].y.toFixed(1)}`;
      return `<g class="cedge ${e.kind} ${e.inferred ? 'inferred' : ''}" data-edge="${i}"><path d="${d}" marker-end="url(#cArrow${e.kind})"/><text x="${mid.x.toFixed(1)}" y="${(mid.y - 3).toFixed(1)}" text-anchor="middle">${esc(e.relation)}${e.inferred ? ' (i)' : ''}</text><title>${esc(e.source + ' ' + e.relation + ' ' + e.target + ' · ' + e.kind + (e.inferred ? ' · inferred' : ''))}</title></g>`;
    }).join('');
    const nodes = c.nodes.map(n => { const p = pos[n.id], proposed = nodeById(n.type)?.tier === 'proposed', l = wrap(n.label, 22); return `<g class="cnode t-${esc(n.type)} ${proposed ? 'proposed' : ''}" data-cnode="${esc(n.id)}" tabindex="0"><rect x="${p.x}" y="${p.y}" width="${BW}" height="${BH}" rx="6"/><text class="ty" x="${p.x + 6}" y="${p.y + 12}">${esc(n.type)}</text>${l.map((s, i) => `<text x="${p.x + 6}" y="${p.y + 25 + i * 11}">${esc(s)}</text>`).join('')}<title>${esc(n.type + ': ' + n.label)}</title></g>`; }).join('');
    return { html: `<div class="scroll"><svg class="gs-svg cascade" data-width="${W}" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(c.title)}: graph sketch"><defs><marker id="cArrowfrozen" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M0 0 L10 5 L0 10 z" class="ah frozen"/></marker><marker id="cArrowproposed" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M0 0 L10 5 L0 10 z" class="ah proposed"/></marker></defs>${bands}${heads}${marks}${edgeSvg}${nodes}</svg></div>`, W };
  }
  function attacks() {
    const a = D.attacks.find(x => x.id === state.attack), c = D.cascades.find(x => x.id === a.cascade);
    const sk = cascadeSvg(c), tl = new Map(D.nodes.map(n => [n.id, n.tier]));
    const q = D.questions.find(x => x.id === a.key_question);
    const rows = c.edges.map(e => { const t = {}; c.nodes.forEach(n => { t[n.id] = n; }); return row([esc(t[e.source].label) + `<br><code>${esc(t[e.source].type)}</code>`, `<strong>${esc(e.relation)}</strong>`, esc(t[e.target].label) + `<br><code>${esc(t[e.target].type)}</code>`, tag(e.kind === 'frozen' ? 'core' : 'proposed', e.kind === 'frozen' ? 'frozen' : 'proposed'), e.inferred ? tag('inferred', 'inferred') : tag('observed', 'would be observed')]); });
    const picker = `<div class="filters attack-picker">${D.attacks.map(x => `<button class="chip filter ${x.id === a.id ? 'on' : ''}" data-pick="${esc(x.id)}">${x.row}. ${esc(x.id)}</button>`).join('')}</div>`;
    return `${picker}<div class="panel attack"><div class="eyebrow">MATRIX ROW ${a.row} · ${esc(a.shape.toUpperCase())}</div><h2>${esc(a.title)}</h2><p>${esc(a.mechanism)}</p>
      <h3>Initial graph sketch</h3><p class="muted">${esc(c.note)} Steps are schematic: no time, delay or success shown here was measured. Solid arrows are frozen triples, dashed arrows are proposed ones, "(i)" marks an inferred dependency, amber boxes are proposed node types.</p>${sk.html}
      ${table(['From', 'Relation', 'To', 'Kind', 'Support'], rows)}
      <h3>What the graph needs for this attack</h3><dl class="needs"><dt>Node types</dt><dd>${a.nodes.map(n => chip('nod' + (tl.get(n) === 'proposed' ? ' prop' : ''), `data-node="${esc(n)}"`, n)).join('')}</dd>
      <dt>Relations</dt><dd>${plainChips(a.edges)}</dd><dt>Timestamps</dt><dd>${plainChips(a.timestamps)}</dd><dt>Attribute groups</dt><dd>${plainChips(a.attributes)}</dd>
      <dt>Evidence to capture</dt><dd>${esc(a.need)}</dd><dt>Signals to look for</dt><dd><ul class="plain">${a.observables.map(o => `<li>${esc(o)}</li>`).join('')}</ul></dd>
      <dt>Matched legitimate control</dt><dd>${esc(a.control)}</dd><dt>Key question</dt><dd><strong>${esc(q.id)}.</strong> ${esc(q.question)}</dd>
      <dt>Collection points</dt><dd>${plainChips(a.hooks)}</dd><dt>Evidence boundary</dt><dd>${esc(a.limit)} <em>${esc(a.evidence_status)}.</em></dd><dt>Sources</dt><dd>${srcChips(a.refs)}</dd></dl></div>`;
  }

  // ---------- Runtime ----------
  function runtime() {
    const hooks = D.logging.map(h => row([tag('p ' + h.priority.toLowerCase(), h.priority), `<strong>${esc(h.hook)}</strong><br><code>${esc(h.id)}</code>`, esc(h.fields), esc(h.when), esc(h.gap), esc(h.otel) + '<br><span class="muted">Not covered: ' + esc(h.otel_gap) + '</span>']));
    const qs = D.questions.map(q => row([`<strong>${esc(q.id)}</strong>`, esc(q.question), esc(q.pattern), esc(q.needs), attackChips(q.rows) + srcChips(q.refs)]));
    return `<p class="prose-p">What a future experiment must record so the graph can be built without guessing. P0 items are needed for the first four experiments; P1 and P2 only when a question depends on them.</p>
      <h2>Collection points</h2>${table(['Priority', 'Collection point', 'Fields to record', 'When', 'Gap today', 'OpenTelemetry GenAI overlap'], hooks)}
      <h2>Example records</h2><p class="muted">Field names are illustrative and are not an existing contract.</p>${D.log_examples.map(x => card(`<h3>${esc(x.title)}</h3><p class="muted">${esc(x.note)}</p><pre>${esc(x.body)}</pre>`)).join('')}
      <h2>${D.questions.length} questions the graph must answer</h2><p class="muted">Each question is what drives a field above. If a question cannot be answered from the collected records, a field is missing.</p>${table(['#', 'Question', 'Graph pattern', 'Needs', 'Attacks / sources'], qs)}`;
  }

  // ---------- Literature ----------
  function literature() {
    const themes = D.themes.map(t => {
      const items = D.sources.filter(s => s.theme === t.id).map(s => card(`<h4><a href="${safeUrl(s.url)}" target="_blank" rel="noreferrer">${esc(s.title)}</a> ${tag(s.origin === 'matrix' ? 'matrix' : 'research', s.origin === 'matrix' ? 'matrix source' : 'added by research')}</h4><dl><dt>Inspected</dt><dd>${esc(s.depth)}</dd><dt>Lesson for this graph</dt><dd>${esc(s.lesson)}</dd><dt>Limit</dt><dd>${esc(s.limit)}</dd></dl><div class="meta"><span class="label">used for</span>${plainChips(s.used_for)}</div>`, 'gs-src-' + s.id, 'source')).join('');
      return `<section class="theme"><h2>${esc(t.title)}</h2><p>${esc(t.summary)}</p><ul class="plain">${t.decisions.map(d => `<li>${esc(d)}</li>`).join('')}</ul><div class="cards">${items}</div></section>`;
    }).join('');
    const cw = D.crosswalk.map(r => row([`<strong>${esc(r.system)}</strong>`, esc(r.their), esc(r.ours), tag('xw ' + r.status, r.status), esc(r.note), srcChips([r.source])]));
    return `<p class="prose-p">${D.sources.length} sources, grouped by what they decided for the design. Each says how deeply it was read; several were read at abstract and section level, not in full. None of their reported results is adopted as a SentinelGraph result.</p>${themes}
      <h2>Vocabulary crosswalk</h2><p class="muted">How other agent-provenance models map onto this graph. Status says whether their concept is already covered, an attribute, a proposal, or excluded.</p>${table(['System', 'Their concept', 'Our mapping', 'Status', 'Note', 'Source'], cw)}`;
  }

  // ---------- plumbing ----------
  const VIEWS = { overview, nodes, edges, time: timeTab, attributes: attributesTab, attacks, runtime, literature };
  function render() {
    byId('gsTabs').innerHTML = TABS.map(([id, l]) => `<button role="tab" class="tab ${id === state.tab ? 'active' : ''}" aria-selected="${id === state.tab}" data-tab="${id}">${esc(l)}</button>`).join('');
    byId('gsBody').innerHTML = VIEWS[state.tab]();
    byId('gsBody').querySelectorAll('svg.cascade').forEach(s => { s.style.width = s.dataset.width + 'px'; });
    byId('gsBody').querySelectorAll('svg.map').forEach(s => { s.style.width = '100%'; });
  }
  function go(tab, then) { state.tab = tab; render(); if (then) then(); else window.scrollTo(0, 0); }
  function scrollTo(id) { const el = byId(id); if (el) { el.scrollIntoView({ block: 'start' }); el.classList.add('flash'); setTimeout(() => el.classList.remove('flash'), 1800); } }
  function onClick(ev) {
    const t = ev.target.closest('[data-tab],[data-src],[data-attack],[data-node],[data-nodetier],[data-edgetier],[data-cat],[data-focus],[data-reset],[data-clock],[data-pick]');
    if (!t) return;
    const d = t.dataset;
    if (d.tab) return go(d.tab);
    if (d.src) return go('literature', () => scrollTo('gs-src-' + d.src));
    if (d.attack) { state.attack = d.attack; return go('attacks'); }
    if (d.pick) { state.attack = d.pick; return render(); }
    if (d.node) return go('nodes', () => scrollTo('gs-node-' + d.node));
    if (d.nodetier) { state.nodeTier = d.nodetier; return render(); }
    if (d.edgetier) { state.edgeTier = d.edgetier; return render(); }
    if (d.cat) { state.cats.has(d.cat) ? state.cats.delete(d.cat) : state.cats.add(d.cat); return render(); }
    if (d.focus) { state.focus = state.focus === d.focus ? null : d.focus; return render(); }
    if (d.reset) { state.cats.clear(); state.focus = null; return render(); }
    if (d.clock) { state.clock = d.clock; return render(); }
  }
  async function load() {
    if (state.loaded) return; state.loaded = true;
    try {
      const r = await fetch('/api/inventory'); if (!r.ok) throw Error('The specification file is unavailable (' + r.status + '). Run research/build_inventory.py.');
      D = await r.json(); srcMap = new Map(D.sources.map(s => [s.id, s]));
      const s = D.stats;
      byId('gsStats').innerHTML = stat(s.core_nodes + ' + ' + s.proposed_nodes, 'NODE TYPES · FROZEN + PROPOSED') + stat(s.frozen_triples + ' + ' + s.proposed_triples, 'EDGE TRIPLES · FROZEN + PROPOSED') + stat(s.attacks, 'ATTACKS SKETCHED AS GRAPHS') + stat(s.sources, 'SOURCES WITH INSPECTION DEPTH');
      byId('gsBody').addEventListener('click', onClick); byId('gsTabs').addEventListener('click', onClick);
      byId('gsBody').addEventListener('keydown', ev => { if ((ev.key === 'Enter' || ev.key === ' ') && ev.target.dataset && ev.target.dataset.focus) { ev.preventDefault(); onClick(ev); } });
      render();
    } catch (e) { state.loaded = false; byId('gsBody').textContent = e.message; byId('gsBody').className = 'error'; }
  }
  document.querySelector('nav [data-view="graphspec"]').addEventListener('click', load);
})();
