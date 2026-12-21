# Tasks: Clap-to-Wake Voice Loop ("Jarvis" Phase 1)

**Input**: `specs/003-jarvis-voice-loop/` (spec, plan, research, data-model, contracts)
**Tests**: required by Constitution IV. Every FR maps to at least one test (see Traceability).

Format: `[ID] [P?] [Story] Description` · `[P]` = can run in parallel · ✅ = done with evidence

## Phase 1: Setup

- [x] T001 Amend constitution to 1.1.0 (Windows-native runtime, Principle VIII) in `.specify/memory/constitution.md` ✅
- [x] T002 Write V1 roadmap `specs/ROADMAP-V1.md` ✅
- [x] T003 [P] Pin `edge-tts==7.4.2` in `src/requirements.txt` ✅
- [x] T004 [P] Add optional `JARVIS_*` and `GROQ_VOICE_FALLBACK_MODEL` fields with defaults to `src/helper/config.py` ✅
- [x] T005 [P] Document new settings in `src/.env.example` ✅
- [x] T006 Point `.specify/feature.json` at this feature ✅

## Phase 2: Foundational

- [x] T007 `JarvisConfig` + `from_settings` in `src/jarvis/config.py` ✅
- [x] T008 [P] DSP helpers (rms, spectral flatness, framing, chimes) in `src/jarvis/dsp.py` ✅
- [x] T009 [P] Synthetic signal generators in `tests/jarvis_signals.py` ✅
- [x] T010 Light package init with no heavy imports in `src/jarvis/__init__.py` ✅

## Phase 3: User Story 1 — Clap, ask, hear the answer (P1) 🎯 MVP

### Tests first

- [x] T011 [P] [US1] Double-clap detection across gaps/amplitudes/noise in `tests/test_jarvis_clap.py` ✅
- [x] T012 [P] [US1] Rejection of speech, tones, music, knocks, single/far claps, long bursts in `tests/test_jarvis_clap.py` ✅
- [x] T013 [P] [US1] Endpointing (silence end, preroll, pauses, timeout, cap, cough) in `tests/test_jarvis_vad.py` ✅
- [x] T014 [P] [US1] Language detection and speakable text in `tests/test_jarvis_text.py` ✅
- [x] T015 [P] [US1] In-memory WAV, Groq transcriber with fake client and model fallback in `tests/test_jarvis_stt_tts.py` ✅
- [x] T016 [P] [US1] Voice choice by language, edge retry, voice fallback, speaker chain in `tests/test_jarvis_stt_tts.py` ✅
- [x] T017 [US1] Full wake → greet → listen → answer → sleep cycle with fakes in `tests/test_jarvis_assistant.py` ✅

### Implementation

- [x] T018 [US1] `ClapDetector` in `src/jarvis/clap.py` ✅
- [x] T019 [US1] `EndpointDetector` in `src/jarvis/vad.py` ✅
- [x] T020 [US1] `detect_language`, `make_speakable`, `phrase` in `src/jarvis/text.py` ✅
- [x] T021 [US1] `GroqTranscriber`, `to_wav_bytes` in `src/jarvis/stt.py` ✅
- [x] T022 [US1] `EdgeSpeaker`, `GroqSpeaker`, `FallbackSpeaker`, `build_speaker` in `src/jarvis/tts.py` ✅
- [x] T023 [US1] `MicSource`, `SoundDevicePlayer`, `list_devices` in `src/jarvis/audio_io.py` ✅
- [x] T024 [US1] `JarvisAssistant.run / handle_wake / converse / respond` in `src/jarvis/assistant.py` ✅
- [x] T025 [US1] Entry point `src/jarvis_app.py` (default mode) ✅

## Phase 4: User Story 2 — Follow-up and sleep (P1)

- [x] T026 [P] [US2] Tests: follow-up without clap, silence → sleep, goodbye skips agent, max wakes in `tests/test_jarvis_assistant.py` ✅
- [x] T027 [P] [US2] Tests: goodbye phrase matching (AR/EN, custom name, not-goodbye cases) in `tests/test_jarvis_text.py` ✅
- [x] T028 [US2] `is_goodbye` + follow-up window in `src/jarvis/text.py`, `src/jarvis/assistant.py` ✅

## Phase 5: User Story 3 — Safe, private, resilient (P1)

