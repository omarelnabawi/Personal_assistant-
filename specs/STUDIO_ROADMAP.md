# Studio Roadmap: hands + voice 3D modelling

**Created:** 2026-12-26 · **Status:** Proposal, nothing implemented ·
**Reference:** <https://www.instagram.com/reels/DhTZN4UqICS/> (67 s) ·
**Extends:** `specs/ROADMAP.md` · **Governed by:** `.specify/memory/constitution.md` v1.0.0

## 1. Target: what the video shows

A webcam feed with a glowing 3D object drawn over it. The user speaks a command, then uses a
hand pinch to set the value. The HUD shows about 60 FPS.

Reviewed from still frames across the whole reel; the audio was not transcribed. Commands below
are the ones printed on the HUD's `VOICE` line.

| Time | Voice command | Result on screen |
|---|---|---|
| ~3 s | "Create a cube" | `NEW RHINO BOX` |
| ~9 s | "Follow my hand rotation and position" | Right pinch moves and rotates the object |
| ~15 s | "Round the corners" … "Done" | Left pinch sets the fillet radius (`FILLET 51%`) |
| ~30 s | "Freeze the object" | `FROZEN`: hands no longer move it |
| ~33 s | "Identify the faces" | `26 FACES`, a number on every face |
| ~38 s | "Pull face six" … "Done" | Left pinch extrudes the face, then pushes it in (`FACE 6 IN 36.4 MM`) |
| ~51 s | "Remove identification" | `NUMBERS OFF` |
| ~54 s | "Spin it around" | `SPIN Y` |
| ~60 s | "Prepare for 3D printing" | `READY TO PRINT` panel |

The print panel shows: size, fit on a 220 mm bed, watertight, part count, thinnest wall, support
volume before/after re-orienting, suggestions, material volume, editable longest side, a
layer-by-layer preview with a slider, and an STL download.

The on-screen name suggests the author drives Rhino. That is an inference, and we do not need
Rhino (see §3).

## 2. Gap against this project

| Capability | Today | Needed |
|---|---|---|
| Agent with tools | ✅ LangGraph + `ToolNode` (`src/agent/graph.py`) | Add studio tools |
| Web server and UI | ✅ FastAPI + plain JS (`src/server.py`, `src/web/`) | New `/studio.html` page |
| Voice input | ⚠️ Browser Web Speech, `ar-EG`, one turn at a time (`src/web/app.js`) | Continuous short commands, Arabic and English |
| Command latency | ❌ Every utterance goes through the LLM | Direct path for known commands |
| Camera, hand tracking | ❌ | New |
| 3D rendering, HUD | ❌ | New |
| CAD kernel | ❌ | New |
| Print checks, STL | ❌ | New |
| CI gate | ❌ 002 is a spec only | Needed before this much new code |

The assistant's brain can be reused. The camera, 3D and CAD layers are all new.

## 3. Architecture

```
Browser (/studio.html)                         Backend (FastAPI)
┌──────────────────────────────┐              ┌───────────────────────────────┐
│ webcam → MediaPipe hands     │              │ studio/commands.py            │
│        → pinch + smoothing   │  command     │   one Pydantic command list   │
│ mic → transcript ────────────┼─────────────►│ studio/parser.py              │
│ mode: idle/follow/adjust/    │              │   known phrase → command      │
│       frozen                 │              │   otherwise → LangGraph agent │
│ three.js object + HUD        │◄─────────────┤ studio/kernel.py  (build123d) │
│                              │ mesh + faces │ studio/printing.py            │
└──────────────────────────────┘              └───────────────────────────────┘
```

