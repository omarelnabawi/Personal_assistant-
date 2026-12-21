# Implementation Plan: Clap-to-Wake Voice Loop ("Jarvis" Phase 1)

**Branch**: `V_1.0` | **Date**: 2026-12-22 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/003-jarvis-voice-loop/spec.md`

## Summary

Add an always-on, local-first voice front end to the existing agent: a NumPy double-clap
detector wakes a small state machine that endpoints one utterance with an energy VAD, sends it as
an in-memory WAV to Groq Whisper, asks the existing `core.ask_detailed()`, and speaks the reply
with edge-tts (Arabic or English voice), then keeps a follow-up window before sleeping again.
All hardware and network sit behind small interfaces so the logic is tested with synthetic audio
and fakes.

## Technical Context

**Language/Version**: Python 3.13
**Primary Dependencies**: numpy, sounddevice, soundfile (already pinned), groq (existing),
**new:** `edge-tts==7.4.2`
**Storage**: none (no recordings; memory/profile handled by existing `core`)
**Testing**: `unittest` (`python -m unittest discover -s tests`), synthetic signals, fakes
**Target Platform**: Windows 11 native (runtime); Linux/WSL2 for tests
**Project Type**: single project (`src/`)
**Performance Goals**: detector < 2 ms per 20 ms frame; end-of-speech → first audio ≤ 4 s median
**Constraints**: nothing leaves the machine while asleep; works without audio libs in `--text`
**Scale/Scope**: single user, one microphone

## Constitution Check

| Principle | Status | How |
|---|---|---|
| I. Backend-Enforced Safety | PASS | Voice only calls `core.ask_detailed()`; pending actions go to the existing typed console confirmation (FR-014); no new tool. |
| II. Local-First Privacy | PASS | No recordings written; transcripts never logged at INFO (FR-019); new settings via `Settings`. |
| III. Resilient by Default | PASS | STT/TTS timeouts and fallback chain; failures spoken and loop continues (FR-009, FR-015). |
| IV. Test-First Evidence | PASS | Every FR mapped to tests in `tasks.md`; no real mic/speaker/API in tests; live checks are separate acceptance tasks. |
| V. Voice-First UX | PASS | Speakable text cleaning (FR-010), language-faithful voice (FR-008), chimes on every state change. |
| VI. Swappable Layers | PASS | `AudioSource`, `Transcriber`, `Speaker`, `Agent` protocols; lazy imports (FR-018); one new pinned dependency justified in research R4. |
| VII. Living Documentation | PASS | README, `.env.example`, `docs/HANDOFF.md` updated in the same change. |
| VIII. Ambient Listening Consent | PASS | Asleep = in-memory detection only (FR-003); Ctrl+C stops capture; mute/tray control is feature 008 (documented gap, console Ctrl+C is the local control for Phase 1). |

## Project Structure

### Documentation (this feature)

```text
specs/003-jarvis-voice-loop/
├── spec.md
├── plan.md            # this file
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── cli.md         # jarvis_app.py flags and console output
│   └── interfaces.md  # AudioSource / Transcriber / Speaker / Agent protocols
├── checklists/requirements.md
└── tasks.md
```

### Source Code (repository root)

```text
src/
├── jarvis_app.py          # entry point (argparse: --calibrate --text --list-devices --once)
└── jarvis/
    ├── __init__.py        # light exports only, no heavy imports
    ├── config.py          # JarvisConfig dataclass built from Settings (defaults for every field)
    ├── dsp.py             # rms, spectral_flatness, framing helpers, chime synthesis
    ├── clap.py            # ClapDetector (frame → WakeEvent | None)
    ├── vad.py             # EndpointDetector (frames → Utterance)
    ├── text.py            # detect_language, make_speakable, is_goodbye, phrases (AR/EN)
    ├── stt.py             # Transcriber protocol, GroqTranscriber, to_wav_bytes
    ├── tts.py             # Speaker protocol, EdgeSpeaker, GroqSpeaker, PrintSpeaker, FallbackSpeaker
    ├── audio_io.py        # MicSource (sounddevice), play_pcm, list_devices — lazy imports
    └── assistant.py       # JarvisAssistant state machine

tests/
├── jarvis_signals.py      # synthetic clap / speech-like / tone / noise generators
├── test_jarvis_clap.py
├── test_jarvis_vad.py
├── test_jarvis_text.py
├── test_jarvis_stt_tts.py
├── test_jarvis_assistant.py
└── test_jarvis_app.py
```

**Structure Decision**: single project, new `jarvis` package next to `voice/`; `core.py` untouched.

## Complexity Tracking

| Violation | Why Needed | Simpler Alternative Rejected Because |
|---|---|---|
| New dependency `edge-tts` | Only free natural Egyptian-Arabic + British voices | Groq TTS has no Egyptian voice quality match; kept as fallback |
