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
  $('sessions').hidden = !v.empty && !v.sessions.length;
  if (v.empty) return;

  $('heading').textContent = v.heading;
  $('total').textContent = v.total;
  $('sub').textContent = v.sub;

  fill($('projects'), v.projects.map(p => ({...p, on: p.key === v.project})), p => {
    const bar = el('span', p.color);
    bar.style.width = p.share * 100 + '%';
    const track = el('span', 'bar', bar);
    track.setAttribute('aria-hidden', 'true');
    const node = button(p.key, '', el('span', 'spread', el('span', '', p.name), el('span', '', p.total)), track);
    node.title = p.path;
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
  await pywebview.api.load();
  await update();
  refresh();
});
