# 🔍 Personal Assistant — Initial Audit Report (Audit-Only Phase)

**Scope:** `/mnt/h/.Projects/Personal_assistant-Copy`, branch `V_0.3` (HEAD `21e7dab`, 2026-10-19), working tree clean except untracked `.opencode/`, `.specify/`.
**Method:** Direct inspection of all source files, git history, README, config, data artifacts; read-only runtime verification against the **installed** environment (Python 3.13.16, langgraph 1.2.11, langchain-groq 1.1.3, groq 0.37.1, langchain-tavily 0.2.14, langchain-google-genai 4.4.0, pydantic-settings 2.15.0).
**No project files were modified, no dependencies installed, no live API calls made.**

> **Status (2026-10-20):** the confirmed findings have been remediated. See [`remediation-status.md`](./remediation-status.md) for the fix/test mapping and the remaining product decisions.

> ⚠️ **Verification constraints (explicit):** I did **not** execute `import core` / `import server` / `import app` because `core.py` has import-time side effects (creates a directory, may prompt on stdin) — that would violate the audit-only rule. Findings about those paths are based on static analysis, AST parsing, compiled-bytecode inspection, git history, and isolated library experiments. Anything requiring a live API call (model IDs, voice names, token-usage shapes) is marked **"needs verification."**

---

## A. Current Architecture and Execution Flow

### A.1 Module responsibilities

| Module | Responsibility | Notes |
|---|---|---|
| `src/app.py` | CLI entry point: text/voice loop (`record`, `rec&res`, `exit`), calls `core.ask`, `voice.*`, `finish_conversation` | 31 lines |
| `src/server.py` | FastAPI entry: `POST /chat`, `POST /new_chat`, static web mount, `threading.Lock` around agent, memory save on shutdown | **Currently unstartable (B-01)** |
| `src/core.py` | Composition root: loads settings, builds graph, resolves user identity, owns the **single global conversation `state`**, `ask()`, `finish_conversation()` | Heavy import-time side effects (B-11, E-05) |
| `src/agent/` | LangGraph state machine: `state.py` (`MessagesState`), `nodes.py` (`summarize_if_needed`, `call_model`), `graph.py` (`START → summarize → call_model ⇄ tools → END`) | B-04 lives here |
| `src/controllers/model_router.py` | Groq multi-model failover → Gemini fallback; `get_working_chat` (chat), `get_working_chat_structured` (json_schema extraction) | B-03, B-08 live here |
| `src/controllers/data_controller.py` | `deep_merge_personal_info` (field-by-field merge of extracted profile) | Correct as written |
| `src/memory/` | `identity.py` (UUID in `data/local_user.json`, startup name prompt), `store.py` (per-user JSON), `extractor.py` (session-end extraction + merge) | B-06, D-02, D-08 (D-07) |
| `src/models/schema/personal_info_sehema.py` | `PersonalInfo` Pydantic schema for long-term memory | Filename typo (D-08/D-09) |
| `src/prompt/system_prompt.py` | Voice-first system prompt: language policy, mandatory-search rules, no-markdown style | Mentions only `tavily_search` (D-12) |
| `src/tools/` | `tavily_search` (web), `device_control.py` (whitelisted app launch + `data/` file read) | Security model reviewed — solid (E-02 residual) |
| `src/voice/` | `STT.py` (sounddevice record → Groq Whisper), `TTS.py` (Groq speech → sounddevice playback), `VAD.py` (stub, unused) | B-09, B-10 |
| `src/helper/` | `config.py` (pydantic-settings), `logger.py` (central logger, DEBUG level) | B-02, B-05 |
| `src/web/` | ChatGPT-style UI: text chat, browser Web-Speech voice, HITL banner, fake Google sign-in | D-04, D-05, B-13 |
| `src/data/` | `local_user.json` (UUID), `users/<id>.json` (profile), `chats_sounds/` (wav recordings) | Git-ignored ✓ |

### A.2 Main execution flows

**CLI (app.py):** `input()` → if `record`/`rec&res`: sounddevice capture → Groq Whisper transcript → `ask()` → (optionally) Groq TTS playback → loop → on `exit`: `finish_conversation()` → extraction call → deep-merge → save profile.

**`ask()` (core.py:50):** append `HumanMessage` to global `state` → `graph.invoke(state, {recursion_limit: 10})` → `summarize_if_needed` (maybe an extra model call) → `call_model` → `get_working_chat` → Groq failover loop → tool loop (`tools_condition`) → `state.update(result)` → return last message content.

**Server flow (intended):** browser `POST /chat` → lock → `ask()` → JSON reply; `POST /new_chat` → `new_conversation()`; on shutdown → `finish_conversation()`. **None of this runs (B-01).**

**Memory flow:** session start (import of `core`): `get_or_create_user_id()` → `get_or_ask_name()` → load `personal_info` → inject as a second `SystemMessage`. Session end: `extract_and_merge` → structured Groq call → `model_dump(exclude_none=True)` → `deep_merge_personal_info` → save + `conversation_count += 1`.

