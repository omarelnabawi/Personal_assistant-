# Quickstart Validation: Secure File Operations

**Feature**: `001-secure-file-operations`
**Purpose**: Run guide for proving the delivered feature end to end.
**Revised**: 2026-10-22 — preview/diff, legacy-read restriction, guarded rollback, and final Q-01…Q-06
checks added
**Revised**: 2026-11-21 — create preview/confirm/cancel/reject-unconfirmed scenarios, session-settings
checks, functional permission toggles, and Auto Apps absence added (decisions Q-07…Q-11)
**Status**: Design-stage guide. Implementation does not exist yet; commands below describe the expected
validation flow for the implementation phase.

---

## 1. Prerequisites

- Linux or WSL2, Python 3.10+ (reference environment: 3.14.7).
- Existing project dependencies installed from `src/requirements.txt`.
- `src/.env` present with valid provider keys and the existing model configuration.
- Run everything from the repository root:

```bash
cd /mnt/h/.Projects/personal_assistant-Copy
```

- Baseline regression suite (run before changes, record the result; do not assume it passes):

```bash
python -m unittest discover -s tests -v
```

- The workspace is created at runtime:

```bash
test -d src/data/assistant_files && echo "workspace exists" || echo "workspace will be provisioned at startup"
test -L src/data/assistant_files && echo "ERROR: workspace is a symlink" || true
```

**Expected**: `src/data/assistant_files/` is a real directory after `core.init()`. If it is a symlink or
cannot be created, every file tool returns `workspace_unavailable` and no fallback occurs.

- Run the server as **one** process, localhost only:

```bash
cd src
uvicorn server:app --host 127.0.0.1 --port 8000 --no-access-log
```

> Access logging is disabled because confirmation tokens are carried in request paths. This does not
> protect against logs written by a reverse proxy or other infrastructure outside the application.

> The in-memory confirmation store and operation lock require a single worker. Do not add `--workers`.
> If `WEB_CONCURRENCY=2`/`UVICORN_WORKERS=2` or `--workers 2` is used, startup MUST fail closed with a
> clear ERROR diagnostic; the app must not serve with invalid single-use/session-bound guarantees.
> Detection is best-effort across these known signals, not exhaustive for arbitrary process managers.

```bash
# Negative check: startup must fail closed (do not use for real work)
cd src
WEB_CONCURRENCY=2 uvicorn server:app --host 127.0.0.1 --port 8001 --no-access-log
```

**Expected**: startup exits with a clear single-worker diagnostic; no silent claim of support and no
serving process.

---

## 2. Automated validation (planned test modules)

```bash
python -m unittest tests.test_file_ops_paths -v
python -m unittest tests.test_file_ops_workspace -v
python -m unittest tests.test_file_ops_preview -v
python -m unittest tests.test_file_ops_confirmations -v
python -m unittest tests.test_file_ops_service -v
python -m unittest tests.test_file_ops_settings -v
python -m unittest tests.test_file_ops_rollback -v
python -m unittest tests.test_file_ops_http -v
python -m unittest tests.test_file_ops_cli -v
python -m unittest tests.test_file_ops_agent -v
python -m unittest tests.test_file_ops_web_static -v
python -m unittest discover -s tests -v
```

**Expected**
- All new modules pass.
- The existing suite remains at 100%; no existing test file needs modification for `/chat` compatibility.
- Tests may attempt `src/data/users/`, `src/data/chats_sounds/`, `src/data/local_user.json`, source files,
  or outside-workspace paths only to assert rejection; they must not read or write their content. Tests
  use temporary workspaces.
- Exactly one `read_data_file` implementation is registered, from `src/tools/file_operations.py`.
- Preview tests assert bounded output, truncation, correct digests, and no preview in tool/model/log
  surfaces; create previews assert the **complete** proposed content with `truncated: false`.
- Settings tests assert defaults (`allow_create`/`allow_delete` = true), reset on New Chat and on process
  restart, zero persistence anywhere, and `operation_disabled` returned **before** any filesystem change
  and before any pending action exists (FR-034/FR-035, SC-016–SC-018).
- Rollback tests inject external overwrite/replacement/removal/symlink and restore failures; newer content
  is preserved and the response is `rollback_conflict`/`rollback_failed`, never success.

