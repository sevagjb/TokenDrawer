'use strict';
// Python decides what the widget shows (limits.card); this file only draws it.

const REFRESH_MS = 10000;
const root = document.documentElement;
const systemDark = matchMedia('(prefers-color-scheme: dark)');
const start = new URLSearchParams(location.hash.slice(1));
let look = {theme: start.get('theme') || 'windows', level: Number(start.get('level')) || 0, blurred: start.get('blurred') === '1'};

function el(tag, className, ...children) {
  const node = document.createElement(tag);
  node.className = className;
  node.append(...children);
  return node;
}

// Also called by Python when the appearance changes in the dashboard
function setLook(changed) {
  look = changed;
  const dark = look.theme === 'windows' ? systemDark.matches : look.theme === 'dark';
  root.dataset.theme = dark ? 'dark' : 'light';
  root.toggleAttribute('data-blurred', look.blurred);
  root.style.setProperty('--alpha', look.blurred ? 1 - look.level / 100 : 1);
}
systemDark.onchange = () => setLook(look);

let drawn = '';
async function update() {
  const card = await pywebview.api.card();
  const text = JSON.stringify(card);
  if (text === drawn) return;
  drawn = text;
  document.body.classList.toggle('old', card.old);
  document.getElementById('meters').replaceChildren(...card.meters.map(m => {
    const bar = el('span', m.state);
    bar.style.width = (m.percent || 0) + '%';
    const track = el('div', 'track', bar);
    track.setAttribute('aria-hidden', 'true');
    const node = el('div', '', el('div', 'spread', el('span', '', m.name), el('span', 'value', m.value)), track);
    node.title = m.text;
    return node;
  }));
  card.lines.forEach((line, i) => { document.getElementById('lines').children[i].textContent = line; });
}

async function refresh() {
  try { await update(); } finally { setTimeout(refresh, REFRESH_MS); }
}

// Dragging starts after a small move, so a double-click still arrives here
let pressed = null;
addEventListener('pointerdown', e => { pressed = e.button === 0 ? [e.screenX, e.screenY] : null; });
addEventListener('pointerup', () => { pressed = null; });
addEventListener('pointermove', e => {
  if (!pressed || !(e.buttons & 1) || Math.hypot(e.screenX - pressed[0], e.screenY - pressed[1]) < 4) return;
  pressed = null;
  pywebview.api.drag();
});
addEventListener('dblclick', () => pywebview.api.open());
addEventListener('contextmenu', e => { e.preventDefault(); pywebview.api.menu(); });

setLook(look);
addEventListener('pywebviewready', refresh);