### A.3 Verified-correct things (so they aren't "fixed" wrongly)
- `tools_condition` returns `"tools"`/`"__end__"` — the `END` mapping key in `graph.py` is correct (verified in installed source).
- Tavily tool name is `tavily_search` — matches the system prompt (verified).
- Groq exception hierarchy: `BadRequestError`/`RateLimitError`/`APIConnectionError`/`APITimeoutError` all subclass `APIError` → the failover catch tuple is actually broad enough (verified).
- `.env` and `src/data/*` are git-ignored and **not tracked** (verified with `git ls-files`); no secret leakage in the repo.
- `device_control.py` security review: schema-level rejection, static whitelist, `resolve()`-based containment, no `shell=True` — well designed (residual risks in E-02 only).
- `.env` inline comments (`MAX_MESSAGES = 5   # ...`) parse correctly (verified: value = 5).
- All DOM ids referenced by `app.js` exist in `index.html` (verified: 26/26) — no null-listener crash.
- Historical wav numbering `1,3,5` was caused by an **older** version of `next_turn_number` (its comment says exactly this); current logic is fine.

---

## B. Confirmed Bugs

### B-01 — 🔴 Critical — `server.py` cannot start: `new_conversation` does not exist
- **File:** `src/server.py:11` (`from core import ask, new_conversation, finish_conversation`), used at `:64`.
- **Evidence:** `core.py` defines only `ask` and `finish_conversation` (AST scan of top-level defs). Project-wide grep for `new_conversation` → only the two `server.py` lines. Compiled `src/__pycache__/core.cpython-313.pyc` does **not** contain the symbol either. `git log -S new_conversation --all` → only commit `de15da7` (which *added the import*); no commit ever defined it — the server was born broken.
- **Repro:** `cd src && python -c "import server"` (not executed by me — `server` imports `core`, which has import-time side effects).
- **Expected:** server starts. **Actual:** `ImportError: cannot import name 'new_conversation' from 'core'` — every route, including `/chat` and the static UI, is dead.
- **Fix:** implement `new_conversation()` in `core.py` (persist memory via `finish_conversation()`, reset `state` to system prompt + fresh context, create a new sound folder) — matches what `web/app.js:419` expects ("saves long-term memory and starts a new session"); or temporarily remove the import/endpoint.
- **Tests:** import test for `server` (with `core` side effects mocked); `/new_chat` endpoint test asserting state reset + memory saved.
- **Dependencies:** blocks all server work; depends on decisions in H-08.

### B-02 — 🔴 Critical — `.env` loading is CWD-relative; documented launch command crashes
- **File:** `src/helper/config.py:21` (`env_file=".env"`), also `src/agent/graph.py:11`, `src/voice/STT.py:8`, `TTS.py:13` (call `get_settings()` at import).
- **Evidence (executed):** from repo root — `Settings()` raises **15 validation errors** (`GROQ_API_KEY`, … all missing); from `src/` — loads fine.
- **Repro:** `cd <repo> && python src/app.py` — exactly the README's documented command (README line 208).
- **Expected:** app starts. **Actual:** `pydantic ValidationError` immediately (unless the user happens to `cd src` first — which is likely why it works for you).
- **Fix:** make the path absolute: `env_file=Path(__file__).resolve().parent.parent / ".env"` (in `config.py`), so any CWD works.
- **Tests:** load `Settings` from three CWDs (root, `src`, elsewhere); CI check that config loads from repo root.
- **Dependencies:** interacts with B-05, B-09.

### B-03 — 🟠 High — Gemini fallback tier **always** crashes (dead failover)
- **File:** `src/controllers/model_router.py:56` — `return _try_gemini(settings, formatted_prompt, stage)`.
- **Root cause:** `_try_gemini(settings, formatted_prompt, tools=None, stage="unknown")` — the third **positional** argument binds to `tools`, not `stage`. So `tools` = the stage string (e.g. `"Call Model"`), `stage` = `"unknown"`, and the real tools are dropped.
- **Evidence (executed):** `chat.bind_tools("Call Model")` → **`ValueError: Unsupported tool type C`** — raised at bind time, before any network call. The stage string is never empty (`"Call Model"`, `"summarization"`, `"extract New Data"`), so this fires **100% of the time** the Gemini path is reached. Also even if `stage` were empty (falsy), tools would never be bound on Gemini.
- **Repro:** force all Groq models to fail (bad key) → any `ask()` → `ValueError` instead of a Gemini reply.
- **Expected:** Groq-total-failure falls back to Gemini (README promises a 2-tier router). **Actual:** `ValueError` propagates → server 500 / CLI crash, and the log says "switching to Gemini…" right before dying.
- **Fix:** keyword args: `_try_gemini(settings, formatted_prompt, tools=tools, stage=stage)`; wrap `_try_gemini` body in try/except and raise a clean `RuntimeError` on failure.
- **Tests:** unit test with fake chat classes asserting (a) tools bound when provided, (b) `stage` reaches logging, (c) Gemini failure raises `RuntimeError` (not `ValueError`).
- **Dependencies:** E-06.