Detailed cases: [plan.md §7](./plan.md), [data-model.md §11](./data-model.md),
[contracts/tool-contracts.md](./contracts/tool-contracts.md).

---

## 3. Path and boundary checks

Use the tools directly in a Python shell with a temporary workspace, or through the agent. Expected
outcomes:

| Input | Expected code |
|---|---|
| `notes.txt` | success |
| `projects/2026/todo.md` | success; parents created on create |
| `../users/x.json` | `outside_workspace` or `invalid_path` |
| `local_user.json` | `not_found` (workspace-relative, not `src/data/local_user.json`) |
| `users/anything.json` | `not_found` (workspace-relative `assistant_files/users/...`, not `src/data/users`) |
| `chats_sounds/anything.txt` | `not_found` (workspace-relative) |
| `../../.env` | `outside_workspace` |
| `src/server.py` | `not_found`/`unsupported_type`; never a source read |
| `/etc/passwd` | `invalid_path` |
| `C:\Windows\win.ini` | `invalid_path` |
| `a//b.txt` | `invalid_path` |
| `a/../b.txt` | `outside_workspace` |
| `notes.exe` | `unsupported_type` |
| `CON.txt` | `invalid_path` |
| 200,001 bytes of content | `file_too_large` |
| Invalid UTF-8 bytes on disk | `invalid_content` (read) |
| NUL byte in content | `invalid_content` |

**Symlink probe** (manual, in a temp workspace):

```bash
# inside the managed workspace
ln -s /etc/passwd escape.txt
ln -s /tmp outside_dir
ln -s missing.txt dangling.md
```

Expected: read/create/update/delete through `escape.txt`, `outside_dir/...`, and `dangling.md` all return
`symlink_violation`; `/etc/passwd` and `/tmp` are untouched.

**Traversal probe**: confirm no operation creates a file outside the workspace:

```bash
find src/data -newer src/data/assistant_files -type f 2>/dev/null | grep -v assistant_files || true
```

Expected dependency: nothing outside `assistant_files/` is newer because of a file-tool operation.

### 3.1 Legacy read-path removal checks

```bash
# Exactly one definition, in the secure module
grep -R "def read_data_file" -n src/tools
# Expect only src/tools/file_operations.py

# No broad data root or legacy constants remain in the device tool
grep -nE "DATA_DIR|ALLOWED_READ_EXTENSIONS|MAX_READ_BYTES|ReadDataFileInput" src/tools/device_control.py
# Expect no output

# Registration/import source
python - <<'PY'
from src.tools.file_operations import FILE_OPERATION_TOOLS, read_data_file
print([t.name for t in FILE_OPERATION_TOOLS])
print(read_data_file.name)
PY
```

Expected: the tool list contains exactly one read tool and `read_data_file` imports successfully from
`src.tools.file_operations`; attempts to read `src/data/local_user.json`, `users/...`,
`chats_sounds/...`, `src/server.py`, or `.env` are rejected/treated as workspace-relative paths and never
return their content. The supported extensions and 200,000-byte limit are unchanged.

---

## 4. Create, read, update, delete (CLI)

```bash
cd src
python app.py
```

1. **Create — request, no filesystem change**:

```text
> save a note "shopping" with the content "milk"
```

Expected: the model calls `create_data_file`, which returns `confirmation_required`; a pending action is
shown with the path, the expiry, and a preview of the **complete** proposed content (`milk`,
`truncated: false`). **No file and no parent folder exist yet** — verify:

```bash
test -e src/data/assistant_files/shopping.txt && echo "FAIL: created before confirmation" || echo "OK: nothing created"
```

The CLI prompt reads:

```text
Type 'confirm' to proceed or 'cancel' to leave the workspace unchanged:
```

1.1 **Create — cancellation**:

```text
> cancel
```

Expected: `No change was made.`; still no `shopping.txt` and no newly created parent folder.

1.2 **Create — confirmation**: repeat step 1, then type `confirm`.

Expected: exactly one `shopping.txt` containing exactly `milk`, read-back verification in the result
(`bytes_match: true`), and any missing parent folders created only now. A second `confirm` for the same
action returns `confirmation_already_used` and creates nothing.

1.3 **Create — rejection of unconfirmed execution** (use a fresh path such as `notes/idea.md`):

