'use strict';
// Python works out every number (tokendrawer/dashboard.py); this file only shows them.
// Text from the logs is always added as text, never as HTML.

const REFRESH_MS = 60000;
const $ = id => document.getElementById(id);
const root = document.documentElement;
const systemDark = matchMedia('(prefers-color-scheme: dark)');
const start = new URLSearchParams(location.hash.slice(1));
const state = {
  period: 'd30', project: '', day: null, view: null,
  theme: start.get('theme') || 'windows', level: Number(start.get('level')) || 0, blurred: start.get('blurred') === '1',
};

function el(tag, className, ...children) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  node.append(...children);
  return node;
}

function button(key, className, ...children) {
  const node = el('button', className, ...children);
  node.type = 'button';
  node.dataset.key = key;
  return node;
}

// Replaces the children only when their data changed, and keeps the keyboard focus.
const drawn = new Map();
function fill(parent, data, make) {
  const text = JSON.stringify(data);
  if (drawn.get(parent) === text) return;
  drawn.set(parent, text);
  const focused = parent.contains(document.activeElement) ? document.activeElement.dataset.key : null;
  parent.replaceChildren(...data.map(make));
  if (focused !== null) [...parent.children].find(c => c.dataset.key === focused)?.focus({preventScroll: true});
}

/* ---- Numbers ---- */

let latest = 0;
async function update() {
  const mine = ++latest;
  const view = await pywebview.api.view(state.period, state.project);
  if (mine === latest) { state.view = view; draw(); }
}

async function refresh() {
  try {
    await pywebview.api.refresh();
    await update();
  } finally {
    setTimeout(refresh, REFRESH_MS);
  }
}

function pick(change) {
  Object.assign(state, change);
  update();
}

function draw() {
  const v = state.view;
  document.body.classList.toggle('empty', v.empty);
  for (const b of $('periods').children) b.setAttribute('aria-pressed', b.dataset.period === v.period);
  $('version').textContent = v.version;
  $('automatic').hidden = !v.automatic;
  if (v.automatic) {
    $('automatic-total').textContent = v.automatic.total;
    $('automatic-text').textContent = v.automatic.text;
  }
  $('notice').hidden = !v.notice;
  $('notice').textContent = v.notice || '';
  $('message').hidden = !v.message;
  $('message-title').textContent = v.message ? v.message.title : '';
  $('message-text').textContent = v.message ? v.message.text : '';
  $('note').textContent = v.note;
  $('sessions').hidden = !v.empty && !v.sessions.length;
  if (v.empty) return;

  $('heading').textContent = v.heading;
  $('total').textContent = v.total;
  $('sub').textContent = v.sub;
  $('chart-title').textContent = v.chart.title;
  $('sessions-title').textContent = v.sessions_title;

  for (const id of ['main', 'parts']) fill($('limits-' + id), v.limits[id], l => drawLimit(l, id === 'main'));
  $('limits-text').textContent = v.limits.text;

  fill($('projects'), v.projects.map(p => ({...p, on: p.key === v.project})), p => {
    const bar = el('span', p.color);
    bar.style.width = p.share * 100 + '%';
    const track = el('span', 'bar', bar);
    track.setAttribute('aria-hidden', 'true');
    const node = button(p.key, '', el('span', 'spread',
      el('span', '', p.name), ...(p.where ? [el('span', 'where', p.where)] : []), el('span', '', p.total)), track);
    node.title = p.path || p.name;
    node.setAttribute('aria-pressed', p.on);
    node.onclick = () => pick({project: p.key});
    return node;
  });

  fill($('axis'), v.chart.axis, label => el('span', '', label));
  fill($('days'), v.chart.days, d => {
    // From the top: small to large project, so the largest stands on the axis
    const node = button(d.day, d.faded ? 'faded' : '', ...d.parts.toReversed().map(p => {
      const bar = el('span', p.color);
      bar.style.height = Math.max(2, p.height * 150) + 'px';
      return bar;
    }));
    node.setAttribute('aria-label', d.text);
    node.onmouseenter = node.onfocus = () => { state.day = d.day; drawReadout(); };
    node.onmouseleave = node.onblur = () => { state.day = null; drawReadout(); };
    return node;
  });
  fill($('day-labels'), v.chart.days.map(d => d.label), label => el('span', '', label));
  drawReadout();

  fill($('rows'), v.sessions, s => {
    const name = el('th', '', el('span', 'session', el('i', s.color), el('span', '', s.title, el('span', 'small', s.project))));
    name.scope = 'row';
    return el('tr', '', name, ...[s.started, String(s.responses), s.unaccounted, s.total].map(t => el('td', '', t)));
  });
}

