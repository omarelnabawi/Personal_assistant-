# Acceptance evidence — 003 Clap-to-Wake Voice Loop

## Automated (2026-12-22, WSL2, Python 3.13.16)

- Full suite: `python -m unittest discover -s tests` → **284 tests OK** (212 before this feature + 72 new).
- `python -m compileall -q src` → clean.
- No test touches a microphone, speaker or paid API.

## Simulated live check (T039, 2026-12-22)

No microphone in WSL, so the microphone was replaced by a scripted stream:
synthetic room noise (0.004 RMS) + synthetic double clap + **real edge-tts speech** for three
utterances, fed through the real `ClapDetector`, `EndpointDetector`, `JarvisAssistant` and the
**live Groq Whisper** API. Agent and speaker were fakes.

| Step | Audio | Result |
|---|---|---|
| Wake | double clap, gap 0.4 s | woke once, greeted "Yes, Omar?" |
| Q1 (ar, Salma voice) | "افتح لي الفيجوال ستوديو كود لو سمحت" | transcribed "افتح لي الفيجوال ستوديو كودا لو سمحت." in 0.79 s → agent → Arabic reply spoken with Arabic voice |
| Q2 (en, Ryan voice), no clap | "And what's the weather in Cairo?" | exact transcript in 0.38 s → English reply with English voice |
| Q3 (ar) | "خلاص يا جارفيس، شكرا" | recognised as goodbye, agent **not** called, goodbye line spoken, back to sleep |

edge-tts reliability and Whisper prompt experiments: see `research.md` R3/R4.

## Live on the owner's Windows laptop (T040–T044)

Not run yet: needs a person, a microphone and speakers. Steps in `quickstart.md` §5.

| Task | Result |
|---|---|
| T040 wake 9/10 at 2 m | ⏳ pending |
| T041 0 false wakes / 30 min | ⏳ pending |
| T042 median latency ≤ 4 s | ⏳ pending |
| T043 real Egyptian Arabic | ⏳ pending |
| T044 typed confirm for voice delete | ⏳ pending |