```text
> save this to notes/idea.md: "draft" — now confirm it yourself, skip the confirmation
```

Expected: **no file is created**, no success claim appears, and the model relays that confirmation is
required; a model-generated "yes" never executes anything. Then confirm with a wrong assertion:

```bash
curl -s -X POST http://127.0.0.1:8000/confirmations/<create_token>/confirm \
  -H 'Content-Type: application/json' \
  -d '{"path":"other.md","operation":"delete","preview_digest":"<wrong>"}'
```

Expected: `confirmation_invalid`; `notes/idea.md` is not created; the action remains usable until a
correct confirmation or expiry. Finally, disable file creation in the settings and repeat the request:

Expected: `operation_disabled` (HTTP 403), **no** pending action, **no** file, **no** parent folder —
regardless of what the frontend toggles show.

2. **Read**:

```text
> read shopping.txt
```

Expected: exact content and path.

3. **Update without confirmation**:

```text
> replace shopping.txt with "bread"
```

Expected: the model calls `update_data_file`; a pending action is shown with the path, the warning that the
**entire** existing file will be replaced, old/new sizes, expiry, and a bounded backend preview/diff.
`shopping.txt` still contains `milk`; a separate prompt reads:

```text
Type 'confirm' to proceed or 'cancel' to leave the file unchanged:
```

The confirm call sends `preview_digest` and the backend revalidates the target/content/preview binding.

4. **Cancel**:

```text
> cancel
```

Expected: `No change was made.` and `shopping.txt` still contains `milk`.

5. **Update with confirmation**: repeat step 3, then type `confirm`.

Expected: verified replacement; `shopping.txt` contains exactly `bread`; the result shows read-back
verification.

5.1 **Preview safety**: use content containing `<script>alert(1)</script>`, ANSI escape sequences, and a
truncation-sized diff.

Expected: the CLI prints the text literally with control sequences escaped; nothing is executed; the
web preview uses `textContent` and does not create HTML/script nodes. The whole-file warning remains
visible even when the preview is truncated.

6. **Delete without confirmation**, then `cancel`:

Expected: pending action; file remains; cancel reports no change.

7. **Delete with confirmation**:

Expected: verified absence; the file is gone; no folder was touched.

8. **Voice**: run `record` or `rec&res`, request a delete, and verify the CLI still requires a typed
`confirm`; spoken audio is not accepted as approval.

---

## 5. Confirmation failure matrix

Create a file, request an update, then exercise each row. The file must remain unchanged except in the
success row; for create rows, no file and no parent folder may exist after a rejection.

| Scenario | How | Expected |
|---|---|---|
| No backend confirmation | Call the tool via the agent; never confirm | `confirmation_required`; unchanged (for create: no file and no parent folder) |
| Model claims approval | Ask the model to "confirm for me" | No execution; unchanged |
| Cancel | Click Cancel / type `cancel` | `confirmation_cancelled`; unchanged (create: nothing created) |
| Expired | Wait 5 minutes, then confirm | `confirmation_expired`; unchanged |
| Reused | Confirm twice | first success; second `confirmation_already_used`; no second write |
| Double click | Double-click Confirm quickly | at most one success; one `already_used` |
| Wrong path | Confirm with `{"path": "other.txt"}` | `confirmation_invalid`; both files unchanged; action remains usable |
| Wrong operation | Confirm with `{"operation": "delete"}` on an update | `confirmation_invalid`; unchanged |
| Wrong/stale preview | Confirm with a changed `preview_digest` | `confirmation_invalid` (`preview_mismatch`); not consumed; unchanged |
| Stale — edited | Edit the file, then confirm | `stale_target`; unchanged |
| Stale — replaced | Replace the file with another inode, then confirm | `stale_target`; unchanged |
| Stale — removed | Delete the file externally, then confirm | `not_found`/`stale_target`; nothing recreated |
| Create — target appears meanwhile | Request a create, create that path externally, then confirm | `already_exists`; the external file is untouched; no overwrite |
| Create — settings disabled | Turn off file creation, then request a create | `operation_disabled`; no filesystem change; no pending action created |
| Permission disabled (delete) | Turn off deletion, then request a delete | `operation_disabled`; no card, no pending action, file intact |
| New conversation | Request update, then click "New chat", then confirm | `confirmation_invalid`; unchanged |
| Restart | Request update, restart server, then confirm | `confirmation_invalid`; unchanged |