### B-04 — 🟠 High — Summarization is self-defeating: ordering corruption, unbounded growth, re-summarizes every turn
- **File:** `src/agent/nodes.py:16-45` (`summarize_if_needed`).
- **Evidence (executed — drove the REAL function with the real `add_messages` reducer and a stubbed model call, MAX_MESSAGES=5, KEEP_RECENT=3):**

```
turn  3: total_msgs= 6 cum_summarize_calls=1 summary_positions=[4] last_human_pos=3
turn  4: total_msgs= 7 cum_summarize_calls=2 summary_positions=[2, 5] last_human_pos=4
turn  5: total_msgs= 8 cum_summarize_calls=3 summary_positions=[1, 3, 6] last_human_pos=5
...
turn 10: total_msgs=13 cum_summarize_calls=8 summary_positions=[1,2,3,4,5,6,8,11] last_human_pos=10
```

Three distinct confirmed defects:
1. **Ordering corruption:** the summary `SystemMessage` is *appended*, so it always lands **after the newest user question** (`last_human_pos` < summary position every turn). The model reads "question → Summary of the previous conversation → answer".
2. **Unbounded context growth:** summaries are `type="system"`, so they are excluded from `old_messages` on every subsequent run → never deleted, never re-merged. Total messages grew 3 → 13 over 10 turns and keeps growing +1/turn — the exact opposite of README line 14's cost claim.
3. **Extra API call every turn:** because system messages count toward `len(messages) > MAX_MESSAGES`, the threshold is never restored, so summarization re-fires **on every turn** (cumulative calls grow +1/turn indefinitely).
- **Expected:** context shrinks/plateaus after summarization; one summarization call per threshold crossing; chronological message order. **Actual:** as above.
- **Fix:** (a) tag summary messages (custom metadata or a dedicated `AgentState.summary` channel) and treat them as *summarizable/deletable*; (b) insert the summary **before** the kept recent messages (or place it via position rather than append); (c) trigger on *conversational backlog size* (excluding protected system + existing summaries), not raw `len(messages)`; (d) merge old summaries into the new one.
- **Tests:** state-machine tests asserting (1) summary index < newest-human index, (2) bounded total message count across 50 simulated turns, (3) summarization model called exactly once per crossing, (4) original system prompt + personal-context messages never deleted.
- **Dependencies:** interacts with B-08 (extra calls hit the usage-log KeyError), H-05 (desired behavior must be confirmed).

### B-05 — 🟠 High — Fresh setup from `.env.example` / README fails validation
- **File:** `src/.env.example` vs `src/helper/config.py:4-21`.
- **Evidence (executed):** copying `.env.example` → `.env` in a temp dir and instantiating the exact `Settings` class → **`1 validation error: GROQ_SOUND_SPEECH_MODEL Field required`**. The example only defines `GROQ_SOUND_SPEECH_FALLBACK_MODELS` (which nothing reads).
- Additional README/config drift (confirmed): README lines 196-201 list `GROQ_TEMPERATURE`, `GROQ_MAX_TOKENS` (real fields: `Model_TEMPERATURE`, `Model_MAX_TOKENS`), omit `tavily_api_key`, `local_user`, `GROQ_VOICE_MODEL`, `GROQ_SOUND_SPEECH_MODEL`; README's fallback list differs from `.env.example`'s and both differ from the actual `.env`.
- **Expected:** following README/`.env.example` yields a working install. **Actual:** crash on first run.
- **Fix:** sync `.env.example` with `Settings` (add `GROQ_SOUND_SPEECH_MODEL`, drop/repurpose the dead `GROQ_SOUND_SPEECH_FALLBACK_MODELS`); consider defaults for tuning knobs so only API keys are hard-required; fix README env section.
- **Tests:** CI test validating `Settings` against the dotenv values of `.env.example`.
- **Dependencies:** B-02 (same root area), D-08/D-09.

