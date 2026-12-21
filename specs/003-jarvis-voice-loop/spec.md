# Feature Specification: Clap-to-Wake Voice Loop ("Jarvis" Phase 1)

**Feature Branch**: `V_1.0` (feature `003-jarvis-voice-loop`)

**Created**: 2026-12-22

**Status**: Implemented — automated tests green; live acceptance on Windows pending (tasks T040–T044)

**Input**: User description: "Turn the assistant into a Jarvis-style ambient assistant on my
Windows laptop. It stays asleep and listens only locally; when I clap twice it wakes up, plays a
sound and greets me, listens to what I say in Egyptian Arabic or English, answers out loud in the
same language using the existing agent, keeps listening for follow-ups for a few seconds, and goes
back to sleep when I stop talking or say goodbye. Nothing is sent anywhere while it sleeps."

## Clarifications

### Session 2026-12-22

- Q: Where does it run? → A: Windows laptop, native Python (WSL has no reliable mic).
- Q: Languages? → A: Egyptian Arabic + English; reply in the language of the user's utterance.
- Q: Voice stack? → A: Free/hybrid — Groq Whisper STT, edge-tts TTS, local clap detection.
- Q: Wake gesture? → A: Double clap for Phase 1 (wake word is feature 005).
- Q: Default follow-up window? → A: 8 seconds (owner may change; open question 4 in the V1 roadmap).
- Q: Keep recordings? → A: No, nothing is written to disk by the voice loop (Principle VIII).
- Q: Assistant name? → A: "Jarvis" by default, configurable (`JARVIS_NAME`).
- Q: Which voices? → A (default chosen during implementation, owner to confirm): English
  `en-GB-RyanNeural`; Arabic `ar-EG-SalmaNeural` first, `ar-EG-ShakirNeural` as fallback,
  because Shakir failed 2 of 3 requests on 2026-12-22 (research R4).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Clap, ask, hear the answer (Priority: P1) 🎯 MVP

The owner is in the room with the laptop running Jarvis. They clap twice. Jarvis plays a short
wake chime and says "Yes, Omar?" (or "أيوه يا عمر؟"). The owner asks a question; when they stop
talking, Jarvis answers out loud in the same language, using the existing agent with its tools
and memory.

**Why this priority**: This is the whole point of V1; everything else builds on this loop.

**Independent Test**: Run `python src/jarvis_app.py`, clap twice, ask "what time is it in Tokyo?",
hear a spoken answer. In automated tests: feed synthetic clap audio + a fake transcriber, agent
and speaker into the state machine and assert the reply is spoken.

**Acceptance Scenarios**:

1. **Given** Jarvis is asleep, **When** two claps occur 0.15–0.8 s apart, **Then** it plays the wake
   chime, greets the owner and starts listening within 0.5 s.
2. **Given** Jarvis is listening, **When** the owner speaks and then stays silent for the endpoint
   silence (default 0.9 s), **Then** the utterance is transcribed and sent to the agent once.
3. **Given** the agent replies in Arabic, **When** Jarvis speaks, **Then** it uses the Arabic voice;
   English replies use the English voice.
4. **Given** a single clap, a door slam or continuous music, **When** no double-clap pattern
   occurs, **Then** Jarvis stays asleep.

---

### User Story 2 - Follow-up conversation and going back to sleep (Priority: P1)

After answering, Jarvis keeps listening for a short window so the owner can continue without
clapping. If nothing is said, or the owner says a goodbye phrase ("that's all", "goodbye",
"خلاص", "شكرا يا جارفيس"), it says a short goodbye, plays the sleep chime and sleeps.

**Why this priority**: Without it every question needs a new clap, which does not feel like a
conversation.

**Independent Test**: State-machine test: after a reply, feed silence for longer than the
follow-up window → state is SLEEPING and the sleep chime was played; feed a goodbye transcript →
the agent is not called and Jarvis sleeps.

**Acceptance Scenarios**:

