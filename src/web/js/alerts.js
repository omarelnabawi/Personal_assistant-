// Warn once when a reading reaches its limit; warn again only after it has
// recovered.  Two points of margin stop a value on the line from repeating.

export const DEFAULT_LIMITS = Object.freeze({ disk: 90, ram: 90 });
const KEY = 'alertLimits.v1';
const RECOVERY = 2;
const RAM_HOLD_MS = 60_000;

export function cleanLimits(raw) {
  const ok = (value) => Number.isFinite(value) && value >= 50 && value <= 99;
  return {
    disk: ok(raw?.disk) ? raw.disk : DEFAULT_LIMITS.disk,
    ram: ok(raw?.ram) ? raw.ram : DEFAULT_LIMITS.ram,
  };
}

export function loadLimits(storage) {
  try { return cleanLimits(JSON.parse(storage.getItem(KEY))); } catch { return { ...DEFAULT_LIMITS }; }
}

export function saveLimits(storage, limits) {
  try { storage.setItem(KEY, JSON.stringify(cleanLimits(limits))); return true; } catch { return false; }
}

export function resetLimits(storage) {
  try { storage.removeItem(KEY); } catch { /* nothing was stored */ }
  return { ...DEFAULT_LIMITS };
}

export class AlertTracker {
  constructor() {
    this.active = new Set();
    this.ramSince = null;
  }

  // Returns the alerts that start with this snapshot.
  check(snapshot, limits, now) {
    const started = [];
    const update = (key, percent, limit, due, alert) => {
      if (percent < limit - RECOVERY) this.active.delete(key);
      else if (due && !this.active.has(key)) { this.active.add(key); started.push(alert); }
    };
    for (const disk of snapshot.disks ?? []) {
      update(`disk:${disk.name}`, disk.percent, limits.disk, disk.percent >= limits.disk, { kind: 'disk', disk });
    }
    if (snapshot.ram) {
      const high = snapshot.ram.percent >= limits.ram;
      this.ramSince = high ? this.ramSince ?? now : null;
      update('ram', snapshot.ram.percent, limits.ram, high && now - this.ramSince >= RAM_HOLD_MS, { kind: 'ram', ram: snapshot.ram });
    }
    return started;
  }
}