### B-06 — 🟠 High — Long-term memory is not being saved (data-loss evidence)
- **Files:** `src/app.py:31` (no `try/finally`), `src/memory/extractor.py:13-45` (no error handling), `src/server.py:23-28` (shutdown-only; server never runs anyway due to B-01).
- **Evidence (data):** user record shows `last_updated = 2026-09-24`, `conversation_count = 75`, yet `chats_sounds` contains **completed voice sessions** (`recording{1,3,5}_user.wav` + matching `_response.wav`) dated **2026-10-05** and **2026-10-11**, plus an import-created folder on **2026-10-18**. At least three real sessions since the last successful save.
- **Root cause (confirmed mechanics, cause mix uncertain):** `finish_conversation()` runs only after a clean `exit` input in `app.py` — any exception, Ctrl+C, or crash skips it (no `finally`); `extract_and_merge` has zero error handling, so a Groq structured-output failure (`RuntimeError`, B-08-adjacent) aborts before `save_user_info`; the server path (the other consumer) never starts (B-01). *Which* cause dominated for the three missed sessions cannot be determined from artifacts — that's stated honestly.
- **Expected:** every session updates the profile + count. **Actual:** ≥3 sessions lost.
- **Fix:** wrap the CLI loop in `try/finally` around `finish_conversation()`; make extraction best-effort (log failure, still save `conversation_count`/`last_updated`, consider retry); optionally extract per-session-end rather than only process-end.
- **Tests:** fault-injection test where the structured call raises → assert record still saved (or failure logged, not raised); `finally` test simulating `KeyboardInterrupt`.
- **Dependencies:** B-01, C-04.

### B-07 — 🟠 High — Failed model call permanently pollutes conversation history
- **File:** `src/core.py:50-56` (`ask`).
- **Evidence:** `state["messages"].append(HumanMessage(...))` happens **before** `graph.invoke`; on any exception there is no rollback, and `server.py` catches the error and returns 500 — the unanswered human message stays in the global state forever. Next turn the model sees two user messages with no reply in between.
- **Repro:** kill network/bad keys for one call → recover → inspect history.
- **Expected:** failed turn leaves state unchanged. **Actual:** dangling message.
- **Fix:** append after successful invoke (build the candidate list locally), or `try/except` → remove the just-added message on failure.
- **Tests:** mock `graph.invoke` to raise once; assert `state["messages"]` identical before/after.
- **Dependencies:** B-06 (session integrity).

### B-08 — 🟠 High — Usage-logging KeyError kills successful model responses
- **File:** `src/controllers/model_router.py:27-28`.
- **Evidence (verified in installed libraries):**
  - `UsageMetadata.output_token_details` is `NotRequired` (langchain-core).
  - langchain-groq's `_create_usage_metadata` only sets it **iff** `reasoning_tokens` is truthy: `if filtered_output := {k: v for ... if v}` (source lines 1618-1619) — zero/absent reasoning → key absent.
  - The log line `response.usage_metadata['output_token_details']['reasoning']/...` then raises **`KeyError: 'output_token_details'`** (reproduced locally with a details-less dict), and `KeyError` is **not** in the caught tuple `(BadRequestError, RateLimitError, APIError)` → propagates out of `_try_groq`, and `get_working_chat` only catches `RuntimeError` → the entire turn fails *after a perfectly good model response*.
  - Secondary: `reasoning / output_tokens` → `ZeroDivisionError` if `output_tokens == 0`.
- **Trigger:** any Groq response without positive reasoning tokens — plausibly `qwen/qwen3.8-27b` or any non-reasoning reply. Exact model behavior **needs a live response to confirm** (mechanism is confirmed; trigger is model-dependent).
- **Fix:** defensive `.get()` chain inside a small helper, or wrap logging in `try/except` (never let telemetry break the call).
- **Tests:** fake response with usage dict lacking details; assert `get_working_chat` still returns.
- **Dependencies:** B-04 (every turn now makes an extra summarization call → more exposure).

### B-09 — 🟠 High — CLI entry point cannot start on this machine (voice import is unconditional)
- **Files:** `src/app.py:2` (`from voice import ...`), `src/voice/__init__.py` → `STT.py:1` (`import sounddevice`).
- **Evidence (executed):** `import voice` → **`OSError: PortAudio library not found`**. So `python app.py` dies before the first prompt on this WSL2 box. (`helper`, `prompt`, `models`, `controllers`, `tools`, `memory`, `agent` all import cleanly — only `voice` fails.)
- **Expected:** text-only usage works without audio libraries. **Actual:** whole CLI blocked by an optional feature.
- **Fix:** lazy-import voice modules inside the `record`/`rec&res` branches with a friendly error message; keep `sounddevice` optional.
- **Tests:** import `app` with `sounddevice` masked → assert text loop still importable.
- **Dependencies:** H-07 (is installing PortAudio in WSL2 the chosen path?).

### B-10 — 🟡 Medium — `TTS.py` self-test block is broken; dead import
- **File:** `src/voice/TTS.py:49-50` — `audio_to_speech(prompt="...")` omits required `folder_path` and `i` → guaranteed `TypeError`. Also `import pygame` (line 3) is never used (likely a leftover playback implementation), yet `pygame` is pinned in requirements.
- **Fix:** complete or delete the `__main__` block; remove `pygame` if truly unused (else use it for playback).

