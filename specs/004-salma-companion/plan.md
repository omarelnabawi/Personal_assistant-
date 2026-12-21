# Implementation Plan: Salma — companion persona, live memory and check-ins

**Branch**: `V_1.0` | **Date**: 2026-12-22 | **Spec**: [spec.md](spec.md)

## Summary

Put a persona in front of the existing system prompt (`salma`, default for `jarvis_app.py`),
give the voice loop persona-specific varied phrases and voices, update long-term memory in a
background thread after each conversation and apply it to the live context at the next wake, and
let the assistant start conversations on a jittered, back-off schedule with lines composed by the
model.

## Technical Context

**Language/Version**: Python 3.13 · **Dependencies**: none new · **Storage**: existing per-user JSON
profile (no new store; recent check-in lines live in memory only) · **Testing**: unittest with fakes ·
**Target**: Windows 11 native (runtime), Linux/WSL2 (tests)

## Design

| Piece | Where | Notes |
|---|---|---|
| Persona prompt | `src/prompt/personas.py`, `SystemPrompt(persona, owner_name)` | Prepended; base prompt unchanged and always follows (FR-002) |
| Persona runtime | `src/jarvis/persona.py` | name, aliases, default language, voices, phrase sets, no-repeat picker, fallback check-in lines |
| Core hooks | `core.init(persona=)`, `memory_snapshot`, `update_memory`, `apply_memory`, `add_assistant_message`, `compose_line` | memory message has a fixed id `memory_context` so it is replaced, not stacked |
| Extraction | `extract_and_merge(..., count_conversation=True)` | background updates pass `False`; prompt also asks for life events (FR-007) |
| Memory sync | `src/jarvis/memory_sync.py` | one worker thread, newest snapshot queued, result applied on the main thread at next wake |
| Check-ins | `src/jarvis/checkin.py` | `CheckinScheduler` (audio-time based, jitter, quiet hours, ×2 back-off, cap) and `CheckinComposer` (model line, no exact repeats, fallbacks) |
| Loop | `JarvisAssistant.handle_checkin`, `_go_to_sleep`, `_frames` | time = frames read; memory sync only if the user spoke |

Time is measured in audio frames read, so tests drive the schedule with synthetic audio; wall clock
is used only for quiet hours and the "time of day" in the compose prompt.

## Constitution Check (v1.2.0)

| Principle | Status | How |
|---|---|---|
| I Safety | PASS | Persona changes tone only; same tools and typed confirmations; `compose_line` passes `tools=None`, so a check-in can never run an action |
| II Privacy | PASS | No new store; profile stays local; check-in history in memory only; transcripts not logged |
| III Resilience | PASS | Memory sync and composing are best-effort with fallbacks; loop never waits for extraction |
| IV Tests | PASS | `tests/test_salma.py` (31 tests) + updated voice-loop tests; no real model/mic |
| V Voice UX | PASS | Short speakable lines, variety, honesty clause, healthy-companion rules (amended 1.2.0) |
| VI Layers | PASS | Persona, memory sync and check-ins are separate modules injected into the assistant |
| VII Docs | PASS | README, `.env.example`, HANDOFF, roadmap updated |
| VIII Ambient consent | PASS | Check-ins: chime + spoken line before listening, can be disabled, quiet hours, back-off (amended 1.2.0) |

## Complexity Tracking

| Item | Why | Simpler alternative rejected |
|---|---|---|
| Background thread for memory | Extraction takes seconds; the clap detector must keep running (SC-003) | Synchronous save after each talk blocks wake detection |
