# Personal Assistant AI Agent 🤖

**Version: V_1.0 (in progress) — "Jarvis" ambient assistant, persona: Salma** · previous release: [`v0.2` NORMAL_ASSISTANT](https://github.com/omarelnabawi/Personal_assistant-/releases/tag/v0.2)

> **V1 direction:** the assistant is becoming a Jarvis-style ambient assistant: clap twice and it
> wakes up, listens in Egyptian Arabic or English, answers out loud, and goes back to sleep.
> Plan: [`specs/ROADMAP-V1.md`](specs/ROADMAP-V1.md) · Phase 1 spec:
> [`specs/003-jarvis-voice-loop/`](specs/003-jarvis-voice-loop/spec.md) · Jump to
> [Jarvis mode](#️-jarvis-mode-v1-phase-1).

---

## 📝 Changelog — `V_0.1` vs `main`

`main` holds the original, simple version of the project: a single-turn Groq/Gemini chat call with a basic system prompt — no memory, no agent framework, no persistent identity. `V_0.1` builds a full stateful agent on top of it. Nothing in `main` was removed; everything below is new.

| Area | `main` (before) | `V_0.1` (now) |
|---|---|---|
| **Conversation** | Stateless — every call to the model is independent, no memory of previous questions | Stateful — built as a **LangGraph** graph (`agent/`) that carries full conversation history across turns |
| **Long conversations** | No handling — full history sent every time, cost grows without limit | **Automatic summarization** (`summarize_if_needed`) once the conversational backlog exceeds `MAX_MESSAGES`. Older turns are merged into **one rolling summary**, the last `KEEP_RECENT` messages stay verbatim, and the summary is injected before recent turns so message order stays chronological and context stays bounded |
| **User memory** | None — the assistant knows nothing about the user between sessions | **Persistent long-term memory** (`memory/`): a structured `PersonalInfo` profile per user, extracted at the end of each session and **deep-merged** into their stored record, then re-injected at the start of the next session |
| **User identity** | None — no concept of "who is asking" | Local **UUID-based identity** (`identity.py`), generated once per installation and reused across runs; optional stored display name |
| **Model output** | Plain text only | Two modes: plain text (`get_working_chat`) for conversation, and **guaranteed-schema structured output** (`get_working_chat_structured`, via `method="json_schema"`) for memory extraction |
| **Reasoning control** | None — reasoning-heavy models could silently return an empty reply on complex questions | `reasoning_effort="low"` + `reasoning_format="hidden"` tuning to prevent reasoning-token exhaustion |
| **System prompt** | Static role/style template, requested JSON output with a `reasoning` field meant for on-screen debugging | Rewritten for a **voice-first assistant**: concise, no markdown/tables in replies, asks one clarifying question instead of guessing, strict language-matching regardless of the language of injected context |
| **Data schema** | None | Explicit `PersonalInfo` Pydantic schema (`models/schema/personal_info.py`) — one field per fact (e.g. a single `current_role` instead of drift-prone duplicate `occupation`/`company` fields) |
| **Storage** | None | Per-user JSON file (`data/users/<user_id>.json`), isolated behind a `store.py` layer so a future move to MongoDB only changes that one file |

A resilient, memory-enabled Python AI Agent built with **LangGraph**, **LangChain**, and **Pydantic**. Features a multi-tiered fallback Model Router across **Groq** and **Google Gemini**, short-term conversation summarization, long-term structured personal-memory extraction, and a persistent local user identity — all designed to scale toward a database-backed, multi-user system.

---

## 🌟 Key Features

- **Multi-Tier Model Routing (`controllers/model_router.py`)**
  - **Primary Provider (Groq)**: Iterates through a fallback sequence of models (`openai/gpt-oss-20b` → `qwen3-32b` → `openai/gpt-oss-120b`) on rate limits, API failures, or bad requests.
  - **Secondary External Provider (Gemini)**: Falls back to `gemini-2.5-flash` via Google's OpenAI-compatible endpoint if every Groq model fails.
  - **Reasoning Control**: Uses `reasoning_effort="low"` and `reasoning_format="hidden"` on both the chat and structured-output paths to keep responses concise and prevent reasoning-token exhaustion on complex queries.
  - **Timeouts**: model calls use `MODEL_REQUEST_TIMEOUT` (default 60s) so one stuck provider cannot block the whole server.
  - **Two invocation modes**: `get_working_chat()` for plain conversational replies, and `get_working_chat_structured()` for guaranteed-schema JSON output (via `method="json_schema"`).

- **Conversational Agent (`agent/`)** — built as a **LangGraph** state machine:
  - `state.py` — `AgentState`, extending `MessagesState`, holds the running conversation plus the rolling summary text.
  - `nodes.py` — two nodes:
    - `summarize_if_needed`: once the conversational backlog exceeds `MAX_MESSAGES`, older turns are merged into a single rolling summary while the last `KEEP_RECENT` messages are kept verbatim. The summary is stored outside the message list and injected before recent turns, so context stays bounded and chronological. System messages (language rules, injected personal context) are never summarised.
    - `call_model`: sends the current state to the model router and appends the reply.
  - `graph.py` — wires the flow: `START → summarize → call_model ⇄ tools → END`.

- **Long-Term Memory (`memory/`)**
  - `identity.py` — generates and persists a local **UUID** per installation (`get_or_create_user_id`), with an optional stored display name (`get_or_ask_name`). Designed to be swapped later for real auth (e.g. Google Sign-In) without touching the rest of the app.
  - `store.py` — reads/writes each user's record as `data/users/<user_id>.json`, containing `user_id`, `created_at`, `last_updated`, `conversation_count`, and `personal_info`. Isolated as the single storage layer — swapping to MongoDB later only changes this file.
  - `extractor.py` — at the end of a session, extracts a structured `PersonalInfo` object (via `get_working_chat_structured`) from the conversation and **deep-merges** it into the existing record field-by-field, so unrelated facts are never wiped by an incomplete extraction.

- **Structured Personal Info Schema (`models/schema/personal_info.py`)**
  - A `PersonalInfo` Pydantic model (name, `current_role`, education, languages, military service, `additional_notes`, …) — a single source of truth per fact, avoiding contradictory duplicate fields (e.g. a unified `current_role` instead of separate, driftable `occupation` / `company` fields).

- **Dynamic System Prompting (`models/system_prompt.py`)**
  - Voice-assistant-oriented: concise, no markdown/tables in spoken-style replies, asks one short clarifying question when needed instead of guessing.
  - Strict language-matching rule (reply in the language of the latest user message, regardless of the language of stored summaries/context).

- **Strict Configuration Management (`helper/config.py`)**
  - `pydantic-settings`-based, type-safe `.env` parsing, including the fallback model list, reasoning/memory tuning knobs (`MAX_MESSAGES`, `KEEP_RECENT`), and both provider API keys.

---

## 📂 Project Architecture

```text
Personal_assistant-/
│
├── src/
│   ├── agent/
│   │   ├── state.py            # AgentState (LangGraph MessagesState + summary)
│   │   ├── nodes.py             # summarize_if_needed, call_model
│   │   └── graph.py             # START → summarize → call_model ⇄ tools → END
│   │
│   ├── controllers/
│   │   ├── model_router.py      # Groq/Gemini fallback + structured output + text normalisation
│   │   └── data_controller.py   # deep merge of extracted profile fields
│   │
│   ├── memory/
│   │   ├── identity.py          # local UUID + optional display name
│   │   ├── store.py             # per-user JSON read/write
│   │   └── extractor.py         # best-effort extraction + deep-merge into personal_info
│   │
│   ├── models/
│   │   ├── schema/
│   │   │   └── personal_info_sehema.py  # Pydantic schema for long-term memory
│   │   └── __init__.py
│   │
│   ├── prompt/
│   │   ├── system_prompt.py     # voice-first system prompt builder (+ optional persona)
│   │   └── personas.py          # Salma persona prompt (feature 004)
│   │
│   ├── tools/
│   │   ├── search_tools.py      # tavily_search
│   │   └── device_control.py    # whitelisted app launch + data/ file read
│   │
│   ├── jarvis/                  # ⭐ V1: clap-to-wake ambient voice loop (feature 003)
│   │   ├── clap.py              # local double-clap detector (NumPy, no audio kept)
│   │   ├── vad.py               # energy end-of-speech detection
│   │   ├── stt.py               # Groq Whisper from in-memory WAV, model fallback
│   │   ├── tts.py               # edge-tts voices (AR/EN) → Groq TTS → text fallback
│   │   ├── text.py              # language pick, speakable text, goodbye phrases
│   │   ├── audio_io.py          # microphone / speaker adapters (lazy sounddevice)
│   │   ├── assistant.py         # state machine: sleep → wake/check-in → listen → think → speak
│   │   ├── persona.py           # Salma / Jarvis: names, voices, varied phrases (feature 004)
│   │   ├── memory_sync.py       # background memory update after each conversation
│   │   ├── checkin.py           # she reaches out by herself: schedule + fresh lines
│   │   ├── config.py            # JarvisConfig from JARVIS_* settings
│   │   └── dsp.py               # RMS, spectral flatness, chimes
│   │
│   ├── voice/
│   │   ├── STT.py               # record → Groq Whisper transcript
│   │   ├── TTS.py               # Groq speech → playback
│   │   └── VAD.py               # RMS microphone monitor (manual helper)
│   │
│   ├── helper/
│   │   ├── config.py            # Pydantic BaseSettings and env parser
│   │   └── logger.py            # central logger
│   │
│   ├── web/                     # browser UI (text chat, Web-Speech voice)
│   ├── data/                    # git-ignored runtime data
│   │   ├── local_user.json      # this installation's user_id
│   │   ├── users/
│   │   │   └── <user_id>.json   # per-user profile + personal_info
│   │   └── chats_sounds/        # voice recordings per session
│   │
│   ├── .env                     # Environment keys (Git-ignored)
│   ├── .env.example             # Example configuration template
│   ├── app.py                   # CLI entry point (text + optional voice)
│   ├── jarvis_app.py            # ⭐ V1 entry point: clap to wake, talk, it answers
│   ├── server.py                # FastAPI entry point (/chat, /new_chat + web UI)
│   └── requirements.txt         # Project dependencies
│
├── tests/                       # unittest suite (run: python -m unittest discover -s tests)
├── docs/                        # audit / design notes, HANDOFF.md
├── specs/                       # Spec Kit features (001, 002, 003) + ROADMAP-V1.md
├── .specify/                    # Spec Kit constitution (v1.1.0), templates, scripts
├── .gitignore
├── LICENSE
└── README.md
```

---

## 🔄 Request Flow

```text
                    [ User Input ]
                          │
                          ▼
              ┌─────────────────────┐
              │  LangGraph Agent    │
              │ summarize → call    │
              └──────────┬──────────┘
                          │
                          ▼
             ┌─────────────────────────┐
             │ Groq Model Failover Loop│
             └────────────┬────────────┘
                          │
       ┌──────────────────┼──────────────────┐
       ▼                  ▼                  ▼
┌──────────────┐   ┌──────────────┐   ┌───────────────┐
│gpt-oss-20b   │──►│qwen3-32b     │──►│gpt-oss-120b   │
└──────┬───────┘   └──────┬───────┘   └──────┬────────┘
       │  (fail)          │  (fail)          │
    (success)          (success)          (success)
       └──────────────────┴─────────┬────────┘
                                    │
                       (All Groq Models Failed)
                                    ▼
                      ┌──────────────────────────┐
                      │ Gemini 2.5 Flash          │
                      │ (OpenAI-compatible fallback)
                      └─────────────┬────────────┘
                                    │
                                    ▼
                             [ Reply to User ]
                                    │
                          (session ends)
                                    ▼
                  ┌───────────────────────────────┐
                  │ extract_and_merge → PersonalInfo│
                  │  deep-merged into data/users/   │
                  └───────────────────────────────┘
```

---

## ⚙️ Prerequisites & Setup

### 1. Clone the Repository
```bash
git clone https://github.com/omarelnabawi/Personal_assistant-.git
cd Personal_assistant-
```

### 2. Set Up Virtual Environment

**Linux / WSL (Conda — Recommended):**
```bash
conda create -n personal_assistant python=3.13 -y
conda activate personal_assistant
```

**Standard venv:**
```bash
python3.13 -m venv personal_assistant
source personal_assistant/bin/activate
```

**Windows (PowerShell / CMD):**
```dos
python -m venv personal_assistant
personal_assistant\Scripts\activate
```

### 3. Install Dependencies
```bash
pip install -r src/requirements.txt
```

---

## 🔑 Environment Variables Setup

Create a `.env` file in `src/` based on `.env.example`:
```bash
cp src/.env.example src/.env
```

Key variables:
```env
GROQ_API_KEY=
GOOGLE_API_KEY=
GROQ_FALLBACK_MODELS=openai/gpt-oss-20b,qwen3-32b,openai/gpt-oss-120b
GEMINI_FALLBACK_MODEL=gemini-2.5-flash
Model_TEMPERATURE=0.4
Model_MAX_TOKENS=2500
Model_TOP_P=1.0
Model_FREQUENCY_PENALTY=0.0
Model_PRESENCE_PENALTY=0.0
MAX_MESSAGES=5
KEEP_RECENT=3
local_user="local"
tavily_api_key=
GROQ_VOICE_MODEL=whisper-large-v3
GROQ_SOUND_SPEECH_MODEL=canopylabs/orpheus-arabic-saudi
MODEL_REQUEST_TIMEOUT=60

# Optional, Jarvis mode (defaults shown in src/.env.example)
JARVIS_NAME=Jarvis
JARVIS_CLAP_MIN_PEAK=0.05
JARVIS_FOLLOW_UP_SECONDS=8
```

---

## 🚀 Usage Example

### CLI (text, with optional voice)

```bash
python src/app.py
```

First run will generate a local user ID and ask for your name once; every session after that recalls your stored profile automatically. Use `record` to transcribe a voice note, `rec&res` to speak and hear the reply, and `exit` to finish (memory is saved even on Ctrl+C). Voice is optional: if PortAudio is missing, text mode keeps working.

### Web UI (FastAPI)

```bash
cd src
uvicorn server:app --host 127.0.0.1 --port 8000 --no-access-log
```

Then open `http://127.0.0.1:8000`. The UI exposes `/chat` and `/new_chat`; `new_chat` saves long-term memory and starts a fresh session. There is **no authentication** — keep the host bound to localhost unless you add auth. Access logging is disabled because confirmation tokens are carried in request paths; reverse-proxy and infrastructure logs are outside this application's control.

### Tests

```bash
python -m unittest discover -s tests -v
```

---

## 🎙️ Jarvis mode (V1) — with Salma

Runs on **native Windows Python** (WSL has no reliable microphone access). The default persona is
**Salma** (`JARVIS_PERSONA=salma`): Omar's girlfriend, warm Egyptian Arabic (English when you speak
English), voices `ar-EG-SalmaNeural` / `en-US-AvaNeural`. `JARVIS_PERSONA=jarvis` gives the plain
butler-style assistant.

```powershell
pip install -r src\requirements.txt
python src\jarvis_app.py --list-devices   # check your mic / speakers
python src\jarvis_app.py --calibrate      # clap to see levels; tune JARVIS_CLAP_MIN_PEAK
python src\jarvis_app.py                  # clap twice → "أيوه يا حبيبي، قولي" → talk
python src\jarvis_app.py --text           # same assistant, typed instead of spoken
```

How it goes:

1. **Asleep**: the mic is analysed in memory only by the local clap detector. Nothing is recorded or sent anywhere.
2. **Double clap** (two claps 0.15–0.8 s apart): chime + a greeting (a different one each time).
3. **Talk**: it stops listening after ~0.9 s of silence, transcribes with Groq Whisper (in memory), and asks the same agent as the CLI (search, apps, files with confirmation, memory).
4. **Answer**: spoken in the reply's language; markdown and links are not read aloud.
5. **Follow-up**: keep talking within 8 s without clapping again.
6. **Sleep**: say "خلاص" / "شكرا يا سلمى" / "that's all", or stay silent → falling chime.
7. **Memory**: after every conversation she updates what she knows about you in the background (new job, an exam, plans…) and knows it next time, and after restarts.
8. **She reaches out**: about every 30 min (±5) she chimes and says something new ("عمر حبيبي، إنت هنا؟", a question about your day…), then listens for 15 s. No answer → she waits longer next time (up to 2 h). Never during quiet hours (01:00–09:00 by default). Turn off with `JARVIS_CHECKINS=false`.

Risky file actions still need you to type `confirm` in the console; a spoken "yes" never confirms.
All `JARVIS_*` settings are optional (defaults in `src/.env.example`). Setup and live checks:
[`specs/003-jarvis-voice-loop/quickstart.md`](specs/003-jarvis-voice-loop/quickstart.md),
[`specs/004-salma-companion/spec.md`](specs/004-salma-companion/spec.md).

**Wake word:** besides two claps, saying "سلمى" / "Salma" / "Hey Salma" wakes her. Detection is offline
(Vosk); the 40 MB model downloads to `src/data/models/` on first run. Turn it off with `JARVIS_WAKE_WORD=false`.
Similar names ("سلمان") may wake her by mistake; raise `JARVIS_WAKE_WORD_THRESHOLD` if so.

**Windows note:** the workspace file tools (create/read/update/delete files) need `O_NOFOLLOW`/`dir_fd`,
which native Windows lacks, so they are disabled there for now; everything else works.

Not yet (see the V1 roadmap): interrupting her while she speaks, streaming
replies, tray icon / autostart, PC control v2, reminders and calendar.

---

## 📄 License
This project is licensed under the terms of the LICENSE file included in the repository.