# Research and plan: Jarvis UI and PC metrics

**Feature**: `017-jarvis-ui` · **Date**: 2026-12-26 · Measurements: owner's PC (i7-4810MQ, Intel HD 4600,
Windows 10), Chromium 1366×768, MediaPipe's sample pictures fed in as a 25 fps camera.

## Structure

| Part | Files |
|---|---|
| Readings | `src/metrics/service.py` (shared sampler), `src/metrics/windows.py` (Windows counters) |
| Assistant tool | `src/tools/system_status.py` |
| Server | `GET /metrics`, page policy and file types in `src/server.py` |
| Page | `src/web/index.html`, `jarvis.css`, `js/` (`assistant`, `metrics`, `alerts`, `commands`, `object`, `camera`, `motion`, `tracker-worker`, `main`) |
| Bundled libraries | `src/web/vendor/` with `SHA256SUMS` |

No Python dependency was added.

## Decisions

**R-01 Readings through `ctypes`, not `psutil`.** `% Processor Utility` is the figure Task Manager shows;
`psutil` reports processor time, which differs when the clock speed changes, and has no GPU load. The cost
is about 200 lines that work on Windows only. Elsewhere the page and tool say "unsupported".

**R-02 Sampling only on demand.** One thread samples every 1.5 s and stops 6 s after the last request. The
last sample is then dropped, so an old value is never served as current.

**R-03 Libraries kept in the repository (15 MB).** MediaPipe tasks-vision 0.10.14 (Apache-2.0), its light
hand model and face model (Apache-2.0), three.js r128 (MIT) and the Alexandria font (OFL-1.1). A download on first run
would break offline use. Only the SIMD build is included; every browser since 2021–2023 supports it. A test
compares each file with `SHA256SUMS`.

**R-04 The browser enforces camera privacy.** The page's Content-Security-Policy allows connections to this
server only, and the tracking worker's own response carries the same policy. The server has no route that
accepts pictures.

**R-05 Approval needs a trusted event.** The approve handler ignores events with `isTrusted` false. A pinch
can press only buttons marked `data-hand`, all of which are object commands. The server is still what
enforces confirmation; this layer stops accidental approval.

**R-06 One fast detector, one scout.** The owner found the first version slow (2026-12-27). Causes measured:
a detector set to two hands searches for the second one in every picture, and the full hand model is heavy.

| Detector, one hand in view | Time per picture |
|---|---|
| Full model, two hands (first version) | 109 ms |
| Full model, one hand | 56 ms |
| Light model, one hand (chosen) | 31 ms |

One worker follows one hand. The other looks for a second hand every 300 ms and takes over while both are
up. The overlay is drawn 30 times a second while tracking, because drawing competes for the graphics
processor. The light model puts the fingertip about 1% of the picture height from where the full one does.

**R-08 Motion and grip.** A One Euro filter steadies the points, and each hand is moved on by its own speed
for the age of the picture (90 ms at most). The palm carries the object, so opening the fingers does not
push it. Letting go needs the fingers apart for 120 ms; a held object survives 600 ms without the hand. A
hand reported twice is ignored: before that it could scale the object by itself.

| Simulated camera, known motion | First version | Now |
|---|---|---|
| Object behind the hand, normal speed | 415 ms | 45–50 ms |
| Object behind the hand, fast | 300 ms | 55–60 ms |
| Updates per second, one hand / two hands | 6–14 / 14 | 27–31 / 14–17 |
| Grip kept after the hand is lost for 300 and 450 ms | No | Yes |

**R-07 Object commands must match the whole phrase.** "كبّر المكعب" is handled in the page; "احذف الملف
مكعب.txt" or a lone "وقف" goes to the assistant.

## Known limits

- Processor load is for the whole PC; the busiest programs are not listed.
- Voice input uses the browser's speech service, which sends audio to the browser's vendor (until 004).
