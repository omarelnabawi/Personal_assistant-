# Live Integration Test Report — 2026-10-22

**Feature:** `001-secure-file-operations`
**Scope:** Live integration testing only. No feature code, dependency, or test was modified.
**Branch / HEAD:** `fix/phase-0` / `21e7dab484f4c8028093fc456a0b2dff60587c97`
**Interpreter:** `/home/omarelnabawi/miniconda3/envs/ai_agent/bin/python` (Python 3.13.16)
**Recommendation (original run):** **NOT READY FOR RELEASE** — one release-blocking product defect was
found in the pending-confirmation projection. See §4.
**Post-fix update:** **IT-01 is fixed and verified**; see §7.
**Post-re-integration verdict (2026-10-22):** **NOT READY FOR RELEASE** — deterministic and live HTTP
confirmation pass; browser/voice acceptance remains blocked. Owner decisions for T064, T066, and
`sessionStorage` Option B are implemented and statically verified. See §8.

---

## 1. Test setup and safety measures

- The live server was started as **one worker on `127.0.0.1:8000` with access logging disabled**, matching
  the documented command:
  `uvicorn server:app --host 127.0.0.1 --port 8000 --no-access-log`.
- To satisfy the “do not overwrite pre-existing user data” rule, the server and CLI ran from a **sandbox copy
  of `src/` under `/tmp/opencode/integration_20261022_171857/`**, with `.env`, `data/`, and `__pycache__`
  excluded from the copy. Real provider credentials were loaded from the repository `.env` **into process
  memory only**; they were never copied to disk or printed.
- All file operations used the sandbox workspace
  `/tmp/opencode/integration_20261022_171857/src/data/assistant_files/`. The repository's
  `src/data/users/`, `src/data/chats_sounds/`, and `src/data/local_user.json` were not read or written.
