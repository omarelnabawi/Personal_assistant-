# V1 Roadmap — "Jarvis" ambient assistant (Spec Kit)

**Created:** 2026-12-22 · **Branch:** `V_1.0` (from `002-release-gate`) · **Governed by:**
`.specify/memory/constitution.md` v1.1.0 · **Replaces:** milestones M2–M4 of `specs/ROADMAP.md`
(features 001/002 and the audit fixes stay as the foundation).

## Vision

A personal assistant in the spirit of Jarvis from *Iron Man*: it sits quietly on the laptop,
wakes up when you clap (later: when you say its name), greets you, talks with you in Egyptian
Arabic or English, does things on the PC for you, and goes back to sleep on its own.

V1 is "done" when the owner can, from across the room:

1. clap twice → hear a chime and "Yes, Omar?" / "أيوه يا عمر؟",
2. ask something in Arabic or English → get a short spoken answer in the same language,
3. keep talking for a few turns without clapping again,
4. ask it to open an app, search the web, set a reminder or tell the day's plan,
5. say "that's all" / "خلاص" (or stay silent) → it says goodbye and sleeps,

…with nothing leaving the laptop while it sleeps, and every risky action still confirmed.

## Owner decisions already taken (2026-12-22)

| Decision | Answer |
|---|---|
| Where it runs | Windows laptop, native Python (not WSL) |
| Languages | Egyptian Arabic + English, reply in the language used |
| Voice stack | Free / hybrid: Groq Whisper STT, edge-tts TTS, local clap + wake-word detection |
| Overnight scope | Full V1 plan + build Phase 1 (feature 003) |
| Persona (2026-12-22, later) | **Salma**: his girlfriend, he is the love of her life; Egyptian; reaches out by herself about every 30 min with a new line each time; memory updates as new things come up (feature 004) |

## Architecture at a glance

```
            ┌──────────── always local, in memory only ────────────┐
 mic ──► AudioSource ──► ClapDetector ─┐                            │
   (sounddevice, 16 kHz)  WakeWord(005)┴─► wake event               │
            └──────────────────────────────────────────────────────┘
                                   │
                                   ▼
          Jarvis state machine:  SLEEPING → WAKING → LISTENING → THINKING → SPEAKING
                                   ▲                 │  (EnergyVAD endpointing)    │
                                   └──── timeout / "goodbye" ◄── follow-up window ◄─┘
                                   │
     utterance (WAV, in memory) ──► Transcriber (Groq Whisper) ──► core.ask_detailed()
                                                                  (existing LangGraph agent,
                                                                   tools, memory, confirmations)
     reply text ──► language pick ──► Speaker (edge-tts → Groq TTS fallback) ──► speakers
```

New code lives in `src/jarvis/`; the agent, memory, model router and file-operation safety from
earlier versions are reused unchanged.

## Milestones and features

```
J0  Hear me & answer me     →  003  (Phase 1 — built overnight)
J1  Feels alive            →  004 (Salma ✅), 005 (wake word ✅), 011
J2  Does things for me      →  006, 007
J3  Always there            →  008, 009
J4  Polish                  →  010 (optional HUD)
```

| # | Feature | Milestone | Depends on | Size |
|---|---|---|---|---|
| 003 | Clap-to-wake voice loop ✅ built | J0 | — | L |
| 004 | Salma: companion persona, live memory, check-ins ✅ built | J1 | 003 | M |
| 005 | Wake word ("Salma" / custom, local) | J1 | 003 | M |
| 006 | Windows PC control v2 | J2 | 003, roadmap 006 (confirmations) | L |
| 007 | Reminders, calendar & daily briefing | J2 | 003, 006 | L |
| 008 | Tray app, autostart & mute | J3 | 003 | M |
| 009 | Sessions, memory v2 & privacy controls | J3 | 003 | M |
| 010 | HUD overlay (orb, captions) | J4 | 004 | M |
| 011 | Barge-in, streaming replies, time-aware greetings | J1 | 003 | M |

The release gate / CI work from the old roadmap (002) runs in parallel and must be green
before V1 merges to `main`.

---

## 003 — Clap-to-wake voice loop (Phase 1)

**Goal:** the smallest thing that already feels like Jarvis: double clap → talk → spoken answer →
back to sleep. Full spec in `specs/003-jarvis-voice-loop/`.

