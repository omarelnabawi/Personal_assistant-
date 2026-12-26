// Hand motion without the page: smoothing, prediction and grip.

export const HOLD_LOST_MS = 600; // blur or a covered finger must not drop the object
export const LOST_MS = 220;
const OPEN_MS = 120; // how long fingers must stay apart to let go
const GRAB_RATIO = 0.36;
const OPEN_RATIO = 0.52;
const MAX_LEAD_MS = 90;

const mix = (a, b, t) => a + (b - a) * t;
const blend = (cutoff, dt) => 1 / (1 + 1 / (2 * Math.PI * cutoff * dt));

// One Euro filter: steady when the hand is still, quick when it moves.
export const still = (value) => ({ raw: value, value, speed: 0 });
export function steady(state, value, dt) {
  const speed = (value - state.raw) / dt;
  state.raw = value;
  state.speed = mix(state.speed, speed, blend(3, dt));
  state.value = mix(state.value, value, blend(1.5 + 0.03 * Math.abs(state.speed), dt));
  return state.value;
}

// A result describes a picture that is already old.  Returns how far the hand
// has probably moved since, and nothing while it is still.
export function lead(speed, age) {
  const pace = Math.hypot(speed.x, speed.y);
  const seconds = (Math.min(Math.max(age, 0), MAX_LEAD_MS) / 1000) * (pace / (pace + 80));
  return { x: speed.x * seconds, y: speed.y * seconds };
}

// In quick motion the detector can report one hand twice, a little apart.  Taken
// as two hands, that would scale the object.  Real pairs are a left and a right.
export function sameHand([a, b], [sideA, sideB]) {
  const apart = Math.hypot(a[9].x - b[9].x, a[9].y - b[9].y);
  const size = Math.max(...[a, b].map((p) => Math.hypot(p[0].x - p[9].x, p[0].y - p[9].y)));
  return apart < size * (sideA === sideB ? 1.5 : 0.5);
}

// `ratio` is the gap between thumb and forefinger compared with the palm.
export function grip(hand, ratio, time) {
  if (!hand.pinched) {
    if (ratio >= GRAB_RATIO) return null;
    hand.pinched = true;
    hand.openSince = null;
    return 'grab';
  }
  if (ratio <= OPEN_RATIO) { hand.openSince = null; return null; }
  hand.openSince ??= time;
  if (time - hand.openSince < OPEN_MS) return null;
  hand.pinched = false;
  return 'release';
}
