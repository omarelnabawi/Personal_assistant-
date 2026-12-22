# Acceptance evidence — 005 wake word

## Automated (2026-12-22, WSL2, Python 3.13)

- `python -m unittest discover -s tests` → **324 tests OK** (9 new in `tests/test_jarvis_wakeword.py`).
- `python -m compileall -q src tests` → clean.

## Offline evaluation with the real Vosk model

TP 9 / FN 0 / FP 2 / TN 10 at threshold 0.7. The false positives were "سلمان" and "Thelma".
CPU about 3 % of one core. Details: research.md R3.

## Live on Windows (T008)

⏳ pending (owner).
