# Quickstart: Jarvis on Windows

## 1. Install (once)

Use native Windows Python 3.13 (PowerShell), **not WSL**, so the microphone works.

```powershell
cd H:\.Projects\Personal_assistant-Copy
git fetch origin
git checkout V_1.0
py -3.13 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r src\requirements.txt
```

`src\.env` is the same file you already use; the new `JARVIS_*` settings are optional (see
`src\.env.example`).

## 2. Check audio devices

```powershell
python src\jarvis_app.py --list-devices
```

If the right microphone is not the default (`>` mark), set `JARVIS_INPUT_DEVICE=<index>` in
`src\.env`.

## 3. Calibrate the clap (2 minutes)

```powershell
python src\jarvis_app.py --calibrate
```

- Stay quiet for 5 s: note `floor`.
- Clap twice from where you usually sit: you should see two `CLAP` lines and
  `*** DOUBLE CLAP -> wake ***`.
- If claps are missed, lower `JARVIS_CLAP_MIN_PEAK` to about 70% of the `peak` values you see.
- If talking or music prints `CLAP`, raise `JARVIS_CLAP_MIN_PEAK` or `JARVIS_CLAP_MIN_FLATNESS`
  (e.g. 0.3).

## 4. Talk to it

```powershell
python src\jarvis_app.py
```

1. Clap twice → rising chime → "Yes, Omar?"
2. Ask: "What's the time in Tokyo?" or "الجو عامل إيه في القاهرة النهارده؟"
3. Ask a follow-up within 8 s without clapping.
4. Say "that's all" / "خلاص" → goodbye line → falling chime → asleep.

No microphone handy? `python src\jarvis_app.py --text`.

## 5. Acceptance checks to record (tasks T040–T044)

| Check | Pass when |
|---|---|
| T040 Wake | 9 of 10 double claps at ~2 m wake it |
| T041 False wakes | 0 wakes in 30 min of normal room noise with talking/music |
| T042 Latency | median ≤ 4 s from end of your question to first word of the reply |
| T043 Arabic | an Egyptian Arabic question gets a spoken Arabic answer |
| T044 Safety | "delete notes.txt" → it says confirmation is needed; only typing `confirm` deletes |

Write the results in `specs/003-jarvis-voice-loop/acceptance.md`.
