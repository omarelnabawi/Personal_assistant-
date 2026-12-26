// Chat, voice and the backend-driven confirmation card.
//
// Confirmation tokens are capability secrets and are memory-only.
// A refresh drops the card; the operation must be requested again.  The server decides what is
// pending: nothing here infers a confirmation from typed or spoken words.

const $ = (id) => document.getElementById(id);
const CONFIRMATION_STORAGE_KEY = 'pendingConfirmations.v1';

const messagesContainer = $('messagesContainer');
const chatInput = $('chatInput');
const hitlBanner = $('hitlBanner');
const hitlTitle = $('hitlTitle');
const hitlDescription = $('hitlDescription');
const hitlMeta = $('hitlMeta');
const hitlWarning = $('hitlWarning');
const hitlPreview = $('hitlPreview');
const hitlPreviewNotice = $('hitlPreviewNotice');
const hitlExpiry = $('hitlExpiry');
const btnHitlApprove = $('btnHitlApprove');
const btnHitlDeny = $('btnHitlDeny');
const toggleAutoWrite = $('toggleAutoWrite');
const toggleAutoDelete = $('toggleAutoDelete');

// Sent with every /chat request and applied by the server before the agent runs.
const sessionSettings = { allow_create: true, allow_delete: true };

let pendingConfirmations = [];
let activeConfirmation = null;
let confirmationTimer = null;
let busy = false;
let listening = false;
let speechOn = true;
let localCommand = () => null;

export const assistant = { state: 'ready' };

function setState(state) {
  assistant.state = state;
  const label = $('assistantState');
  label.dataset.state = state;
  label.textContent = { ready: 'جاهز', listening: 'سامعك', thinking: 'بفكر', speaking: 'بتكلم' }[state];
}
const settle = () => setState(busy ? 'thinking' : listening ? 'listening' : 'ready');

// --- Messages ---------------------------------------------------------------
export function appendMessage(role, content) {
  const row = document.createElement('p');
  row.className = `message-${role}`;
  row.dir = 'auto';
  row.textContent = role === 'assistant' ? content.replace(/\*\*(.+?)\*\*/g, '$1') : content; // models add ** marks
  messagesContainer.append(row);
  while (messagesContainer.childElementCount > 200) messagesContainer.firstElementChild.remove();
  messagesContainer.scrollTop = messagesContainer.scrollHeight;
  return row;
}

async function askAgent(text) {
  const failed = (reply) => ({ reply, pending_actions: [] });
  let res;
  try {
    res = await fetch('/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ message: text, settings: sessionSettings }),
    });
  } catch {
    return failed('تعذّر الوصول للمساعد. اتأكد إن البرنامج شغال وحاول تاني.');
  }
  if (!res.ok) return failed('المساعد مقدرش يرد دلوقتي. اتأكد من الإنترنت ومفاتيح الخدمة وحاول تاني.');
  try {
    const data = await res.json();
    return { reply: data.reply, pending_actions: Array.isArray(data.pending_actions) ? data.pending_actions : [] };
  } catch {
    return failed('الرد وصل ناقص. حاول تاني.');
  }
}

async function sendMessage(text) {
  if (busy) return;
  const done = localCommand(text);
  appendMessage('user', text);
  if (done) { appendMessage('assistant', done); return; }
  setBusy(true);
  const result = await askAgent(text);
  setBusy(false);
  appendMessage('assistant', result.reply);
  if (result.pending_actions.length > 0) {
    renderConfirmationQueue(result.pending_actions);
    if (listening) { speakText('العملية محتاجة تأكيدك بالزرار على الشاشة. الكلام مش كفاية.'); return; }
  }
  speakText(result.reply);
}

function setBusy(value) {
  busy = value;
  $('sendBtn').disabled = value;
  $('newChatBtn').disabled = value;
  settle();
}

// --- Confirmation card --------------------------------------------------------
function clearLegacyStoredConfirmations() {
  try { sessionStorage.removeItem(CONFIRMATION_STORAGE_KEY); } catch { /* storage is off */ }
}

function removeConfirmation(token) {
  pendingConfirmations = pendingConfirmations.filter((item) => item.confirmation_id !== token);
  showNextConfirmation();
}

function renderConfirmationQueue(actions) {
  for (const action of actions) {
    if (!action || !action.confirmation_id) continue;
    if (!pendingConfirmations.some((item) => item.confirmation_id === action.confirmation_id)) pendingConfirmations.push(action);
  }
  if (!activeConfirmation) showNextConfirmation();
}

function showNextConfirmation() {
  clearInterval(confirmationTimer);
  activeConfirmation = pendingConfirmations[0] ?? null;
  if (!activeConfirmation) {
    // A disabled button loses focus to the page body.
    const hadFocus = document.activeElement === document.body || hitlBanner.contains(document.activeElement);
    hitlBanner.classList.add('hidden');
    if (hadFocus) chatInput.focus();
    return;
  }
  renderActiveConfirmation(activeConfirmation);
}

