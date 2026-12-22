# Tasks — 005 wake word

- [x] T001 Research engines and grammar; measure (research.md)
- [x] T002 `src/jarvis/wakeword.py`: detector, model download, builder that returns None if missing
- [x] T003 Wire into `JarvisAssistant.run` and `_go_to_sleep` (reset)
- [x] T004 Config: `JarvisConfig`, `Settings`, `.env.example`, `requirements.txt`
- [x] T005 `jarvis_app.py`: build detector and update the startup message
- [x] T006 Tests `tests/test_jarvis_wakeword.py` (fake recogniser, no vosk needed): 9 tests
- [x] T007 Docs: README, HANDOFF, ROADMAP
- [ ] T008 Live on Windows (owner): say "سلمى" from 1–3 m → she wakes; normal talk/TV for 1 h →
      ≤ 1 false wake; check that her own voice never wakes her