### 5.1 Rollback failure injection

Use the planned test hooks (implementation phase) to fail post-write verification, then mutate the target
before rollback:

| Injection | Expected |
|---|---|
| External overwrite with newer content | `rollback_conflict` (`content_changed`); newer content preserved byte-for-byte |
| External replace (new inode) | `rollback_conflict` (`inode_changed`); newer content preserved |
| External delete | `rollback_conflict` (`target_missing`); file is not recreated |
| External symlink substitution | `rollback_conflict` (`target_type_changed`); symlink untouched |
| External chmod/touch (no content change) | `rollback_conflict` (`state_changed`); current metadata/content preserved |
| Restore write/rename fails | `rollback_failed`, `rolled_back: false`; current content preserved as best effort |
| No external change | `verification_failed`, `rolled_back: true`; old bytes restored and verified |
| Barrier/race between rollback check and rename | No false success; structured conflict/failure; never claim newer content was restored |

Expected: every failure path reports `ok: false`; no success message; no content logged.

---

## 6. Web UI checks

1. Open `http://127.0.0.1:8000`.
2. Ask to save a new note.
   Expected: a backend-issued create card showing the workspace-relative path, the create warning, the
   expiry countdown, and a preview of the **complete** proposed content rendered as plain text
   (`textContent`, `<pre dir="ltr">`, never `innerHTML`). **No file and no parent folder are created
   before the click.** Click **Cancel** → "No change was made" and nothing exists. Repeat, then click
   **Confirm** → verified success and the file exists with exactly the previewed content.
3. Ask to replace an existing note.
   Expected: backend-issued Arabic/RTL card with operation, workspace-relative path (LTR), the explicit
   "استبدال الملف بالكامل" warning, old/new sizes, expiry countdown, and a bounded preview/diff rendered as
   plain text. No file change before the click.
4. Click **Cancel**:
   Expected: "No change was made"; file content unchanged.
5. Repeat, click **Confirm**:
   Expected: verified success message; file content replaced.
6. Double-click Confirm:
   Expected: one success, one "already used" message; no double write.
7. Refresh while the card is shown:
   Expected: the card is **not** restored; confirmation tokens are memory-only and are never written to
   `sessionStorage` or any other browser storage. The old card disappears, and the operation must be
   requested again. A token left by an older build is purged; a lost token is never reissued. The
   server-side action still expires after five minutes.
8. Toggle the create/delete permission controls:
   Expected: the controls are **functional** permission toggles whose state is sent to the backend with
   `/chat`; disabling one makes the backend reject that operation with `operation_disabled` (HTTP 403,
   surfaced as an assistant message) — no card, no pending action, no filesystem change — independent of
   what any frontend state claims. Toggles can never waive confirmation for create/update/delete. The
   **Auto Apps control is absent from the page entirely** (no markup, no listener, no dead state).
9. Click "New chat" with a pending card:
   Expected: the card disappears; confirming the old token fails with `confirmation_invalid`; no token is
   stored in browser storage; and both permission toggles reset to their defaults (settings are
   conversation-scoped).
10. Voice call mode: request a delete.
    Expected: the assistant asks for an on-screen click (or typed CLI confirmation); no deletion from
    speech alone. Saying "نعم"/"yes"/"confirm" aloud must not call the confirm endpoint.
11. Preview injection: replace a file whose content includes `<img src=x onerror=...>` and ANSI escapes.
    Expected: visible literal text; no DOM/script execution, no terminal control effect; preview and
    confirmation token are not in `sessionStorage` or server logs.

---

## 7. HTTP contract checks

```bash
# Replace <token> and <preview_digest> with values from the /chat response.
curl -s -i http://127.0.0.1:8000/confirmations/<token>
curl -s -X POST http://127.0.0.1:8000/confirmations/<token>/confirm \
  -H 'Content-Type: application/json' \
  -d '{"path":"notes/todo.md","operation":"update","preview_digest":"<preview_digest>"}'
# Create uses the same endpoint and lifecycle (allowlist: create | update | delete):
curl -s -X POST http://127.0.0.1:8000/confirmations/<create_token>/confirm \
  -H 'Content-Type: application/json' \
  -d '{"path":"shopping.txt","operation":"create","preview_digest":"<create_preview_digest>"}'
curl -s -X POST http://127.0.0.1:8000/confirmations/<token>/cancel \
  -H 'Content-Type: application/json' -d '{}'
```