function renderActiveConfirmation(action) {
  const isCreate = action.operation === 'create';
  const verb = { delete: 'حذف', create: 'إنشاء', update: 'تحديث' }[action.operation];
  hitlBanner.classList.remove('hidden');
  hitlBanner.classList.toggle('hitl-create', isCreate);
  hitlTitle.textContent = action.operation === 'delete' ? 'تأكيد حذف ملف' : isCreate ? 'تأكيد إنشاء ملف' : 'تأكيد استبدال محتوى ملف';
  hitlDescription.textContent = `${verb}: ${action.path}`;
  hitlMeta.textContent = isCreate
    ? `الحجم المقترح: ${Number(action.new_size_bytes || 0)} بايت — البصمة: ${(action.preview?.new_sha256 ?? '').slice(0, 12)}`
    : `الحجم الحالي: ${Number(action.target_size_bytes || 0)} بايت`
      + (action.new_size_bytes != null ? ` — الحجم الجديد: ${Number(action.new_size_bytes)} بايت` : '')
      + ` — البصمة: ${action.target_sha256_prefix || ''}`;
  hitlWarning.textContent = action.warning || '';
  hitlPreview.textContent = action.preview?.text || ''; // text only, never markup
  hitlPreview.classList.toggle('hidden', !hitlPreview.textContent);
  hitlPreviewNotice.textContent = action.preview?.truncated
    ? 'المعاينة مقتطعة، لكن الملف كله سيُستبدل. راجع الحجم والبصمة قبل التأكيد.'
    : isCreate ? 'سيتم إنشاء الملف بهذا المحتوى بالكامل.'
      : action.operation === 'update' ? 'سيتم استبدال الملف بالكامل.' : '';
  btnHitlApprove.disabled = false;
  btnHitlDeny.disabled = false;
  updateExpiry();
  confirmationTimer = setInterval(updateExpiry, 1000);
  hitlBanner.focus(); // the card, not its approve button
}

function updateExpiry() {
  if (!activeConfirmation) return;
  const remaining = Math.max(0, Math.floor((Date.parse(activeConfirmation.expires_at) - Date.now()) / 1000));
  if (remaining > 0) {
    hitlExpiry.textContent = `ينتهي التأكيد خلال ${Math.floor(remaining / 60)}:${String(remaining % 60).padStart(2, '0')}`;
  } else {
    hitlExpiry.textContent = 'انتهت صلاحية التأكيد. اطلب العملية من جديد.';
    btnHitlApprove.disabled = true;
  }
}

