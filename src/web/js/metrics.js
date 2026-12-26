// The right-hand panel.  A reading that is null is shown as unavailable.
import { AlertTracker } from './alerts.js';

const $ = (id) => document.getElementById(id);
const DIALS = [['cpu', 'المعالج'], ['ram', 'الرامات'], ['disk', 'التخزين'], ['gpu', 'كارت الشاشة']];
const UNAVAILABLE = 'غير متاحة';
const gb = (n) => `${n < 100 ? n.toFixed(1) : Math.round(n)} جيجا`;
const rate = (n) => (n == null ? '—' : n < 1 ? `${Math.round(n * 1000)} ك.بت` : `${n.toFixed(1)} م.بت`);

export const ringValues = [null, null, null];

export function startMetrics({ limits, onAlert }) {
  const tracker = new AlertTracker();
  $('dials').innerHTML = DIALS.map(([id, name]) => `<div class="dial" data-k="${id}"><svg viewBox="0 0 120 120" aria-hidden="true"><circle cx="60" cy="60" r="50" fill="none" stroke="#7df3ff30" stroke-width="7" stroke-dasharray="2 4"/><circle class="arc" cx="60" cy="60" r="50" fill="none" stroke="#7df3ff" stroke-width="7" stroke-dasharray="314" transform="rotate(-90 60 60)"/><circle cx="60" cy="60" r="40" fill="none" stroke="#7df3ff55"/></svg><b></b><small>${name}</small></div>`).join('');

  function dial(id, value, name) {
    const box = document.querySelector(`.dial[data-k=${id}]`);
    box.querySelector('.arc').style.strokeDashoffset = 314 * (1 - (value ?? 0) / 100);
    const number = box.querySelector('b');
    number.textContent = value == null ? '—' : `${Math.round(value)}%`;
    number.title = value == null ? UNAVAILABLE : '';
    if (name) box.querySelector('small').textContent = name;
  }

  function show(data) {
    // The fullest disk is the one worth a dial; the list has them all.
    const disk = data?.disks.reduce((a, b) => (a && a.percent >= b.percent ? a : b), null);
    const values = [data?.cpu, data?.ram?.percent, disk?.percent, data?.gpu];
    DIALS.forEach(([id], i) => dial(id, values[i], id === 'disk' && disk ? `التخزين ${disk.name}` : ''));
    values.slice(0, 3).forEach((value, i) => { ringValues[i] = value ?? null; });
    const rows = data ? [
      ['الرامات المستخدمة', data.ram ? `${data.ram.used.toFixed(1)} من ${gb(data.ram.total)}` : UNAVAILABLE],
      ...data.disks.map((d) => [`فاضل على ${d.name}`, gb(d.free)]),
      ['الشبكة، تنزيل / رفع', `${rate(data.net.down)} / ${rate(data.net.up)}`],
      ['البطارية', data.battery ? `${data.battery.percent}%${data.battery.charging ? '، بتشحن' : ''}` : UNAVAILABLE],
      ['الحرارة', data.temperature == null ? UNAVAILABLE : `${Math.round(data.temperature)}°`],
    ] : [];
    $('facts').replaceChildren(...rows.map(([label, value]) => {
      const li = document.createElement('li');
      const name = document.createElement('span');
      const number = document.createElement('bdi');
      name.textContent = label;
      number.textContent = value;
      li.append(name, number);
      return li;
    }));
  }

  let timer;
  async function poll() {
    clearTimeout(timer);
    if (document.hidden) return; // the server stops sampling when nobody asks
    let data = null;
    let note = '';
    try {
      const response = await fetch('/metrics', { cache: 'no-store', signal: AbortSignal.timeout(4000) });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const body = await response.json();
      if (body.state === 'ok') data = body;
      else note = body.state === 'unsupported' ? 'القراءات متاحة على Windows بس' : 'بقرا جهازك';
    } catch {
      note = 'القراءات واقفة. اتأكد إن المساعد شغال.';
    }
    show(data);
    if ($('metricsNote').textContent !== note) $('metricsNote').textContent = note;
    if (data) {
      for (const alert of tracker.check(data, limits(), performance.now())) {
        onAlert(alert.kind === 'disk'
          ? `الهارد ${alert.disk.name} وصل ${Math.round(alert.disk.percent)}%، وفاضل عليه ${gb(alert.disk.free)}.`
          : `الرامات بقالها دقيقة عند ${Math.round(alert.ram.percent)}%.`);
      }
    }
    clearTimeout(timer);
    timer = setTimeout(poll, 1500);
  }
  document.addEventListener('visibilitychange', poll);
  show(null);
  poll();
}
