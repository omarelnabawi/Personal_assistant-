// The 3D object: a cube whose edges round up to a sphere, and the one drag
// logic that hands, mouse, touch and keyboard share.
/* global THREE */

const $ = (id) => document.getElementById(id);
export const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
export const mix = (a, b, t) => a + (b - a) * t;
// A smoothing step written for 60 frames a second, kept equal at any rate.
export const ease = (k) => 1 - (1 - k) ** view.step;
export const calm = matchMedia('(prefers-reduced-motion:reduce)');

const SIZE_MM = 48;
const euler = (x, y, z) => new THREE.Quaternion().setFromEuler(new THREE.Euler(x, y, z));

export const shape = { x: 0, y: 0, s: 1, r: 0.03, q: euler(0.45, 0.6, 0), mode: 'move', frozen: false, spin: false };
export const view = { W: 1, H: 1, D: 1, step: 1 };
export const drags = new Map();
export const unit = () => Math.min(view.W, view.H) * 0.105;

let renderer, scene, camera, mesh, uniforms, pair = null;
const goal = new THREE.Vector3();

const VERTEX = `uniform float r;varying vec3 o,n,e;
void main(){o=position;vec3 i=clamp(position,-(1.-r),1.-r);vec3 d=normalize(position-i);
vec4 p=modelViewMatrix*vec4(i+d*r,1.);n=normalize(normalMatrix*d);e=normalize(-p.xyz);gl_Position=projectionMatrix*p;}`;
const FRAGMENT = `uniform float r,glow;varying vec3 o,n,e;
void main(){float f=abs(dot(normalize(n),normalize(e)));vec3 a=abs(abs(o)-(1.-r));vec3 w=fwidth(o)*1.1;
vec3 onFace=step(vec3(.999),abs(o));float l=0.;
for(int k=0;k<3;k++){if(onFace[k]<.5)l=max(l,1.-smoothstep(0.,w[k],a[k]));}
float top=.5+.5*normalize(n).y;vec3 c=mix(vec3(.05,.55,.62),vec3(.49,.95,1.),top);c=mix(c,vec3(1.,.77,.42),glow);
float al=.2+.55*pow(1.-f,2.)+.16*top;gl_FragColor=vec4(mix(c,vec3(1.),l*.85),clamp(al+l*.7,0.,1.));}`;

function resize() {
  view.W = innerWidth;
  view.H = innerHeight;
  view.D = Math.min(devicePixelRatio || 1, 1.25);
  const { W, H, D } = view;
  $('fx').width = W * D;
  $('fx').height = H * D;
  if (!renderer) return;
  renderer.setPixelRatio(D);
  renderer.setSize(W, H, false);
  camera.aspect = W / H;
  camera.position.z = H / 2 / Math.tan((camera.fov * Math.PI) / 360);
  camera.far = camera.position.z * 3;
  camera.updateProjectionMatrix();
}

export function describe() {
  const mm = (SIZE_MM * shape.s).toFixed(1);
  $('objSize').textContent = `${mm} × ${mm} × ${mm} mm`;
  $('objHint').textContent = shape.frozen ? 'متثبت، الإيد مش هتحركه' : {
    move: 'اقرص وحرّك أو لف إيدك',
    size: 'اقرص واسحب لفوق أو لتحت لتغيير الحجم',
    edge: `اقرص واسحب لتدوير الحواف، دلوقتي ${Math.round(shape.r * 100)}%`,
  }[shape.mode];
  for (const button of document.querySelectorAll('[data-cmd]')) {
    const cmd = button.dataset.cmd;
    const pressed = cmd === 'freeze' ? shape.frozen
      : cmd === 'spin' ? shape.spin
        : cmd === 'bare' ? $('hud').classList.contains('bare')
          : ['move', 'size', 'edge'].includes(cmd) ? shape.mode === cmd && !shape.frozen : null;
    if (pressed !== null) button.setAttribute('aria-pressed', pressed);
  }
}

export function begin(id, x, y, q) {
  drags.set(id, { x0: x, y0: y, x, y, q, q0: q && q.clone().invert(), ox: shape.x, oy: shape.y, oq: shape.q.clone(), s: shape.s, r: shape.r });
  pair = null;
}

export function drag(id, x, y, q) {
  const d = drags.get(id);
  if (!d || shape.frozen) return;
  d.x = x;
  d.y = y;
  if (q) d.q = q;
  if (drags.size > 1) {
    const [a, b] = [...drags.values()];
    const length = Math.hypot(a.x - b.x, a.y - b.y);
    pair ??= { length: Math.max(length, 30), s: shape.s };
    shape.s = clamp((pair.s * length) / pair.length, 0.3, 3);
  } else if (shape.mode === 'move') {
    shape.x = d.ox + x - d.x0;
    shape.y = d.oy - (y - d.y0);
    if (q && d.q0) shape.q.copy(q).multiply(d.q0).multiply(d.oq);
  } else {
    const up = (d.y0 - y) / (view.H * 0.45);
    if (shape.mode === 'size') shape.s = clamp(d.s * Math.exp(up * 1.2), 0.3, 3);
    else shape.r = clamp(d.r + up, 0.03, 1);
  }
  if (drags.size > 1 || shape.mode !== 'move') describe();
}

export function end(id) {
  if (!drags.delete(id)) return;
  pair = null;
  for (const [key, d] of [...drags]) begin(key, d.x, d.y, d.q); // the other hand carries on from here
}

