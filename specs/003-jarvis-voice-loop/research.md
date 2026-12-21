# Research: Clap-to-Wake Voice Loop

## R1 — Clap detection: hand-written DSP vs a model

**Decision:** Hand-written detector in NumPy over 20 ms frames:

1. Frame energy (RMS) against an adaptive noise floor (slow exponential average of quiet frames).
2. **Onset**: frame RMS ≥ `onset_ratio` (default 6×) the floor and ≥ `min_peak` absolute.
3. **Impulsiveness**: the loud burst must decay below `release_ratio` of its peak within
   `max_clap_ms` (default 120 ms). Speech and music stay loud for longer.
4. **Broadband**: spectral flatness of the onset frame ≥ `min_flatness` (default 0.25). Claps are
   noise-like (flat spectrum); voiced speech and tones are peaky (flatness ≪ 0.1).
5. **Refractory** period (default 100 ms) after a clap to swallow echoes.
6. **Pattern**: two claps with a gap in `[min_gap, max_gap]` (0.15–0.8 s) → wake event; a
   third clap within the window does not fire again (cooldown 1.5 s).

**Rationale:** No dependency, deterministic, testable with synthetic signals, CPU cost is
negligible (one FFT per 20 ms frame). The thresholds are exposed for `--calibrate`.

**Alternatives:** `piclap` (unmaintained, Raspberry Pi oriented); training a small classifier
(needs data we don't have yet); openWakeWord has no clap model. Revisit if live false-wake rate
(SC-004) fails.

## R2 — End-of-speech detection

**Decision:** Energy VAD with adaptive threshold (noise floor × `speech_ratio`, default 3×,
minimum absolute level), `min_speech_ms` 200, trailing silence `end_silence_ms` 900, cap
`max_utterance_s` 20, `start_timeout_s` (= follow-up window) for no speech at all. Pre-roll of
300 ms is kept so the first syllable isn't cut.

**Rationale:** Replaces the `VAD.py` stub; no new dependency. Good enough in a quiet room.

**Alternatives:** `webrtcvad` (C extension, wheels are flaky on Windows/Py3.13), Silero VAD (needs
torch or onnxruntime — will arrive with openWakeWord in 005, then VAD can be swapped behind the
same interface).

## R3 — Speech-to-text

**Decision:** Groq `audio.transcriptions.create` with `GROQ_VOICE_MODEL` (default
`whisper-large-v3`, best for Egyptian Arabic), `response_format="verbose_json"` to get the
detected language, input is an in-memory WAV (`io.BytesIO`, 16 kHz mono PCM16). Timeout from
`MODEL_REQUEST_TIMEOUT`. Fallback model `whisper-large-v3-turbo` on error.

**Rationale:** Already used by the CLI, free tier, fast. In-memory upload satisfies
Principle VIII (no recordings on disk).

**Prompt experiment (2026-12-22, synthetic edge-tts speech, `whisper-large-v3`, temperature 0):**

| Prompt | "الساعة كام دلوقتي في طوكيو؟" | "افتح جوجل كروم وابحث عن الجو" | English sentences |
|---|---|---|---|
| Bilingual *instruction* ("Conversation in Egyptian Arabic or English") | الساعتكم بالوقت في توكيو ❌ | — | exact |
| None | الساعة **كم** دلوقتي في توكيو | افتحكو كل كرومة… ❌ | exact |
| Mixed *example sentences* (chosen) | الساعة كام دلوقتي في توكيو ✅ | افتح كوكل كوروما… (meaning kept) | exact |

`whisper-large-v3-turbo` was worse on Egyptian Arabic ("كامد الوقت"), so it is only the fallback.
STT latency: 0.5–0.9 s per utterance. Real human speech must be re-checked in acceptance T043.

## R4 — Text-to-speech

**Decision:** `edge-tts==7.4.2` (Microsoft Edge neural voices, free, no key). Each language takes
a fallback list: English `en-GB-RyanNeural,en-US-GuyNeural` (British male, "Jarvis-like"),
Arabic `ar-EG-SalmaNeural,ar-EG-ShakirNeural`.

**Reliability check (2026-12-22, 3–5 requests each, 3 s apart):** Ryan 3/3 (1.2–2.0 s),
Salma 3/3 (1.2–1.4 s), Shakir (Egyptian male) 1/3 and 17 s when it worked. Shakir is therefore
the Arabic *fallback*, not the default, until the owner decides (V1 roadmap open question 2).
Sending Arabic text to an English voice fails, so voice choice follows the reply's script. Output is MP3, decoded
with `soundfile` (libsndfile ≥ 1.1 reads MP3; the bundled wheel has 1.2.2) and played with
`sounddevice`. Fallback: Groq TTS (existing `GROQ_SOUND_SPEECH_MODEL`), then print.

**Rationale:** Best free Arabic voice quality; no extra decoder dependency.

**Risk:** edge-tts relies on an unofficial endpoint and can break; that is why the fallback chain
exists (Principle III).

## R5 — Language choice for the reply voice

**Decision:** Count Arabic-script letters vs Latin letters in the reply; Arabic if Arabic ≥ 40%
of letters. The agent already replies in the user's language (Principle V), so the reply text is
the most reliable signal; the transcript language is only used for the "didn't catch that" line
and the greeting.

## R6 — Concurrency model

**Decision:** Single-threaded loop that pulls fixed-size frames from an `AudioSource` iterator.
`sounddevice.InputStream` callback pushes into a `queue.Queue`; the main loop reads it. While
THINKING/SPEAKING the queue is drained and discarded (half-duplex, FR-013).

**Rationale:** Easy to test (a fake source is just a list of frames), no locks around the agent.

## R7 — Where it lives

**Decision:** New package `src/jarvis/` (pure logic + adapters) and entry point
`src/jarvis_app.py`. The old `src/voice/` CLI helpers stay untouched for the `record` command of
`app.py`; they are merged into `jarvis` adapters in feature 004.
