# Plan — 005 wake word

## Approach

Vosk 0.3.45 (Kaldi, offline, CPU) with `vosk-model-small-en-us-0.15`, run as **grammar-restricted
keyword spotting**: the recogniser may only output `salma` or `[unk]`. A final result containing
`salma` with confidence ≥ threshold becomes `WakeEvent(source="wake_word")`.

The roadmap first suggested openWakeWord, but it has no "Salma" model, and training one needs
recorded data. Vosk works with any word today (research below).

## Design

- `src/jarvis/wakeword.py`:
  - `WakeWordDetector(recognizer_factory, sample_rate, words, threshold)`: `process(frame)` and
    `reset()`.
  - `ensure_model()` handles download and unzip.
  - `build_wake_word()` returns `None` when vosk or the model is unavailable.
- `JarvisAssistant.run`: `event = clap.process(frame) or wake_word.process(frame)` while sleeping.
  `_go_to_sleep` calls `wake_word.reset()`.
- `JarvisConfig` / `Settings`: the four `JARVIS_WAKE_WORD*` fields.
- `jarvis_app.py`: builds the detector and prints "Clap twice or say "Salma"".
- `requirements.txt`: `vosk==0.3.45`.

## Constitution check

- Principle VIII: detection is local and audio is discarded. ✅
- Principle III: works without the model (claps only). ✅
- No new secrets. ✅