### B-11 — 🟡 Medium — `input()` and file I/O execute at `import core`
- **File:** `src/core.py:17-45` (settings, graph build, UUID file, **name prompt** at line 24 via `get_or_ask_name` → `identity.py:37 input(...)`), plus `folder_path.mkdir` (line 30).
- **Evidence:** AST scan of `core.py` top-level statements; `get_or_ask_name` source. On a machine where `data/users/<id>.json` lacks `name` (fresh install), importing the server **blocks on stdin** or dies with `EOFError` under a daemon/nohup. Latent on this machine (name already stored).
- **Fix:** move all orchestration into explicit `init()`/factory called by both entry points; never `input()` at import.
- **Tests:** import-with-stdin-closed test (after refactoring).

### B-12 — 🟢 Low — `.gitignore` line is malformed
- **File:** `.gitignore:222` — `.streamlit/secrets.tomlsrc/data/*` (two patterns merged by a missing newline). Effect: `.streamlit/secrets.toml` is *not* ignored, and a `src/config/*` block (lines 223-225) ignores a directory that doesn't exist. **Mitigated** because `.env` (line 155) and `src/data/*` (line 147) are correctly listed — verified untracked.

### B-13 — 🟢 Low — Web "mute" button is inert
- **File:** `src/web/app.js:28` grabs `muteMicBtn`; **no `addEventListener` for it anywhere** (grep confirmed). The button renders but does nothing.

---

## C. Potential Bugs Requiring Verification

| ID | Sev | Item | Why it's *not* yet confirmed | How to verify |
|---|---|---|---|---|
| **C-01** | 🟡 | `.env` model id `qwen/qwen3.8-27b` may not exist on Groq (README/`.env.example` say `qwen3-32b`) | Offline; an invalid id → `BadRequestError` → silently skipped every call (wasted attempt, confusing logs) | One `client.chat.completions.create(model=...)` call, or check Groq console |
| **C-02** | 🟡 | TTS: `model=canopylabs/orpheus-arabic-saudi`, `voice="abdullah"` — SDK types `voice` as plain `str` (verified), so validity is server-side only | Cannot verify offline; if invalid → every `audio_to_speech` fails (note: paired response wavs exist through 11 Oct, suggesting it worked recently) | One live TTS call |
| **C-03** | 🟡 | `GEMINI_FALLBACK_MODEL=gemini-3.1-flash-lite` (README says 2.5-flash) may not be a valid id on Google's OpenAI-compat endpoint — and the fallback is unreachable anyway until B-03 | Offline | Live call after B-03 fix |
| **C-04** | 🟡 | Chat path sets **no** `reasoning_effort`/`reasoning_format` (only `get_working_chat_structured` does, lines 75-76) — README (lines 18, 32) claims it's a router-wide feature. Groq defaults `reasoning_format=raw` (per ChatGroq docstring) → replies may contain `<think>` text, and reasoning-token exhaustion (the original "empty reply" problem) may persist in normal chat | Code mismatch is **confirmed** (D-08); the user-visible symptom needs a live chat | Send a complex prompt to each fallback model; inspect raw `content` |
| **C-05** | 🟡 | `web/app.js:110` checks `event.results[0].isFinal` instead of the **last** result index — with `interimResults: true` this can finalize the wrong segment | Browser-dependent | Test in Chrome with multi-phrase speech |
| **C-06** | 🟡 | `graph.invoke(..., recursion_limit=10)` (core.py:52): summarize node (1) + each tool round (2) → roughly **4 tool rounds max** → `GraphRecursionError` on multi-hop searches | Parameter confirmed; trigger depends on model behavior | Ask a question needing >4 searches |
| **C-07** | 🟢 | `STT.py:41` logs `transcription.x_groq`, but the SDK's `Transcription` model declares only `text: str` (verified; `extra='allow'`). Works today (successful paired recordings postdate the line's 2026-09-23 commit — so the API evidently returns the field), but it's an undocumented dependency that will `AttributeError` if the API/SDK changes | Evidence says it currently works → potential, not confirmed | Run one transcription; optionally wrap in `getattr(..., None)` |
| **C-08** | 🟡 | Empty reply: no guard for `content == ""` anywhere (README acknowledges reasoning-exhaustion empties). CLI prints `Answer: `, web shows an empty bubble | Needs a live trigger | Simulate empty `AIMessage` |
| **C-09** | 🟢 | Two sessions started within the same second with the same `conversation_count` → same folder name → files mixed (`mkdir(exist_ok=True)`) | Unlikely in practice | Code review / simulated timestamps |

---

## D. Logic and Design Problems

