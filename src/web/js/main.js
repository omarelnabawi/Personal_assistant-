import { appendMessage, applyPermissions, assistant, restorePermissionToggles, setSpeech, startAssistant } from './assistant.js';
import { loadLimits, resetLimits, saveLimits } from './alerts.js';
import { drawHands, face, moveHands, startCamera, tracking } from './camera.js';
import { objectCommand } from './commands.js';
import { ringValues, startMetrics } from './metrics.js';
import { calm, clamp, ease, mix, renderObject, runCommand, shape, startObject, unit, view } from './object.js';

const $ = (id) => document.getElementById(id);

let flashTimer;
function flash(text) {
  $('flash').textContent = text;
  clearTimeout(flashTimer);
  flashTimer = setTimeout(() => { $('flash').textContent = ''; }, 3500);
}

function clock() {
  const now = new Date();
  $('time').textContent = now.toLocaleTimeString('ar-EG-u-nu-latn', { hour: 'numeric', minute: '2-digit' });
  $('date').textContent = now.toLocaleDateString('ar-EG-u-nu-latn', { weekday: 'long', day: 'numeric', month: 'long' });
}

// --- Settings ---------------------------------------------------------------
let limits = loadLimits(localStorage);
const dialog = $('settings');
const fillLimits = (values) => { $('limitDisk').value = values.disk; $('limitRam').value = values.ram; };
$('settingsBtn').addEventListener('click', () => {
  restorePermissionToggles();
  fillLimits(limits);
  dialog.returnValue = '';
  dialog.showModal();
});
$('settingsClose').addEventListener('click', () => dialog.close());
$('settingsReset').addEventListener('click', () => { limits = resetLimits(localStorage); fillLimits(limits); });
dialog.addEventListener('close', () => {
  if (dialog.returnValue !== 'save') return;
  applyPermissions();
  setSpeech($('toggleSpeech').checked);
  limits = { disk: Number($('limitDisk').value), ram: Number($('limitRam').value) };
  flash(saveLimits(localStorage, limits) ? 'اتحفظت' : 'الإعدادات شغالة لحد ما تقفل الصفحة بس');
});

// --- Overlay: ring, hands, size label -------------------------------------------
const g = $('fx').getContext('2d');
const ring = { x: 0, y: 0, h: 0 };
const COLOURS = { ready: '#7df3ff', listening: '#9dffb0', thinking: '#ffc46b', speaking: '#eafcff' };

function arc(x, y, r, a, b, width, colour) {
  g.beginPath();
  g.arc(x, y, r, a, b);
  g.lineWidth = width;
  g.strokeStyle = colour;
  g.stroke();
}

function paintRing(time) {
  const { W, H } = view;
  const following = face.a > 0;
  const goal = following ? face : { x: W / 2, y: H * 0.4, h: Math.min(W, H) * 0.2 };
  for (const key of ['x', 'y', 'h']) ring[key] = ring[key] ? mix(ring[key], goal[key], ease(0.12)) : goal[key];
  const speed = { thinking: 1.6, speaking: 0.6 }[assistant.state] ?? 0.25;
  const t = calm.matches ? 0 : time / 1000;
  const pulse = assistant.state === 'speaking' && !calm.matches ? Math.sin(t * 9) * 5 : 0;
  const { x, y } = ring;
  const r = clamp(ring.h * 1.02, 80, H * 0.4) + pulse;
  const colour = COLOURS[assistant.state];
  g.globalAlpha = following ? 0.85 : 0.6;
  for (const start of [t * speed, t * speed + Math.PI]) arc(x, y, r, start, start + 1.1, 2.5, colour);
  ringValues.forEach((value, i) => {
    const start = -Math.PI / 2 + i * 2.0944 + 0.1;
    arc(x, y, r + 13, start, start + 1.85, 5, '#7df3ff2e');
    if (value != null) arc(x, y, r + 13, start, start + (1.85 * value) / 100, 5, i === 2 ? '#ffc46b' : '#7df3ff');
  });
  g.beginPath();
  for (let i = 0; i < 72; i++) {
    const a = (i / 72) * Math.PI * 2 - t * 0.08;
    const near = r + 24;
    const far = near + (i % 6 ? 5 : 11);
    g.moveTo(x + Math.cos(a) * near, y + Math.sin(a) * near);
    g.lineTo(x + Math.cos(a) * far, y + Math.sin(a) * far);
  }
  g.lineWidth = 1.3;
  g.strokeStyle = '#7df3ff99';
  g.stroke();
  g.globalAlpha = 1;
  const root = document.documentElement.style; // the panels lean with the user's head
  root.setProperty('--px', `${following && !calm.matches ? clamp((face.x - W / 2) * 0.06, -30, 30) : 0}px`);
  root.setProperty('--py', `${following && !calm.matches ? clamp((face.y - H / 2) * 0.06, -20, 20) : 0}px`);
}

function paint(time) {
  const { W, H, D } = view;
  g.setTransform(D, 0, 0, D, 0, 0);
  g.clearRect(0, 0, W, H);
  if (!$('hud').classList.contains('bare')) paintRing(time);
  const x = W / 2 + shape.x;
  const y = H / 2 - shape.y;
  drawHands(g, shape.frozen ? null : { x, y });
  if (!has3d) return;
  const labelY = y + unit() * shape.s * 1.75 + 18;
  g.font = '500 14px Alexandria,sans-serif';
  g.textAlign = 'center';
  g.direction = 'ltr';
  g.fillStyle = '#02161bcc';
  g.fillRect(x - 40, labelY - 16, 80, 23);
  g.fillStyle = '#7df3ff';
  g.fillText(shape.mode === 'edge' ? `${Math.round(shape.r * 100)}%` : `${(48 * shape.s).toFixed(1)} mm`, x, labelY);
}

// Hand tracking also needs the graphics processor.  Drawing the overlay 60 times
// a second halved the tracking rate on the owner's PC, so it draws 30 times then.
const TRACKING_FRAME_MS = 1000 / 30;
let since = 0;
let drawn = 0;
function tick(time) {
  requestAnimationFrame(tick); // paused by the browser while the page is hidden
  if (tracking.on && time - drawn < TRACKING_FRAME_MS - 4) return;
  view.step = clamp((time - drawn) / 16.7, 0.2, 6);
  drawn = time;
  moveHands(time);
  renderObject();
  paint(time);
  if (time - since > 1000) {
    const k = 1000 / (time - since);
    $('fps').textContent = tracking.on ? `كاميرا ${Math.round(tracking.frames * k)} · تتبع ${Math.round(tracking.count * k)} في الثانية` : '';
    since = time;
    tracking.frames = tracking.count = 0;
  }
}

// --- Start ----------------------------------------------------------------------
// The buttons wrap on narrow screens; what sits above them follows.
new ResizeObserver(([dock]) => document.documentElement.style.setProperty('--dock', `${dock.contentRect.height}px`))
  .observe(document.querySelector('.dock'));
const has3d = startObject();
$('tools').addEventListener('click', (event) => {
  const name = event.target.closest('button')?.dataset.cmd;
  if (name) flash(runCommand(name));
});
startAssistant({ command: (text) => { const name = objectCommand(text); return name && runCommand(name); } });
if (!has3d) appendMessage('assistant', 'المتصفح مش قادر يعرض المجسم. باقي الشاشة شغالة.');
startMetrics({ limits: () => limits, onAlert: (text) => { flash(text); appendMessage('alert', text); } });
startCamera(flash);
clock();
setInterval(clock, 5000);
requestAnimationFrame(tick);