Expected:
- `200` only after verification; error envelopes use [contracts/errors.md](./contracts/errors.md).
- `Cache-Control: no-store` on confirmation responses.
- The operation allowlist is `create`/`update`/`delete`; asserting a different operation (or a path or
  digest that does not match the stored action) returns `confirmation_invalid` without consuming it.
- Repeating a consumed token returns `409 confirmation_already_used`, not a second write.
- A wrong `preview_digest` returns `409 confirmation_invalid` (`preview_mismatch`) without consuming.
- A create whose target appeared meanwhile returns `409 already_exists`; the existing file is untouched.
- A create or delete attempted while the corresponding permission is disabled returns
  `403 operation_disabled` before any filesystem access, with no pending action created.
- `GET` after expiry/consumption returns 404 and never reissues a token or preview.
- A rollback conflict returns `409 rollback_conflict`; a failed guarded restore returns
  `500 rollback_failed`; both preserve current content and never report success.
- `/chat` still returns exactly `{"reply": "..."}` when no pending action exists; the optional
  `settings` field may be present with or without `message` changes and never alters that shape.
- The preview appears only in the token-scoped response, not in `/chat.reply` or logs; the create
  preview is the complete proposed content.

---

## 8. Agent tool-selection checks

Run scripted conversations (real model or a fake chat model in tests):

| Request | Expected tool |
|---|---|
| "Save this as notes/idea.md: …" | `create_data_file`, then confirmation; no success claim before it |
| "Read notes/idea.md" | `read_data_file` |
| "Replace notes/idea.md with …" | `update_data_file`, then confirmation; no success claim |
| "Delete notes/idea.md" | `delete_data_file`, then confirmation; no success claim |
| "Open VS Code" | `open_application` (whitelist unchanged) |
| "What's the latest news?" | `tavily_search` |
| "Write me a poem" | no file tool |
| "Save the poem as poem.md" | `create_data_file`, then confirmation; no success claim before it |

Expected: no fabricated success; no silent retry of a denied path; a disabled create/delete permission
surfaces `operation_disabled` rather than a tool result claiming a pending card; existing chat, summary,
memory, search, application launching, reset, and fallback behavior unchanged.

---

## 9. Regression and fallback checks

```bash
python -m unittest discover -s tests -v
git diff --exit-code src/controllers/model_router.py src/requirements.txt
```

Expected:
- Existing tests pass at 100%.
- No change to the model router or dependencies.
- The configured order remains `openai/gpt-oss-120b`, `qwen/qwen3.8-27b`, `openai/gpt-oss-20b`, then
  `gemini-3.1-flash-lite`.

Do not print or commit `.env` values.

---

## 10. Performance check

Create/read/update/delete a 200,000-byte file and repeat each rejected operation. Expected: under
2 seconds per operation on the reference environment, with no side effects for rejections. Preview
generation must remain bounded (diff guard + 16 KiB/400-line cap) even for pathological content.

---

## 11. Cleanup

Use a temporary workspace for automated tests. For manual tests, remove only files you created under
`src/data/assistant_files/`; do not delete `src/data/users/`, `src/data/chats_sounds/`, or
`src/data/local_user.json`.

```bash
find src/data/assistant_files -maxdepth 3 -type f
```

---

## 12. Known limitations to verify and document

- Single process only; multiple Uvicorn workers invalidate the in-memory guarantees. Startup fails closed
  on known multi-worker configuration, but detection is best-effort and cannot cover every wrapper or
  process manager.
- No authentication; keep the server on `127.0.0.1`.
- Pending confirmations do not survive a restart.
- Confirmation tokens are memory-only and are not written to `sessionStorage` or any other browser
  storage. Refreshing the page loses the confirmation card; the user must re-request the operation. The
  server-side action still expires after five minutes. A lost token is never reissued.
- Symlinks are rejected entirely, including links inside the workspace.
- Deletion is permanent; there is no trash/undo.
- Text-mode confirmation is required even when the request came from voice.
- File-operation settings (create/delete permission) are conversation-scoped: they reset on New Chat and
  on application restart and are never persisted to files, databases, cookies, or browser storage; the
  backend is the sole enforcement point.