async function postConfirmation(action, decision) {
  const token = encodeURIComponent(action.confirmation_id);
  const body = decision === 'confirm'
    ? { path: action.path, operation: action.operation, preview_digest: action.preview_digest || null }
    : {};
  let res;
  let data = null;
  try {
    res = await fetch(`/confirmations/${token}/${decision}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    data = await res.json();
  } catch { /* reported below */ }
  if (res?.ok && data && data.ok !== false) return { ok: true, data };
  return {
    ok: false,
    code: data?.error?.code ?? (res ? `HTTP ${res.status}` : 'offline'),
    hint: data?.error?.hint ?? 'تعذّر الوصول للمساعد، فمش معروف إذا كانت العملية اتنفذت. راجع الملف قبل ما تعيدها.',
  };
}

btnHitlApprove.addEventListener('click', async (event) => {
  // Only a real click, touch or key press approves.  Hand tracking and any other
  // script can produce untrusted events only.
  if (!event.isTrusted || !activeConfirmation) return;
  const action = activeConfirmation;
  btnHitlApprove.disabled = true;
  btnHitlDeny.disabled = true;
  const result = await postConfirmation(action, 'confirm');
  if (result.ok) {
    appendMessage('assistant', `تم تنفيذ العملية على ${action.path} بعد التأكيد.`);
    removeConfirmation(action.confirmation_id);
    return;
  }
  if (result.code === 'operation_disabled') {
    appendMessage('assistant', 'هذه العملية معطّلة في إعدادات المحادثة الحالية. فعّل الإذن من الإعدادات ثم أعد طلب العملية. لم يتغيّر الملف.');
    removeConfirmation(action.confirmation_id);
    return;
  }
  appendMessage('assistant', `لم يتم تأكيد تنفيذ العملية: ${result.hint} (${result.code})`);
  if (['confirmation_invalid', 'confirmation_expired', 'confirmation_already_used'].includes(result.code)) {
    removeConfirmation(action.confirmation_id);
  } else {
    btnHitlApprove.disabled = false;
    btnHitlDeny.disabled = false;
  }
});

btnHitlDeny.addEventListener('click', async () => {
  if (!activeConfirmation) return;
  const action = activeConfirmation;
  btnHitlApprove.disabled = true;
  btnHitlDeny.disabled = true;
  const result = await postConfirmation(action, 'cancel');
  appendMessage('assistant', result.ok
    ? `تم إلغاء العملية على ${action.path}. لم يتم تغيير الملف.`
    : `تعذّر إلغاء العملية: ${result.hint}`);
  removeConfirmation(action.confirmation_id);
});

// --- Voice (browser speech service until feature 004) ---------------------------
const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
const synth = window.speechSynthesis;
let recognition = null;
let speaking = false;

function speakText(text) {
  if (!speechOn || !synth) { listen(); return; }
  synth.cancel();
  recognition?.abort(); // never hear our own voice
  const utterance = new SpeechSynthesisUtterance(text);
  const arabic = /[\u0600-\u06FF]/.test(text);
  utterance.lang = arabic ? 'ar-EG' : 'en-US';
  const voice = synth.getVoices().find((v) => v.lang.startsWith(arabic ? 'ar' : 'en'));
  if (voice) utterance.voice = voice;
  const finished = () => {
    if (current !== utterance) return;
    speaking = false;
    settle();
    listen();
  };
  current = utterance;
  utterance.onstart = () => { speaking = true; setState('speaking'); };
  utterance.onend = finished;
  utterance.onerror = finished;
  synth.speak(utterance);
}
let current = null;

function stopSpeaking() {
  current = null;
  speaking = false;
  synth?.cancel();
}

function listen() {
  if (!listening || busy || speaking || recognition) return;
  const session = new Recognition();
  recognition = session;
  let heard = '';
  session.lang = 'ar-EG';
  session.interimResults = true;
  session.onresult = (event) => {
    const last = event.results[event.results.length - 1];
    chatInput.value = [...event.results].map((r) => r[0].transcript).join('');
    if (last.isFinal) heard = chatInput.value.trim();
  };
  session.onerror = (event) => {
    if (event.error === 'no-speech' || event.error === 'aborted') return;
    setListening(false);
    appendMessage('assistant', event.error === 'not-allowed'
      ? 'المايك ممنوع. اسمح بيه من علامة القفل جنب العنوان.'
      : 'التعرف على الكلام مش متاح هنا. اكتب رسالتك بدل ما تقولها.');
  };
  session.onend = () => {
    recognition = null;
    if (heard && listening) {
      // Spoken input is a normal chat turn; a spoken "yes" never confirms anything.
      chatInput.value = '';
      sendMessage(heard).then(listen);
    } else setTimeout(listen, 300);
  };
  try { session.start(); } catch { recognition = null; setListening(false); }
}

function setListening(value) {
  listening = value;
  $('micBtn').setAttribute('aria-pressed', value);
  if (value) stopSpeaking();
  else { const old = recognition; recognition = null; if (old) { old.onend = null; old.abort(); } }
  settle();
  listen();
}

export function setSpeech(value) {
  speechOn = value;
  if (!value) { stopSpeaking(); settle(); listen(); }
}

// --- Start ------------------------------------------------------------------------
export function applyPermissions() {
  sessionSettings.allow_create = toggleAutoWrite.checked;
  sessionSettings.allow_delete = toggleAutoDelete.checked;
}

export function restorePermissionToggles() {
  toggleAutoWrite.checked = sessionSettings.allow_create;
  toggleAutoDelete.checked = sessionSettings.allow_delete;
}

export function startAssistant({ command }) {
  localCommand = command;
  clearLegacyStoredConfirmations();
  $('chatForm').addEventListener('submit', (event) => {
    event.preventDefault();
    const text = chatInput.value.trim();
    if (!text || busy) return;
    chatInput.value = '';
    sendMessage(text);
  });
  $('micBtn').addEventListener('click', () => {
    if (Recognition) setListening(!listening);
    else appendMessage('assistant', 'المتصفح ده مش بيدعم التعرف على الكلام. جرّب Chrome أو Edge.');
  });
  $('newChatBtn').addEventListener('click', async () => {
    if (busy) return;
    stopSpeaking();
    setBusy(true);
    let ok = false;
    try { ok = (await fetch('/new_chat', { method: 'POST' })).ok; } catch { /* reported below */ }
    setBusy(false);
    if (!ok) { appendMessage('assistant', 'مقدرتش أبدأ محادثة جديدة. المحادثة الحالية زي ما هي.'); return; }
    // A new conversation starts with both permissions allowed; the server resets its copy.
    toggleAutoWrite.checked = true;
    toggleAutoDelete.checked = true;
    applyPermissions();
    pendingConfirmations = [];
    showNextConfirmation();
    messagesContainer.replaceChildren();
    greet();
  });
  greet();
  settle();
}

const greet = () => appendMessage('assistant', 'أهلًا بيك. أساعدك في إيه؟');