| ID | Sev | Problem | Evidence |
|---|---|---|---|
| **D-01** | 🟡 | **One global conversation for all clients.** `core.state` is module-level; the `threading.Lock` (server.py:20) serializes access but does not isolate sessions — two browser tabs/users interleave into one history, one memory extraction | `core.py:34,50-56`; server lock scope |
| **D-02** | 🟡 | **Startup name is never injected into the prompt.** `core.py:36-45` injects only `record["personal_info"]`; the `name` you type at first launch is stored at record top-level and is *not* part of `personal_info` unless the extractor happens to re-derive it from conversation text (where it was never spoken). Two competing name sources exist (`record["name"]` vs `personal_info["name"]` — both present in current data) | `core.py:24,36`; `identity.py:31-40`; user record keys |
| **D-03** | 🟡 | Extraction prompt never sees the stored top-level `name` — only `personal_info` + human/ai text (`extractor.py:18-34`) | source |
| **D-04** | 🟢 | HITL guardrails are **frontend-only** keyword checks: `autoWrite` triggers on any message containing "اكتب" ("write me a poem" → blocked), and **`autoDelete` / `autoApps` are never read by any condition** (grep: written at init + listener only). The backend has **no write/delete tool at all**, so the whole guardrail UI is theater relative to the real attack surface (`read_data_file`) | `app.js:59-63,257-268,325-333,406-408` |
| **D-05** | 🟢 | Google Sign-In is a client-side simulation (comment says so): hardcoded profile "Omar Elnabawi"/unsplash avatar, no auth anywhere server-side | `app.js:433-439`, `index.html:79-84` |
| **D-06** | 🟡 | **Two parallel, inconsistent voice stacks**: CLI uses backend Groq STT/TTS; web UI uses browser Web-Speech + `speechSynthesis` (backend voice modules unused by web). `VAD.py` is an unused stub (prints RMS forever, `stage` param unused, not referenced by anything) | `voice/*`, `app.js:88-164` |
| **D-07** | 🟡 | **Fragile circular imports**: `memory/__init__` → `extractor`/`identity` which do `from memory import ...` (identity.py:8 import is immediately shadowed by line 10); same pattern `agent/__init__` ↔ `nodes` ↔ `graph`. Currently works (verified all import OK) but depends on statement order in `__init__` files | import scans |
| **D-08** | 🟡 | **README/architecture drift** (all confirmed): paths `models/system_prompt.py` → actual `prompt/system_prompt.py`; `models/schema/personal_info.py` → actual `personal_info_sehema.py` (typo filename); architecture tree omits `server.py`, `web/`, `voice/`, `tools/`, `data_controller.py`; env var names wrong (B-05); fallback model lists disagree across README/`.env.example`/actual `.env`; reasoning-control claim vs chat path (C-04); entrypoint `python src/app.py` broken from root (B-02) | README vs source |
| **D-09** | 🟡 | **Module-level side effects make testing/importing hard**: `core` (mkdir + stdin prompt + graph build), `graph.py:11` (`settings=get_settings()` at import — unused inside `build_graph`, which takes `settings` as a parameter), STT/TTS/VAD each re-instantiate `Settings()` (no caching in `get_settings`) | source |
| **D-10** | 🟢 | `sanitize_messages` (model_router.py:93-98) **mutates caller-owned message objects in place** — changes escape the graph's knowledge (surprising with future checkpointing); runs redundantly on both chat and structured paths | source |
| **D-11** | 🟢 | Dead code/config: `extract_answer` (defined, never used), `Settings.local_user`, `Model_TOP_P`, `Model_FREQUENCY_PENALTY`, `Model_PRESENCE_PENALTY` — **never referenced anywhere** (grep), yet README advertises them; unused imports in `nodes.py` (`StateGraph, MessagesState, END`) and `voice/TTS.py` (`pygame`) | grep results |
| **D-12** | 🟢 | System prompt announces only `tavily_search`; two device tools are bound via docstrings alone — model discovers them inconsistently | `system_prompt.py:15-16` vs `graph.py:16` |
| **D-13** | 🟢 | `app.py` edge cases: empty transcript from `record` still calls `ask("")`; `exit` typed as a *voice* answer is treated as a question; typing `exit` immediately still runs extraction + bumps `conversation_count` | `app.py:11-31` |
| **D-14** | 🟢 | Session state is volatile — a crash loses the whole short-term conversation (no persistence/checkpointing); acceptable for v0.1 but should be a conscious decision | by inspection |

---

## E. Security and Reliability Risks