- Local double-clap detector (energy onset + spectral flatness, pattern of 2 claps in 0.15–0.8 s).
- Energy-based voice activity detection to know when the user finished talking.
- Groq Whisper speech-to-text from an in-memory WAV (no file on disk).
- Replies through the existing `core.ask_detailed()` (tools, memory, confirmations unchanged).
- edge-tts voices with fallbacks: `en-GB-RyanNeural` for English, `ar-EG-SalmaNeural` (then `ar-EG-ShakirNeural`) for Arabic; Groq TTS
  fallback; text fallback when there is no audio output.
- Follow-up window (keep listening for N seconds after a reply), sleep on timeout or on a
  goodbye phrase.
- Wake/sleep chimes; `--calibrate` mode to tune clap sensitivity to the room; `--text` mode.

## 004 — Salma: companion persona, live memory, check-ins ✅

Built 2026-12-22, full spec in `specs/004-salma-companion/`.

- Persona `salma` in front of the base prompt: his girlfriend, warm Egyptian, short spoken lines,
  honest if sincerely asked whether she is an AI, healthy (no guilt/jealousy), same tools and rules.
- Voices: `ar-EG-SalmaNeural`, `en-US-AvaNeural`; varied greetings/goodbyes, never back-to-back.
- Memory updated in the background after each conversation, applied at the next wake.
- Check-ins about every 30 min (±5), quiet hours 01:00–09:00, ×2 back-off when unanswered, a new
  model-written line each time.

## 011 — Barge-in, streaming & time-aware greetings

(Moved out of the old 004.) Interrupt her while she speaks by clapping or talking; speak the first
sentence while the rest is generated (first audio < 2.5 s); greetings that know the time of day and
how long since the last talk; filler lines while a tool runs.

## 005 — Wake word (local) ✅ built 2026-12-22

Built with Vosk keyword spotting ("سلمى" / "Salma"), see `specs/005-wake-word/`. Original sketch:

- openWakeWord (ONNX, runs on CPU, offline) with the built-in "hey jarvis" model first;
  custom Arabic-friendly name later.
- Clap and wake word both enabled; each can be turned off.
- False-wake budget: < 1 per hour of normal room noise; measured with recorded evidence.

## 006 — Windows PC control v2

- **First:** port the secure workspace file tools to native Windows (today they fail closed: no
  `O_NOFOLLOW`/`dir_fd`). Needs a Windows-safe design for symlink/junction/reparse-point checks.

- Open/close apps by friendly name from an editable allow-list (`apps.yaml`), open websites,
  media keys (play/pause/next), volume up/down/mute, lock screen, screenshot to workspace.
- Built on the generic confirmation framework (old roadmap 006): closing apps, shutdown, sleep
  and anything destructive ask for confirmation on screen or by typed command, never by voice
  "yes" (Principle I).
- Fails closed with `unsupported_platform` on Linux.

## 007 — Reminders, calendar & daily briefing

- "Remind me in 20 minutes to …" → local persisted scheduler; Jarvis wakes itself and speaks.
- Google Calendar read + create/move/cancel with confirmation (old roadmap 007).
- "What's my day?" → spoken briefing: time, weather, calendar, reminders.

## 008 — Tray app, autostart & mute

- System-tray icon (pystray) showing state (sleeping / listening / muted); global hotkey to
  mute/unmute and to wake without clapping.
- Start with Windows (Startup folder shortcut, opt-in); single-instance lock; log file rotation.
- Mute stops mic capture entirely (Principle VIII).

## 009 — Sessions, memory v2 & privacy controls

- Each wake starts or resumes a conversation; conversations persist (SQLite) — old roadmap 003.
- "What do you know about me?" / "انسى …" — old roadmap 005, by voice and in the web UI.
- Recording retention settings (default: keep nothing).

## 010 — HUD overlay (optional)

- Small always-on-top translucent orb that pulses while listening and shows live captions
  (reply text in RTL for Arabic). Click-through, hides when asleep.

---

## Open owner questions (answer any time; defaults in brackets are used until then)

1. ~~Name~~ → **Salma** (decided 2026-12-22). Wake word for 005: "سلمى" / "Hey Salma"? [yes]
2. Voice: British male `en-GB-RyanNeural` for English. For Arabic, the Egyptian male voice `ar-EG-ShakirNeural` was unreliable on 2026-12-22, so the default is the Egyptian female `ar-EG-SalmaNeural` with Shakir as fallback. Keep that, or prefer Shakir anyway? [Salma first]
3. Should it greet you with your name and the time of day on every wake? [yes]
4. Follow-up window after a reply before it sleeps again? [8 seconds]
5. Keep any voice recordings for debugging? [no]
6. Next after 004: barge-in/streaming (011) or wake word (005)? [011]
7. Should it start automatically with Windows (feature 008)? [opt-in, off by default]
