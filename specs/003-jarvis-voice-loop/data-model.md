# Data Model: Clap-to-Wake Voice Loop

Nothing in this feature is persisted. All entities live in memory for at most one turn.

## JarvisConfig (`src/jarvis/config.py`)

Frozen dataclass; every field has a default. Built from `Settings` by `JarvisConfig.from_settings()`.

| Field | Default | Setting | Meaning |
|---|---|---|---|
| `name` | `Jarvis` | `JARVIS_NAME` | Assistant name (also accepted in goodbye phrases) |
| `owner_name` | `""` | from `core.USER_NAME` | Used in the greeting |
| `sample_rate` / `frame_ms` | 16000 / 20 | — | Mic format; `frame_len` = 320 samples |
| `clap_min_peak` | 0.05 | `JARVIS_CLAP_MIN_PEAK` | Absolute minimum frame RMS for a clap |
| `clap_onset_ratio` | 6.0 | `JARVIS_CLAP_ONSET_RATIO` | Clap must be this many times the noise floor |
| `clap_min_flatness` | 0.25 | `JARVIS_CLAP_MIN_FLATNESS` | Spectral flatness of the clap's loudest frame |
| `clap_max_ms` | 120 | — | Longer bursts are not claps |
| `clap_release_ratio` | 0.25 | — | Burst ends when level falls below this × peak |
| `clap_refractory_ms` | 100 | — | Echo suppression after a clap |
| `clap_min_gap_s` / `clap_max_gap_s` | 0.15 / 0.8 | — | Allowed gap between the two claps |
| `clap_cooldown_s` | 1.5 | — | No second wake right after a wake |
| `vad_speech_ratio` / `vad_min_level` | 3.0 / 0.01 | — | Speech threshold = max(min_level, floor × ratio) |
| `vad_min_speech_ms` | 200 | — | Shorter loud bursts (coughs) are ignored |
| `vad_end_silence_ms` | 900 | `JARVIS_END_SILENCE_MS` | Trailing silence that ends an utterance |
| `vad_max_utterance_s` | 20 | `JARVIS_MAX_UTTERANCE_SECONDS` | Hard cap |
| `vad_preroll_ms` | 300 | — | Audio kept from before speech started |
| `listen_timeout_s` | 6 | `JARVIS_LISTEN_TIMEOUT_SECONDS` | Wait for the first question after waking |
| `follow_up_s` | 8 | `JARVIS_FOLLOW_UP_SECONDS` | Wait for a follow-up after each reply |
| `chimes` | true | `JARVIS_CHIMES` | Wake/sleep sounds |
| `voice_en` / `voice_ar` | `en-GB-RyanNeural,en-US-GuyNeural` / `ar-EG-SalmaNeural,ar-EG-ShakirNeural` (first = preferred) | `JARVIS_VOICE_EN` / `JARVIS_VOICE_AR` | edge-tts voices |

Other settings: `GROQ_VOICE_FALLBACK_MODEL` (STT fallback), `JARVIS_GROQ_TTS_VOICE` (Groq TTS
fallback voice), `JARVIS_INPUT_DEVICE` / `JARVIS_OUTPUT_DEVICE`.

## WakeEvent (`clap.py`)

`time_s: float` (stream time of the second clap) · `source: "clap"` · `peak: float`

## Clap (`clap.py`)

`time_s` · `peak` · `flatness` — passed to the optional `on_clap` callback (calibration).

## Utterance (`vad.py`)

`samples: float32[]` · `sample_rate: int` · `reason: "silence" | "max_length" | "end_of_stream"` ·
`duration_s` (derived). Discarded right after transcription.

## Transcript (`stt.py`)

`text` · `language: "ar" | "en"` · `provider` (e.g. `groq:whisper-large-v3`) · `latency_s`.

## AgentReply (`assistant.py`)

`reply: str` · `pending_actions: list[dict]` (views from `core.ask_detailed`, unchanged format).

## JarvisState (`assistant.py`)

```
SLEEPING ──double clap──► WAKING ──chime + greeting──► LISTENING
LISTENING ──utterance──► THINKING ──reply──► SPEAKING ──► LISTENING (follow-up window)
LISTENING ──no speech within window──► SLEEPING (sleep chime)
THINKING ──goodbye phrase──► SPEAKING (goodbye) ──► SLEEPING
any ──Ctrl+C / --once done──► STOPPED
```