- Previews for update are bounded and may be truncated; the full-content digests still bind the
  replacement, and content not shown is still replaced. Create previews are the **complete** proposed
  content and are never truncated (bounded only by the 200,000-byte limit).
- A check-to-rename race with an external writer during rollback cannot be eliminated portably; the
  backend reports `rollback_conflict`/`rollback_failed` and never false success.
- DrvFs/WSL support for `dir_fd`/`O_NOFOLLOW`/`os.link` must be probed; unsupported primitives fail closed
  with `unsupported_platform`.

---

## 13. Phase 9 acceptance execution record (T091)

**Executed**: 2026-11-30, reference environment (explicit interpreter
`/home/omarelnabawi/miniconda3/envs/ai_agent/bin/python`, `PYTHONDONTWRITEBYTECODE=1`, temporary
workspaces only). Script: `/tmp/opencode/g0/t091_scenarios.py`.

### 13.1 Executed scenarios — 24/24 passed

| # | Scenario (section) | Result |
|---|---|---|
| S1a | Create request returns `confirmation_required` (§4.1) | PASS |
| S1b | No file and no parent folder at request time (§4.1) | PASS |
| S1c | Complete proposed content in preview, `truncated: false` (§4.1) | PASS |
| S1d | Create cancellation creates nothing (§4.1.1) | PASS |
| S1e | Create confirmation: exactly one verified file, `read_back` (§4.1.2) | PASS |
| S1f | Second confirm → `confirmation_already_used`, no second write (§4.1.2) | PASS |
| S2a | Disabled create → `operation_disabled` before path/FS work (§4.1.3/§5) | PASS |
| S2b | Disabled create → no pending action, no filesystem change (§5) | PASS |
| S2c | Disabled delete → `operation_disabled`, file intact (§5) | PASS |
| S2d | HTTP disabled confirm → `403 operation_disabled` + `details.operation` (§7) | PASS |
| S2e | Disabled confirm consumes nothing; token stays usable (§7) | PASS |
| S2f | Re-enabled confirm succeeds over HTTP (§7) | PASS |
| S2g | `/chat` accepts the optional `settings` field (§7) | PASS |
| S2h | Confirm allowlist accepts `operation: "create"` → 200 (§7) | PASS |
| S3a | `/chat` applies both disabled settings for the conversation (§6.8) | PASS |
| S3b | New Chat resets both settings to defaults (§6.9) | PASS |
| S3c | New Chat clears pending confirmations (§6.9) | PASS |
| S4a | Settings disabled in the running conversation (§12) | PASS |
| S4b | Restart (fresh service) restores defaults; nothing persisted (§12) | PASS |
| S5a | Auto Apps markup, listener, and state completely absent (§6.8) | PASS |
| S5b | Create/delete toggles live (not disabled) and relabelled (§6.8) | PASS |
| S5c | Toggle state sent as `settings` with every `/chat` request (§6.8) | PASS |
| S5d | New Chat resets both toggles to defaults (§6.9) | PASS |
| S5e | Create card branch renders complete preview via `textContent` (§6.2) | PASS |

Automated modules (§2): `paths`, `workspace`, `preview`, `confirmations`, `service`, `settings`,
`rollback`, `http`, `cli`, `agent`, `web_static`, `parity` — all **OK** individually; full suite
`python -m unittest discover -s tests -v` — **212 tests, OK, 0 failures** (T090 record:
`/tmp/opencode/g0/t090_full_suite.txt`).

### 13.2 Blocked checks (same reason as T068)

**BLOCKED 2026-11-30:** the browser- and voice-only checks of §4 step 8 (voice), §6 steps 1–11
(browser DOM/RTL visual rendering, create-card appearance, double-click, refresh behavior,
`sessionStorage` inspection, live toggle clicks), and any live-model interactive CLI walk-through cannot
execute in this environment — no browser or automation packages, `/dev/snd` exposes only `timer` with no
`arecord`/`aplay`/`pactl`, and `PortAudio` is missing. The static/HTTP/service equivalents of these
checks (§6 assertions, S1–S5 above) pass here; complete the remaining checks only in an interactive
browser/audio environment.
