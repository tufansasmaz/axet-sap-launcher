'use strict';
// abap-json-architect page. Talks only to the server that served it (same origin);
// every value from a spec is written with textContent, never as HTML.

const $ = (id) => document.getElementById(id);
const state = { api: null, ops: [], op: null, result: null, tab: 'url' };
const TABS = [
  ['url', 'URL'], ['minimal', 'Request (required)'], ['request', 'Request (all)'],
  ['response', 'Response'], ['fields', 'Fields'], ['types', 'ABAP types'],
  ['mapping', 'Name mapping'], ['usage', 'Usage'], ['notes', 'Guesses']
];

async function call(path, opts = {}) {
  const r = await fetch('/api/' + path, { ...opts, headers: { 'X-Architect': '1', ...(opts.headers || {}) } });
  const body = await r.json().catch(() => ({ error: 'no answer' }));
  if (!r.ok) throw new Error(body.error || ('HTTP ' + r.status));
  return body;
}

function status(text, bad) {
  $('status').textContent = text || '';
  $('status').classList.toggle('bad', !!bad);
}

function item(list, text, sub, onPick) {
  const li = document.createElement('li');
  const b = document.createElement('button');
  b.type = 'button';
  const main = document.createElement('span');
  main.textContent = text;
  b.append(main);
  if (sub) { const s = document.createElement('small'); s.textContent = sub; b.append(s); }
  b.addEventListener('click', () => {
    list.querySelectorAll('button.on').forEach((x) => x.classList.remove('on'));
    b.classList.add('on');
    onPick();
  });
  li.append(b);
  list.append(li);
}

let searchTimer = 0;
async function search() {
  const q = encodeURIComponent($('q').value.trim());
  const kind = encodeURIComponent($('kind').value);
  try {
    const rows = await call(`list?q=${q}&kind=${kind}&limit=80`);
    const list = $('api-list');
    list.replaceChildren();
    rows.forEach((r) => item(list, r.name, `${r.kind} | ${r.n_ops} ops | ${r.title}`, () => pickApi(r.name)));
    if (!rows.length) {
      const li = document.createElement('li');
      li.className = 'muted';
      li.textContent = 'Nothing matches. Not bundled? See "Not in the list?" below.';
      list.append(li);
    }
  } catch (e) { status(e.message, true); }
}

async function pickApi(api) {
  state.api = api;
  try {
    state.ops = await call('ops?api=' + encodeURIComponent(api));
    $('opq').value = '';
    renderOps();
    $('title').textContent = state.ops.length ? api : api + ': no REST/OData operations (a SOAP service)';
  } catch (e) { status(e.message, true); }
}

function renderOps() {
  const f = $('opq').value.trim().toLowerCase();
  const list = $('op-list');
  list.replaceChildren();
  state.ops.filter((o) => !f || (o.method + ' ' + o.path + ' ' + o.summary).toLowerCase().includes(f))
    .forEach((o) => item(list, `${o.method} ${o.path}`, o.summary, () => pickOp(o.no)));
}

async function pickOp(no) {
  state.op = no;
  const q = `show?api=${encodeURIComponent(state.api)}&op=${no}&target=${$('target').value}` +
            `&er=${$('er').value || 0}&es=${$('es').value || 0}`;
  try {
    status('...');
    state.result = await call(q);
    $('title').textContent = `${state.api}  ${state.result.method} ${state.result.path}  ${state.result.summary}`;
    status('');
    render();
  } catch (e) { status(e.message, true); }
}

const json = (v) => JSON.stringify(v, null, 2);

function fieldTable(rows) {
  if (!rows.length) return '(none)';
  return rows.map((r) => [r.required ? 'REQ' : '   ', r.path.padEnd(48), (r.type || '').padEnd(8),
    (r.format || '').padEnd(14), r.max_length ? 'len ' + r.max_length : (r.precision ? `p${r.precision},${r.scale || 0}` : ''),
    r.nav ? 'nav' : '', '-> ' + (r.abap || '-'), r.label || ''].join(' ')).join('\n');
}

function paneText() {
  const r = state.result;
  if (!r) return '';
  const a = r.abap;
  switch (state.tab) {
    case 'url': return [r.url, '', ...r.parameters.map((p) =>
      `${p.in.padEnd(6)} ${p.name.padEnd(22)} ${p.required ? 'required' : 'optional'}` +
      `${p.enum_count ? ' (' + p.enum_count + ' values)' : ''}  ${p.description}`)].join('\n');
    case 'minimal': return r.request_minimal == null ? r.request_note : json(r.request_minimal) + '\n\n' + r.request_note;
    case 'request': return r.request == null ? r.request_note : json(r.request);
    case 'response': return r.response == null ? r.response_note : json(r.response);
    case 'fields': return 'REQUEST\n' + fieldTable(r.request_fields) + '\n\nRESPONSE\n' + fieldTable(r.response_fields);
    case 'types': return a.types;
    case 'mapping': return a.mapping || (a.unmappable.length ? 'xco cannot map these; rename by hand:\n' + a.unmappable.join('\n') : 'no name mapping needed');
    case 'usage': return a.usage || 'nothing to serialize';
    case 'notes': return [['Guesses', a.guesses], ['Names shortened to 30', a.shortened],
      ['Name mapping conflicts', a.conflicts], ['Navigation left out (raise the depth)', a.cut_navigation]]
      .filter(([, v]) => v.length).map(([k, v]) => k + '\n  ' + v.join('\n  ')).join('\n\n') || 'none';
    default: return '';
  }
}

function render() {
  const nav = $('tabs');
  nav.replaceChildren();
  TABS.forEach(([key, label]) => {
    const b = document.createElement('button');
    b.type = 'button';
    b.setAttribute('role', 'tab');
    b.setAttribute('aria-selected', String(state.tab === key));
    b.textContent = label;
    b.addEventListener('click', () => { state.tab = key; render(); });
    nav.append(b);
  });
  $('pane').textContent = paneText();
}

async function upload(file) {
  if (!file) return;
  try {
    const buf = await file.arrayBuffer();
    const r = await call('upload', { method: 'POST', body: buf,
      headers: { 'Content-Type': 'application/json', 'X-File-Name': file.name.replace(/[^\x20-\x7e]/g, '_') } });
    await pickApi(r.api);
    status('using your file: ' + file.name);
  } catch (e) { status(e.message, true); }
}

async function init() {
  try {
    const m = await call('meta');
    $('meta').textContent = `${m.count} bundled S/4HANA APIs, fetched ${m.fetched}`;
    $('terms').textContent = `Specs: SAP's content from the SAP Business Accelerator Hub; its terms of use apply (${m.terms_url}).`;
  } catch (e) { status(e.message, true); }
  $('q').addEventListener('input', () => { clearTimeout(searchTimer); searchTimer = setTimeout(search, 200); });
  $('kind').addEventListener('change', search);
  $('opq').addEventListener('input', renderOps);
  ['target', 'er', 'es'].forEach((id) => $(id).addEventListener('change', () => state.op && pickOp(state.op)));
  $('file').addEventListener('change', (e) => upload(e.target.files[0]));
  $('copy').addEventListener('click', async () => {
    try { await navigator.clipboard.writeText($('pane').textContent); status('copied'); }
    catch (e) { status('select the text and copy it by hand', true); }
  });
  render();
  search();
}

init();