function drawLimit(l, main) {
  const bar = el('span', l.state);
  bar.style.width = (l.percent || 0) + '%';
  const track = el('div', 'track', bar);
  track.setAttribute('aria-hidden', 'true');
  const node = el('div', '', el('div', 'spread strong', el('span', '', l.name), el('span', '', l.value)), track);
  if (l.text && main) node.append(el('div', 'small', l.text));
  else node.title = l.text;
  return node;
}

function drawReadout() {
  const day = state.view.chart.days.find(d => d.day === state.day);
  $('readout').textContent = day ? day.text : 'Point at a day for details';
}

/* ---- Appearance ---- */

function drawLook() {
  const dark = state.theme === 'windows' ? systemDark.matches : state.theme === 'dark';
  root.dataset.theme = dark ? 'dark' : 'light';
  root.toggleAttribute('data-blurred', state.blurred);
  root.style.setProperty('--alpha', state.blurred ? 1 - state.level / 100 : 1);
  for (const b of $('themes').children) b.setAttribute('aria-pressed', b.dataset.theme === state.theme);
  $('level').value = state.level;
  $('level-text').textContent = state.level + '%';
  $('no-blur').hidden = pendingLooks > 0 || state.blurred || state.level === 0;
}

let pendingLooks = 0;
async function setLook(change) {
  Object.assign(state, change);
  pendingLooks++;
  drawLook();
  const blurred = await pywebview.api.look(state.theme, state.level);
  if (--pendingLooks === 0) { state.blurred = blurred; drawLook(); }
}

// Called by Python when Windows' "Transparency effects" is turned on or off
async function blurChanged() {
  state.blurred = await pywebview.api.blurred();
  drawLook();
}

let foldTimer;
function fold(open) {
  clearTimeout(foldTimer);
  $('look').hidden = !open;
  $('appearance').classList.toggle('open', open);
  $('fold').setAttribute('aria-expanded', open);
}
function foldSoon() {
  clearTimeout(foldTimer);
  // Not while the slider is still being dragged
  foldTimer = setTimeout(() => $('appearance').matches(':active') ? foldSoon() : fold(false), 800);
}
$('fold').onclick = () => fold($('look').hidden);
$('appearance').onmouseenter = () => clearTimeout(foldTimer);
$('appearance').onmouseleave = foldSoon;
for (const b of $('themes').children) b.onclick = () => setLook({theme: b.dataset.theme});
$('level').oninput = () => setLook({level: Number($('level').value)});
systemDark.onchange = drawLook;

function drawStartup(on) {
  $('startup-line').hidden = on === null;
  $('startup').checked = Boolean(on);
}
$('startup').onchange = async () => drawStartup(await pywebview.api.set_startup($('startup').checked));

// Also called by Python when the widget is shown or hidden from its own menu
function drawWidget(on) { $('widget').checked = on; }
$('widget').onchange = () => pywebview.api.set_widget($('widget').checked);

/* ---- Add from Claude ---- */

function say(text, good = false) {
  $('cloud-message').hidden = !text;
  $('cloud-message').textContent = text || '';
  $('cloud-message').classList.toggle('good', good);
}