1. **Given** Jarvis just finished speaking, **When** the owner speaks within the follow-up window,
   **Then** the new utterance is handled without a new clap.
2. **Given** Jarvis just finished speaking, **When** the follow-up window passes in silence,
   **Then** it plays the sleep chime and returns to SLEEPING.
3. **Given** the owner says a goodbye phrase, **When** it is transcribed, **Then** Jarvis says a
   goodbye line, does not call the agent, and sleeps.
4. **Given** the owner keeps talking past the maximum utterance length (default 20 s), **When**
   the limit is hit, **Then** the captured audio is processed anyway (no hang).

---

### User Story 3 - Safe, private and resilient (Priority: P1)

While asleep, nothing is recorded or sent. If speech-to-text, the model or the voice fails,
Jarvis says (or prints) a short apology and keeps running. If the agent proposes a risky file
action, Jarvis says it needs confirmation on screen and shows the typed confirmation in the
console; a spoken "yes" never confirms.

**Why this priority**: Constitution Principles I, III and VIII are non-negotiable for an
always-listening assistant.

**Independent Test**: Unit tests with fakes: (a) no transcriber call happens before a wake event;
(b) a transcriber exception leads to a spoken error and the loop continues; (c) a reply with
pending actions triggers the console confirmation hook and never treats speech as consent.

**Acceptance Scenarios**:

1. **Given** Jarvis is asleep for any length of time, **When** sounds that are not a double clap
   occur, **Then** the transcriber is never called and no audio is stored.
2. **Given** the STT provider times out, **When** the owner finishes speaking, **Then** Jarvis says
   "Sorry, I didn't catch that" (in the session language) and keeps listening/sleeps normally.
3. **Given** the agent returns pending confirmation actions, **When** the reply is spoken,
   **Then** Jarvis also says the action needs confirmation on screen, and the typed confirmation
   prompt is shown in the console.
4. **Given** no audio output device (or edge-tts unavailable), **When** a reply is produced,
   **Then** it falls back to Groq TTS and finally to printing the text.

---

### User Story 4 - Tune it to my room (Priority: P2)

The owner can run a calibration mode that shows live sound levels and detected clap peaks,
and adjust sensitivity through settings. A `--text` mode lets them type instead of speak (for
testing the loop without a microphone), and `--list-devices` shows input/output devices.

**Why this priority**: Rooms and microphones differ a lot; without tuning, claps are missed or
false wakes happen.

**Independent Test**: Run `--calibrate` and see per-frame levels and "CLAP" markers; run
`--text` without any audio library installed and still get answers.

**Acceptance Scenarios**:

1. **Given** `--calibrate`, **When** the owner claps, **Then** each detected clap and each
   double-clap is printed with its peak level.
2. **Given** `--text` and no PortAudio, **When** the owner types a question, **Then** the reply is
   printed (and spoken if audio output works).

### Edge Cases

- Background speech or TV while asleep → no wake (claps need a sharp onset and broadband flatness).
- Clap echo in a reverberant room → treated as one clap thanks to the refractory period.
- Three or more rapid claps → one wake event, not several.
- Clapping while Jarvis is speaking → ignored in Phase 1 (barge-in is feature 004).
- Jarvis hears its own voice → the microphone is not processed while it speaks (half-duplex).
- Empty or whitespace transcript (cough, noise) → ignored, keep listening until the follow-up window ends.
- Mixed Arabic/English sentence → voice chosen by the dominant script of the reply.
- Ctrl+C at any time → finishes cleanly and runs memory extraction like the CLI.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The system MUST detect a double clap locally from microphone audio, with default
  inter-clap gap 0.15–0.8 s, and emit one wake event per pattern.
- **FR-002**: The clap detector MUST reject sustained sounds (speech, music) and single impulses
  using an adaptive noise floor, a minimum onset ratio, a spectral-flatness check and a maximum
  clap duration, all configurable.
- **FR-003**: While asleep, audio MUST be processed only in memory by the detector; nothing is
  written to disk or sent over the network (Principle VIII).
