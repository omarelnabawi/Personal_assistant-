# Feature 005 — Wake word "سلمى" (local)

**Status:** built (2026-12-22) · **Branch:** `V_1.0` · **Depends on:** 003, 004

## Owner request

> "الى يصحيها يبقا سقفتين و سلمى": two claps **or** saying "سلمى" wakes her.

## Requirements

- **FR-001** While sleeping, saying "سلمى" / "Salma" / "Hey Salma" wakes her exactly like a double clap
  (same chime, greeting and conversation).
- **FR-002** Claps keep working. Each trigger can be turned off on its own (`JARVIS_WAKE_WORD=false`;
  claps are always on in this version).
- **FR-003** Detection is fully offline. No audio leaves the PC before a wake event (Principle VIII).
- **FR-004** Light: under 10 % of one CPU core while sleeping.
- **FR-005** If the recogniser library or its model is missing, she still starts with claps only and
  says so in the log. The model (~40 MB) downloads on first run into `src/data/models/` (git-ignored).
- **FR-006** The detector is not fed while she is awake, and it forgets partial audio when she goes
  back to sleep, so her own voice cannot wake her.
- **FR-007** Settings: `JARVIS_WAKE_WORD`, `JARVIS_WAKE_WORDS` (default `salma`),
  `JARVIS_WAKE_WORD_THRESHOLD` (default 0.7), `JARVIS_WAKE_WORD_MODEL` (path to another Vosk model).

## Success criteria

- **SC-001** On the evaluation set, every "سلمى" utterance is detected (recall 100 %).
- **SC-002** At most 1 false wake per hour of ordinary room speech. Measured live by the owner (T008).

## Known limitations

- Words that sound alike wake her: "سلمان" and "Thelma" did in the tests. Raise
  `JARVIS_WAKE_WORD_THRESHOLD` if this happens often.
- The English model hears the Arabic name through its English spelling. A custom-trained model is
  future work.
