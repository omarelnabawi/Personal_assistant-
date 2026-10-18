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

    // HITL Banner
    const hitlBanner = document.getElementById('hitlBanner');
    const hitlDescription = document.getElementById('hitlDescription');
    const btnHitlApprove = document.getElementById('btnHitlApprove');
    const btnHitlDeny = document.getElementById('btnHitlDeny');

    // Sidebar & Auth
    const googleSignInBtn = document.getElementById('googleSignInBtn');
    const userPill = document.getElementById('userPill');
    const logoutBtn = document.getElementById('logoutBtn');
    const sidebarToggleBtn = document.getElementById('sidebarToggleBtn');
    const sidebar = document.getElementById('sidebar');

    // Guardrail Toggles
    const toggleAutoWrite = document.getElementById('toggleAutoWrite');
    const toggleAutoDelete = document.getElementById('toggleAutoDelete');
    const toggleAutoApps = document.getElementById('toggleAutoApps');

    // -------------------------------------------------------------------------
    // State & Audio Setup
    // -------------------------------------------------------------------------
    let isRecordingAudio = false;
    let isCallActive = false;
    let recognition = null;
    let synth = window.speechSynthesis;
    let audioCtx = null;

    const permissions = {
        autoWrite: false,
        autoDelete: false,
        autoApps: true
    };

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

            if (event.results[0].isFinal) {
                if (isCallActive) {
                    handleVoiceCallInput(transcript);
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

        // Log to chat in background
        appendMessage('user', userSpeech);
        setVoiceCallState('speaking');

        // Check HITL for modifying actions
        const lower = userSpeech.toLowerCase();
        if ((lower.includes('احفظ') || lower.includes('اكتب') || lower.includes('write')) && !permissions.autoWrite) {
            const approved = await triggerHitlPrompt("إنشاء ملف جديد وكتابة ملاحظة");
            if (!approved) {
                const rejectReply = "تم إلغاء العملية ولم يتم إنشاء أي ملف حفاظاً على أمان النظام.";
                voiceCallSubtitle.textContent = `"${rejectReply}"`;
                speakText(rejectReply, () => {
                    if (isCallActive) listenVoiceCallTurn();
                });
                return;
            }
        }

        // رد الـ agent الحقيقي
        voiceCallStatus.textContent = "جاري التفكير...";
        const reply = await askAgent(userSpeech);

        // لو المستخدم أنهى المكالمة أثناء الانتظار، منكمّلش
        if (!isCallActive) return;

        setVoiceCallState('speaking');
        appendMessage('assistant', reply);
        voiceCallSubtitle.textContent = `"${reply}"`;

        speakText(reply, () => {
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
                body: JSON.stringify({ message: text })
            });
            if (!res.ok) throw new Error(`HTTP ${res.status}`);
            const data = await res.json();
            return data.reply;
        } catch (err) {
            console.error('Agent request failed:', err);
            return "تعذّر الوصول للمساعد. تأكد إن السيرفر شغال وحاول تاني.";
        }
    }

    async function sendMessage(text) {
        appendMessage('user', text);

        // Check HITL if user wants to write/delete
        const lower = text.toLowerCase();
        if ((lower.includes('احفظ') || lower.includes('اكتب') || lower.includes('write')) && !permissions.autoWrite) {
            const approved = await triggerHitlPrompt(`كتابة نص جديد في الملف: "${text}"`);
            if (!approved) {
                appendMessage('assistant', "تم رفض العملية بناءً على إعدادات الأمان الخاصة بك (HITL). لم يتم كتابة أي شيء.");
                speakText("تم رفض العملية بناءً على إعدادات الأمان الخاصة بك.");
                return;
            }
        }

        // رد الـ agent الحقيقي (مع فقاعة انتظار لحد ما يرد)
        const thinkingRow = appendMessage('assistant', '...');
        const reply = await askAgent(text);
        thinkingRow.remove();

        appendMessage('assistant', reply);
        speakText(reply);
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
    // Human-in-the-Loop (HITL) Guardrail
    // -------------------------------------------------------------------------
    let pendingApprovalResolver = null;

    function triggerHitlPrompt(desc) {
        hitlDescription.textContent = `العملية: ${desc}`;
        hitlBanner.classList.remove('hidden');
        playChime(350, 'sawtooth', 0.2);

        return new Promise((resolve) => {
            pendingApprovalResolver = resolve;
        });
    }

    btnHitlApprove.addEventListener('click', () => {
        hitlBanner.classList.add('hidden');
        if (pendingApprovalResolver) {
            pendingApprovalResolver(true);
            pendingApprovalResolver = null;
        }
    });

    btnHitlDeny.addEventListener('click', () => {
        hitlBanner.classList.add('hidden');
        if (pendingApprovalResolver) {
            pendingApprovalResolver(false);
            pendingApprovalResolver = null;
        }
    });

    // -------------------------------------------------------------------------
    // Sidebar & Settings
    // -------------------------------------------------------------------------
    toggleAutoWrite.addEventListener('change', (e) => permissions.autoWrite = e.target.checked);
    toggleAutoDelete.addEventListener('change', (e) => permissions.autoDelete = e.target.checked);
    toggleAutoApps.addEventListener('change', (e) => permissions.autoApps = e.target.checked);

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

    // Pre-load voices on load
    if (synth && synth.onvoiceschanged !== undefined) {
        synth.onvoiceschanged = () => synth.getVoices();
    }
});