- [x] T029 [P] [US3] Test: nothing reaches STT while asleep; detector stores no audio ✅
- [x] T030 [P] [US3] Test: pending actions → spoken notice + typed confirmation handler; spoken "yes" is only text ✅
- [x] T031 [P] [US3] Tests: STT failure, agent failure, chime failure, empty transcript keep the loop alive ✅
- [x] T032 [US3] Half-duplex flush after speaking; transcripts never logged (FR-019) ✅

## Phase 6: User Story 4 — Tune it to my room (P2)

- [x] T033 [P] [US4] Tests: CLI flags, `--list-devices` without PortAudio, text loop, text-mode main saves memory in `tests/test_jarvis_app.py` ✅
- [x] T034 [P] [US4] Test: importing `jarvis` loads no sounddevice/edge_tts/soundfile/groq ✅
- [x] T035 [US4] `--calibrate`, `--text`, `--list-devices`, `--once`, `--mute-voice` in `src/jarvis_app.py` ✅

## Phase 7: Polish & Docs

- [x] T036 README: Jarvis section (run, calibrate, settings, privacy) ✅
- [x] T037 `docs/HANDOFF.md`: V1 status and next steps ✅
- [x] T038 Full suite green + `compileall` clean ✅
- [x] T039 Simulated live check (synthetic claps + real edge-tts speech + live Groq Whisper) recorded in `acceptance.md` ✅

## Phase 8: Live acceptance on the owner's Windows laptop (needs a human and a microphone)

- [ ] T040 [US1] SC-003 wake reliability: 9/10 double claps at ~2 m
- [ ] T041 [US3] SC-004 false wakes: 0 in 30 min of normal room activity
- [ ] T042 [US1] SC-005 latency: median ≤ 4 s end-of-speech → first audio
- [ ] T043 [US1] Real Egyptian Arabic speech transcribed well enough for the agent to answer correctly
- [ ] T044 [US3] Voice-originated delete requires typed `confirm`

## Traceability

| Requirement | Tasks | Tests |
|---|---|---|
| FR-001 | T018 | `test_jarvis_clap.DoubleClapDetected.*` |
| FR-002 | T018 | `test_jarvis_clap.NotAWake.*` |
| FR-003 | T018, T024 | `test_nothing_is_transcribed_while_asleep`, `test_detector_keeps_no_audio` |
| FR-004 | T024 | `test_full_cycle` (greeting + chimes) |
| FR-005 | T019 | `test_jarvis_vad.Endpointing.*` |
| FR-006 | T021 | `test_jarvis_stt_tts.Transcriber.*`, `Wav.*` |
| FR-007 | T024 | `test_full_cycle`, `test_text_mode_main_saves_memory_on_exit` |
| FR-008 | T020, T022 | `test_arabic_reply_uses_arabic_voice`, `test_edge_speaker_picks_voice_by_language` |
| FR-009 | T022 | `test_fallback_chain_uses_next_speaker`, `test_all_speakers_failing_does_not_raise`, `test_next_voice_is_tried_when_the_first_fails` |
| FR-010 | T020 | `test_jarvis_text.Speakable.*` |
| FR-011 | T024 | `test_follow_up_without_a_new_clap`, `test_silence_after_follow_up_window_goes_to_sleep` |
| FR-012 | T028 | `test_jarvis_text.Goodbye.*`, `test_goodbye_sleeps_without_calling_the_agent` |
| FR-013 | T032 | `test_full_cycle` (flushes) |
| FR-014 | T024 | `test_pending_actions_need_typed_confirmation`, `test_spoken_yes_is_just_another_question` |
| FR-015 | T024 | `test_jarvis_assistant.Resilience.*` |
| FR-016 | T035 | `test_jarvis_app.Cli.*` |
| FR-017 | T004, T005 | `test_settings_defaults_exist_for_every_jarvis_field`, `test_env_example_documents_jarvis_settings` |
| FR-018 | T010, T023 | `test_importing_jarvis_needs_no_audio_or_tts_library` |
| FR-019 | T032 | code review (no transcript in `logger` calls) |
| FR-020 | T025 | `test_text_mode_main_saves_memory_on_exit` |
| SC-001 / SC-002 | T011, T012 | clap tests |
| SC-003..SC-005 | T040–T042 | live, pending |
| SC-006 | T038 | full suite |
| SC-007 | T033 | `test_text_mode_main_saves_memory_on_exit` |
