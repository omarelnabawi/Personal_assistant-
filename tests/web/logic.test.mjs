// Pure page logic.  Run by tests/test_jarvis_web.py through Node; it has no Node
// imports, so a browser can run it too.
import { AlertTracker, DEFAULT_LIMITS, cleanLimits, loadLimits, resetLimits, saveLimits } from '../../src/web/js/alerts.js';
import { objectCommand } from '../../src/web/js/commands.js';
import { grip, lead, sameHand, steady, still } from '../../src/web/js/motion.js';

const failures = [];
const same = (actual, expected, name) => {
  if (JSON.stringify(actual) !== JSON.stringify(expected)) failures.push(`${name}: ${JSON.stringify(actual)} != ${JSON.stringify(expected)}`);
};

const commands = {
  'كبّر المكعب': 'bigger', 'كبر الكرة شوية': 'bigger', 'صغّر المكعب': 'smaller', 'يا جارفيس كبر المكعب': 'bigger',
  'دوّر الحواف': 'edge', 'لف المكعب': 'spin', 'وقف اللف': 'stop', 'ثبت المجسم': 'freeze', 'فك المكعب': 'unfreeze',
  'مكعب': 'cube', 'مكعب جديد': 'cube', 'رجع المكعب': 'cube', 'اعمل كرة': 'sphere', 'خليه كرة': 'sphere', 'نضف الشاشة': 'bare',
  'رجع البيانات': 'bare', 'Make the cube bigger': 'bigger', 'make the cube smaller': 'smaller', 'make the cube': 'cube',
  'make it a sphere': 'sphere', 'spin the cube.': 'spin', 'round the edges': 'edge',
};
for (const [text, name] of Object.entries(commands)) same(objectCommand(text), name, text);

// These belong to the assistant.
for (const text of [
  'كام حجم الملف؟', 'كبّر الخط في الملف notes.txt', 'احذف الملف مكعب.txt', 'مين كسب ماتش الكرة؟', 'اخبار كرة القدم', 'لف',
  'وقف', 'ثبت برنامج', 'حرك الملف', 'اكتب عن المكعب', 'الهارد فاضل فيه كام؟', 'what is a cube?', 'delete the cube file', 'stop', 'أيوه', 'yes',
]) same(objectCommand(text), null, text);

const disk = (percent) => ({ disks: [{ name: 'C', percent, free: 1 }], ram: { percent: 10 } });
let t = new AlertTracker();
const counts = [89, 90, 95, 89, 90, 87, 90].map((p) => t.check(disk(p), DEFAULT_LIMITS, 0).length);
same(counts, [0, 1, 0, 0, 0, 0, 1], 'disk alert is not repeated until it recovers');

t = new AlertTracker();
const ram = (percent) => ({ disks: [], ram: { percent } });
same([[95, 0], [95, 59_000], [95, 60_000], [95, 200_000], [80, 210_000], [95, 220_000], [95, 281_000]]
  .map(([p, now]) => t.check(ram(p), DEFAULT_LIMITS, now).length), [0, 0, 1, 0, 0, 0, 1], 'memory must stay high for a minute');
t = new AlertTracker();
same([[95, 0], [50, 30_000], [95, 40_000], [95, 70_000]].map(([p, now]) => t.check(ram(p), DEFAULT_LIMITS, now).length), [0, 0, 0, 0], 'a dip restarts the minute');
same(new AlertTracker().check({ disks: [], ram: null }, DEFAULT_LIMITS, 0), [], 'missing readings raise nothing');

same(cleanLimits({ disk: 500, ram: '80' }), DEFAULT_LIMITS, 'bad limits fall back');
const memory = new Map();
const storage = { getItem: (k) => memory.get(k) ?? null, setItem: (k, v) => memory.set(k, v), removeItem: (k) => memory.delete(k) };
same(loadLimits(storage), DEFAULT_LIMITS, 'defaults');
saveLimits(storage, { disk: 80, ram: 85 });
same(loadLimits(storage), { disk: 80, ram: 85 }, 'saved');
resetLimits(storage);
same([memory.size, loadLimits(storage)], [0, DEFAULT_LIMITS], 'reset deletes what was stored');

// Grip: [time, ratio] results, and what each one changes.
const grips = (rows) => { const hand = { pinched: false, openSince: null }; return rows.map(([time, ratio]) => grip(hand, ratio, time)); };
same(grips([[0, 0.6], [33, 0.3], [66, 0.4], [99, 0.7], [132, 0.4], [165, 0.7], [198, 0.4]]),
  [null, 'grab', null, null, null, null, null], 'one bad result does not drop the object');
same(grips([[0, 0.3], [33, 0.7], [99, 0.7], [160, 0.7], [193, 0.7]]), ['grab', null, null, 'release', null], 'opening the fingers lets go');

const follow = (position, frames) => {
  const state = still(position(0));
  return Array.from({ length: frames }, (_, i) => steady(state, position(i + 1), 1 / 30) - position(i + 1));
};
const shaking = follow((i) => (i % 2 ? 2 : -2), 60).map((error, i) => error + ((i + 1) % 2 ? 2 : -2)).slice(20);
same(Math.max(...shaking.map(Math.abs)) < 1, true, 'a still hand is steadied');
same(Math.abs(follow((i) => i * 20, 30).at(-1)) < 6, true, 'a fast hand is followed closely');
same(lead({ x: 0, y: 0 }, 50), { x: 0, y: 0 }, 'a still hand is not moved on');
same(lead({ x: 600, y: 0 }, 5000).x < 54, true, 'a lost hand does not fly away');

const hand = (x) => Array.from({ length: 21 }, (_, i) => ({ x, y: i === 0 ? 100 : 0 }));
same([sameHand([hand(0), hand(95)], ['Left', 'Left']), sameHand([hand(0), hand(95)], ['Left', 'Right']), sameHand([hand(0), hand(350)], ['Left', 'Left']), sameHand([hand(0), hand(20)], ['Left', 'Right'])],
  [true, false, false, true], 'one hand reported twice is one hand');

if (failures.length) throw new Error(failures.join('\n'));
export default 'ok';