| Decision | Choice | Why |
|---|---|---|
| Hand tracking | `@mediapipe/tasks-vision` in the browser | No video round trip, and camera frames never leave the machine |
| Rendering | `three` | Move, rotate and spin run locally at full frame rate |
| CAD kernel | `build123d` (OpenCascade) in Python | Real fillets, numbered faces, STL/STEP export, no Rhino licence. A cube with all edges filleted has 6+12+8 = 26 faces, matching the video |
| Print analysis | `trimesh` | Watertight, volume and layer sections |
| Model state | An ordered list of operations, re-evaluated | Gives undo, save and re-edit from one mechanism |
| Voice routing | Fixed phrases first, LLM for the rest | "Done" and "freeze" cannot wait for a model reply |
| Transport | HTTP; during a pinch, one request in flight and only the newest value kept | No new WebSocket dependency |

Published packages checked 2026-12-26: `build123d` 0.15.0 (Python ≥3.12) with `cadquery-ocp`
wheels for Python 3.13 on Linux and Windows; `trimesh` 5.2.6; `three` 0.188.0;
`@mediapipe/tasks-vision` 1.5.0. Compatibility between them has not been tested by installing.

### Rules that follow from the constitution

- **Privacy (II):** camera frames and hand landmarks are never uploaded or logged. JS libraries
  and the hand model are vendored at a pinned version, not loaded from a CDN. Web Speech may send
  audio to the browser vendor; the page must say so until 004 provides the Groq path.
- **Safety (I):** the LLM can only choose from the command list with bounded values. It never
  writes or runs CAD code. Export is a browser download, so nothing is written to the user's files.
- **Resilience (III):** no camera means mouse/keyboard control; no mic means typed commands; a
  failed operation keeps the last good shape. The studio uses its own lock, not `agent_lock`.
- **UX (V):** every command has Arabic and English phrases; the page supports RTL and keyboard.

## 4. Features

```
002 CI gate → 010 Spike → 011 Viewer + commands → 012 Hands ──┐
                                      │                       ├→ 014 Print → 015 Polish
                                      └→ 013 Voice ───────────┘
```

| # | Feature | Size | Depends on | You can see |
|---|---|---|---|---|
| 002 | Release gate, CI part first | S | none | Green check on PRs |
| 010 | Feasibility spike (throwaway) | S | none | Three measurements, go/no-go |
| 011 | Studio page, CAD kernel, typed commands | L | 002, 010 | Type "create a cube", round it, pull face 6 |
| 012 | Hand control | M | 011 | Move and size the object by pinching |
| 013 | Voice control | M | 011 | Full modelling flow by voice |
| 014 | Print preparation | L | 011 | Print panel and STL download |
| 015 | More shapes and polish | M | 012–014 | Goes beyond the video |

Features 003–009 in the main roadmap are not prerequisites. Building the studio first delays them;
that is the main trade-off to accept.

### 010: Feasibility spike

Answer these before building anything:

1. **CAD speed:** median time to fillet a cube, extrude one face and return a mesh.
   Target ≤100 ms. If missed: preview an approximation in the browser and compute the exact shape on "done".
2. **Hands:** FPS with camera, two hands and one glowing object on the owner's machine.
   Target ≥30. If missed: track at a lower rate than rendering.
   *Early reading (2026-12-26):* one hand-detection call took about 53 ms on CPU and 70 ms on GPU
   (Intel HD 4600), so roughly 14-19 updates per second at best. The prototype therefore tracks in a
   worker and smooths between updates. Frame rate with a real camera is still to be measured.
3. **Voice:** recognition of 20 command phrases in Arabic and 20 in English, with the owner's mic.
   Target ≥90%. If missed: use Groq Whisper, which brings part of 004 forward.

### 011: Studio page, CAD kernel, typed commands

- `src/studio/`: `commands.py`, `parser.py`, `document.py` (operation list, undo), `kernel.py`.
- Commands: create box, set size, fillet, show/hide faces, push/pull face, spin, freeze, undo, reset.
- Endpoints: `GET /studio/state`, `POST /studio/command`, `POST /studio/preview`.
- The mesh carries a face number per triangle. Numbers stay stable while a value is being adjusted.
- The same commands are exposed as LangGraph tools, so chat can drive the studio.
- **Done when:** the modelling part of the video is reproducible by typing; impossible values (a fillet
  larger than the part) return a readable error and leave the shape unchanged.

