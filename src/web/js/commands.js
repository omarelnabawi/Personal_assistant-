// Typed or spoken phrases that act on the 3D object.  The whole phrase must
// match: "كبّر المكعب" is a command, "كام حجم الملف؟" goes to the assistant.

const OBJ = '(?:(?:ال)?(?:مكعب|كره|مجسم|شكل))';
const EN = '(?:the )?(?:cube|box|sphere|ball|object|shape)';

const RULES = [
  ['bigger', `(?:كبر|زود حجم) ${OBJ}(?: شويه)?`, `(?:enlarge|make) ${EN}(?: bigger)?|scale up ${EN}`],
  ['smaller', `(?:صغر|قلل حجم) ${OBJ}(?: شويه)?`, `shrink ${EN}|make ${EN} smaller|scale down ${EN}`],
  ['size', `(?:غير )?حجم ${OBJ}|الحجم`, `resize ${EN}`],
  ['edge', `(?:دور )?(?:ال)?(?:حواف|زوايا)(?: ${OBJ})?`, `round (?:the )?(?:edges|corners)`],
  ['stop', `(?:وقف|بطل) (?:ال)?لف(?: ${OBJ})?|وقف ${OBJ}`, `stop (?:spinning|${EN})`],
  ['spin', `لف ${OBJ}`, `(?:spin|rotate) ${EN}`],
  ['unfreeze', `فك ${OBJ}|فك تثبيت ${OBJ}`, `unfreeze ${EN}`],
  ['freeze', `ثبت ${OBJ}`, `freeze ${EN}`],
  ['move', `حرك ${OBJ}`, `move ${EN}`],
  ['sphere', `(?:اعمل |خليه |هات )?كره(?: جديده)?|حول ${OBJ} (?:ل|الي )?كره`, `(?:make (?:it )?)?(?:a )?(?:new )?(?:sphere|ball)`],
  ['cube', `(?:اعمل |خليه |هات )?مكعب(?: جديد)?|رجع ${OBJ}`, `(?:make (?:it )?)?(?:a )?(?:new )?(?:cube|box)|reset ${EN}`],
  ['bare', `(?:نضف|نظف) الشاشه|(?:اخفي|خبي|رجع|اظهر) البيانات`, `(?:hide|show) (?:the )?(?:data|panels)`],
].map(([name, ar, en]) => [name, new RegExp(`^(?:${ar}|${en})$`)]);

export function normalize(text) {
  return text
    .toLowerCase()
    .replace(/[\u064B-\u0652\u0640]/g, '') // diacritics and tatweel
    .replace(/[أإآ]/g, 'ا')
    .replace(/ة/g, 'ه')
    .replace(/ى/g, 'ي')
    .replace(/[.!؟?،,]+/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

export function objectCommand(text) {
  const phrase = normalize(text).replace(/^(?:يا )?(?:جارفيس|jarvis) /, '').replace(/ (?:لو سمحت|please)$/, '');
  // "make the cube" alone means a new cube, not a bigger one.
  if (/^make (?:the )?(?:cube|box)$/.test(phrase)) return 'cube';
  if (/^make (?:the )?(?:sphere|ball)$/.test(phrase)) return 'sphere';
  return RULES.find(([, pattern]) => pattern.test(phrase))?.[0] ?? null;
}