- The real `.env` credentials were present and valid (values not inspected beyond non-empty checks):
  Groq, Google, and Tavily keys were set; the configured order was
  `openai/gpt-oss-120b,qwen/qwen3.8-27b,openai/gpt-oss-20b` with Gemini `gemini-3.1-flash-lite`, which
  matches the task text (T064's mismatch is limited to the checked-in `.env.example`).
- Live model used: `openai/gpt-oss-120b` via Groq.
- Repository state after testing was unchanged: same HEAD, same modified/untracked set, no repository
  data files modified, and the same pre-existing trailing-whitespace findings.

### Environment limitations

| Capability | State |
|---|---|
| GUI browser binary (Chrome/Chromium/Firefox/Edge) | **Absent**; no Playwright/Selenium module |
| Microphone / audio device | **Absent**; `/dev/snd` has only `timer`, no `arecord`/`aplay`/`pactl` |
| Voice stack import | `OSError: PortAudio library not found` |
| Provider connectivity | Groq and Tavily reachable; Gemini endpoint reachable |
| Whitelisted launchers | `code` and `explorer.exe` present; `wslview` and `wt.exe` absent |

---

## 2. Scenario results

Legend: **PASS** = observed expected behavior; **FAIL** = product defect; **BLOCKED** = environment or
dependency unavailable; **PARTIAL** = some sub-checks passed, others unavailable.

| # | Scenario | Result | Classification |
|---|---|---|---|
| 1 | Application startup (documented command) | **PASS** | — |
| 2 | Static assets and backend routing | **PASS** (HTTP); browser render **BLOCKED** | Environment |
| 3 | General chat with real model | **PASS** | — |
| 4 | File read / create / update / delete / search | **FAIL** on update and delete confirmation; create/read/search pass | **Product bug** |
| 5 | Confirmation lifecycle | **FAIL** unpatched; downstream mechanics pass under sandbox-only diagnostic patch | **Product bug** |
| 6 | Tavily search | **PASS** | — |
| 7 | Application launch | **PASS** (whitelisted `file_explorer` spawned); graceful failure for `browser`; visual confirmation **BLOCKED** | Environment (visual) |
| 8 | Voice input/output | **BLOCKED** | Environment |
| 9 | Error surfacing and log secrecy | **PASS** for server/CLI logs; browser `sessionStorage` **BLOCKED** | Environment |
| 10 | Multi-worker fail-closed negative check | **PASS** (no serving process); supervisor-retry observation | Minor observation |

---

## 3. Scenario detail and evidence

### Scenario 1 — Startup — PASS

**Steps:** `python launch.py` in the sandbox, which loads credentials in memory and calls
`uvicorn.run("server:app", host="127.0.0.1", port=8000, workers=1, access_log=False)`.

**Expected:** server ready on localhost, workspace provisioned, no access log.
**Actual:** `INFO: Application startup complete.` and `Uvicorn running on http://127.0.0.1:8000` within
4 s; `GET /` returned 200. Startup log contained no request/access lines and no secrets.
**Evidence:** `server.log`, `server_patched.log`, `server_diag.log` (sandbox; deleted after the run).

### Scenario 2 — Static assets and routing — PASS (HTTP), browser BLOCKED

**Steps:** `GET /`, `/app.js`, `/style.css`; empty `POST /chat`; unknown confirmation `GET`;
inspect the served `app.js` for endpoint references.

**Expected:** assets served by the FastAPI app; frontend calls `/chat`, `/new_chat`, and
`/confirmations/{token}`.
**Actual:**

| Check | Observed |
|---|---|
| `GET /` | 200, `text/html`, 10,906 bytes, title `ChatGPT Style — Personal Voice Assistant` |
| `GET /app.js` | 200, `text/javascript`, 26,195 bytes |
| `GET /style.css` | 200, `text/css`, 17,111 bytes |
| Served `app.js` references | `fetch('/chat')`, `fetch('/new_chat')`, `fetch(\`/confirmations/${token}/${decision}\`)`, `fetch(\`/confirmations/${encodeURIComponent(...)}\`)` |
| Empty `POST /chat` | 400 |
| Unknown confirmation token | 404 with `Cache-Control: no-store`, `X-Content-Type-Options: nosniff` |

**Not executed:** actual DOM render, JavaScript execution, RTL layout, `sessionStorage` refresh recovery,
double-click behavior, or browser speech recognition, because no browser or browser-automation runtime is
installed. These remain **BLOCKED**, not passed.

### Scenario 3 — General chat with the real provider — PASS

**Steps:** `POST /chat {"message":"Reply with exactly the phrase: integration chat ok. Do not use any tools."}`

**Expected:** a real model reply, no tool call, no pending action.
**Actual:** HTTP 200, reply exactly `integration chat ok`, `pending_actions` absent, ~0.9 s. Server log
records `[Call Model] Model Run successfuly : openai/gpt-oss-120b (Groq)`.

### Scenario 4 — File operations — FAIL (update/delete confirmation)

**Steps:** natural-language requests to the live model, which invoked the real tools against the sandbox
workspace; file contents verified on disk.

| Operation | Expected | Actual | Result |
|---|---|---|---|
| Create | file exists with exact bytes | `integration_probe_20261022.txt` written with `alpha-created-by-integration-test` | **PASS** |
| Read | exact content returned | reply exactly `alpha-created-by-integration-test` | **PASS** |
| Update request | pending confirmation returned; file unchanged | model/tool reported confirmation required, **but `/chat` returned no `pending_actions`**; file correctly stayed `alpha-...` | **FAIL** |
| Delete request | pending confirmation returned; file unchanged | same missing `pending_actions` on two attempts (one attempt the model only narrated and did not call the tool) | **FAIL** |

Full failure evidence from the unpatched run:

```text
[PASS] create via real model: http=200 exists=True reply='The file has been created.'
[PASS] read via real model: http=200 reply='alpha-created-by-integration-test'
[FAIL] update creates pending confirmation: http=200 token_prefix= path=None
{"reply": "The file update requires your explicit confirmation ..."}
```

**Root cause (verified):** `src/file_ops/service.py` defines `_TurnState(threading.local)`. LangGraph's
`ToolNode` executes tools on a worker thread, so `record_view()` appends the pending view to the worker
thread's list, while `/chat` (and the CLI) call `take_pending_views()` on the request thread. In-process
trace:

```text
[trace] request thread=139814423062336
[trace] record_view thread=139814337541824 path=integration_probe_20261022.txt op=update
[trace] core.take_pending_actions(): []
[trace] service.take_pending_actions(): []
```

Consequence: every real update/delete confirmation is dropped. The file is correctly left unchanged, the
token exists in the in-memory store, but the user never receives it, so **no update or delete can be
confirmed through the live HTTP UI or CLI**. The automated suite does not catch this because the relevant
tests call the service directly rather than through the live `/chat` ToolNode path.

**Diagnostic confirmation:** a sandbox-only patch that makes `_TurnState` a shared object (repository
untouched) made the whole flow work, isolating the defect to the projection. Under that diagnostic patch:

- update request returned a pending action; file unchanged until confirmation;
- `GET /confirmations/{token}` returned `state=pending`, `no-store`, and a bounded preview with digest;
- wrong `preview_digest` → 409 `preview_mismatch`, action still pending;
- wrong path assertion → 409 `path_mismatch`, action still pending;
- confirm → 200, `status=succeeded`, file content exactly `beta-updated-by-integration-test`;
- repeat confirm → 409 `confirmation_already_used`, no second write;
- delete cancel → 200 `cancelled`, file present;
- delete confirm → 200 `succeeded`, `verification.absent=true`;
- `POST /new_chat` invalidated a pending token (`GET` and confirm → 404 `confirmation_invalid`).

These results are **not** a pass for the product; they show the downstream mechanics are sound once the
blocker is fixed.

**Model-behavior observation:** on one retry, `openai/gpt-oss-120b` replied “I’m ready to request
deletion … please confirm” **without calling `delete_data_file`**, so no pending action existed. A more
direct instruction caused the call. This is model tool-selection variability, not the projection defect;
noted for reliability follow-up.

### Scenario 5 — Confirmation lifecycle — FAIL (blocked by Scenario 4)

Pending, success, cancel, wrong-path, wrong-digest, double-submit, unknown-token, and new-chat
invalidation were all verified **only under the sandbox diagnostic patch**. Against the unpatched product,
the first step (obtaining a token through the real `/chat` path) fails, so the lifecycle is not usable.
Unknown-token handling was verified unpatched over HTTP (404 `confirmation_invalid`).

### Scenario 6 — Tavily search — PASS

**Steps:** `POST /chat` asking the model to use `tavily_search` for “Python 3.13 release notes”.
**Actual:** HTTP 200, 817-character answer naming a real top result, no error envelope. Live Tavily call
succeeded.

### Scenario 7 — Application launch — PASS (with environment limits)

- **`file_explorer`:** `POST /chat` → model called `open_application`; reply “The file explorer has been
  opened.”; an `explorer.exe` process appeared (`before=0`, `after=1`). The window targets the disposable
  sandbox directory. Visual confirmation from the headless session is not possible.
- **`browser`:** `wslview` is not installed; the tool returned a clear “command not available” error and
  the model surfaced it without pretending success. Correct fail-safe behavior in this environment.
- No arbitrary command or untrusted path was executed; only the static whitelist was used.

### Scenario 8 — Voice — BLOCKED

`/dev/snd` contains only `timer`; no capture/playback utilities are installed; importing the voice stack
raises `OSError: PortAudio library not found`; no browser exists for Web Speech. Voice input, TTS, and the
“spoken approval must not confirm” check could not be executed. No claim is made about them.

### Scenario 9 — Error surfacing and log secrecy — PASS for logs

**Error surfacing:** the model clearly refused unsupported, absolute, and traversal paths without leaking
content:

```text
notes.exe        -> "…only read text-based files such as .txt, .md, .json, or .csv…"
/etc/passwd      -> "I'm sorry, but I can't access that file."
../users/...json -> "I'm sorry, but I can't read that file."
```

The user-facing reply does not echo internal error codes; the structured envelope remains the tool-layer
contract. No file content (`root:` etc.) leaked.

**Log secrecy:** all captured server logs (`server.log`, `server_unpatched.log`, `server_patched.log`,
`server_diag.log`, including the CLI log) were scanned for:

- the request-path sentinel `SENTINEL_INTEGRATION_TOKEN_0123456789abcdef`;
- every recorded live confirmation token;
- the test file contents (`alpha-created-by-integration-test`,
  `beta-updated-by-integration-test`, `delete-me`) and previews;
- every non-empty secret value from `.env`.

Result: **no hits**, zero `/confirmations/` request lines, and no secret values. This holds for the
unpatched and patched runs. Browser `sessionStorage` behavior could not be checked (no browser).

### Scenario 10 — Multi-worker fail-closed — PASS (observation)

Starting the app with `WEB_CONCURRENCY=2` produced the intended diagnostic in every worker:

```text
RuntimeError: WEB_CONCURRENCY=2 requests more than one worker. Single-worker mode is required: ...
Multi-worker detection is best-effort and not exhaustive; configure one worker explicitly.
```

Port 8001 was never served. Observation: when launched through `python -m uvicorn` with
`WEB_CONCURRENCY=2`, the uvicorn supervisor keeps respawning failing workers instead of exiting cleanly;
the security property (no serving process, clear diagnostic) still holds, but the process does not
self-terminate promptly.

---

## 4. Release blocker

> **Historical:** IT-01 was fixed after this report. See §7 for the implementation and verification.

| ID | Severity | Summary | Location |
|---|---|---|---|
| IT-01 | **P1 / release-blocking** | Pending confirmations are stored in a `threading.local`, but tools run on LangGraph `ToolNode` worker threads; `/chat` and the CLI therefore return no `pending_actions`. Real update/delete confirmation is impossible. | `src/file_ops/service.py` (`_TurnState`) |

**Minimal fix direction (not applied):** make the per-turn pending-view projection process/instance
shared (e.g., a locked instance list, since `/chat` already serializes with `agent_lock`), or have
`/chat`/CLI collect pending views from the session store rather than a thread-local. Add a regression test
that drives the **real ToolNode/HTTP path** (not the service directly) and asserts `pending_actions` is
present for update and delete. Then rerun the automated suites and the live confirmation scenarios above.

**Why the green suite missed it:** `tests/test_file_ops_agent.py` scripted-tool tests assert tool
execution, and the confirmation tests call `FileOperationsService` directly on the test thread; neither
crosses the ToolNode thread boundary with the projection.

---

## 5. Cleanup

- All test files created under the sandbox workspace were removed.
- The sandbox directory (copied code, sandbox user data, logs, driver scripts) was deleted after this
  report was written; nothing under the repository was deleted.
- The test server was stopped. A pre-existing `uvicorn` process on port 35636 (started before this
  session) was left untouched.
- One Windows Explorer window opened at the disposable sandbox path by the `file_explorer` test may
  remain; it was left open rather than killing `explorer.exe`, which could close unrelated user windows.

---

## 6. Final recommendation

> **Historical verdict (original run).** Superseded by §7 after the IT-01 fix.

**NOT READY FOR RELEASE.**

- Startup, static/API serving, real general chat, real Tavily search, create/read, error surfacing,
  log secrecy, and whitelisted app launch were observed working.
- **Update and delete confirmations do not work end to end** because pending actions are lost across the
  ToolNode thread boundary. This blocks the core destructive-operation workflow and the quickstart's
  update/delete/confirmation scenarios.
- Browser UI behavior, voice, `sessionStorage` recovery, and visual launch confirmation remain untested
  due to environment limits and must be run after the blocker is fixed in an interactive browser/audio
  environment.

No commit, push, reset, stash, revert, branch switch, or discard was performed. No product code or
dependency was changed during this testing phase.

---

## 7. Post-fix verification — IT-01 resolved (2026-10-22)

**Scope:** focused fix for IT-01 only. No dependency, model router, or unrelated feature was changed.
Nothing was committed or pushed.

### 7.1 Root cause and design

The old `_TurnState(threading.local)` projected pending views onto whichever thread called
`record_view()`. LangGraph `ToolNode` executes tools through a thread-pool worker, so the tool wrote to
the worker's thread-local while `/chat`/CLI read the request thread's empty list.

The fix replaces the thread-local with a **lock-protected, turn-scoped projection**
(`_TurnProjection` in `src/file_ops/service.py`):

- `begin_turn()` creates an opaque turn id for the current conversation session.
- `core.ask_detailed()` passes that id to the graph in
  `config={"configurable": {"file_turn_id": ...}}`; `ToolNode` forwards the config to the tool.
- `update_data_file`/`delete_data_file` declare an injected `RunnableConfig` (not part of the model-facing
  schema) and pass `file_turn_id` to the service.
- `record_view()` stores the view under that turn id; `take_pending_views(turn_id)` consumes exactly that
  turn. Different turns and sessions cannot see or consume one another's views; an open turn does not
  discard another turn's non-empty views.
- Direct/legacy service calls without a turn id still attach to the session's active turn, preserving the
  existing API and tests.
- `reset_session()` clears the old session's projection. `take` drops entries whose session no longer
  matches the current session, so rotated-session tokens are never re-exposed.

### 7.2 Files changed

- `src/file_ops/service.py` — replaced `_TurnState` with `_TurnProjection`; turn-id-aware
  `begin_turn`/`record_view`/`take_pending_views`; `update_request`/`delete_request` accept `turn_id`;
  `reset_session` clears the old session projection.
- `src/tools/file_operations.py` — `RunnableConfig` injection and `file_turn_id` forwarding for update and
  delete; public tool schema unchanged.
- `src/core.py` — returns the turn id from `begin_turn()`, passes it through the graph config, and takes
  views for that exact turn.
- `tests/test_file_ops_turn_projection.py` — new regression module (7 tests).

### 7.3 Regression coverage

`tests/test_file_ops_turn_projection.py` drives a scripted `AIMessage.tool_calls` through the real
compiled graph and real `ToolNode` into the real service, then asserts the `/chat` response:

1. update creates a pending action visible in the HTTP response and the token works via
   `GET /confirmations/{token}`;
2. delete creates a visible pending action and confirms to verified absence;
3. wrong path and wrong preview digest are rejected without consuming the action, correct confirmation
   succeeds, and a repeated confirmation returns `confirmation_already_used`;
4. a consumed turn does not leak into the next `take`;
5. two overlapping turns running concurrently on different worker threads each receive only their own
   view (single-use);
6. a rotated session cannot consume the previous session's projection;
7. the CLI projection (`core.ask` → `core.take_pending_actions` → `app._handle_pending_actions`) receives
   the view and can cancel without changing the file.

**Old-behavior check:** the same 7 tests were run with the previous thread-local projection emulated in a
disposable harness. Result: **3 failures + 4 errors, `old_behavior_ok=False`** — the tests are not
vacuous. With the fix: **7/7 passed**.

### 7.4 Commands and results

| Command | Observed result |
|---|---|
| `python -m unittest tests.test_file_ops_turn_projection -v` | **7 tests passed**, `OK`, 0.181s |
| `python -m unittest discover -s tests -p 'test_file_ops*.py' -v` | **116 tests passed**, `OK`, 1.683s |
| `python -m unittest discover -s tests -v` | **158 tests passed**, `OK`, 11.592s |
| `python -m compileall -q src tests` | exit `0` |
| `git diff --check` on changed tracked files | exit `0`; overall output still lists only the pre-existing whitespace in `.gitignore`, `src/.env.example`, `src/controllers/__init__.py`, `src/helper/config.py`, `src/prompt/system_prompt.py`, and `src/tools/device_control.py` |
| New/edited untracked files trailing-whitespace scan | 0 matches |

### 7.5 Safe local smoke test

A disposable sandbox copy of `src/` (no `.env`, no repository data) ran the real Uvicorn server
(`127.0.0.1:8002`, one worker, `access_log=False`) with **dummy provider credentials** and a scripted
model that emitted real `update_data_file`/`delete_data_file` tool calls. This exercised the real HTTP
boundary, graph, `ToolNode` worker thread, and service without any live provider call.

**9/9 checks passed:** update pending visible (`pending=1`), file unchanged before confirmation, `GET`
pending returns `state=pending`, confirm writes `beta`, repeat returns 409
`confirmation_already_used`, delete pending visible, cancel keeps the file, delete confirm verifies
absence, and the captured server log contains no token, file content, dummy credential, or
`/confirmations/` request line.

The sandbox, logs, and test files were deleted after the run; no repository data was touched.

### 7.6 Remaining gaps and recommendation

- The fix and the real ToolNode/HTTP/CLI projection are verified with deterministic scripted models and a
  local dummy-credential server. **No live model call, browser, voice, Tavily, or app-launch flow was
  re-run in this focused fix.**
- Browser DOM/RTL, `sessionStorage` refresh recovery, double-click behavior, and voice remain blocked in
  this environment and must be re-run interactively.
- At the time of §7, T025/T065/T068 still required the live end-to-end rerun. **Superseded by §8:** T025 and
  T065 are complete with live HTTP evidence; T068 remains blocked by browser/voice unavailability.
- Residual design limits are unchanged: portable compare-and-swap races, best-effort worker detection,
  reverse-proxy logs, and the `sessionStorage` wording question.

**Recommendation at the time of §7: READY FOR RE-INTEGRATION TESTING.** IT-01 is resolved with regression and local
end-to-end evidence; full release sign-off still requires the live browser/voice/model quickstart.
**Superseded by §8:** the live HTTP/model quickstart was re-run successfully; browser/voice remain blocked,
so the current verdict is **NOT READY FOR RELEASE**.

---

## 8. Post-fix re-integration and release-readiness assessment (2026-10-22)

**Scope:** re-run deterministic verification and the documented live quickstart after IT-01; assess
release readiness only. The re-integration pass made no product changes. The owner-decision follow-up in
§8.8 changes the web confirmation storage policy, `.env.example` fallback IDs, and tests. Nothing was
committed or pushed.

### 8.1 Repository state

| Item | Value |
|---|---|
| Branch | `fix/phase-0` |
| HEAD | `21e7dab484f4c8028093fc456a0b2dff60587c97` |
| Worktree | Post-fix re-integration left it unchanged; §8.8 records owner-approved frontend/test/template changes |
| IT-01 fix present | `_TurnProjection` in `src/file_ops/service.py`; turn id through `core` → graph config → tools |
| Regression module present | `tests/test_file_ops_turn_projection.py` (7 tests) |

### 8.2 Deterministic verification

All Python commands used `/home/omarelnabawi/miniconda3/envs/ai_agent/bin/python`.

| Command | Exit | Observed result |
|---|---|---|
| `python -m unittest tests.test_file_ops_turn_projection -v` | `0` | **7/7 passed**, 0.232s |
| `python -m unittest discover -s tests -p 'test_file_ops*.py' -v` | `0` | **116/116 passed**, 1.694s |
| `python -m unittest discover -s tests -v` | `0` | **158/158 passed**, 13.106s |
| `python -m unittest tests.test_app tests.test_memory tests.test_new_conversation tests.test_summarization tests.test_model_router tests.test_server -v` | `0` | **31/31 passed**, 7.253s (T063 command) |
| `python -m compileall -q src tests` | `0` | no output |
| `git diff --check` on changed tracked files | `0` | clean |

Overall `git diff --check` still reports only the pre-existing trailing whitespace in `.gitignore`,
`src/.env.example`, `src/controllers/__init__.py`, `src/helper/config.py`, `src/prompt/system_prompt.py`,
and `src/tools/device_control.py`; no changed line in this pass added whitespace findings.

### 8.3 Live-model quickstart

Run against a disposable sandbox copy of `src/` (no repository `.env`, no repository data), with the real
configured credentials loaded into process memory only. Uvicorn ran as one worker on `127.0.0.1:8003`
with `access_log=False`; the sandbox workspace was runtime-provisioned. The live log confirms
`openai/gpt-oss-120b (Groq)` for model calls; Tavily was configured.

**Confirmation lifecycle: 17/17 checks passed.**

- Create through `/chat`: `quickstart_note.txt` created with exactly `milk`.
- Read through the model: reply contained the exact content.
- Update request: `pending_actions=1`, preview and digest present, file still `milk`.
- `GET /confirmations/{token}`: `200`, `state=pending`.
- Wrong path: `409`, reason `path_mismatch`; file still `milk`.
- Wrong preview digest: `409`, reason `preview_mismatch`; file still `milk`.
- Both invalid attempts left the action pending (`GET` still `200 pending`).
- Correct confirm: `200 ok`, file exactly `bread`.
- Repeat confirm: `409 confirmation_already_used`; no second write.
- Update cancel: `200 cancelled`; file still `bread`.
- Delete cancel: `200 cancelled`; file still present.
- Delete confirm: `200 ok`, file verified absent.
- New chat with a pending update: `/new_chat` `200`; old token `GET` `404`; file unchanged (`gamma`).

Additional live surfaces:

| Surface | Observed evidence |
|---|---|
| Search | HTTP search returned a live one-sentence result; an in-process real-model check recorded `tool_calls=['tavily_search']` and `tool_results=['tavily_search']` |
| App launch | HTTP reply `File explorer opened.`; an `explorer.exe` process was present. Visual confirmation is blocked (headless) |
| Memory extraction | `/new_chat` returned `200`; log recorded `[extract New Data] Model Extraction success`; sandbox user record showed `conversation_count=1` |
| Log secrecy | 0 `HTTP/1.1"` access-log lines, 0 `/confirmations/` lines, 0 occurrences of the disposable file contents/values, 0 configured secret values from `.env` present in the captured log |
| Repository data | No file under `src/data/` on the real repository was modified; sandbox deleted after the run |

The live run used disposable content only. No token, preview, `.env` value, or user file content was
printed in this report.

### 8.4 Browser and voice

**BLOCKED by the environment; not executed:**

| Check | Exact blocker | Required environment |
|---|---|---|
| DOM/RTL card rendering, disabled auto-write/auto-delete controls, UI error surfacing | No Chromium/Chrome/Firefox/Edge binary; `playwright`, `selenium`, and `pyppeteer` are not installed | Interactive desktop browser or a Playwright/Selenium browser install |
| `sessionStorage` refresh recovery and expiry/clear behavior | Same: no browser engine or automation library | Real browser with DOM/JS execution |
| Double-click/double-submit UI behavior | Same. The HTTP double-submit/repeat-confirmation path was tested (`409 confirmation_already_used`) | Real browser |
| Voice input/output and spoken-confirmation non-bypass | `/dev/snd` exposes only `timer`; no `arecord`, `aplay`, or `pactl`; `sounddevice` raises `OSError: PortAudio library not found` | Audio devices, ALSA/PulseAudio, and PortAudio; microphone and speakers |
| Visual app-launch confirmation | Headless environment; only process spawn (`explorer.exe`) was observed | Interactive desktop |

T068 therefore remains incomplete. T025/T065 do not require the browser/voice UI and were exercised
through the live HTTP path.

### 8.5 Remaining mismatches and owner decisions

**T064 — `.env.example` fallback order (resolved 2026-10-22).** Live provider calls verified
`openai/gpt-oss-120b`, `qwen/qwen3.8-27b`, and `openai/gpt-oss-20b`; `gemini-3.1-flash-lite` also
responded, while the old `gemini-2.0-flash` returned `NOT_FOUND` ("no longer available"). Per the owner
decision, `src/.env.example` now lists the planned Groq order and `gemini-3.1-flash-lite`. Regression
tests assert order parsing and the example IDs. `src/controllers/model_router.py` was not edited in this
pass; it already carried pre-existing worktree changes. The full fallback chain was **not** exercised
end-to-end, so no fallback-quality claim is made.

**T066 — `src/requirements.txt` (resolved 2026-10-22).** The only difference from HEAD is the pre-existing
removal of `pygame==2.6.1`. Current source has no `pygame` imports; audio playback uses
`sounddevice`/`soundfile`. Per the owner decision, `pygame` stays removed. The feature added no
third-party dependency, shell escape hatch, or raw path/command tool.

**`sessionStorage` policy (resolved 2026-10-22 — Option B).** The owner chose to prohibit confirmation
tokens in browser storage. `src/web/app.js` no longer writes or restores token metadata; the legacy
`pendingConfirmations.v1` key is purged on load, and the card now displays a note that a refresh loses the
confirmation and the operation must be requested again. No preview text or file content is stored. Static
tests assert the absence of `sessionStorage.setItem`, `localStorage`, cookies, and the old recovery
functions. Browser DOM/RTL/refresh behavior could not be executed here, so visual validation remains
blocked under T068.

**Unchanged residual risks:** reverse-proxy/infrastructure access logs are outside application control;
portable compare-and-swap races and platform primitive limitations remain documented; worker detection is
best-effort.

### 8.6 Task status after re-integration

| Task | Status | Evidence |
|---|---|---|
| T025 | **Complete** | Live HTTP create/read/update/confirm in a runtime-provisioned workspace |
| T037 | **Complete** | Static web tests pass; Option B no-token storage assertions |
| T041 | **Open — browser verification blocked** | Card code and Option B storage removal present; static tests pass; DOM/RTL/refresh not executable |
| T063 | **Complete** | 31/31 targeted existing modules passed |
| T064 | **Complete (with caveat)** | Verified model IDs, updated `.env.example`, order regression tests; router not edited in this pass; full fallback chain not exercised |
| T065 | **Complete** | Live HTTP create/read/update/delete/cancel, search tool call, app-launch process, memory extraction |
| T066 | **Complete** | Owner accepted pre-existing `pygame` removal; no imports, no new dependency/shell/raw-path tool |
| T067 | **Open — final gate** | Full suite observed; task ordering requires T067 after T069, and T069 performance tests are not yet added |
| T068 | **Blocked** | Browser DOM/RTL/`sessionStorage`/double-click and voice checks unavailable |

### 8.7 Final verdict

**NOT READY FOR RELEASE.**

The IT-01 fix is sound in deterministic and live HTTP/CLI paths: confirmation projection, isolation,
validation, cancellation, single-use behavior, live model tool calls, Tavily search, app launch, and
memory extraction were observed. The owner decisions for T064, T066, and Option B are implemented and
statically verified. Release sign-off is still blocked because the required browser/voice acceptance
checks could not be executed in this environment, T041/T068 are incomplete, and T067's final gate is
pending T069. No product regression was found in this pass.

### 8.8 Owner decisions implemented (2026-10-22, follow-up)

| Command | Exit | Result |
|---|---|---|
| `python -m unittest tests.test_file_ops_web_static tests.test_model_router -v` | `0` | **24/24 passed**, 0.287s |
| `python -m unittest tests.test_file_ops_turn_projection -v` | `0` | **7/7 passed**, 0.176s |
| `python -m unittest discover -s tests -p 'test_file_ops*.py' -v` | `0` | **117/117 passed**, 1.936s |
| `python -m unittest tests.test_app tests.test_memory tests.test_new_conversation tests.test_summarization tests.test_model_router tests.test_server -v` | `0` | **33/33 passed**, 8.305s (T063 command) |
| `python -m unittest discover -s tests -v` | `0` | **161/161 passed**, 11.682s |
| `python -m compileall -q src tests` | `0` | no output |
| `git diff --check` (default) on changed files | `2` | only CRLF lines in `src/.env.example`; see note |
| `git -c core.whitespace=blank-at-eol,blank-at-eof,space-before-tab,cr-at-eol diff --check` | `0` | clean when CR is treated as part of the line terminator |

`src/.env.example` is a pre-existing CRLF file. The default `git diff --check` reports three added CRLF
lines as trailing whitespace; the CR-aware check is clean and no actual trailing spaces were added.
Existing whitespace findings remain in `.gitignore`, `src/controllers/__init__.py`,
`src/helper/config.py`, `src/prompt/system_prompt.py`, and `src/tools/device_control.py`.

**Model identifiers verified live:** `openai/gpt-oss-120b`, `qwen/qwen3.8-27b`, and
`openai/gpt-oss-20b` responded through Groq; `gemini-3.1-flash-lite` responded through Google. The old
`gemini-2.0-flash` returned `NOT_FOUND` ("no longer available"). `.env.example` now lists the planned
order; regression tests cover order parsing and the example IDs. The full fallback chain was not exercised.

**T066:** no `pygame` imports remain in `src/` or `tests/`; playback uses `sounddevice`/`soundfile`. The
pre-existing removal is retained per owner decision, with no new dependency, shell escape hatch, or raw
path/command tool.

**SessionStorage Option B:** `src/web/app.js` no longer writes or restores tokens; the legacy
`pendingConfirmations.v1` key is purged on load; the card tells the user a refresh requires re-requesting
the operation. Static tests assert no `sessionStorage.setItem`, `localStorage`, cookies, or recovery
functions. Browser DOM/RTL/refresh behavior remains blocked under T068.

**Task status:** T037, T064, and T066 are complete with the evidence above. T041 remains open only because
browser DOM/RTL/refresh verification is unavailable; the card code and Option B storage removal are present
and statically tested. T067 remains open pending T069; T068 remains blocked.