const scaleBy = (k) => { shape.s = clamp(shape.s * k, 0.3, 3); };
const rotate = (x, y) => shape.q.premultiply(euler(x, y, 0));

export function runCommand(name) {
  const thaw = () => { shape.frozen = false; };
  switch (name) {
    case 'bigger': thaw(); scaleBy(1.25); break;
    case 'smaller': thaw(); scaleBy(0.8); break;
    case 'move': case 'size': case 'edge': thaw(); shape.mode = name; break;
    case 'freeze': shape.frozen = !shape.frozen; shape.spin = false; break;
    case 'unfreeze': thaw(); break;
    case 'spin': shape.spin = !shape.spin; if (shape.spin) thaw(); break;
    case 'stop': shape.spin = false; break;
    case 'cube': Object.assign(shape, { r: 0.03, s: 1, frozen: false, mode: 'move' }); break;
    case 'sphere': thaw(); shape.r = 1; break;
    case 'bare': $('hud').classList.toggle('bare'); break;
    default: return null;
  }
  describe();
  return {
    bigger: 'كبّرته', smaller: 'صغّرته', move: 'اقرص وحرّك المجسم', size: 'اقرص واسحب لفوق أو لتحت',
    edge: 'اقرص واسحب لتدوير الحواف', freeze: shape.frozen ? 'اتثبت' : 'اتفك', unfreeze: 'اتفك',
    spin: shape.spin ? 'بيلف' : 'وقف', stop: 'وقف', cube: 'مكعب جديد', sphere: 'بقى كرة',
    bare: $('hud').classList.contains('bare') ? 'البيانات اختفت' : 'البيانات رجعت',
  }[name];
}

function keyboard(event) {
  if (event.ctrlKey || event.altKey || event.metaKey) return;
  const arrows = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, 1], ArrowDown: [0, -1] }[event.key];
  if (!arrows && !['+', '=', '-', '[', ']'].includes(event.key)) return;
  event.preventDefault();
  if (shape.frozen) return;
  if (arrows && event.shiftKey) rotate(-arrows[1] * 0.12, arrows[0] * 0.12);
  else if (arrows) { shape.x += arrows[0] * 16; shape.y += arrows[1] * 16; }
  else if (event.key === '[') shape.r = clamp(shape.r - 0.05, 0.03, 1);
  else if (event.key === ']') shape.r = clamp(shape.r + 0.05, 0.03, 1);
  else scaleBy(event.key === '-' ? 0.93 : 1.07);
  describe();
}

export function startObject() {
  try {
    renderer = new THREE.WebGLRenderer({ canvas: $('gl'), alpha: true, antialias: true });
    scene = new THREE.Scene();
    camera = new THREE.PerspectiveCamera(32, 1, 10, 9000);
    uniforms = { r: { value: shape.r }, glow: { value: 0 } };
    const geometry = new THREE.BoxGeometry(2, 2, 2, 18, 18, 18);
    mesh = new THREE.Group();
    [THREE.BackSide, THREE.FrontSide].forEach((side, order) => {
      const part = new THREE.Mesh(geometry, new THREE.ShaderMaterial({
        uniforms, side, transparent: true, depthWrite: false, vertexShader: VERTEX, fragmentShader: FRAGMENT, extensions: { derivatives: true },
      }));
      part.renderOrder = order;
      mesh.add(part);
    });
    scene.add(mesh);
  } catch (error) {
    console.error(error);
    renderer = null;
  }
  resize();
  addEventListener('resize', resize);
  shape.x = view.W < 860 ? 0 : -view.W * 0.1;
  shape.y = view.W < 860 ? -view.H * 0.02 : view.H * 0.05;

  const pad = $('pad');
  pad.addEventListener('keydown', keyboard);
  pad.addEventListener('pointerdown', (e) => { pad.setPointerCapture(e.pointerId); begin(`p${e.pointerId}`, e.clientX, e.clientY); });
  pad.addEventListener('pointermove', (e) => {
    const id = `p${e.pointerId}`;
    if (!drags.has(id)) return;
    if (!e.shiftKey) drag(id, e.clientX, e.clientY);
    else if (!shape.frozen) { rotate(e.movementY * 0.01, e.movementX * 0.01); begin(id, e.clientX, e.clientY); }
  });
  for (const type of ['pointerup', 'pointercancel']) pad.addEventListener(type, (e) => end(`p${e.pointerId}`));
  pad.addEventListener('wheel', (e) => { if (!shape.frozen) { scaleBy(Math.exp(-e.deltaY * 0.001)); describe(); } }, { passive: true });
  describe();
  return Boolean(renderer);
}

export function renderObject() {
  if (!renderer) return;
  const { W, H } = view;
  if (shape.spin && !drags.size) rotate(0, 0.015 * view.step);
  shape.x = clamp(shape.x, -W * 0.48, W * 0.48);
  shape.y = clamp(shape.y, -H * 0.46, H * 0.46);
  mesh.position.lerp(goal.set(shape.x, shape.y, 0), ease(drags.size ? 0.75 : 0.4));
  mesh.quaternion.slerp(shape.q, ease(0.5));
  mesh.scale.setScalar(unit() * shape.s);
  uniforms.r.value = mix(uniforms.r.value, shape.r, ease(0.25));
  uniforms.glow.value = mix(uniforms.glow.value, drags.size && !shape.frozen ? 0.45 : 0, ease(0.2));
  renderer.render(scene, camera);
}