| ID | Sev | Risk | Notes / evidence |
|---|---|---|---|
| **E-01** | 🟠 High *(if exposed)* | **No authentication** on FastAPI: `/chat` + tools + static UI are open to anyone reaching the port. Whether uvicorn binds `127.0.0.1` or `0.0.0.0` **I could not verify** (no run scripts in repo) → **question H-02**. No rate limit → cost abuse (every request = paid tokens) | `server.py` |
| **E-02** | 🟡 Medium | **Prompt injection → tool use**: Tavily results and conversation text flow unfiltered into a context that has `read_data_file` (can exfiltrate `data/users/*.json` — real personal profile present on disk — into the chat) and `open_application`. Backend HITL does not exist (D-04). Mitigations that ARE in place and reviewed as sound: schema-level argument rejection, path/extension/size checks with `resolve()` containment, static app whitelist, no shell, no write/delete tools | `device_control.py`, `search_tools.py` |
| **E-03** | 🟢 Low | **Profile poisoning** via extraction: conversation content is interpolated into the extraction prompt; a malicious/odd turn can rewrite stored `PersonalInfo` (single-user local ⇒ low impact) | `extractor.py:22-34` |
| **E-04** | 🟡 Medium | **Single hung call blocks everything**: no explicit timeouts on model/Tavily calls; `/chat` holds `agent_lock` for the duration → one stuck provider stalls the entire server (client sees a hanging request) | `server.py:51`, `model_router.py` |
| **E-05** | 🟡 Medium | **Unbounded disk growth + junk folders**: every `import core` creates a timestamped folder even if nothing is recorded (verified: `chats_sounds/75_18102026_203741` is **empty**), and all 16 wavs (7.5 MB today) accumulate forever with no cleanup | `core.py:29-30`, data dir |
| **E-06** | 🟡 Medium | **All-providers-down = hard crash**: Groq loop raises `RuntimeError`; structured path has *no* Gemini fallback at all; nothing converts these into user-friendly messages on the CLI, and `finish_conversation` failure loses memory (B-06) | `model_router.py:35,86` |
| **E-07** | 🟢 Low | Secrets hygiene is **good** (verified): `.env` and `src/data/*` untracked and ignored; no keys in git history of tracked files; keys loaded via `SecretStr`. Console logger at DEBUG may print message content (privacy on shared terminals) | `logger.py:46` |
| **E-08** | 🟢 Low | No CI/lint/type-check config at all → regressions like B-01 reach `main` unnoticed (B-01 proves a plain `import server` test would have caught it) | no `.github/`, no ruff/mypy |

---

## F. Missing Tests

**Current state: zero automated tests.** `src/test.py` is a manual Tavily smoke script (live network + API key, prints result); no `pytest` in requirements; no test directory; no CI (verified).

Priority gaps (each maps to a finding):

1. **F-01 Import smoke tests** — `import server`, `import app`, `import core` (with side effects isolated) → would have caught B-01, B-09.
2. **F-02 Config tests** — load `Settings` from multiple CWDs (B-02); validate `.env.example` against the schema (B-05); unknown/missing keys.
3. **F-03 Model-router failover** — fake Groq classes: model1 fails `RateLimitError` → model2 succeeds; all fail → Gemini receives **tools** and **stage** (B-03); usage-log with/without reasoning details (B-08).
4. **F-04 Summarization state-machine tests** — ordering, bounded growth, single trigger, protection of the real system prompt (B-04).
5. **F-05 `ask()` failure rollback** (B-07).
6. **F-06 Extraction/store round-trip** — tmp-dir store, deep-merge semantics (None skipped, nested dict merge, overwrite), extraction failure still saves `conversation_count` (B-06).
7. **F-07 Tool security tests** — `../../etc/passwd`, absolute paths, symlinks, wrong extension, oversized file, non-whitelisted app name (schema rejection), and "valid file inside data/" allowed.
8. **F-08 Server endpoint tests** — `/chat` happy path + empty message 400 + agent failure 500; `/new_chat` reset semantics (blocked by B-01/H-08).
9. **F-09 Voice unit tests with mocked `sounddevice`/`Groq`** — empty-recording path (currently `np.concatenate([])` raises — worth fixing when touched), filename numbering.
10. **F-10 Frontend minimum** — mute button wiring (B-13), `isFinal` index (C-05).

---

## G. Prioritized Remediation Roadmap

**Phase 0 — Make things run (unblock everything)**
1. **B-01** implement `new_conversation()` (needs H-08) — *test F-01, F-08*
2. **B-02** absolute `.env` path — *test F-02*
3. **B-05** sync `.env.example` + README env section — *test F-02*
4. **B-09** lazy voice import — *test F-01*
5. **B-03** fix Gemini fallback args — *test F-03*

**Phase 1 — Stop losing data / corrupting turns**
6. **B-06** `try/finally` + best-effort extraction — *test F-06*
7. **B-07** rollback failed turns — *test F-05*
8. **B-08** defensive usage logging — *test F-03*
9. **B-11** remove import-time `input()`/side effects — *test F-01*

**Phase 2 — Fix the context engine**
10. **B-04** rework summarization (ordering, summary lifecycle, trigger condition) — *test F-04* — **design decision needed (H-05)**
11. **C-04** decide reasoning settings for the chat path (after live verification)
12. **C-06** recursion limit sizing

**Phase 3 — Hardening & hygiene**
13. **E-04** timeouts around model calls; **E-01** auth/host decision (H-02); **E-05** don't create folders at import / cleanup policy
14. **D-11** dead config/code cleanup; **B-12** `.gitignore`; **B-13** mute button; **C-05** `isFinal`; **B-10** TTS `__main__`
15. **D-04/D-05** decide HITL/auth reality vs UI simulation

**Phase 4 — Test suite + docs**
16. **F-01…F-10**, CI (import + config + failover + summarize tests are cheap and catch the worst regressions), **D-08** README sync.