- **FR-004**: On wake, the system MUST play a wake chime and speak a greeting containing the
  owner's name when known.
- **FR-005**: The system MUST capture one utterance using energy-based endpointing: start on speech
  above an adaptive threshold, end after configurable trailing silence (default 0.9 s), hard cap
  (default 20 s), and give up if no speech starts within the listen timeout.
- **FR-006**: The utterance MUST be transcribed by Groq Whisper from an in-memory WAV, with a
  timeout, returning text and detected language.
- **FR-007**: Non-empty transcripts MUST be sent to the existing agent via `core.ask_detailed()`;
  conversation state, tools, memory and confirmation rules are unchanged.
- **FR-008**: The reply MUST be spoken with an Arabic voice when its dominant script is Arabic and
  an English voice otherwise; voices are configurable.
- **FR-009**: Speech synthesis MUST fall back from edge-tts to Groq TTS to printed text.
- **FR-010**: Markdown and URLs MUST be stripped or shortened before speaking (Principle V).
- **FR-011**: After speaking, the system MUST listen again for a follow-up window (default 8 s);
  silence for the whole window returns it to sleep with a sleep chime.
- **FR-012**: Goodbye phrases in Arabic and English MUST put it to sleep without calling the agent.
- **FR-013**: The microphone MUST NOT be analysed while the system is speaking (no self-wake).
- **FR-014**: Pending confirmation actions MUST be announced by voice and handled only through the
  existing typed console confirmation; speech is never consent (Principle I).
- **FR-015**: Any STT, agent or TTS failure MUST produce a short user-facing apology and keep the
  loop alive (Principle III).
- **FR-016**: The entry point MUST provide `--calibrate`, `--text`, `--list-devices` and
  `--once` (handle one wake cycle then exit) modes.
- **FR-017**: All new settings MUST have defaults so an existing `.env` keeps working, and MUST be
  documented in `.env.example` and the README.
- **FR-018**: Importing `jarvis` MUST NOT require PortAudio, edge-tts or network access (lazy
  imports, Principle VI); text mode works without them.
- **FR-019**: State transitions MUST be logged at INFO without any transcript or audio content
  at INFO level (Principle II).
- **FR-020**: On exit (Ctrl+C or `--once` finished), the system MUST run `core.finish_conversation()`
  so long-term memory is updated, as the CLI does.

### Key Entities

- **WakeEvent**: time, source (`clap` now, `wake_word` later), peak level.
- **Utterance**: in-memory PCM samples, sample rate, duration, reason it ended (silence / max / timeout).
- **Transcript**: text, language code, provider, latency.
- **JarvisState**: SLEEPING, WAKING, LISTENING, THINKING, SPEAKING, STOPPED.
- **JarvisConfig**: all thresholds, windows, voices and names (from `Settings`).

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: In automated tests, synthetic double claps are detected in 100% of cases across gaps
  of 0.2–0.7 s and amplitudes 0.3–0.9 with background noise up to 0.01 RMS, and at amplitude 0.7
  with noise of 0.02 RMS.
- **SC-002**: In automated tests, synthetic speech-like signals, sustained tones, music-like chords
  and single claps never produce a wake event.
- **SC-003**: Live on the owner's laptop: ≥ 9 of 10 double claps at 2 m wake Jarvis (acceptance T041).
- **SC-004**: Live: no false wake during 30 minutes of normal room activity with speech (T042).
- **SC-005**: Live: from end of speech to first audio of the reply ≤ 4 s median for a simple
  question (T043). (Streaming in 004 targets 2.5 s.)
- **SC-006**: The full test suite stays green and no test touches a real microphone, speaker or
  paid API.
- **SC-007**: With no audio libraries installed, `--text` mode answers questions.

## Assumptions

- The owner's laptop has a working default microphone and speakers and Python 3.13.
- Groq free tier is enough for personal STT volume; edge-tts needs internet.
- Phase 1 is half-duplex (no barge-in) and single-user.
