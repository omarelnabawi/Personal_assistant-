# Tasks: Jarvis UI and PC metrics

Automated tests: `tests/test_metrics.py`, `tests/test_jarvis_web.py`, `tests/web/logic.test.mjs`.

| Requirement | Evidence |
|---|---|
| FR-001 | Automated; live chat, create and delete on 2026-12-26 |
| FR-002 | Automated; in the browser a scripted click and a pinch on the approve button sent nothing |
| FR-003, FR-004 | Automated; live question about drive C and temperature answered from readings |
| FR-005, FR-006 | Automated (alert once, one-minute hold, recovery, limits kept in the browser) |
| FR-007, FR-008 | Automated (page policy, no outside address, file hashes) |
| FR-009 | Browser at 375 px and 1366 px; card approved by keyboard. Reduced motion: code only, not observed |
| FR-010, FR-011 | Automated; foreign Host answered 403 |
| FR-012 | Automated (phrases) and live |

| Criterion | Result |
|---|---|
| SC-001 | Pass: processor 36.0 against 36.1 (30 s average); memory 59.97 against 59.70; disks equal |
| SC-002 | Pass: assistant process 0.04% of the processor while two pages polled it |
| SC-003 | Simulated camera only: 29–31 fps. **Real camera not measured** |
| SC-004 | Pass: feature-001 suite, plus the card tests for the new page |
| SC-005 | Every request is local and outside ones are blocked. **Not tried with the network unplugged** |

## Open

- [x] T00 Owner tried it on 2026-12-27: hands too slow. Reworked, see R-06 and R-08.
- [x] T01 Owner tried real hands again on 2026-12-27 and accepted the screen. The rates shown were not reported.
- [ ] T02 Owner: open the page with the internet disconnected.
- [x] T03 Removed `src/web/classic/`. Its confirmation tests (`tests/test_file_ops_web_static.py`) now check the new page.