---

## H. Questions That Must Be Answered Before Implementation

1. **H-01 Entry point:** Is the FastAPI + web UI the primary product going forward, with `app.py` secondary (or vice versa)? Affects where fixes concentrate.
2. **H-02 Exposure:** How do you launch uvicorn (host/port)? Is this ever reachable beyond localhost? (Decides E-01 severity: auth needed or not.)
3. **H-03 Single vs multi user:** Is single-user-local a firm assumption? If multi-user is near-term, D-01 (global state) must be restructured now, not later.
4. **H-04 Model IDs:** Do `qwen/qwen3.8-27b`, `gemini-3.1-flash-lite`, and `canopylabs/orpheus-arabic-saudi` + voice `abdullah` actually work today? (C-01/C-02/C-03 — one live call each.)
5. **H-05 Summarization policy (for B-04):** Confirm target behavior — e.g. "trigger only when > N *conversation* messages; keep one rolling summary; never let total context exceed ~X". Also acceptable cost of an extra summarization call?
6. **H-06 Name handling (D-02):** Should the startup-provided name be injected directly into the system prompt (recommended) and merged into `personal_info` immediately?
7. **H-07 Voice environment:** Is WSL2 the target (PortAudio missing here)? Want voice to be strictly optional (recommended), or should setup install audio libs?
8. **H-08 `new_conversation` semantics:** Confirm intended behavior: extract memory → reset messages to prompt → new sound folder → increment count? And should `/new_chat` be reachable while a call is in progress?
9. **H-09 Voice stack (D-06):** Keep both browser Web-Speech and backend Groq STT/TTS, or converge on one? What is `VAD.py` intended to become?
10. **H-10 HITL (D-04):** Are guardrails meant to become server-side enforcement (implying write/delete tools are coming), or should the UI toggles be removed/hidden for now?
11. **H-11 Extraction cadence (B-06):** Only at session end, or also periodically / on server shutdown?
12. **H-12 `src/test.py`:** Keep as a manual smoke script, or replace with the pytest suite?
13. **H-13 Python target:** 3.13 only? (Stale 3.10 `.pyc` files exist; `requirements` pins like `numpy==2.4.6` may not install on 3.10.)
14. **H-14 README rewrite:** Should doc sync (D-08) be in scope of remediation?

---

## 📋 Summary

The codebase's core skeleton (LangGraph loop, Groq failover, deep-merge memory, whitelist-based tools) is sound, but it is **not currently in a runnable, reliable state**:

- **The web server cannot start at all** (B-01 — `new_conversation` never existed), and the **documented launch command crashes** on config loading (B-02), and **a fresh setup from `.env.example` fails validation** (B-05).
- The **secondary Gemini fallback is dead code in practice** (B-03, proven by execution: `bind_tools("Call Model")` → `ValueError`).
- The **summarization system does the opposite of its purpose** (B-04, proven by running the real function: summary lands after the user's question, summaries accumulate forever, an extra API call fires every turn).
- **Long-term memory demonstrably hasn't saved since 2026-09-24** despite ≥3 completed sessions in October (B-06), and a single failed call can poison history (B-07) or crash an otherwise successful turn (B-08).
- On this machine, the CLI can't even start because `import voice` requires PortAudio (B-09).

**Confirmed:** 13 bugs (B-01…B-13), each with evidence. **Potential:** 9 items (C-01…C-09), each with a concrete verification step. **Design concerns:** 14 (D-01…D-14), **security/reliability:** 8 (E-01…E-08) — the security posture is better than expected (tool whitelist, git hygiene are genuinely good); the biggest real risks are "no auth if exposed" (E-01) and prompt-injection-to-`read_data_file` (E-02).

**Recommended order:** Phase 0 (make it run) → Phase 1 (stop data loss) → Phase 2 (context engine) → Phases 3-4 (hardening, tests, docs).

**Existing behavior that must be preserved** (do not break during remediation):
- Deep-merge semantics of `personal_info` (None skipped, nested dicts merged, unrelated fields never wiped).
- The user-tuned system prompt (language policy, voice-first style, mandatory-search rules).
- Device-tool security model: schema-level rejection, static app whitelist, `data/`-only reads with `resolve()` containment, no shell, no write/delete tools.
- Model fallback **order** as configured in `.env` (user-chosen: `openai/gpt-oss-120b` first).
- Conversation folder naming `{count}_{ddmmyyyy_HHMMSS}` and `recording{N}_user.wav` / `recording{N}_response.wav` pairing.
- Stable installation UUID in `data/local_user.json` (must never be regenerated).
- Lock-serialized single-state access in the server (until D-01 is deliberately redesigned).
- Arabic-first web UI and language-matching reply behavior.

**Open questions:** H-01 … H-14 above must be answered before implementation begins.

*Awaiting approval. No fixes have been implemented.*
