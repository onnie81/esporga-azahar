// Copyright © 2026 Danele Murua
// SPDX-License-Identifier: MIT
(function () {
  const root = document.body.dataset.root || '';
  const $ = (s, e) => (e || document).querySelector(s);
  const $$ = (s, e) => Array.from((e || document).querySelectorAll(s));
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);
  const num = (n) => Number(n).toLocaleString('en-US');
  const good = (code) => code === 'exact' || code === 'ran';
  const pct = (p) => {
    if (p === null || p === undefined) return ['', 'grey'];
    if (Math.abs(p) < 1) return [(p < 0 ? '−' : '+') + Math.abs(p).toFixed(1) + '%', 'grey'];
    return [(p < 0 ? 'faster ' : 'slower ') + Math.abs(p).toFixed(1) + '%', p < 0 ? 'good' : 'bad'];
  };
  const setOn = (btns, pred) => btns.forEach((b) => {
    const on = !!pred(b);
    b.classList.toggle('on', on);
    if (b.getAttribute('role') === 'tab') b.setAttribute('aria-selected', on);
    else b.setAttribute('aria-pressed', on);
  });
  const resText = (r) => !r ? 'not run' : r[0] === 'differs' ? (r[1] > 0 ? num(r[1]) + ' px' : 'size differs') : r[0];

  const gs = $('#gamesearch');
  if (gs) gs.addEventListener('change', () => {
    const o = $$('#allgames option').find((o) => o.value === gs.value);
    if (o) location.href = root + 'g/' + o.dataset.slug + '.html';
  });

  // ------------------------------------------------------------ release
  const ag = $('#against');
  if (ag) ag.addEventListener('change', () => {
    if (!$$('#againstlist option').some((o) => o.value === ag.value)) return;
    const f = ag.dataset.build, d = ag.dataset.default;
    location.href = root + 'r/' + f + (ag.value === d ? '' : '--' + ag.value) + '.html';
  });
  const gd = $('#gdata');
  if (gd) {
    const D = JSON.parse(gd.textContent);
    let sort = 'change', filter = '', plat = 'NVIDIA 1×';
    const P = (r) => r.perf[plat] || { cols: [], spark: [], ch: null };
    const last = (r) => { const c = P(r).cols; return c.length ? c[c.length - 1] : null; };
    const spark = (v) => {
      const vals = v.filter((x) => x !== null);
      if (vals.length < 2) return '';
      const base = vals[0];
      return v.map((x, i) => x === null ? null : (2 + i * 116 / (v.length - 1)).toFixed(1) + ',' +
        Math.min(26, Math.max(2, 14 - (x / base - 1) * 40)).toFixed(1)).filter(Boolean).join(' ');
    };
    const render = () => {
      const f = filter.toLowerCase();
      let rows = D.rows.filter((r) => !f || r.t.toLowerCase().includes(f));
      if (sort === 'change') rows.sort((a, b) => (P(b).ch === null ? -1 : Math.abs(P(b).ch)) - (P(a).ch === null ? -1 : Math.abs(P(a).ch)));
      if (sort === 'slowest') rows.sort((a, b) => (last(b) === null ? -1 : last(b)) - (last(a) === null ? -1 : last(a)));
      if (sort === 'name') rows.sort((a, b) => a.t.localeCompare(b.t));
      $('#gbody').innerHTML = rows.map((r) => {
        const p = P(r), [d, dc] = pct(p.ch);
        const sv = p.spark.filter((x) => x !== null);
        const label = sv.length ? `Frame time ${sv[0].toFixed(2)} ms first, ${sv[sv.length - 1].toFixed(2)} ms last` : 'No frame times';
        return `<tr><td class="stick ell"><a href="${root}g/${r.s}.html" class="b">${esc(r.t)}</a></td>` +
          `<td class="r bb ${dc}" style="font-size:13px">${d || (p.ch === null ? 'n/a' : '')}</td>` +
          p.cols.map((v, i) => `<td class="mono r" style="font-size:13px;font-weight:${i === p.cols.length - 1 ? 700 : 400}">${v === null ? 'n/a' : v.toFixed(2)}</td>`).join('') +
          `<td><svg viewBox="0 0 120 28" width="120" height="28" role="img" aria-label="${label}"><line x1="0" y1="14" x2="120" y2="14" stroke="#E5E7EB"></line><polyline points="${spark(p.spark)}" fill="none" stroke="#334155" stroke-width="1.6"></polyline></svg></td>` +
          r.st.map((s) => `<td><span class="b ${s[1]}" style="font-size:13px">${esc(s[0])}</span></td>`).join('') +
          `<td class="mono r" style="font-size:13px">${r.n}</td></tr>`;
      }).join('');
      $('#gcount').textContent = rows.length + ' of ' + D.rows.length;
    };
    $$('[data-sort]').forEach((b) => b.addEventListener('click', () => { sort = b.dataset.sort; setOn($$('[data-sort]'), (x) => x.dataset.sort === sort); render(); }));
    $('#gfilter').addEventListener('input', (e) => { filter = e.target.value; render(); });
    $('#perfplat').addEventListener('change', (e) => { if (D.rows.length && D.rows[0].perf[e.target.value]) { plat = e.target.value; render(); } });
    render();
  }

  // ------------------------------------------------------------ game
  const gm = $('#gamedata');
  if (gm) {
    const G = JSON.parse(gm.textContent);
    const nameOf = Object.fromEntries(G.builds.map((b) => [b[1], b[0]]));
    const labelOf = Object.fromEntries(G.builds.map((b) => [b[0], b[1]]));
    const platOf = { 'NVIDIA': 'nvidia', 'lavapipe': 'lavapipe', 'Adreno 740': 'turnip-a740', 'Mali-G610': 'panvk-g610' };
    let build = G.builds[0][0], plat = 'nvidia', conf = 'x1', n = 40;
    let frame = +(location.hash.slice(1)) || G.states[0].frame;
    if (!G.states.some((s) => s.frame === frame)) frame = G.states[0].frame;
    const ki = (p, c) => G.cells.findIndex((x) => x[0] === p && x[1] === c);
    const res = (st, b, k) => (st.r[b] || {})[k] || null;
    const img = (kind, b, p, c) => root + 'img/' + kind + '/' + (b ? b + '/' : '') + p + '/' + c + '/' + G.slug + '_' + frame + '_' + n + (kind === 'heat' ? '.png' : '.webp');
    const fig = (src, alt, cap) => src ? `<figure><img src="${src}" alt="${esc(alt)}"><figcaption>${cap}</figcaption></figure>`
      : `<figure><div class="none">${esc(alt)}</div><figcaption>${cap}</figcaption></figure>`;
    const older = (st, k) => {
      const i = G.chron.indexOf(build);
      for (let j = i - 1; j >= 0; j--) { const r = res(st, G.chron[j], k); if (r) return [G.chron[j], r]; }
      return null;
    };
    const render = () => {
      const st = G.states.find((s) => s.frame === frame);
      $$('#confs .btn').forEach((b) => { b.hidden = ki(plat, b.dataset.conf) < 0; });
      if (ki(plat, conf) < 0) conf = 'x1';
      const k = ki(plat, conf), drawn = G.cells[k][3];
      setOn($$('#confs .btn'), (b) => b.dataset.conf === conf);
      setOn($$('#frames .btn'), (b) => +b.dataset.n === n);
      $('#frames').parentElement.hidden = !drawn;
      $$('#tabs .btn').forEach((b) => {
        const s = G.states.find((x) => x.frame === +b.dataset.frame), r = res(s, build, k), t = $('.st', b);
        t.textContent = r ? (good(r[0]) ? r[0] : '▼ ' + resText(r)) : 'not run';
        t.className = 'st ' + (r && !good(r[0]) ? 'bad' : 'grey');
      });
      setOn($$('#tabs .btn'), (b) => +b.dataset.frame === frame);
      const r = res(st, build, k), o = older(st, k), bl = labelOf[build], pl = $('#gplat').value;
      let main = 'not run', mcls = 'grey', sub = '';
      if (r) {
        const h = r[n === 10 ? 5 : 6];
        if (r[0] === 'differs') {
          const px = r[n === 10 ? 3 : 4];
          main = (o && good(o[1][0]) ? '▼ ' : '') + (px > 0 ? num(px) + ' px differ' : px === 0 ? 'exact at frame ' + n : 'size differs');
          mcls = px === 0 ? 'ink' : 'bad';
          sub = [h ? `largest Δ ${h[3]} of 255 · ${num(h[2])} px over 8` : '', o ? `${resText(o[1])} in ${labelOf[o[0]] || o[0]}` : ''].filter(Boolean).join(' · ');
        } else {
          main = good(r[0]) ? r[0] : (o && good(o[1][0]) ? '▼ ' : '') + r[0];
          mcls = good(r[0]) ? 'ink' : 'bad';
          sub = [r[2] ? r[2].toFixed(2) + ' ms' : '', !good(r[0]) && o ? `${resText(o[1])} in ${labelOf[o[0]] || o[0]}` : ''].filter(Boolean).join(' · ');
        }
      }
      $('#dmain').textContent = main; $('#dmain').className = mcls; $('#dsub').textContent = sub;
      let figs = '';
      if (drawn) {
        const ref = img('ref', null, plat, conf), h = r ? r[n === 10 ? 5 : 6] : null;
        const cap = `${esc(bl)} · ${esc(pl)}`;
        figs += fig(ref, `Golden picture, state ${frame}, frame ${n}`, plat === 'nvidia' ? 'Golden' : 'Golden · ' + esc(pl));
        if (r && r[0] === 'differs' && h) {
          figs += fig(img('run', build, plat, conf), `${bl} on ${pl}, state ${frame}, frame ${n}`, cap);
          figs += fig(img('heat', build, plat, conf), 'Difference by size: yellow 1 to 2, orange 3 to 8, magenta over 8',
            `<span class="sw"><i style="background:#FDE047;border:1px solid #A16207"></i>Δ 1–2 · ${num(h[0])}</span><span class="sw"><i style="background:#F97316"></i>Δ 3–8 · ${num(h[1])}</span><span class="sw"><i style="background:#DB2777"></i>Δ &gt;8 · ${num(h[2])}</span>`);
        } else if (r && good(r[0])) {
          figs += fig(ref, `${bl} on ${pl}, state ${frame}, frame ${n}`, cap) + fig(null, 'No difference', 'Difference');
        } else {
          figs += fig(null, r ? r[0] : 'not run', cap) + fig(null, 'No picture', 'Difference');
        }
      } else {
        figs += fig(root + 'img/ref/nvidia/x1/' + G.slug + '_' + frame + '_40.webp', `Golden picture, state ${frame}`, 'Golden · NVIDIA');
        figs += fig(null, r ? (good(r[0]) ? 'Nothing drawn · ran' : r[0]) : 'not run', `${esc(bl)} · ${esc(pl)}`);
      }
      $('#pics').innerHTML = figs;
      $('#histtitle').textContent = `State ${frame} by build`;
      $('#histbody').innerHTML = G.builds.filter((b) => b[0] !== 'golden').map((b) => {
        const row = st.r[b[0]] || {};
        return `<tr><td class="stick"><a href="${root}r/${b[0]}.html" class="b">${esc(b[1])}</a></td>` +
          G.cells.map((c, j) => { const x = row[j] || null; return `<td class="b ${!x ? 'grey' : good(x[0]) ? 'ink' : 'bad'}">${esc(resText(x))}</td>`; }).join('') +
          `<td class="mono r">${row[0] && row[0][2] ? row[0][2].toFixed(2) : 'n/a'}</td></tr>`;
      }).join('');
      $('#charttitle').textContent = `Frame time, state ${frame}, NVIDIA 1×`;
      const pts = G.chron.map((b) => [b, (res(st, b, 0) || [])[2] || null]).filter((x) => x[1]);
      const svg = $('#chart');
      if (pts.length >= 2) {
        const vs = pts.map((x) => x[1]);
        let lo = Math.floor(Math.min(...vs) * 0.95), hi = Math.ceil(Math.max(...vs) * 1.05);
        if (hi <= lo) hi = lo + 1;
        const poly = pts.map((x, i) => `${(i * 400 / (pts.length - 1)).toFixed(1)},${(200 - (x[1] - lo) / (hi - lo) * 200).toFixed(1)}`).join(' ');
        svg.innerHTML = `<line x1="0" y1="0" x2="400" y2="0" stroke="#F3F4F6" vector-effect="non-scaling-stroke"></line><line x1="0" y1="100" x2="400" y2="100" stroke="#F3F4F6" vector-effect="non-scaling-stroke"></line><line x1="0" y1="200" x2="400" y2="200" stroke="#D1D5DB" vector-effect="non-scaling-stroke"></line><polyline points="${poly}" fill="none" stroke="#334155" stroke-width="2" vector-effect="non-scaling-stroke"></polyline>`;
        svg.setAttribute('aria-label', `Frame time of state ${frame} on NVIDIA 1x: ` + pts.map((x) => `${x[1].toFixed(2)} ms in ${labelOf[x[0]] || x[0]}`).join(', '));
        $('#chy').innerHTML = `<span>${hi} ms</span><span>${((hi + lo) / 2).toFixed(1)} ms</span><span>${lo} ms</span>`;
        const pick = [...new Set([0, Math.round((pts.length - 1) / 3), Math.round(2 * (pts.length - 1) / 3), pts.length - 1])];
        $('#chx').innerHTML = pick.map((i) => `<span>${esc(labelOf[pts[i][0]] || pts[i][0])}</span>`).join('');
      } else {
        svg.innerHTML = ''; svg.setAttribute('aria-label', 'Not enough builds measured');
        $('#chy').innerHTML = ''; $('#chx').innerHTML = `<span>${pts.length ? esc(labelOf[pts[0][0]]) + ' · ' + pts[0][1].toFixed(2) + ' ms' : 'n/a'}</span>`;
      }
      $('#crumbbuild').textContent = bl; $('#crumbbuild').href = root + 'r/' + build + '.html';
    };
    $$('#tabs .btn').forEach((b) => b.addEventListener('click', () => { frame = +b.dataset.frame; history.replaceState(null, '', '#' + frame); render(); }));
    $$('#confs .btn').forEach((b) => b.addEventListener('click', () => { conf = b.dataset.conf; render(); }));
    $$('#frames .btn').forEach((b) => b.addEventListener('click', () => { n = +b.dataset.n; render(); }));
    $('#gbuild').addEventListener('change', (e) => { if (nameOf[e.target.value]) { build = nameOf[e.target.value]; render(); } });
    $('#gplat').addEventListener('change', (e) => { if (platOf[e.target.value]) { plat = platOf[e.target.value]; render(); } });
    render();
  }

  // ------------------------------------------------------------ compare
  const cd = $('#cdata');
  if (cd) {
    const C = JSON.parse(cd.textContent), NC = C.cells.length;
    const nameOf = Object.fromEntries(C.builds.map((b) => [b[1], b[0]]));
    const B = Object.fromEntries(C.builds.map((b) => [b[0], { label: b[1], date: b[2] }]));
    const chron = C.builds.filter((b) => b[0] !== 'golden').slice().sort((a, b) => a[2].localeCompare(b[2])).map((b) => b[0]);
    const q = new URLSearchParams(location.search);
    const rels = C.builds.filter((b) => b[0] !== 'golden');
    let to = nameOf[q.get('to')] || (rels[0] || [])[0], from = nameOf[q.get('from')] || (rels[1] || rels[0] || [])[0], game = q.get('game') || '';
    const on = { broke: true, fixed: true, slower: true, faster: true, failing: false };
    $('#cfrom').value = B[from] ? B[from].label : ''; $('#cto').value = B[to] ? B[to].label : ''; $('#cgame').value = game;
    const between = () => chron.filter((b) => B[b].date > (B[from].date || '') && B[b].date <= B[to].date);
    const first = (si, k, pred) => { for (const b of between()) { const x = C.r[b][si * NC + k]; if (x && pred(x)) return b; } return to; };
    const render = () => {
      if (!C.r[from] || !C.r[to]) return;
      const ra = C.r[from], rb = C.r[to], all = [];
      C.states.forEach((s, si) => {
        if (game && s[1] !== game) return;
        for (let k = 0; k < NC; k++) {
          const a = ra[si * NC + k], b = rb[si * NC + k];
          if (!a || !b) continue;
          const base = { game: s[1], slug: s[0], frame: s[2], platform: C.cells[k] };
          if (good(a[0]) && !good(b[0])) all.push({ ...base, k: 'broke', change: '▼ broke', cls: 'bad', a: resText(a), b: resText(b), first: first(si, k, (x) => !good(x[0])), o: 0 });
          else if (!good(a[0]) && good(b[0])) all.push({ ...base, k: 'fixed', change: '▲ fixed', cls: 'good', a: resText(a), b: resText(b), first: first(si, k, (x) => good(x[0])), o: 1 });
          else if (!good(a[0]) && !good(b[0])) all.push({ ...base, k: 'failing', change: a[0] === b[0] ? b[0] + ', unchanged' : b[0], cls: 'grey', a: resText(a), b: resText(b), first: to, o: 4 });
          if (k === 0 && a[2] && b[2]) {
            const p = (b[2] / a[2] - 1) * 100;
            if (p >= 5) all.push({ ...base, k: 'slower', change: 'slower ' + p.toFixed(1) + '%', cls: 'bad', a: a[2].toFixed(2) + ' ms', b: b[2].toFixed(2) + ' ms', first: to, o: 2, p: -p });
            if (p <= -5) all.push({ ...base, k: 'faster', change: 'faster ' + (-p).toFixed(1) + '%', cls: 'good', a: a[2].toFixed(2) + ' ms', b: b[2].toFixed(2) + ' ms', first: to, o: 3, p: p });
          }
        }
      });
      const n = (k) => all.filter((x) => x.k === k).length;
      const cm = C.commits[from + '|' + to];
      $('#ckpis').innerHTML = [['Fixed, all configs', n('fixed') ? '▲ ' + n('fixed') : '0', n('fixed') ? 'good' : 'grey'],
        ['Broke, all configs', n('broke') ? '▼ ' + n('broke') : '0', n('broke') ? 'bad' : 'grey'],
        ['Faster 5%+, NVIDIA 1×', n('faster'), ''], ['Slower 5%+, NVIDIA 1×', n('slower'), ''],
        ['Commits', cm === undefined ? 'n/a' : cm, '']].map((x) => `<div class="card kpi"><div class="l">${x[0]}</div><div class="v ${x[2]}">${x[1]}</div></div>`).join('');
      $$('#chips .btn').forEach((b) => { $('.n', b).textContent = n(b.dataset.k); });
      setOn($$('#chips .btn'), (b) => on[b.dataset.k]);
      const rows = all.filter((x) => on[x.k]).sort((x, y) => x.o - y.o || (x.p || 0) - (y.p || 0) || x.game.localeCompare(y.game));
      const shown = rows.slice(0, 500);
      $('#cha').textContent = B[from].label; $('#chb').textContent = B[to].label;
      $('#cbody').innerHTML = shown.map((r) => `<tr><td class="stick ell"><a href="${root}g/${r.slug}.html#${r.frame}" class="b">${esc(r.game)}</a></td>` +
        `<td class="bb ${r.cls}">${esc(r.change)}</td><td>${esc(r.platform)}</td><td class="mono" style="font-size:13px">${r.frame}</td>` +
        `<td>${esc(r.a)}</td><td>${esc(r.b)}</td><td><a href="${root}r/${r.first}.html" class="mono" style="font-size:13px">${esc(B[r.first] ? B[r.first].label : r.first)}</a></td></tr>`).join('');
      $('#cshown').textContent = `${shown.length} of ${rows.length} rows`;
      const u = new URLSearchParams({ from: B[from].label, to: B[to].label });
      if (game) u.set('game', game);
      history.replaceState(null, '', '?' + u);
    };
    $('#cfrom').addEventListener('change', (e) => { if (nameOf[e.target.value]) { from = nameOf[e.target.value]; render(); } });
    $('#cto').addEventListener('change', (e) => { if (nameOf[e.target.value]) { to = nameOf[e.target.value]; render(); } });
    $('#cgame').addEventListener('change', (e) => { game = e.target.value; render(); });
    $$('#chips .btn').forEach((b) => b.addEventListener('click', () => { on[b.dataset.k] = !on[b.dataset.k]; render(); }));
    render();
  }
})();
