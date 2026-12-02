/* SE Trainer front end (no build step). */
'use strict';
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const view = $('#view');
const S = { meta: null, cleanup: [] };

const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const md = (s) => DOMPurify.sanitize(marked.parse(String(s ?? '')));
const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
const fmtDate = (s) => (s ? new Date(s).toLocaleString([], { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' }) : '');
const fmtDay = (s) => (s ? new Date(s).toLocaleDateString([], { month: 'short', day: 'numeric' }) : '');
const num = (v, d = 0) => (v == null ? '–' : Number(v).toFixed(d));
const skillName = (id) => S.meta.skills.find((s) => s.id === id)?.name || id;
const subjName = (id) => S.meta.subjects.find((s) => s.id === id)?.name || id;
const levelName = (id) => S.meta.levels.find((l) => l.id === id)?.name || id;
const focusName = (id) => S.meta.focuses.find((f) => f.id === id)?.name || id;
const skillColor = (id) => css(`--s${S.meta.skills.findIndex((s) => s.id === id) + 1}`);
const scoreClass = (s) => (s == null ? '' : s >= 80 ? 'good' : s >= 60 ? 'warn' : 'bad');

function toast(msg) {
  const t = $('#toast');
  t.textContent = msg;
  t.classList.add('show');
  clearTimeout(t._h);
  t._h = setTimeout(() => t.classList.remove('show'), 2600);
}

async function api(method, path, body) {
  const r = await fetch(path, {
    method, credentials: 'same-origin',
    headers: body !== undefined ? { 'Content-Type': 'application/json' } : {},
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  if (r.status === 401 && path !== '/api/login') { showLogin(); throw new Error('auth'); }
  const ct = r.headers.get('content-type') || '';
  const data = ct.includes('json') ? await r.json() : r;
  if (!r.ok) throw new Error(data.error || `HTTP ${r.status}`);
  return data;
}

function cleanup() { S.cleanup.forEach((f) => { try { f(); } catch (e) { /* ignore */ } }); S.cleanup = []; }

/* ---------- login / boot ---------- */
function showLogin() {
  cleanup();
  $('#nav').hidden = true;
  view.innerHTML = `<div class="login card"><img src="/icons/icon-192.png" alt=""><h1>SE Trainer</h1>
    <p class="muted">Systems engineering practice with Claude feedback</p>
    <form><input type="password" id="pw" placeholder="Password" autocomplete="current-password" required>
    <button class="primary">Sign in</button><div class="err" id="err"></div></form></div>`;
  $('form', view).onsubmit = async (e) => {
    e.preventDefault();
    try { await api('POST', '/api/login', { password: $('#pw').value }); boot(); }
    catch (err) { $('#err').textContent = err.message; }
  };
  $('#pw').focus();
}

async function boot() {
  try { S.meta = await api('GET', '/api/meta'); } catch { return; }
  $('#nav').hidden = false;
  if (!location.hash) location.hash = '#/dashboard';
  route();
}

const setNav = (n) => $$('#nav a').forEach((a) => a.classList.toggle('active', a.dataset.nav === n));
const routes = {
  dashboard: viewDashboard, practice: viewPractice, active: viewActive, history: viewHistory, settings: viewSettings, attempt: viewAttempt,
};
async function route() {
  if (!S.meta) return;
  cleanup();
  const [name, arg] = location.hash.replace(/^#\/?/, '').split('?')[0].split('/');
  setNav(name === 'attempt' ? '' : name);
  view.innerHTML = '<div class="spinner"></div>';
  try { await (routes[name] || viewDashboard)(arg); } catch (e) { if (e.message !== 'auth') view.innerHTML = `<div class="card err">${esc(e.message)}</div>`; }
  window.scrollTo(0, 0);
}
window.addEventListener('hashchange', route);

/* ---------- dashboard ---------- */
function gaugeSVG(value, levels, targetThr) {
  const cx = 160, cy = 150, R = 120, w = 22;
  const pt = (v, r) => { const a = Math.PI * (1 - v / 100); return [cx + r * Math.cos(a), cy - r * Math.sin(a)]; };
  const arc = (a, b) => { const [x1, y1] = pt(a, R), [x2, y2] = pt(b, R); return `M${x1},${y1} A${R},${R} 0 0 1 ${x2},${y2}`; };
  const bounds = [0, 25, 50, 75, 100];
  let s = `<svg class="gauge" viewBox="0 0 320 190" role="img" aria-label="Overall skill ${value.toFixed(0)} of 100">`;
  for (let i = 0; i < 4; i++) {
    s += `<path d="${arc(bounds[i] + 0.6, bounds[i + 1] - 0.6)}" stroke="var(--band${i + 1})" stroke-width="${w}" fill="none"/>`;
    const [lx, ly] = pt((bounds[i] + bounds[i + 1]) / 2, R + 24);
    s += `<text class="lab" x="${lx}" y="${ly}" text-anchor="middle">${esc(levels[i].name.replace(' (Entry)', '').replace(' / Lead', ''))}</text>`;
  }
  const [t1x, t1y] = pt(targetThr, R - w / 2 - 4), [t2x, t2y] = pt(targetThr, R + w / 2 + 4);
  s += `<line x1="${t1x}" y1="${t1y}" x2="${t2x}" y2="${t2y}" stroke="var(--text)" stroke-width="3" stroke-dasharray="3 2"/>`;
  const [nx, ny] = pt(value, R - 6);
  s += `<line x1="${cx}" y1="${cy}" x2="${nx}" y2="${ny}" stroke="var(--text)" stroke-width="4" stroke-linecap="round"/>
    <circle cx="${cx}" cy="${cy}" r="9" fill="var(--text)"/>
    <text x="${cx}" y="${cy + 36}" text-anchor="middle" font-size="30" font-weight="800">${value.toFixed(0)}</text></svg>`;
  return s;
}

async function viewDashboard() {
  const d = await api('GET', '/api/dashboard');
  const tgt = S.meta.levels.find((l) => l.id === d.target_level);
  const sorted = Object.entries(d.ratings).sort((a, b) => b[1] - a[1]);
  const [best, worst] = [sorted[0], sorted[sorted.length - 1]];
  view.innerHTML = `
  <div class="page-head"><div><h1>Dashboard</h1><div class="muted">Target role: <b>${esc(tgt.name)}</b> · <a href="#/settings">change</a></div></div>
    <div class="row"><a class="btn" href="#/practice?subject=${d.recommended}">Practice weakest: ${esc(subjName(d.recommended))}</a><a class="btn primary" href="#/practice">New practice</a></div></div>
  <div class="grid g-dash">
    <div class="card"><h2>Role readiness</h2>${gaugeSVG(d.overall, S.meta.levels, tgt.threshold)}
      <p style="text-align:center;margin:.25rem 0 1rem">Current level: <b>${esc(d.overall_level)}</b></p>
      <div class="row spread small"><span>Ready for ${esc(tgt.name)}</span><b>${num(d.readiness)}%</b></div>
      <div class="bar" role="progressbar" aria-valuenow="${num(d.readiness)}" aria-valuemin="0" aria-valuemax="100"><span style="width:${d.readiness}%"></span></div>
      <p class="muted small">Dashed mark = target for ${esc(tgt.name)} (${tgt.threshold}). Skill scale 0–100 across all role levels.</p></div>
    <div class="stack">
      <div class="tiles">
        <div class="card tile"><div class="label">Problems graded</div><div class="value">${d.graded}</div><div class="sub">${d.queue ? d.queue + ' job(s) running' : 'all caught up'}</div></div>
        <div class="card tile"><div class="label">Avg score (last 10)</div><div class="value">${num(d.avg_last10)}</div><div class="sub">all-time ${num(d.avg_score)}</div></div>
        <div class="card tile"><div class="label">Strongest</div><div class="value" style="font-size:1.1rem">${esc(skillName(best[0]))}</div><div class="sub">${num(best[1])}</div></div>
        <div class="card tile"><div class="label">Weakest</div><div class="value" style="font-size:1.1rem">${esc(skillName(worst[0]))}</div><div class="sub">${num(worst[1])}</div></div>
      </div>
      <div class="card"><div class="row spread"><h2>Skill growth over time</h2><span class="muted small">Click legend items to show/hide</span></div><div class="chart-box"><canvas id="cLine"></canvas></div></div>
    </div>
  </div>
  <div class="grid g-2" style="margin-top:16px">
    <div class="card"><h2>Strengths &amp; weaknesses</h2><div class="chart-box tall"><canvas id="cRadar"></canvas></div></div>
    <div class="card"><h2>Skill ratings</h2><div class="skill-list">${sorted.map(([k, v]) => `
      <div class="skill-row"><span><span class="dot" style="background:${skillColor(k)}"></span>${esc(skillName(k))}</span>
      <div class="track" title="${esc(skillName(k))}: ${num(v, 1)} (${d.counts[k] || 0} graded)"><div class="fill" style="width:${v}%;background:${skillColor(k)}"></div><div class="tick" style="left:${tgt.threshold}%"></div></div>
      <span class="val">${num(v)}</span></div>`).join('')}</div>
      <p class="muted small">Tick = ${esc(tgt.name)} target. Ratings rise when you beat the expected score for a problem's difficulty.</p>
      <h3>Recent work</h3><div class="list">${d.recent.map(attemptItem).join('') || '<p class="muted">No attempts yet. Start a practice problem.</p>'}</div></div>
  </div>`;

  const grid = css('--border'), txt = css('--text-2'), ink = css('--text');
  Chart.defaults.color = txt; Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
  const labels = d.history.map((h, i) => (i === 0 ? 'Start' : `#${i}`));
  const ds = [{ label: 'Overall', data: d.history.map((h) => h.overall), borderColor: ink, backgroundColor: ink, borderWidth: 3, pointRadius: 3, tension: 0.25 }];
  S.meta.skills.forEach((s) => ds.push({ label: s.name, data: d.history.map((h) => h.ratings[s.id]), borderColor: skillColor(s.id), backgroundColor: skillColor(s.id), borderWidth: 2, pointRadius: 2, tension: 0.25, hidden: d.history.length > 1 ? false : true }));
  const line = new Chart($('#cLine'), {
    type: 'line', data: { labels, datasets: ds },
    options: { maintainAspectRatio: false, interaction: { mode: 'index', intersect: false },
      scales: { y: { min: 0, max: 100, grid: { color: grid }, title: { display: true, text: 'Rating' } }, x: { grid: { display: false } } },
      plugins: { legend: { position: 'bottom', labels: { boxWidth: 10, boxHeight: 10 } },
        tooltip: { callbacks: { title: (it) => { const h = d.history[it[0].dataIndex]; return `${it[0].label} · ${fmtDate(h.ts)}`; }, label: (c) => `${c.dataset.label}: ${num(c.parsed.y, 1)}` } } } },
  });
  const radar = new Chart($('#cRadar'), {
    type: 'radar',
    data: { labels: S.meta.skills.map((s) => s.name), datasets: [
      { label: 'You', data: S.meta.skills.map((s) => d.ratings[s.id]), borderColor: css('--s1'), backgroundColor: css('--s1') + '33', borderWidth: 2, pointRadius: 4 },
      { label: `${tgt.name} target`, data: S.meta.skills.map(() => tgt.threshold), borderColor: txt, borderDash: [5, 4], borderWidth: 2, pointRadius: 0, fill: false },
    ] },
    options: { maintainAspectRatio: false, scales: { r: { min: 0, max: 100, ticks: { stepSize: 25, backdropColor: 'transparent' }, grid: { color: grid }, angleLines: { color: grid }, pointLabels: { font: { size: 11 } } } },
      plugins: { legend: { position: 'bottom', labels: { boxWidth: 10, boxHeight: 10 } }, tooltip: { callbacks: { label: (c) => `${c.dataset.label}: ${num(c.parsed.r, 1)}` } } } },
  });
  S.cleanup.push(() => line.destroy(), () => radar.destroy());
}

function attemptItem(a) {
  const st = a.status === 'graded' ? `<span class="score chip ${scoreClass(a.score)}">${num(a.score)}</span>` : `<span class="chip status-${a.status}">${a.status}</span>`;
  return `<a class="item" href="#/attempt/${a.id}"><span class="title">${esc(a.title)}</span>${st}
    <span class="muted small">${esc(subjName(a.subject))} · ${esc(levelName(a.level))} · diff ${num(a.difficulty)}</span><span class="muted small">${fmtDay(a.graded_at || a.started_at)}</span></a>`;
}

/* ---------- practice picker ---------- */
async function viewPractice() {
  const params = new URLSearchParams(location.hash.split('?')[1] || '');
  const d = await api('GET', '/api/dashboard');
  const st = S.meta.settings;
  const sel = { subject: params.get('subject') || 'adaptive', level: params.get('level') || st.default_level, focus: params.get('focus') || st.default_focus };
  view.innerHTML = `
  <div class="page-head"><div><h1>New practice problem</h1><div class="muted">Claude writes a new problem sized to your current skill level.</div></div></div>
  <div class="card stack">
    <div><h2>Role level</h2><div class="seg" id="lvl">${S.meta.levels.map((l) => `<button data-v="${l.id}">${esc(l.name)}</button>`).join('')}</div>
      <p class="muted small" id="lvlDesc"></p></div>
    <div><h2>Domain focus</h2><select id="focus">${S.meta.focuses.map((f) => `<option value="${f.id}">${esc(f.name)}</option>`).join('')}</select>
      <p class="muted small" id="focusDesc"></p></div>
    <div><h2>Subject</h2><div class="subjects" id="subjects">
      <button class="subj" data-v="adaptive"><div class="n">★ Recommended</div><div class="d">Targets your weakest skill (now: ${esc(subjName(d.recommended))}).</div></button>
      ${S.meta.subjects.map((s) => `<button class="subj" data-v="${s.id}"><div class="n">${esc(s.name)}</div><div class="d">${esc(s.desc)}</div>
        <div class="r muted">${s.skills.map((k) => `<span class="dot" style="background:${skillColor(k)}"></span>${esc(skillName(k))} ${num(d.ratings[k])}`).join(' · ')}</div></button>`).join('')}
    </div></div>
    <div class="row"><button class="primary" id="go">Generate problem</button><span class="muted small">Takes about 20–90 s. ${d.queue ? `${d.queue} job(s) ahead.` : ''}</span></div>
  </div>`;
  const paint = () => {
    $$('#lvl button').forEach((b) => b.classList.toggle('on', b.dataset.v === sel.level));
    $$('#subjects .subj').forEach((b) => b.classList.toggle('on', b.dataset.v === sel.subject));
    $('#lvlDesc').textContent = S.meta.levels.find((l) => l.id === sel.level).desc;
    $('#focus').value = sel.focus;
    $('#focusDesc').textContent = S.meta.focuses.find((f) => f.id === sel.focus).desc;
  };
  $('#lvl').onclick = (e) => { const b = e.target.closest('button'); if (b) { sel.level = b.dataset.v; paint(); } };
  $('#subjects').onclick = (e) => { const b = e.target.closest('button'); if (b) { sel.subject = b.dataset.v; paint(); } };
  $('#focus').onchange = (e) => { sel.focus = e.target.value; paint(); };
  $('#go').onclick = () => generate(sel);
  paint();
}

function overlay(html) {
  const o = document.createElement('div');
  o.className = 'overlay';
  o.innerHTML = `<div class="card">${html}</div>`;
  document.body.appendChild(o);
  return o;
}

async function generate(sel) {
  let job;
  try { job = await api('POST', '/api/generate', sel); } catch (e) { toast(e.message); return; }
  const t0 = Date.now();
  const o = overlay(`<div class="spinner"></div><h2>Claude is writing your problem…</h2><p class="muted" id="ovl">0 s</p><button id="ovc">Hide (keeps running)</button>`);
  let stop = false;
  $('#ovc', o).onclick = () => { stop = true; o.remove(); toast('It will appear under Active when ready.'); };
  while (!stop) {
    await new Promise((r) => setTimeout(r, 2500));
    $('#ovl', o).textContent = `${Math.round((Date.now() - t0) / 1000)} s`;
    let j;
    try { j = await api('GET', `/api/jobs/${job.job_id}`); } catch { continue; }
    if (j.status === 'done') { o.remove(); location.hash = `#/attempt/${j.attempt_id}`; return; }
    if (j.status === 'error') {
      o.querySelector('.card').innerHTML = `<h2>Generation failed</h2><p class="err" style="white-space:pre-wrap;text-align:left">${esc(j.error)}</p><div class="row" style="justify-content:center"><button id="r">Retry</button><button id="c">Close</button></div>`;
      $('#r', o).onclick = () => { o.remove(); generate(sel); };
      $('#c', o).onclick = () => o.remove();
      return;
    }
  }
}

/* ---------- attempt workspace ---------- */
async function viewAttempt(id) {
  const d = await api('GET', `/api/attempts/${id}`);
  const { attempt: a, problem: p } = d;
  const editable = a.status === 'draft' || a.status === 'error';
  const graded = a.status === 'graded';
  setNav(graded ? 'history' : 'active');
  const dl = p.deliverables || {};
  const tabs = [['doc', 'Document'], ['sheet', 'Spreadsheet'], ['text', 'Notes / short answer']];
  const first = dl.doc ? 'doc' : dl.sheet ? 'sheet' : 'text';
  const tries = d.attempts.length > 1 ? `<span class="muted small">Attempt ${d.attempts.findIndex((x) => x.id === a.id) + 1} of ${d.attempts.length}: ${d.attempts.map((x, i) => `<a href="#/attempt/${x.id}">${i + 1}${x.score != null ? ` (${num(x.score)})` : ''}</a>`).join(' ')}</span>` : '';

  view.innerHTML = `
  <div class="page-head"><div><h1>${esc(p.title)}</h1>
    <div class="row"><span class="chip">${esc(subjName(p.subject))}</span><span class="chip">${esc(levelName(p.level))}</span><span class="chip">Difficulty ${num(p.difficulty)}</span><span class="chip">${esc(focusName(p.focus))}</span><span class="chip">~${p.estimated_minutes || '?'} min</span>${tries}</div></div>
    <div class="row" id="acts"></div></div>
  <div id="fb"></div>
  <div class="ws ${graded ? 'graded' : ''}">
    <div class="card problem md"><h2>Scenario</h2>${md(p.scenario)}<h2>Tasks</h2><ol>${(p.tasks || []).map((t) => `<li>${md(t)}</li>`).join('')}</ol>
      ${p.deliverable_notes ? `<p class="muted"><b>Deliverables:</b> ${esc(p.deliverable_notes)}</p>` : ''}
      <p class="muted small">Skills: ${(p.skills || []).map((k) => esc(skillName(k))).join(', ')} · Rubric: ${(p.rubric || []).map((r) => `${esc(r.criterion)} (${r.points})`).join('; ')}</p></div>
    <div class="card"><div class="tabs" id="tabs">${tabs.map(([k, n]) => `<button data-t="${k}">${n}${dl[k] && k !== 'text' ? '<span class="req">●</span>' : ''}</button>`).join('')}</div>
      <div class="pane" data-p="doc"><div class="officebar" id="ob-docx"></div><div class="builtin"><div class="toolbar">${editable ? '<button class="sm" id="docLink" title="Insert a range from the spreadsheet. It updates when the spreadsheet changes.">Insert from spreadsheet</button><button class="sm" id="docImp">Import into editor</button>' : ''}<button class="sm" id="docExp">Export .docx</button></div><textarea id="docEd"></textarea></div></div>
      <div class="pane" data-p="sheet"><div class="officebar" id="ob-xlsx"></div><div class="builtin">
        ${editable ? `<div class="toolbar fmt">
          <button class="sm" id="fB" title="Bold"><b>B</b></button>
          <button class="sm" data-al="left" title="Align left">Left</button><button class="sm" data-al="center" title="Align center">Center</button><button class="sm" data-al="right" title="Align right">Right</button>
          <label class="btn sm colorbtn" title="Text color"><span>Text</span><input type="color" id="fColor" value="#c00000"></label>
          <label class="btn sm colorbtn" title="Fill color"><span>Fill</span><input type="color" id="fFill" value="#fff2cc"></label>
          <button class="sm" id="fMerge" title="Merge selected cells">Merge</button><button class="sm" id="fUnmerge" title="Unmerge">Unmerge</button><button class="sm" id="fClear" title="Clear formatting">Clear format</button>
          <span class="muted small" id="selInfo"></span></div>` : ''}
        <div class="toolbar">
        ${editable ? '<button class="sm" id="shRow">+ Row</button><button class="sm" id="shCol">+ Column</button><button class="sm" id="shImp">Import into editor</button>' : ''}
        <button class="sm" id="shExp">Export .xlsx</button><span class="muted small">Formulas: =SUM(B2:B5), =B2*C2, =AVERAGE(), =IF(), =SQRT()… Right-click for more.</span></div>
        <div class="sheet-wrap"><div id="sheet"></div></div></div></div>
      <div class="pane" data-p="text"><textarea id="txt" placeholder="Short answers, assumptions, notes for the grader…" ${editable ? '' : 'readonly'}></textarea></div>
      <div class="row spread" style="margin-top:12px"><span class="savestate" id="saveState">${editable ? 'Autosave on' : 'Read-only'}</span>
        <span class="row" id="subRow"></span></div>
    </div>
  </div>
  <input type="file" id="fileIn" hidden>`;

  /* tabs */
  const show = (t) => { $$('#tabs button').forEach((b) => b.classList.toggle('on', b.dataset.t === t)); $$('.pane').forEach((p2) => { p2.hidden = p2.dataset.p !== t; }); if (t === 'sheet') sheetInit(); if (t === 'doc') refreshLinks(); };
  $('#tabs').onclick = (e) => { const b = e.target.closest('button'); if (b) show(b.dataset.t); };

  /* text */
  $('#txt').value = a.text_answer || '';

  /* document editor */
  const jodit = Jodit.make('#docEd', {
    readonly: !editable, height: 520, toolbarAdaptive: true, toolbarSticky: false, askBeforePasteHTML: false, askBeforePasteFromWord: false,
    defaultActionOnPaste: 'insert_clear_html', showCharsCounter: false, showXPathInStatusbar: false,
    uploader: { insertImageAsBase64URI: true }, sourceEditor: 'area', beautifyHTML: false, beautifyHTMLCDNUrlsJS: [], sourceEditorCDNUrlsJS: [], disablePlugins: ['speech-recognize', 'about'],
    buttons: ['bold', 'italic', 'underline', 'strikethrough', '|', 'ul', 'ol', '|', 'paragraph', 'fontsize', '|', 'table', 'link', 'image', 'hr', '|', 'align', 'indent', 'outdent', '|', 'undo', 'redo', '|', 'find', 'fullsize'],
  });
  jodit.value = a.doc_html || '';
  S.cleanup.push(() => jodit.destruct());

  /* spreadsheet */
  let isDirty = false, saving = false, ready = false;
  let sheet = null, lastSel = null;
  const saved = a.sheet || {};
  const sheetData = (saved.data && saved.data.length) ? saved.data : (p.sheet_starter || []);
  const sheetEvent = () => { if (!ready) return; dirty(); scheduleLinks(); };
  function sheetInit() {
    if (sheet) return;
    const cols = Math.max(8, ...sheetData.map((r) => r.length));
    const rows = Math.max(25, sheetData.length + 10);
    const widths = saved.widths || [];
    sheet = jspreadsheet($('#sheet'), {
      data: sheetData.map((r) => r.map((c) => (c == null ? '' : c))), minDimensions: [cols, rows], defaultColWidth: 120,
      columns: Array.from({ length: cols }, (_, i) => ({ width: Number(widths[i]) || 120, align: 'left' })),
      style: cleanStyles(saved.style || {}), mergeCells: saved.merge || {},
      tableOverflow: true, tableHeight: '480px', editable, allowExport: false, about: false,
      onchange: sheetEvent, onafterchanges: sheetEvent, oninsertrow: sheetEvent, ondeleterow: sheetEvent, oninsertcolumn: sheetEvent,
      ondeletecolumn: sheetEvent, onpaste: sheetEvent, onchangestyle: sheetEvent, onmerge: sheetEvent, onresizecolumn: dirty,
      onselection: (el, x1, y1, x2, y2) => {
        lastSel = [Math.min(x1, x2), Math.min(y1, y2), Math.max(x1, x2), Math.max(y1, y2)];
        if ($('#selInfo')) $('#selInfo').textContent = `Selected: ${rangeName(lastSel)}`;
      },
    });
    S.cleanup.push(() => { try { jspreadsheet.destroy($('#sheet')); } catch { /* ignore */ } });
  }
  function sheetValue() {
    if (!sheet) return a.sheet || { data: sheetData };
    const raw = sheet.getData();
    const values = raw.map((r, y) => r.map((c, x) => (String(c).startsWith('=') ? (sheet.records[y]?.[x]?.innerText ?? '') : c)));
    let lr = 0, lc = 0;
    raw.forEach((r, y) => r.forEach((c, x) => { if (String(c).trim() !== '') { lr = Math.max(lr, y + 1); lc = Math.max(lc, x + 1); } }));
    const trim = (m) => m.slice(0, lr).map((r) => r.slice(0, lc));
    return { data: trim(raw), values: trim(values), style: cleanStyles(sheet.getStyle() || {}), merge: sheet.getMerge() || {}, widths: sheet.getWidth() };
  }
  sheetInit(); // init now so linked document tables can read it

  /* formatting (applies to the last selected range) */
  const eachCell = (sel, fn) => { for (let y = sel[1]; y <= sel[3]; y++) for (let x = sel[0]; x <= sel[2]; x++) fn(cellName(x, y), x, y); };
  const needSel = () => { if (!lastSel) { toast('Select cells in the spreadsheet first'); return false; } return true; };
  function styleSel(prop, val) {
    if (!needSel()) return;
    const o = {};
    eachCell(lastSel, (n) => { o[n] = `${prop}: ${val}`; });
    sheet.setStyle(o, null, null, true);
    sheetEvent();
  }
  if (editable) {
    $('#fB').onclick = () => {
      if (!needSel()) return;
      const bold = /font-weight:\s*bold/.test(sheet.getStyle(cellName(lastSel[0], lastSel[1])) || '');
      styleSel('font-weight', bold ? 'normal' : 'bold');
    };
    $$('[data-al]').forEach((b) => { b.onclick = () => styleSel('text-align', b.dataset.al); });
    $('#fColor').addEventListener('input', (e) => styleSel('color', e.target.value));
    $('#fFill').addEventListener('input', (e) => styleSel('background-color', e.target.value));
    $('#fMerge').onclick = () => {
      if (!needSel()) return;
      const [x1, y1, x2, y2] = lastSel;
      if (x1 === x2 && y1 === y2) return toast('Select 2 or more cells to merge');
      sheet.setMerge(cellName(x1, y1), x2 - x1 + 1, y2 - y1 + 1);
      sheet.setStyle(cellName(x1, y1), 'text-align', 'center', true);
      sheetEvent();
    };
    $('#fUnmerge').onclick = () => {
      if (!needSel()) return;
      const m = sheet.getMerge() || {};
      Object.keys(m).forEach((n) => { const [x, y] = parseCell(n); if (x >= lastSel[0] && x <= lastSel[2] && y >= lastSel[1] && y <= lastSel[3]) sheet.removeMerge(n); });
      sheetEvent();
    };
    $('#fClear').onclick = () => {
      if (!needSel()) return;
      const o = {};
      eachCell(lastSel, (n) => { o[n] = ''; });
      sheet.resetStyle(o);
      sheetEvent();
    };
  }

  /* document tables linked to spreadsheet ranges */
  function rangeHTML(rng) {
    const [x1, y1, x2, y2] = parseRange(rng);
    const merges = sheet.getMerge() || {}, covered = new Set(), spans = {};
    Object.entries(merges).forEach(([n, [cs, rs]]) => {
      const [mx, my] = parseCell(n);
      for (let y = my; y < my + rs; y++) for (let x = mx; x < mx + cs; x++) if (x !== mx || y !== my) covered.add(`${x},${y}`);
      spans[`${mx},${my}`] = [Math.min(cs, x2 - mx + 1), Math.min(rs, y2 - my + 1)];
    });
    let h = '';
    for (let y = y1; y <= y2; y++) {
      h += '<tr>';
      for (let x = x1; x <= x2; x++) {
        if (covered.has(`${x},${y}`)) continue;
        const sp = spans[`${x},${y}`];
        const st = cleanStyle(sheet.getStyle(cellName(x, y)) || '');
        const txt = sheet.records[y]?.[x]?.innerText ?? '';
        h += `<td${sp && sp[0] > 1 ? ` colspan="${sp[0]}"` : ''}${sp && sp[1] > 1 ? ` rowspan="${sp[1]}"` : ''}${st ? ` style="${esc(st)}"` : ''}>${esc(txt)}</td>`;
      }
      h += '</tr>';
    }
    return h;
  }
  let linkTimer = null;
  function scheduleLinks() { clearTimeout(linkTimer); linkTimer = setTimeout(refreshLinks, 300); }
  function refreshLinks() {
    if (!editable || !sheet) return;
    let changed = false;
    jodit.editor.querySelectorAll('table[data-sheet-range]').forEach((t) => {
      let body;
      try { body = `<tbody>${rangeHTML(t.dataset.sheetRange)}</tbody>`; } catch { return; }
      if (t.innerHTML !== body) { t.innerHTML = body; changed = true; }
    });
    if (changed) { jodit.synchronizeValues(); dirty(); }
  }
  if (editable) {
    $('#docLink').onclick = () => {
      const def = lastSel ? rangeName(lastSel) : 'A1:D5';
      const r = (prompt('Spreadsheet range to insert (example A1:D8).\nThe table stays linked: it updates when you change the spreadsheet.', def) || '').trim().toUpperCase();
      if (!r) return;
      if (!/^[A-Z]{1,2}\d{1,4}(:[A-Z]{1,2}\d{1,4})?$/.test(r)) return toast('Use a range like A1:D8');
      const rng = r.includes(':') ? r : `${r}:${r}`;
      jodit.s.insertHTML(`<table class="sheet-link" data-sheet-range="${rng}" title="Linked to spreadsheet ${rng}. Edit the spreadsheet to change it."><tbody>${rangeHTML(rng)}</tbody></table><p><br></p>`);
      dirty();
    };
  }

  /* autosave */
  function dirty() { if (editable && ready) { isDirty = true; $('#saveState').textContent = 'Unsaved changes'; } }
  const payload = () => ({ text_answer: $('#txt').value, doc_html: jodit.value, sheet: (sheet || (dl.sheet || a.sheet)) ? sheetValue() : undefined });
  async function save() {
    if (!isDirty || saving || !editable) return;
    saving = true; isDirty = false;
    try { await api('PUT', `/api/attempts/${a.id}`, payload()); $('#saveState').textContent = `Saved ${new Date().toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })}`; }
    catch (e) { isDirty = true; $('#saveState').textContent = `Save failed: ${e.message}`; }
    saving = false;
  }
  if (editable) {
    $('#txt').addEventListener('input', dirty);
    jodit.events.on('change', dirty);
    const iv = setInterval(save, 4000);
    const unload = () => { if (isDirty) fetch(`/api/attempts/${a.id}`, { method: 'PUT', keepalive: true, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload()) }); };
    window.addEventListener('beforeunload', unload);
    S.cleanup.push(() => { clearInterval(iv); unload(); window.removeEventListener('beforeunload', unload); });
  }

  /* toolbar actions */
  const fileIn = $('#fileIn');
  const pick = (accept, fn) => { fileIn.accept = accept; fileIn.value = ''; fileIn.onchange = async () => { const f = fileIn.files[0]; if (f) fn(await f.arrayBuffer()); }; fileIn.click(); };
  const fname = p.title.replace(/[^A-Za-z0-9 _-]/g, '').slice(0, 60) || 'work';
  $('#docExp').onclick = async () => {
    const r = await fetch('/api/export/docx', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ html: jodit.value, filename: fname, title: p.title }) });
    if (!r.ok) return toast('Export failed');
    download(await r.blob(), `${fname}.docx`);
  };
  if ($('#docImp')) $('#docImp').onclick = () => pick('.docx', async (buf) => { const r = await mammoth.convertToHtml({ arrayBuffer: buf }); jodit.value = r.value; dirty(); toast('Document imported'); });
  $('#shExp').onclick = () => {
    sheetInit();
    const v = sheetValue();
    const aoa = v.data.map((r, y) => r.map((c, x) => {
      const s = String(c);
      if (s.startsWith('=')) { const val = Number(v.values[y][x]); return { t: Number.isNaN(val) ? 's' : 'n', f: s.slice(1), v: Number.isNaN(val) ? v.values[y][x] : val }; }
      return s !== '' && !Number.isNaN(Number(s)) ? Number(s) : s;
    }));
    const ws = XLSX.utils.aoa_to_sheet(aoa);
    ws['!merges'] = Object.entries(v.merge || {}).map(([n, [cs, rs]]) => { const [c, r] = parseCell(n); return { s: { r, c }, e: { r: r + rs - 1, c: c + cs - 1 } }; });
    ws['!cols'] = (v.widths || []).map((w) => ({ wpx: Number(w) || 120 }));
    const wb = XLSX.utils.book_new();
    XLSX.utils.book_append_sheet(wb, ws, 'Sheet1');
    XLSX.writeFile(wb, `${fname}.xlsx`);
  };
  if ($('#shImp')) {
    $('#shImp').onclick = () => pick('.xlsx,.xls,.csv', (buf) => {
      const wb = XLSX.read(buf, { cellFormula: true });
      const ws = wb.Sheets[wb.SheetNames[0]];
      const rg = XLSX.utils.decode_range(ws['!ref'] || 'A1');
      const data = [];
      for (let r = 0; r <= rg.e.r; r++) { const row = []; for (let c = 0; c <= rg.e.c; c++) { const cell = ws[XLSX.utils.encode_cell({ r, c })]; row.push(cell ? (cell.f ? `=${cell.f}` : cell.v) : ''); } data.push(row); }
      sheetInit();
      const cols = Math.max(8, ...data.map((r) => r.length));
      Object.keys(sheet.getMerge() || {}).forEach((n) => sheet.removeMerge(n));
      sheet.setData(data.map((r) => { const x = [...r]; while (x.length < cols) x.push(''); return x; }));
      (ws['!merges'] || []).forEach((m) => { try { sheet.setMerge(cellName(m.s.c, m.s.r), m.e.c - m.s.c + 1, m.e.r - m.s.r + 1); } catch { /* skip */ } });
      (ws['!cols'] || []).forEach((c, i) => { if (c && c.wpx) sheet.setWidth(i, c.wpx); });
      sheetEvent(); toast('Spreadsheet imported');
    });
    $('#shRow').onclick = () => { sheet.insertRow(5); dirty(); };
    $('#shCol').onclick = () => { sheet.insertColumn(1); dirty(); };
  }

  /* real desktop Office files (WebDAV links + upload) */
  let officeFiles = {};
  const OFFICE = { xlsx: 'Excel', docx: 'Word' };
  async function loadOffice() {
    try { officeFiles = (await api('GET', `/api/attempts/${a.id}/office`)).files; renderOffice(); } catch { /* offline */ }
  }
  function renderOffice() {
    Object.entries(OFFICE).forEach(([kind, app]) => {
      const f = officeFiles[kind], el = $(`#ob-${kind}`);
      el.closest('.pane').classList.toggle('office-active', !!f);
      if (!f) {
        el.innerHTML = editable ? `<div class="row small"><span class="muted">Prefer desktop ${app}?</span>
          <button class="sm" data-oa="open" data-k="${kind}">Open in ${app}</button><button class="sm" data-oa="upload" data-k="${kind}">Upload .${kind}</button></div>` : '';
        return;
      }
      const saved = new Date(f.saved_at * 1000).toLocaleString([], { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit', second: '2-digit' });
      el.innerHTML = `<div class="office-on"><div><b>${app} file ${editable ? 'in use' : 'submitted'}</b> · <span class="muted small">${esc(f.name)} · last saved ${saved}</span></div>
        ${editable ? `<div class="muted small">This file is graded instead of the built-in editor. Edit in ${app} and press Ctrl+S to save back here.</div>` : ''}
        <div class="row" style="margin-top:8px">
          ${editable ? `<button class="sm primary" data-oa="open" data-k="${kind}">Open in ${app}</button>` : `<button class="sm" data-oa="view" data-k="${kind}">Open in ${app} (read-only)</button>`}
          <a class="btn sm" href="/api/attempts/${a.id}/office/${kind}/download">Download</a>
          ${editable ? `<button class="sm" data-oa="upload" data-k="${kind}">Upload new version</button>` : ''}
          <button class="sm" data-oa="copy" data-k="${kind}" title="For File > Open in ${app}">Copy link</button>
          ${editable ? `<button class="sm danger" data-oa="stop" data-k="${kind}">Stop using ${app} file</button>` : ''}</div></div>`;
    });
  }
  async function uploadOffice(kind, buf) {
    const r = await fetch(`/api/attempts/${a.id}/office/${kind}`, { method: 'PUT', headers: { 'Content-Type': 'application/octet-stream' }, body: buf });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) return toast(d.error || 'Upload failed');
    officeFiles = d.files; renderOffice(); toast(`${OFFICE[kind]} file uploaded`);
  }
  $('.ws').addEventListener('click', async (e) => {
    const b = e.target.closest('[data-oa]');
    if (!b) return;
    const kind = b.dataset.k, app = OFFICE[kind], act = b.dataset.oa;
    try {
      if (act === 'open') {
        if (!officeFiles[kind]) { isDirty = false; officeFiles = (await api('POST', `/api/attempts/${a.id}/office/${kind}/start`, payload())).files; renderOffice(); }
        location.href = officeFiles[kind].open_uri;
        toast(`Opening ${app}… If nothing opens, use Copy link and open it from ${app} (File > Open).`);
      } else if (act === 'view') location.href = officeFiles[kind].view_uri;
      else if (act === 'upload') pick(`.${kind}`, (buf) => uploadOffice(kind, buf));
      else if (act === 'copy') { await navigator.clipboard.writeText(officeFiles[kind].url); toast('Link copied'); }
      else if (act === 'stop') {
        if (!confirm(`Stop using the ${app} file?\n\nThe file is removed from this problem (download it first to keep it). The built-in editor is graded instead.`)) return;
        officeFiles = (await api('DELETE', `/api/attempts/${a.id}/office/${kind}`, {})).files; renderOffice();
      }
    } catch (err) { toast(err.message); }
  });
  loadOffice();
  if (editable) { const ivo = setInterval(loadOffice, 10000); S.cleanup.push(() => clearInterval(ivo)); }

  /* submit / status */
  const acts = $('#acts'), subRow = $('#subRow');
  if (editable) {
    acts.innerHTML = '<button class="danger" id="del">Delete problem</button>';
    $('#del').onclick = async () => {
      if (!(await deleteAttempt(a.id, p.title))) return;
      isDirty = false;
      location.hash = '#/active';
    };
    subRow.innerHTML = `${a.status === 'error' ? `<span class="err small">Grading failed: ${esc(a.error)}</span>` : ''}<button class="primary" id="submit">${a.status === 'error' ? 'Retry grading' : 'Submit for grading'}</button>`;
    $('#submit').onclick = async () => {
      if (!confirm('Submit this work for grading? It becomes read-only.\n\nUsing desktop Excel or Word? Save (Ctrl+S) and close the file there first.')) return;
      isDirty = false;
      try { await api('POST', `/api/attempts/${a.id}/submit`, payload()); route(); } catch (e) { toast(e.message); }
    };
  }
  if (a.status === 'grading') {
    $('#fb').innerHTML = `<div class="card row" style="margin-bottom:16px"><div class="spinner" style="margin:0"></div><div><b>Claude is grading your work…</b><div class="muted small" id="gwait">Submitted ${fmtDate(a.submitted_at)}. ${d.queue > 1 ? `${d.queue - 1} job(s) ahead.` : ''} This page updates by itself.</div></div></div>`;
    const iv = setInterval(async () => { try { const n = await api('GET', `/api/attempts/${a.id}`); if (n.attempt.status !== 'grading') route(); } catch { /* retry */ } }, 4000);
    S.cleanup.push(() => clearInterval(iv));
  }
  if (!editable) {
    acts.innerHTML = `<button id="retry">Retry this problem</button><a class="btn primary" href="#/practice?subject=${p.subject}&level=${p.level}&focus=${p.focus}">Next problem</a>`;
    $('#retry').onclick = async () => { const r = await api('POST', `/api/attempts/${a.id}/retry`, {}); location.hash = `#/attempt/${r.attempt_id}`; };
  }
  if (graded) renderFeedback(a.feedback, p);
  show(first);
  ready = true;
}

/* spreadsheet cell helpers */
const colLetters = (i) => { let s = ''; i += 1; while (i) { const r = (i - 1) % 26; s = String.fromCharCode(65 + r) + s; i = Math.floor((i - 1) / 26); } return s; };
const cellName = (x, y) => `${colLetters(x)}${y + 1}`;
function parseCell(n) {
  const m = /^([A-Z]+)(\d+)$/.exec(String(n).toUpperCase());
  if (!m) throw new Error(`Bad cell ${n}`);
  const x = [...m[1]].reduce((acc, ch) => acc * 26 + ch.charCodeAt(0) - 64, 0) - 1;
  return [x, Number(m[2]) - 1];
}
function parseRange(r) {
  const [a, b] = String(r).split(':');
  const [x1, y1] = parseCell(a), [x2, y2] = parseCell(b || a);
  return [Math.min(x1, x2), Math.min(y1, y2), Math.max(x1, x2), Math.max(y1, y2)];
}
const rangeName = (s) => (s[0] === s[2] && s[1] === s[3] ? cellName(s[0], s[1]) : `${cellName(s[0], s[1])}:${cellName(s[2], s[3])}`);
const STYLE_OK = ['color', 'background-color', 'font-weight', 'font-style', 'text-align'];
function cleanStyle(st) {
  return String(st).split(';').map((d) => d.split(':').map((v) => v.trim()))
    .filter(([k, v]) => STYLE_OK.includes((k || '').toLowerCase()) && v && /^[#a-z0-9(),.%\s-]+$/i.test(v) && !(k.toLowerCase() === 'text-align' && v === 'left'))
    .map(([k, v]) => `${k.toLowerCase()}: ${v}`).join('; ');
}
const cleanStyles = (o) => Object.fromEntries(Object.entries(o || {}).map(([k, v]) => [k, cleanStyle(v)]).filter(([, v]) => v));

function download(blob, name) {
  const u = URL.createObjectURL(blob);
  const l = document.createElement('a');
  l.href = u; l.download = name; document.body.appendChild(l); l.click(); l.remove();
  setTimeout(() => URL.revokeObjectURL(u), 1000);
}

function renderFeedback(f, p) {
  if (!f) return;
  const ch = (f.rating_changes || []).map((c) => { const dd = c.after - c.before; return `<span class="chip"><span class="dot" style="background:${skillColor(c.skill)}"></span>${esc(skillName(c.skill))} ${num(c.before)} → ${num(c.after)} <b class="${dd >= 0 ? 'delta-up' : 'delta-down'}">${dd >= 0 ? '+' : ''}${num(dd, 1)}</b></span>`; }).join(' ');
  $('#fb').innerHTML = `<div class="card fb stack" style="margin-bottom:16px">
    <div class="fb-head"><div><div class="muted small">Score</div><div class="big-score ${'status-' + (f.score >= 80 ? 'graded' : f.score >= 60 ? 'grading' : 'error')}">${num(f.score)}</div></div>
      <div style="flex:1;min-width:240px"><p style="margin:0">${esc(f.summary)}</p><div class="row" style="margin-top:8px">${ch}</div></div></div>
    <div class="grid g-2"><div><h3>Strengths</h3><ul>${(f.strengths || []).map((s) => `<li>${esc(s)}</li>`).join('')}</ul></div>
      <div><h3>Improve</h3><ul>${(f.improvements || []).map((s) => `<li>${esc(s)}</li>`).join('')}</ul></div></div>
    ${(f.line_feedback || []).length ? `<div><h3>Line-by-line</h3>${f.line_feedback.map((l) => `<div class="quote">“${esc(l.quote)}”</div><div class="small">${esc(l.comment)}</div>`).join('')}</div>` : ''}
    <div><h3>Rubric</h3><div style="overflow-x:auto"><table class="tbl"><tr><th>Criterion</th><th>Skill</th><th>Points</th><th>Comment</th></tr>
      ${(f.rubric || []).map((r) => `<tr><td>${esc(r.criterion)}</td><td>${esc(skillName(r.skill))}</td><td class="score">${num(r.awarded)}/${num(r.points)}</td><td>${esc(r.comment)}</td></tr>`).join('')}</table></div></div>
    ${f.next_focus ? `<p class="muted"><b>Next focus:</b> ${esc(f.next_focus)}</p>` : ''}
    <details><summary>Model answer</summary><div class="md">${md(f.model_answer)}</div></details>
    ${p.reference_notes ? `<details><summary>Grader reference notes</summary><div class="md">${md(p.reference_notes)}</div></details>` : ''}
  </div>`;
}

/* ---------- active + history ---------- */
const scoreCls = (v) => 'status-' + (v == null ? '' : v >= 80 ? 'graded' : v >= 60 ? 'grading' : 'error');
const subjOpts = () => `<option value="">All subjects</option>${S.meta.subjects.map((s) => `<option value="${s.id}">${esc(s.name)}</option>`).join('')}`;
const fmtFull = (s) => (s ? new Date(s).toLocaleString([], { year: 'numeric', month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' }) : '–');

async function deleteAttempt(id, title) {
  if (!confirm(`Delete "${title}"? Your work on it will be lost. This cannot be undone.`)) return false;
  try { await api('DELETE', `/api/attempts/${id}`, {}); toast('Problem deleted'); return true; } catch (e) { toast(e.message); return false; }
}

async function viewActive() {
  const rows = (await api('GET', '/api/attempts')).filter((r) => r.status !== 'graded')
    .sort((x, y) => (y.updated_at || y.started_at).localeCompare(x.updated_at || x.started_at));
  const label = { draft: 'In progress', grading: 'Grading…', error: 'Grading failed' };
  view.innerHTML = `<div class="page-head"><div><h1>Active problems</h1><div class="muted">${rows.length} not yet graded · most recently worked first</div></div>
    <a class="btn primary" href="#/practice">New practice</a></div>
    <div class="card" style="overflow-x:auto"><table class="tbl"><thead><tr><th>Last worked</th><th>Problem</th><th>Subject</th><th>Level</th><th>Diff.</th><th>Status</th><th></th></tr></thead>
    <tbody id="ab">${rows.map((r) => `<tr class="click" data-id="${r.id}"><td class="small">${fmtFull(r.updated_at || r.started_at)}</td><td><b>${esc(r.title)}</b></td><td>${esc(subjName(r.subject))}</td><td>${esc(levelName(r.level))}</td><td>${num(r.difficulty)}</td><td class="status-${r.status}">${label[r.status] || r.status}</td>
      <td>${r.status === 'grading' ? '' : `<button class="sm danger" data-del="${r.id}" title="Delete" aria-label="Delete ${esc(r.title)}">Delete</button>`}</td></tr>`).join('')
      || '<tr><td colspan="7" class="muted">No active problems. Start a new practice problem.</td></tr>'}</tbody></table></div>`;
  $('#ab').onclick = async (e) => {
    const del = e.target.closest('[data-del]');
    if (del) { const r = rows.find((x) => String(x.id) === del.dataset.del); if (await deleteAttempt(r.id, r.title)) route(); return; }
    const tr = e.target.closest('tr[data-id]'); if (tr) location.hash = `#/attempt/${tr.dataset.id}`;
  };
  if (rows.some((r) => r.status === 'grading')) { const iv = setInterval(() => route(), 10000); S.cleanup.push(() => clearInterval(iv)); }
}

const SORTS = {
  done_desc: ['Completed: newest first', (a, b) => b.graded_at.localeCompare(a.graded_at)],
  done_asc: ['Completed: oldest first', (a, b) => a.graded_at.localeCompare(b.graded_at)],
  score_desc: ['Score: high to low', (a, b) => b.score - a.score],
  score_asc: ['Score: low to high', (a, b) => a.score - b.score],
  diff_desc: ['Difficulty: hardest first', (a, b) => b.difficulty - a.difficulty],
  title: ['Title: A–Z', (a, b) => a.title.localeCompare(b.title)],
};
const HEAD_SORT = { done: ['done_desc', 'done_asc'], score: ['score_desc', 'score_asc'], diff: ['diff_desc'], title: ['title'] };

async function viewHistory() {
  const rows = (await api('GET', '/api/attempts')).filter((r) => r.status === 'graded');
  const saved = localStorage.getItem('histSort');
  const sort = saved in SORTS ? saved : 'done_desc';
  view.innerHTML = `<div class="page-head"><div><h1>History</h1><div class="muted">${rows.length} graded problems</div></div>
    <div class="row"><input id="q" placeholder="Search titles"><select id="fs">${subjOpts()}</select>
    <label class="row small muted">Sort <select id="so">${Object.entries(SORTS).map(([k, v]) => `<option value="${k}" ${k === sort ? 'selected' : ''}>${v[0]}</option>`).join('')}</select></label></div></div>
    <div class="card" style="overflow-x:auto"><table class="tbl"><thead><tr>
      <th class="click" data-h="done" data-t="Completed">Completed</th><th class="click" data-h="title" data-t="Problem">Problem</th><th>Subject</th><th>Level</th>
      <th class="click" data-h="diff" data-t="Diff.">Diff.</th><th class="click" data-h="score" data-t="Score">Score</th></tr></thead><tbody id="hb"></tbody></table></div>`;
  const paint = () => {
    const q = $('#q').value.toLowerCase(), fs = $('#fs').value, so = $('#so').value;
    localStorage.setItem('histSort', so);
    const f = rows.filter((r) => (!q || r.title.toLowerCase().includes(q)) && (!fs || r.subject === fs)).sort(SORTS[so][1]);
    $$('th[data-h]').forEach((th) => { th.textContent = th.dataset.t + (HEAD_SORT[th.dataset.h].includes(so) ? (so.endsWith('asc') ? ' ▲' : ' ▼') : ''); });
    $('#hb').innerHTML = f.map((r) => `<tr class="click" data-id="${r.id}"><td class="small">${fmtFull(r.graded_at)}</td><td><b>${esc(r.title)}</b></td><td>${esc(subjName(r.subject))}</td><td>${esc(levelName(r.level))}</td><td>${num(r.difficulty)}</td><td class="score ${scoreCls(r.score)}">${num(r.score)}</td></tr>`).join('')
      || '<tr><td colspan="6" class="muted">No graded problems yet.</td></tr>';
  };
  ['q', 'fs', 'so'].forEach((i) => $('#' + i).addEventListener('input', paint));
  $$('th[data-h]').forEach((th) => { th.onclick = () => { const ks = HEAD_SORT[th.dataset.h]; const so = $('#so'); so.value = ks[(ks.indexOf(so.value) + 1) % ks.length]; paint(); }; });
  $('#hb').onclick = (e) => { const tr = e.target.closest('tr[data-id]'); if (tr) location.hash = `#/attempt/${tr.dataset.id}`; };
  paint();
}

/* ---------- settings ---------- */
async function viewSettings() {
  const st = S.meta.settings, c = S.meta.claude;
  const opts = (list, v) => list.map((x) => `<option value="${x.id}" ${x.id === v ? 'selected' : ''}>${esc(x.name)}</option>`).join('');
  view.innerHTML = `<div class="page-head"><h1>Settings</h1></div>
  <div class="grid g-2">
    <div class="card stack"><h2>Goals &amp; defaults</h2>
      <label class="field">Target role (dashboard readiness)<select id="tl">${opts(S.meta.levels, st.target_level)}</select></label>
      <label class="field">Default practice level<select id="dl">${opts(S.meta.levels, st.default_level)}</select></label>
      <label class="field">Default domain focus<select id="df">${opts(S.meta.focuses, st.default_focus)}</select></label>
      <div><button class="primary" id="saveS">Save</button></div></div>
    <div class="card stack"><h2>Claude grading</h2>
      <p>Status: <b>${c.mock ? 'Mock mode' : c.available ? 'CLI found' : 'CLI missing'}</b><br><span class="muted small">Generate: ${esc(c.model_generate)} · Grade: ${esc(c.model_grade)} · Uses your Claude subscription through Claude Code, not API billing.</span></p>
      <div class="row"><button id="test">Test connection</button><span class="small" id="testOut"></span></div>
      <h2>Starting level</h2><p class="muted small">Reset all skill ratings to a starting point. History is kept.</p>
      <div class="row"><select id="rl">${opts(S.meta.levels, 'intern')}</select><button class="danger" id="recal">Reset ratings</button></div>
      <div><button id="logout">Sign out</button></div></div>
  </div>`;
  $('#saveS').onclick = async () => {
    const r = await api('PUT', '/api/settings', { target_level: $('#tl').value, default_level: $('#dl').value, default_focus: $('#df').value });
    S.meta.settings = r.settings; toast('Saved');
  };
  $('#test').onclick = async () => { $('#testOut').textContent = 'Testing… (up to a minute)'; const r = await api('GET', '/api/claude/test'); $('#testOut').innerHTML = `<span class="${r.ok ? 'status-graded' : 'status-error'}">${r.ok ? 'OK' : 'Failed'}</span> ${esc(r.detail)}`; };
  $('#recal').onclick = async () => { if (confirm('Reset all skill ratings to this level?')) { await api('POST', '/api/recalibrate', { level: $('#rl').value }); toast('Ratings reset'); } };
  $('#logout').onclick = async () => { await api('POST', '/api/logout', {}); showLogin(); };
}

if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(() => {});
boot();
