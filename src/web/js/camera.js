// Camera picture, hands and face.  Frames go to the tracking worker in this
// page and nowhere else.
/* global THREE */
import { HOLD_LOST_MS, LOST_MS, grip, lead, sameHand, steady, still } from './motion.js';
import { begin, clamp, drag, drags, end, mix, view } from './object.js';

const $ = (id) => document.getElementById(id);
const PREFERENCE = 'camera.v1';
const video = $('cam');

export const face = { x: 0, y: 0, h: 0, a: 0 };
export const tracking = { hands: [], count: 0, frames: 0, ready: false, on: false };

// Looking for a hand costs more than following one.  A detector that follows one
// hand never looks for a second, so it is about three times as fast.  The other
// one looks for the second hand now and then, and takes over while both are up.
const SCOUT_MS = 300;

let one, two, stream, both = false, scouted = 0, fresh = null, lastResult = 0, nextId = 0, attempt = 0, notify = () => {};

const cover = () => Math.max(view.W / video.videoWidth, view.H / video.videoHeight);
function toScreen(p) { // the picture is mirrored and cropped to fill the window
  const w = video.videoWidth * cover();
  const h = video.videoHeight * cover();
  return { x: view.W - (p.x * w + (view.W - w) / 2), y: p.y * h + (view.H - h) / 2 };
}

function palm(world) {
  const v = (i) => new THREE.Vector3(-world[i].x, -world[i].y, -world[i].z);
  const y = v(9).sub(v(0)).normalize();
  const x = v(5).sub(v(17)).normalize();
  const z = x.clone().cross(y).normalize();
  x.copy(y).cross(z).normalize();
  return new THREE.Quaternion().setFromRotationMatrix(new THREE.Matrix4().makeBasis(x, y, z));
}

// A pinch may press only buttons marked data-hand, never an approval.
function pressAt(x, y) {
  const button = document.elementFromPoint(x, y)?.closest?.('button, a, input, dialog, .card');
  if (!button) return false;
  if (button.hasAttribute('data-hand')) button.click();
  else notify('ده بالماوس أو اللمس أو الكيبورد بس');
  return true;
}

const PALM = [0, 5, 9, 13, 17];
const palmCentre = (points) => ({
  x: PALM.reduce((sum, i) => sum + points[i].x, 0) / PALM.length,
  y: PALM.reduce((sum, i) => sum + points[i].y, 0) / PALM.length,
});

function newHand(points, time) {
  return { id: `h${nextId++}`, time, pinched: false, openSince: null, filters: points.map((p) => [still(p.x), still(p.y)]) };
}

function readHands(landmarks, world, time) {
  const seen = [];
  const distance = (h, c) => Math.hypot(h.points[9].x - c.x, h.points[9].y - c.y);
  landmarks.forEach((marks, i) => {
    const points = marks.map(toScreen);
    let hand = tracking.hands.filter((h) => !seen.includes(h)).sort((a, b) => distance(a, points[9]) - distance(b, points[9]))[0];
    if (!hand || distance(hand, points[9]) > view.W * 0.25) hand = newHand(points, time - 33);
    const dt = clamp((time - hand.time) / 1000, 0.005, 0.5);
    hand.time = time;
    const P = hand.points = points.map((p, k) => ({ x: steady(hand.filters[k][0], p.x, dt), y: steady(hand.filters[k][1], p.y, dt) }));
    const q = palm(world[i]);
    hand.q = hand.q ? hand.q.slerp(q, 1 - (1 - clamp(hand.q.angleTo(q), 0.12, 0.6)) ** (dt * 30)) : q;
    hand.speed = PALM.reduce((sum, k) => ({ x: sum.x + hand.filters[k][0].speed / PALM.length, y: sum.y + hand.filters[k][1].speed / PALM.length }), { x: 0, y: 0 });
    // The palm carries the object: unlike the fingertips it does not move when
    // the fingers open, so letting go does not push the object.
    hand.palm = palmCentre(P);
    hand.at = { x: (P[4].x + P[8].x) / 2, y: (P[4].y + P[8].y) / 2 };
    const gap = (a, b) => Math.hypot(points[a].x - points[b].x, points[a].y - points[b].y);
    const ratio = gap(4, 8) / Math.max(gap(5, 17), gap(0, 9) * 0.6, 1);
    const change = grip(hand, ratio, time);
    if (change === 'release') end(hand.id);
    else if (change === 'grab' && !pressAt(hand.at.x, hand.at.y)) begin(hand.id, hand.palm.x, hand.palm.y, hand.q.clone());
    seen.push(hand);
  });
  for (const hand of tracking.hands) {
    if (seen.includes(hand)) continue;
    if (time - hand.time < (drags.has(hand.id) ? HOLD_LOST_MS : LOST_MS)) seen.push(hand);
    else end(hand.id);
  }
  tracking.hands = seen;
  document.querySelectorAll('button.near').forEach((b) => b.classList.remove('near'));
  for (const { at } of seen) document.elementFromPoint(at.x, at.y)?.closest?.('button[data-hand]')?.classList.add('near');
}