```
Add a 3D studio page to the personal assistant. The user types short commands in Arabic or English
to create a box in real millimetres, round its edges, number its faces, push or pull a numbered
face, spin it, freeze it and undo. The object is shown in 3D with its dimensions. Commands come
from a fixed, validated list that the chat assistant can also use; the model can never run
arbitrary code. An impossible operation explains why and leaves the object unchanged. One local
user, localhost only.
```

### 012: Hand control

- Camera behind the object, hand skeleton overlay, HUD for FPS, mode and values.
- Right pinch: position and rotation. Left pinch: the value being adjusted.
- Separate thresholds for starting and releasing a pinch, plus smoothing, so values do not jitter.
- Losing the hand holds the last value. "Done", Enter or the on-screen button ends an adjustment.
- **Done when:** fillet and push/pull can be set by pinch with a live value; recorded landmark
  sequences test the gestures in CI without a camera.

```
Let the user control the 3D studio with their hands through the webcam. Tracked hands are drawn over
the live camera image. A right-hand pinch moves and rotates the object; a left-hand pinch sets the
value currently being adjusted, such as corner radius or face depth, with the value shown live.
Values must not jitter, and losing sight of a hand must not change the object. Camera images never
leave the device. Without a camera, everything still works by mouse and keyboard.
```

### 013: Voice control

- Continuous listening with a visible on/off state; the HUD shows what was heard.
- Fixed Arabic and English phrases go straight to commands; everything else goes to the agent.
- Spoken numbers: "face six", "الوش رقم ستة", "خليه خمسين مللي".
- Unclear speech does nothing and shows what was heard. (The video has a misheard line too:
  "Remove added" just before "Remove identification".)
- **Done when:** all nine commands in §1 work in both languages; a known command takes effect within
  300 ms of the final transcript.

```
Let the user drive the 3D studio by voice in Arabic or English, hands-free. Common commands take
effect immediately; free-form requests are interpreted by the assistant and limited to the same
command list. The screen always shows whether the microphone is on and what was heard. Unrecognised
speech changes nothing. Typed commands remain available without a microphone.
```

### 014: Print preparation

- Checks: size, bed fit (configurable, default 220 mm), watertight, part count, thinnest wall,
  support volume, material volume.
- Try several orientations and pick the one needing least support; show before and after.
- Layer preview with slider; editable longest side; STL download, STEP as an extra.
- Wall thickness and support are labelled as estimates. Slicing to G-code stays in the user's slicer.
- **Done when:** known test shapes give the expected results (including one that is too large and one
  with a thin wall), and the exported STL opens in a real slicer at the right size.

```
Prepare a studio object for 3D printing. Show whether it fits the user's printer bed, is watertight
and in one piece, its thinnest wall, how much support it needs and how much material it uses.
Suggest the orientation needing the least support. Let the user resize by longest side, step through
the layers and download an STL at real size. Problems are explained in plain language with a
suggested fix. Estimates are labelled as estimates.
```

### 015: More shapes and polish

Cylinder, sphere, holes and joining parts; save and reopen designs (with a way to view and delete
them, per Principle II); colour and glow; free-form requests such as "make me a phone stand".

## 5. Main risks

| Risk | Response |
|---|---|
| CAD too slow for live pinching | Measured in 010, with a fallback defined |
| Arabic short commands misheard | Measured in 010; phrase aliases; Whisper fallback |
| Face numbers change after an edit | Freeze numbers during an adjustment; re-number visibly afterwards |
| OpenCascade is a large dependency | Separate `requirements-studio.txt`; chat runs without it |
| Scope grows into a full CAD program | The video's nine commands are the limit until 014 ships |

## 6. Owner decisions

1. Studio before 003–009, or after? **Updated 2026-12-26:** now recommended after
   the Jarvis track (`JARVIS_ROADMAP.md`), as a screen inside that app.
2. Command language: Arabic, English or both? **Recommended:** both.
3. Printer model and bed size? Default is 220 mm.