async function drawCloud() {
  const info = await pywebview.api.cloud_info();
  $('added').hidden = !info.projects.length;
  $('added-list').replaceChildren(...info.projects.map(p => {
    const remove = button(p.name, '', 'Remove');
    remove.setAttribute('aria-label', 'Remove ' + p.name);
    remove.onclick = async () => {
      if (remove.textContent === 'Remove') { remove.textContent = 'Click again to remove'; return; }
      await pywebview.api.remove_project(p.name);
      say(p.name + ' is removed.', true);
      await Promise.all([drawCloud(), update()]);
    };
    return el('div', '', el('span', '', p.name), el('span', 'small', p.copied), remove);
  }));
  if (document.activeElement !== $('receiver')) $('receiver').value = info.receiver;
  $('receiver-status').textContent = info.status;
}

let checks = 0;
async function checkReport() {
  const mine = ++checks;
  $('save').disabled = true;
  const text = $('report').value;
  const p = text.trim() ? await pywebview.api.preview_report(text) : null;
  if (mine !== checks) return;
  $('preview').hidden = !p || Boolean(p.error);
  say(p && (p.error || p.warning));
  if (!p || p.error) return;
  $('preview-name').textContent = p.project;
  $('preview-total').textContent = p.total;
  $('preview-text').textContent = p.text;
  $('target').replaceChildren(...p.choices.map(c => new Option(c.name, c.key)));
  $('target').value = p.target;
  if ($('target').selectedIndex < 0) $('target').value = '';
  $('save').disabled = false;
}

$('add').onclick = async () => {
  await drawCloud();
  if (!$('cloud').open) $('cloud').showModal();
  $('report').focus();
};
$('cancel').onclick = () => $('cloud').close();
$('cloud').onclose = () => { checks++; $('report').value = ''; $('preview').hidden = true; $('save').disabled = true; say(''); };
$('report').oninput = checkReport;
$('save').onclick = async () => {
  $('save').disabled = true;
  const r = await pywebview.api.add_report($('report').value, $('target').value);
  if (r.error) { say(r.error); $('save').disabled = false; return; }
  $('report').value = '';
  $('preview').hidden = true;
  say(r.message, true);
  $('report').focus();
  // A first report has no dates, so it is only visible in All
  Object.assign(state, {period: 'all', project: ''});
  await Promise.all([drawCloud(), update()]);
};
$('connect').onclick = async () => {
  $('connect').disabled = true;
  $('receiver-status').textContent = 'Connecting';
  const r = await pywebview.api.set_receiver($('receiver').value);
  $('connect').disabled = false;
  await Promise.all([drawCloud(), update()]);
  if (r.error) $('receiver-status').textContent = r.error;
};
$('receiver').onkeydown = e => { if (e.key === 'Enter') $('connect').click(); };

/* ---- Window ---- */

for (const id of ['minimize', 'maximize', 'close']) $(id).onclick = () => pywebview.api[id]();
for (const edge of ['top', 'bottom', 'left', 'right', 'top-left', 'top-right', 'bottom-left', 'bottom-right']) {
  const node = el('div', 'edge ' + edge);
  node.onpointerdown = e => { if (e.button === 0) { e.preventDefault(); pywebview.api.resize(edge); } };
  document.body.append(node);
}
function checkMaximized() {
  const maximized = outerWidth >= screen.availWidth && outerHeight >= screen.availHeight - 1;
  root.toggleAttribute('data-maximized', maximized);
  $('maximize').setAttribute('aria-label', maximized ? 'Restore' : 'Maximize');
}
addEventListener('resize', checkMaximized);

for (const b of $('periods').children) {
  b.setAttribute('aria-pressed', b.dataset.period === state.period);
  b.onclick = () => pick({period: b.dataset.period});
}
document.body.classList.add('empty');
drawLook();
checkMaximized();
addEventListener('pywebviewready', async () => {
  drawStartup(await pywebview.api.startup());
  drawWidget(await pywebview.api.widget());
  await pywebview.api.load();
  await update();
  refresh();
});