// Called for each drawn frame.  A result describes a picture that is already
// old, so the hand is moved on by its own speed for the time that has passed.
export function moveHands(now) {
  for (const hand of tracking.hands) {
    hand.lead = lead(hand.speed, now - hand.time);
    if (drags.has(hand.id)) drag(hand.id, hand.palm.x + hand.lead.x, hand.palm.y + hand.lead.y, hand.q.clone());
  }
}

function readFace(box) {
  if (!box) { face.a = Math.max(0, face.a - 0.35); return; }
  const c = toScreen({ x: box.x + box.w / 2, y: box.y + box.h * 0.4 });
  const k = face.a ? 0.5 : 1;
  face.x = mix(face.x, c.x, k);
  face.y = mix(face.y, c.y, k);
  face.h = mix(face.h, box.h * video.videoHeight * cover(), k);
  face.a = Math.min(1, face.a + 0.4);
}

function clearTracking() {
  tracking.hands.forEach((h) => end(h.id));
  tracking.hands = [];
  face.a = 0;
  document.querySelectorAll('button.near').forEach((b) => b.classList.remove('near'));
}

function trackingFailed(reason) {
  console.error('Hand tracking stopped:', reason);
  one?.terminate();
  two?.terminate();
  one = two = null;
  tracking.ready = both = false;
  clearTracking();
  notify('تتبع الإيد مش شغال. الصورة والماوس والكيبورد شغالين.');
}

function detector(hands, onResult) {
  const worker = new Worker('js/tracker-worker.js');
  worker.idle = false;
  worker.onerror = (e) => trackingFailed(e.message);
  worker.onmessage = ({ data }) => {
    if (data.error) { trackingFailed(data.error); return; }
    worker.idle = true;
    if (data.ready) {
      if (one?.idle && two?.idle) { tracking.ready = true; notify('ارفع إيدك قدام الكاميرا'); }
    } else if (stream) onResult(data);
    feed(); // a newer picture may be waiting
  };
  worker.postMessage({ init: true, hands });
  return worker;
}

function use(data) {
  if (data.time <= lastResult) return; // a newer picture has been used
  lastResult = data.time;
  tracking.count++;
  readHands(data.hands, data.world, data.time);
}

function startTracking() {
  if (one) return;
  notify('بجهّز تتبع الإيد');
  one = detector(1, (data) => { if (!both) use(data); });
  two = detector(2, (data) => {
    if ('face' in data) readFace(data.face);
    const copied = data.hands.length === 2 && sameHand(data.hands.map((h) => h.map(toScreen)), data.sides);
    const found = data.hands.length === 2 && !copied;
    if (both && !found) scouted = 0; // look again at once
    both = found;
    if (!copied) use(data);
  });
}

async function send(worker, time) {
  worker.idle = false;
  try {
    const width = 640;
    const frame = await createImageBitmap(video, { resizeWidth: width, resizeHeight: Math.round((width * video.videoHeight) / video.videoWidth) });
    if (worker === one || worker === two) worker.postMessage({ frame, time }, [frame]);
    else frame.close();
  } catch { worker.idle = true; }
}

function feed() {
  if (!tracking.ready || !stream || fresh === null || !video.videoWidth) return;
  const time = fresh;
  const scout = both || time - scouted >= SCOUT_MS;
  if (scout && two.idle) { scouted = time; send(two, time); if (both) fresh = null; }
  if (!both && one.idle) { fresh = null; send(one, time); }
}

// Runs once for each camera picture, and not at all while the page is hidden.
function watch(mine) {
  let last = -1;
  const next = (callback) => (video.requestVideoFrameCallback ? video.requestVideoFrameCallback(callback) : requestAnimationFrame(callback));
  const seen = (now, info) => {
    if (stream !== mine) return;
    next(seen);
    if (video.currentTime === last) return;
    last = video.currentTime;
    tracking.frames++;
    fresh = Math.max(info?.captureTime ?? now, (fresh ?? lastResult) + 1);
    feed();
  };
  next(seen);
}

