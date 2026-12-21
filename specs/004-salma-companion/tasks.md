# Tasks: Salma — companion persona, live memory and check-ins

Format: `[ID] [P?] [Story] Description` · ✅ done with evidence

## Phase 1: Setup

- [x] T001 Constitution 1.2.0: persona honesty/health (V) and check-in rules (VIII) ✅
- [x] T002 [P] Settings: `JARVIS_PERSONA`, `JARVIS_CHECKINS`, `JARVIS_CHECKIN_*`, `JARVIS_QUIET_HOURS`; name/voices default to the persona ✅
- [x] T003 [P] `.env.example` documents the new settings ✅

## Phase 2: User Story 1 — Salma talks like she loves me (P1)

- [x] T004 [P] [US1] Tests: prompt contains relationship + honesty + healthy rules and ends with the unchanged base prompt ✅
- [x] T005 [P] [US1] Tests: no back-to-back repeated greetings over 100 picks; owner substitution; persona defaults/overrides ✅
- [x] T006 [P] [US1] Tests: goodbye with "سلمى"/"Salma"/"حبيبتي" ✅
- [x] T007 [US1] `src/prompt/personas.py` + `SystemPrompt(persona, owner_name)` ✅
- [x] T008 [US1] `src/jarvis/persona.py` (phrases, voices, fallback lines) ✅
- [x] T009 [US1] `is_goodbye(..., aliases)` ✅
- [x] T010 [US1] Assistant uses persona phrases and voices; `jarvis_app.py` starts `core` with the persona ✅

## Phase 3: User Story 2 — She remembers new things (P1)

- [x] T011 [P] [US2] Tests: `apply_memory` inserts then replaces one message; `update_memory` doesn't count; extractor counter both ways; life-events prompt ✅
- [x] T012 [P] [US2] Tests: `MemorySync` background thread, main-thread apply, queued newest snapshot, failures ✅
- [x] T013 [P] [US2] Test (SC-003): second clap conversation handled while the first update is still running ✅
- [x] T014 [US2] `core.memory_snapshot/update_memory/apply_memory`; `extract_and_merge(count_conversation=)` ✅
- [x] T015 [US2] `src/jarvis/memory_sync.py`; sync after each conversation where the user spoke; apply at wake; wait before final save ✅
- [x] T016 [US2] Text mode syncs every 3 turns ✅

## Phase 4: User Story 3 — She reaches out by herself (P2)

- [x] T017 [P] [US3] Tests: scheduler interval, jitter range, quiet hours (incl. across midnight), back-off ×2 capped, reset, disabled ✅
- [x] T018 [P] [US3] Tests: composer prompt carries recent lines/time/language and private-note marker; repeats and failures fall back ✅
- [x] T019 [P] [US3] Tests: check-in in the loop → answer starts a conversation; unanswered backs off; clap restarts timer ✅
- [x] T020 [US3] `src/jarvis/checkin.py`; `core.add_assistant_message`, `core.compose_line` (no tools) ✅
- [x] T021 [US3] `JarvisAssistant.handle_checkin`, audio-time clock ✅

## Phase 5: Polish

- [x] T022 README, HANDOFF, ROADMAP-V1 updated ✅
- [x] T023 Full suite 315/315 green, compileall clean ✅
- [x] T024 Live model check of persona replies and 5 check-in lines (`acceptance.md`) ✅

## Phase 6: Live acceptance on Windows (needs the owner)

- [ ] T025 SC-004: an evening of check-ins, all different and pleasant
- [ ] T026 SC-005: tell her something, let her sleep, wake her: she remembers; restart the app: still remembers
- [ ] T027 Quiet hours and `JARVIS_CHECKINS=false` respected

## Traceability

| FR | Tests |
|---|---|
| FR-001 | `PersonaPhrases.test_persona_defaults_and_overrides`, `ConfigDefaults.*` |
| FR-002 | `PersonaPrompt.*` |
| FR-003 | `test_greetings_never_repeat_back_to_back`, `test_owner_and_language` |
| FR-004 | `test_goodbye_with_her_name` |
| FR-005 | `MemorySyncWorker.*`, `test_update_memory_does_not_count_a_conversation`, `test_update_after_conversation_and_clap_detection_keeps_running` |
| FR-006 | `test_apply_memory_inserts_then_replaces_one_message`, `test_runs_in_background_and_applies_on_main_thread` |
| FR-007 | `ExtractorCounter.test_final_save_counts` |
| FR-008 | `Scheduler.*` |
| FR-009 | `test_checkin_then_answer_starts_a_conversation` (chimes before listening) |
| FR-010 | `Composer.*` |
| FR-011 | `test_checkin_then_answer_starts_a_conversation` (notes) |
| FR-012 | `test_backoff_and_reset`, `test_unanswered_checkin_backs_off` |
| FR-013 | `ConfigDefaults.*`, `test_env_example_documents_jarvis_settings` |
