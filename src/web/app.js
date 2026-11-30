/**
 * ChatGPT Style — Personal Assistant Web Client
 * Features:
 * 1. Audio Recording Button (تسجيل صوت) in input bar
 * 2. Voice Call Button (مكالمة صوتية) with ChatGPT-style voice modal
 * 3. Text chat with reliable voice-out replies
 * 4. Google Sign-In & HITL permissions
 * 5. Connected to the FastAPI backend (/chat, /new_chat)
 */

document.addEventListener('DOMContentLoaded', () => {
    // -------------------------------------------------------------------------
    // DOM Elements
    // -------------------------------------------------------------------------
    const chatInput = document.getElementById('chatInput');
    const sendBtn = document.getElementById('sendBtn');
    const recordAudioBtn = document.getElementById('recordAudioBtn');
    const recordPulseDot = document.getElementById('recordPulseDot');
    const voiceCallBtn = document.getElementById('voiceCallBtn');
    const messagesContainer = document.getElementById('messagesContainer');
    const emptyState = document.getElementById('emptyState');
    const newChatBtn = document.getElementById('newChatBtn');

    // Voice Call Overlay
    const voiceCallOverlay = document.getElementById('voiceCallOverlay');
    const closeCallBtn = document.getElementById('closeCallBtn');
    const endCallBtn = document.getElementById('endCallBtn');
    const muteMicBtn = document.getElementById('muteMicBtn');
    const voiceCallStatus = document.getElementById('voiceCallStatus');
    const voiceCallSubtitle = document.getElementById('voiceCallSubtitle');

    // Backend-driven confirmation card
    const hitlBanner = document.getElementById('hitlBanner');
    const hitlTitle = document.getElementById('hitlTitle');
    const hitlDescription = document.getElementById('hitlDescription');
    const hitlMeta = document.getElementById('hitlMeta');
    const hitlWarning = document.getElementById('hitlWarning');
    const hitlPreview = document.getElementById('hitlPreview');
    const hitlPreviewNotice = document.getElementById('hitlPreviewNotice');
    const hitlExpiry = document.getElementById('hitlExpiry');
    const btnHitlApprove = document.getElementById('btnHitlApprove');
    const btnHitlDeny = document.getElementById('btnHitlDeny');

    // Sidebar & Auth
    const googleSignInBtn = document.getElementById('googleSignInBtn');
    const userPill = document.getElementById('userPill');
    const logoutBtn = document.getElementById('logoutBtn');
    const sidebarToggleBtn = document.getElementById('sidebarToggleBtn');
    const sidebar = document.getElementById('sidebar');

    // Guardrail Toggles (functional permission switches, FR-034/FR-035)
    const toggleAutoWrite = document.getElementById('toggleAutoWrite');
    const toggleAutoDelete = document.getElementById('toggleAutoDelete');

    // -------------------------------------------------------------------------
    // State & Audio Setup
    // -------------------------------------------------------------------------
    let isRecordingAudio = false;
    let isCallActive = false;
    let isMicMuted = false;
    let recognition = null;
    let synth = window.speechSynthesis;
    let audioCtx = null;

    // Session permission settings (FR-034/FR-035): sent as `settings` with
    // every /chat request, applied server-side before the agent runs, and
    // reset to defaults (both allowed) by New Chat or by an omitted field.
    // These toggles never bypass the backend confirmation flow.
    const sessionSettings = {
        allow_create: true,
        allow_delete: true
    };

    const CONFIRMATION_STORAGE_KEY = 'pendingConfirmations.v1';
    let pendingConfirmations = [];
    let activeConfirmation = null;
    let confirmationTimer = null;

    // Audio chime generator for acoustic feedback
    function playChime(freq = 520, type = 'sine', duration = 0.15) {
        try {
            if (!audioCtx) audioCtx = new (window.AudioContext || window.webkitAudioContext)();
            if (audioCtx.state === 'suspended') audioCtx.resume();
            const osc = audioCtx.createOscillator();
            const gain = audioCtx.createGain();
            osc.type = type;
            osc.frequency.value = freq;
            gain.gain.setValueAtTime(0.15, audioCtx.currentTime);
            gain.gain.exponentialRampToValueAtTime(0.001, audioCtx.currentTime + duration);
            osc.connect(gain);
            gain.connect(audioCtx.destination);
            osc.start();
            osc.stop(audioCtx.currentTime + duration);
        } catch (e) {
            console.warn("Audio chime error:", e);
        }
    }

    // -------------------------------------------------------------------------
    // Speech Recognition Setup
    // -------------------------------------------------------------------------
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (SpeechRecognition) {
        recognition = new SpeechRecognition();
        recognition.continuous = false;
        recognition.interimResults = true;
        recognition.lang = 'ar-EG'; // Primary Arabic with English fallback

        recognition.onstart = () => {
            playChime(640, 'triangle', 0.1);
        };

        recognition.onresult = (event) => {
            let transcript = '';
            for (let i = event.resultIndex; i < event.results.length; i++) {
                transcript += event.results[i][0].transcript;
            }
            if (isCallActive) {
                voiceCallSubtitle.textContent = `"${transcript}"`;
            } else if (isRecordingAudio) {
                chatInput.value = transcript;
            }

            // C-05: check the last result, not the first, when using interim results.
            const lastResult = event.results[event.results.length - 1];
            if (lastResult && lastResult.isFinal) {
                if (isCallActive) {
                    if (!isMicMuted) handleVoiceCallInput(transcript);
                } else if (isRecordingAudio) {
                    stopAudioRecording(transcript);
                }
            }
        };

        recognition.onerror = (e) => {
            console.warn("Recognition error:", e);
            if (isRecordingAudio) stopAudioRecording();
        };

        recognition.onend = () => {
            if (isRecordingAudio) {
                stopAudioRecording();
            }
        };
    }

    // -------------------------------------------------------------------------
    // Speech Synthesis (Voice Out)
    // -------------------------------------------------------------------------
    function speakText(text, callback) {
        if (!synth) {
            if (callback) callback();
            return;
        }

        synth.cancel(); // Stop any active audio
        playChime(440, 'sine', 0.1);

        const utterance = new SpeechSynthesisUtterance(text);
        utterance.rate = 1.0;
        utterance.pitch = 1.0;

        // Try to pick Arabic voice if available
        const voices = synth.getVoices();
        const arabicVoice = voices.find(v => v.lang.includes('ar') || v.name.includes('Arabic'));
        if (arabicVoice) {
            utterance.voice = arabicVoice;
        }

        utterance.onend = () => {
            if (callback) callback();
        };

        utterance.onerror = (err) => {
            console.warn("TTS Error:", err);
            if (callback) callback();
        };

        synth.speak(utterance);
    }

    // -------------------------------------------------------------------------
    // Button 1: Audio Recording (زر لتسجيل الصوت)
    // -------------------------------------------------------------------------
    recordAudioBtn.addEventListener('click', () => {
        if (!isRecordingAudio) {
            startAudioRecording();
        } else {
            stopAudioRecording();
        }
    });

    function startAudioRecording() {
        isRecordingAudio = true;
        recordAudioBtn.classList.add('recording');
        recordPulseDot.classList.remove('hidden');
        chatInput.placeholder = "جاري الاستماع... تحدث الآن";

        if (recognition) {
            try { recognition.start(); } catch (e) {}
        }
    }

    function stopAudioRecording(finalText = null) {
        isRecordingAudio = false;
        recordAudioBtn.classList.remove('recording');
        recordPulseDot.classList.add('hidden');
        chatInput.placeholder = "اكتب رسالتك هنا...";

        const textToSend = finalText || chatInput.value.trim();
        if (textToSend) {
            chatInput.value = '';
            sendMessage(textToSend);
        }
    }

    // -------------------------------------------------------------------------
    // Button 2: Voice Call (زر للمكالمة)
    // -------------------------------------------------------------------------
    voiceCallBtn.addEventListener('click', openVoiceCall);
    closeCallBtn.addEventListener('click', endVoiceCall);
    endCallBtn.addEventListener('click', endVoiceCall);

    // B-13: mute button now actually controls the microphone.
    muteMicBtn.addEventListener('click', () => {
        isMicMuted = !isMicMuted;
        muteMicBtn.classList.toggle('muted', isMicMuted);
        muteMicBtn.title = isMicMuted ? 'إلغاء كتم الصوت' : 'كتم الصوت';
        muteMicBtn.innerHTML = isMicMuted
            ? '<i class="fa-solid fa-microphone-slash"></i>'
            : '<i class="fa-solid fa-microphone"></i>';

        if (isMicMuted) {
            if (recognition) {
                try { recognition.stop(); } catch (e) {}
            }
            if (isCallActive) {
                voiceCallStatus.textContent = "الميك مكتوم...";
            }
        } else if (isCallActive) {
            listenVoiceCallTurn();
        }
    });

    function openVoiceCall() {
        isCallActive = true;
        voiceCallOverlay.classList.remove('hidden');
        setVoiceCallState('listening');
        voiceCallSubtitle.textContent = '"مرحباً يا عمر! أنا أسمعك الآن، تفضل بالتحدث."';

        // Greet user with speech
        speakText("أهلاً بك! أنا معك في مكالمة صوتية مباشرة. تفضل بسؤالي.", () => {
            if (isCallActive) listenVoiceCallTurn();
        });
    }

    function endVoiceCall() {
        isCallActive = false;
        voiceCallOverlay.classList.add('hidden');
        if (synth) synth.cancel();
        if (recognition) {
            try { recognition.stop(); } catch (e) {}
        }
        playChime(320, 'sine', 0.2);
    }

    function listenVoiceCallTurn() {
        if (!isCallActive) return;
        if (isMicMuted) {
            voiceCallStatus.textContent = "الميك مكتوم...";
            return;
        }
        setVoiceCallState('listening');
        if (recognition) {
            try { recognition.start(); } catch (e) {}
        }
    }

    function setVoiceCallState(state) {
        voiceCallOverlay.classList.remove('listening', 'speaking');
        if (state === 'listening') {
            voiceCallOverlay.classList.add('listening');
            voiceCallStatus.textContent = "أنا أسمعك الآن...";
        } else if (state === 'speaking') {
            voiceCallOverlay.classList.add('speaking');
            voiceCallStatus.textContent = "المساعد يتحدث...";
        }
    }

    async function handleVoiceCallInput(userSpeech) {
        if (!userSpeech || !userSpeech.trim()) return;

        // Spoken input is a normal chat turn. A spoken "yes" never confirms a
        // destructive action; only a click or typed CLI confirmation does.
        appendMessage('user', userSpeech);
        setVoiceCallState('speaking');
        voiceCallStatus.textContent = "جاري التفكير...";

        const result = await askAgent(userSpeech);
        if (!isCallActive) return;

        setVoiceCallState('speaking');
        appendMessage('assistant', result.reply);
        voiceCallSubtitle.textContent = `"${result.reply}"`;

        const needsConfirmation = result.pending_actions && result.pending_actions.length > 0;
        if (needsConfirmation) {
            renderConfirmationQueue(result.pending_actions);
            const notice = "العملية تحتاج تأكيدًا صريحًا على الشاشة. القول الشفهي لا يكفي.";
            voiceCallSubtitle.textContent = `"${notice}"`;
            speakText(notice, () => {
                if (isCallActive) listenVoiceCallTurn();
            });
            return;
        }

        speakText(result.reply, () => {
            if (isCallActive) listenVoiceCallTurn();
        });
    }

    // -------------------------------------------------------------------------
    // Chat & Messaging Logic
    // -------------------------------------------------------------------------
    sendBtn.addEventListener('click', () => {
        const text = chatInput.value.trim();
        if (text) {
            chatInput.value = '';
            sendMessage(text);
        }
    });

    chatInput.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' && !e.shiftKey) {
            e.preventDefault();
            sendBtn.click();
        }
    });

    // نداء الـ agent الحقيقي (FastAPI /chat) بدل الردود الوهمية
    async function askAgent(text) {
        try {
            const res = await fetch('/chat', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ message: text, settings: sessionSettings })
            });
            if (!res.ok) throw new Error(`HTTP ${res.status}`);
            const data = await res.json();
            return {
                reply: data.reply,
                pending_actions: Array.isArray(data.pending_actions) ? data.pending_actions : []
            };
        } catch (err) {
            console.error('Agent request failed:', err);
            return {
                reply: "تعذّر الوصول للمساعد. تأكد إن السيرفر شغال وحاول تاني.",
                pending_actions: []
            };
        }
    }

    async function sendMessage(text) {
        appendMessage('user', text);

        // The backend decides whether a destructive action is pending. The
        // client never infers confirmation from keywords or spoken input.
        const thinkingRow = appendMessage('assistant', '...');
        const result = await askAgent(text);
        thinkingRow.remove();

        appendMessage('assistant', result.reply);
        if (result.pending_actions.length > 0) {
            renderConfirmationQueue(result.pending_actions);
        }
        speakText(result.reply);
    }

    function appendMessage(role, content) {
        // أول رسالة بتشيل شاشة الترحيب (حتى بعد "محادثة جديدة")
        const emptyEl = document.getElementById('emptyState');
        if (emptyEl) emptyEl.remove();

        const row = document.createElement('div');
        row.className = `message-row message-${role}`;

        if (role === 'assistant') {
            row.innerHTML = `
                <div class="assistant-avatar"><i class="fa-solid fa-robot"></i></div>
                <div class="message-bubble">${escapeHtml(content)}</div>
            `;
        } else {
            row.innerHTML = `
                <div class="message-bubble">${escapeHtml(content)}</div>
            `;
        }

        messagesContainer.appendChild(row);
        messagesContainer.scrollTop = messagesContainer.scrollHeight;
        return row;
    }

    function escapeHtml(text) {
        return text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
    }

    // -------------------------------------------------------------------------
    // Backend-driven confirmation card
    // -------------------------------------------------------------------------
    // Confirmation tokens are capability secrets and are memory-only.  A page
    // refresh intentionally loses the card; the user must re-request the
    // operation.  The legacy key is purged so older builds cannot leave a token
    // behind in sessionStorage.
    function clearLegacyStoredConfirmations() {
        try { sessionStorage.removeItem(CONFIRMATION_STORAGE_KEY); } catch (err) {}
    }

    function removeConfirmation(token) {
        pendingConfirmations = pendingConfirmations.filter((item) => item.confirmation_id !== token);
        showNextConfirmation();
    }

    function renderConfirmationQueue(actions) {
        for (const action of actions) {
            if (!action || !action.confirmation_id) continue;
            if (!pendingConfirmations.some((item) => item.confirmation_id === action.confirmation_id)) {
                pendingConfirmations.push(action);
            }
        }
        if (!activeConfirmation) showNextConfirmation();
    }

    function showNextConfirmation() {
        if (confirmationTimer) {
            clearInterval(confirmationTimer);
            confirmationTimer = null;
        }
        activeConfirmation = pendingConfirmations.length > 0 ? pendingConfirmations[0] : null;
        if (!activeConfirmation) {
            hitlBanner.classList.add('hidden');
            return;
        }
        renderActiveConfirmation(activeConfirmation);
    }

    function renderActiveConfirmation(action) {
        hitlBanner.classList.remove('hidden');
        playChime(350, 'sawtooth', 0.2);
        const isCreate = action.operation === 'create';
        hitlBanner.classList.toggle('hitl-create', isCreate);
        hitlTitle.textContent = action.operation === 'delete'
            ? 'تأكيد حذف ملف'
            : isCreate
                ? 'تأكيد إنشاء ملف'
                : 'تأكيد استبدال محتوى ملف';
        hitlDescription.textContent = `${action.operation === 'delete' ? 'حذف' : isCreate ? 'إنشاء' : 'تحديث'}: ${action.path}`;
        hitlMeta.textContent = isCreate
            ? `الحجم المقترح: ${Number(action.new_size_bytes || 0)} بايت` +
              ` — البصمة: ${(action.preview && action.preview.new_sha256 ? action.preview.new_sha256 : '').slice(0, 12)}`
            : `الحجم الحالي: ${Number(action.target_size_bytes || 0)} بايت` +
              (action.new_size_bytes != null ? ` — الحجم الجديد: ${Number(action.new_size_bytes)} بايت` : '') +
              ` — البصمة: ${action.target_sha256_prefix || ''}`;
        hitlWarning.textContent = action.warning || '';
        // Complete proposed content, rendered as text only — never HTML —
        // for create (complete by contract) and update alike.
        hitlPreview.textContent = action.preview && action.preview.text ? action.preview.text : '';
        hitlPreview.classList.toggle('hidden', !hitlPreview.textContent);
        hitlPreviewNotice.textContent = action.preview && action.preview.truncated
            ? 'المعاينة مقتطعة، لكن الملف كله سيُستبدل. راجع الحجم والبصمة قبل التأكيد.'
            : (isCreate
                ? 'سيتم إنشاء الملف بهذا المحتوى بالكامل.'
                : (action.operation === 'update' ? 'سيتم استبدال الملف بالكامل.' : ''));
        btnHitlApprove.disabled = false;
        btnHitlDeny.disabled = false;
        updateExpiry();
        confirmationTimer = setInterval(updateExpiry, 1000);
    }

    function updateExpiry() {
        if (!activeConfirmation) return;
        const expires = Date.parse(activeConfirmation.expires_at);
        const remaining = Math.max(0, Math.floor((expires - Date.now()) / 1000));
        if (remaining <= 0) {
            hitlExpiry.textContent = 'انتهت صلاحية التأكيد. اطلب العملية من جديد.';
            btnHitlApprove.disabled = true;
        } else {
            const minutes = Math.floor(remaining / 60);
            const seconds = String(remaining % 60).padStart(2, '0');
            hitlExpiry.textContent = `ينتهي التأكيد خلال ${minutes}:${seconds}`;
        }
    }

    async function postConfirmation(action, decision) {
        const token = encodeURIComponent(action.confirmation_id);
        const body = decision === 'confirm'
            ? {
                path: action.path,
                operation: action.operation,
                preview_digest: action.preview_digest || null
            }
            : {};
        const res = await fetch(`/confirmations/${token}/${decision}`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(body)
        });
        let data = null;
        try { data = await res.json(); } catch (err) { data = null; }
        if (!res.ok || !data || data.ok === false) {
            const code = data && data.error ? data.error.code : `HTTP ${res.status}`;
            const hint = data && data.error ? data.error.hint : 'تعذّر تنفيذ التأكيد.';
            return { ok: false, code, hint };
        }
        return { ok: true, data };
    }

    btnHitlApprove.addEventListener('click', async () => {
        if (!activeConfirmation) return;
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
            // Settings refusal (FR-035): relay it as a plain assistant
            // message — never promise that a confirmation card will appear.
            // The card is dropped; the next /chat request re-syncs the
            // settings and supersedes this pending action.
            appendMessage('assistant', 'هذه العملية معطّلة في إعدادات المحادثة الحالية. فعّل الإذن من إعدادات الأمان في القائمة الجانبية ثم أعد طلب العملية. لم يتغيّر الملف.');
            removeConfirmation(action.confirmation_id);
            return;
        }
        appendMessage('assistant', `لم يتم تنفيذ العملية: ${result.hint} (${result.code})`);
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

    // -------------------------------------------------------------------------
    // Sidebar & Settings
    // -------------------------------------------------------------------------
    // Both toggles are live permission switches: their state is stored in
    // sessionSettings and sent as `settings` with every /chat request.
    toggleAutoWrite.checked = sessionSettings.allow_create;
    toggleAutoDelete.checked = sessionSettings.allow_delete;
    toggleAutoWrite.addEventListener('change', () => {
        sessionSettings.allow_create = toggleAutoWrite.checked;
        playChime(toggleAutoWrite.checked ? 520 : 320, 'sine', 0.1);
    });
    toggleAutoDelete.addEventListener('change', () => {
        sessionSettings.allow_delete = toggleAutoDelete.checked;
        playChime(toggleAutoDelete.checked ? 520 : 320, 'sine', 0.1);
    });

    if (sidebarToggleBtn) {
        sidebarToggleBtn.addEventListener('click', () => {
            sidebar.classList.toggle('open');
        });
    }

    newChatBtn.addEventListener('click', async () => {
        if (synth) synth.cancel();
        try {
            // السيرفر بيحفظ الذاكرة طويلة المدى ويبدأ جلسة جديدة
            await fetch('/new_chat', { method: 'POST' });
        } catch (err) {
            console.error('New chat request failed:', err);
        }
        // FR-034/SC-017: a new conversation starts from default settings
        // (both permissions allowed); the server resets its own copy.
        toggleAutoWrite.checked = true;
        toggleAutoDelete.checked = true;
        sessionSettings.allow_create = true;
        sessionSettings.allow_delete = true;
        pendingConfirmations = [];
        activeConfirmation = null;
        if (confirmationTimer) {
            clearInterval(confirmationTimer);
            confirmationTimer = null;
        }
        hitlBanner.classList.add('hidden');
        try { sessionStorage.removeItem(CONFIRMATION_STORAGE_KEY); } catch (err) {}
        messagesContainer.innerHTML = `
            <div class="empty-state" id="emptyState">
                <div class="empty-icon"><i class="fa-solid fa-brain"></i></div>
                <h2>كيف يمكنني مساعدتك اليوم؟</h2>
                <p>أنا مساعدك الشخصي الصوتي، جاهز للتحدث معك وتنفيذ مهامك بأمان تام.</p>
            </div>
        `;
    });

    // Google Sign-In Simulation
    googleSignInBtn.addEventListener('click', () => {
        googleSignInBtn.classList.add('hidden');
        userPill.classList.remove('hidden');
        appendMessage('assistant', "أهلاً بك يا عمر! تم تسجيل دخولك بحساب Google بنجاح وتم ربط الذاكرة الشخصية.");
        speakText("أهلاً بك يا عمر! تم تسجيل دخولك بنجاح.");
    });

    logoutBtn.addEventListener('click', () => {
        userPill.classList.add('hidden');
        googleSignInBtn.classList.remove('hidden');
    });

    // Tokens are memory-only.  A refresh drops the card; the operation must be
    // requested again, and any token left by an older build is purged.
    clearLegacyStoredConfirmations();

    // Pre-load voices on load
    if (synth && synth.onvoiceschanged !== undefined) {
        synth.onvoiceschanged = () => synth.getVoices();
    }
});