function remember(value) { try { localStorage.setItem(PREFERENCE, value); } catch { /* only a preference */ } }

function showState(on) {
  tracking.on = on;
  $('live').classList.toggle('off', !on);
  $('camState').textContent = on ? 'الكاميرا شغالة على جهازك بس' : 'الكاميرا مقفولة';
  $('camToggle').textContent = on ? 'اقفل الكاميرا' : 'شغّل الكاميرا';
}

const PROBLEMS = {
  NotAllowedError: 'الكاميرا ممنوعة. اسمح بيها من علامة القفل جنب العنوان، وبعدها جرّب تاني.',
  NotFoundError: 'مش لاقي كاميرا متوصلة بالجهاز.',
  NotReadableError: 'فيه برنامج تاني مستخدم الكاميرا. اقفله وجرّب تاني.',
};

export async function openCamera() {
  const mine = ++attempt;
  try {
    if (!navigator.mediaDevices) throw new Error('no media devices');
    const next = await navigator.mediaDevices.getUserMedia({ video: { width: { ideal: 1280 }, height: { ideal: 720 }, frameRate: { ideal: 30 }, facingMode: 'user' }, audio: false });
    if (mine !== attempt) { next.getTracks().forEach((t) => t.stop()); return; } // turned off meanwhile
    stream = next;
    video.srcObject = stream;
    stream.getVideoTracks()[0].addEventListener('ended', () => { if (stream === next) { stopCamera(); notify('الكاميرا اتفصلت'); } });
    await video.play();
    if (stream !== next) return;
    $('gate').hidden = true;
    showState(true);
    remember('on');
    watch(next);
    startTracking();
  } catch (error) {
    if (mine !== attempt) return;
    stopCamera();
    $('gateTitle').textContent = 'الكاميرا مش شغالة';
    $('gateText').textContent = PROBLEMS[error.name] ?? 'مقدرتش أشغّل الكاميرا. كل حاجة تانية شغالة من غيرها.';
    $('gate').hidden = false;
  }
}

function stopCamera() {
  attempt++;
  stream?.getTracks().forEach((t) => t.stop());
  stream = null;
  video.srcObject = null;
  fresh = null;
  both = false;
  clearTracking();
  showState(false);
}

export function startCamera(onNotice) {
  notify = onNotice;
  $('camToggle').addEventListener('click', () => {
    if (stream) { stopCamera(); remember('off'); } else openCamera();
  });
  $('gateRetry').addEventListener('click', openCamera);
  $('gateSkip').addEventListener('click', () => { $('gate').hidden = true; remember('off'); });
  let wanted = 'on';
  try { wanted = localStorage.getItem(PREFERENCE) ?? 'on'; } catch { /* only a preference */ }
  if (wanted !== 'off') openCamera();
}

const BONES = [[0, 1, 2, 3, 4], [0, 5, 6, 7, 8], [5, 9, 10, 11, 12], [9, 13, 14, 15, 16], [13, 17, 18, 19, 20], [0, 17]];

export function drawHands(g, target) {
  for (const hand of tracking.hands) {
    const shift = (p) => ({ x: p.x + (hand.lead?.x ?? 0), y: p.y + (hand.lead?.y ?? 0) });
    const P = hand.points.map(shift);
    const at = shift(hand.at);
    g.lineJoin = 'round';
    for (const [width, colour] of [[7, '#7df3ff33'], [2, '#7df3ff']]) {
      g.beginPath();
      for (const bone of BONES) bone.forEach((k, i) => (i ? g.lineTo(P[k].x, P[k].y) : g.moveTo(P[k].x, P[k].y)));
      g.lineWidth = width;
      g.strokeStyle = colour;
      g.stroke();
    }
    g.fillStyle = '#fff';
    for (const p of P) { g.beginPath(); g.arc(p.x, p.y, 3, 0, 7); g.fill(); }
    g.beginPath();
    g.arc(at.x, at.y, hand.pinched ? 13 : 22, 0, 7);
    g.lineWidth = hand.pinched ? 4 : 1.5;
    g.strokeStyle = hand.pinched ? '#ffc46b' : '#7df3ffaa';
    g.stroke();
    if (drags.has(hand.id) && target) {
      g.setLineDash([4, 6]);
      g.beginPath();
      g.moveTo(at.x, at.y);
      g.lineTo(target.x, target.y);
      g.lineWidth = 1.2;
      g.stroke();
      g.setLineDash([]);
    }
  }
}
