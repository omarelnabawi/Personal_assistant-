# Implementation Plan: Reliable Agent Tool Usage and Secure File Operations

**Feature identifier**: `001-secure-file-operations`
**Actual Git branch**: `fix/phase-0` (no branch was created, switched, or renamed by planning)
**Date**: 2026-10-21
**Revised**: 2026-10-22 — final product decisions Q-01…Q-06, backend preview/diff, legacy-read
restriction, and rollback-conflict protection integrated
**Revised**: 2026-11-21 — approved decisions Q-07…Q-11 integrated: create confirmation with
complete-content preview (reversing the no-confirmation create), session-scoped settings with
server-side permission enforcement, Auto Apps toggle removal, and explicit preservation of the
update/delete confirmation safety architecture
**Revised**: 2026-11-21 (Phase 0b) — sibling documents aligned with the same decisions:
`contracts/tool-contracts.md`, `contracts/http-confirmation-api.md`, `quickstart.md`, `research.md`
(Auto Apps decision superseded, history kept), and `data-model.md` (`FileOperationSettings`); tasks
T093–T095 added (documentation-only, completed)
**Spec**: [spec.md](./spec.md)
**Research**: [research.md](./research.md)
**Data model**: [data-model.md](./data-model.md)
**Contracts**: [contracts/](./contracts/)
**Quickstart**: [quickstart.md](./quickstart.md)

**Input**: Feature specification from `specs/001-secure-file-operations/spec.md`, including the
2026-10-21 clarification session and the 2026-10-22 final decisions and security hardening
requirements.

> **Branch note**: `/speckit.plan`'s `setup-plan.sh --json` reported `BRANCH=001-secure-file-operations`.
> That value is the feature-directory identifier produced by `.specify/feature.json`, not a Git branch.
> The repository is actually on `fix/phase-0` at `21e7dab`. Nothing in this plan requires or creates a
> feature branch.

---

## 1. Summary

Add four agent file tools — read, create, update, delete — that operate **only** inside
`src/data/assistant_files/`, with backend-enforced containment, no symlink following, atomic writes,
post-operation verification, and structured errors. The legacy broad `read_data_file` is removed and
replaced by the workspace-scoped read tool; no alternate read path may remain. **Creating a file,
updating an existing file, and deleting a file are never executed by a model tool call**: each creates a
backend-recorded **pending confirmation** that only a distinct web-UI click or typed CLI action can
consume. Confirmations are single-use, cancellable, bound to operation + exact path + active conversation +
target identity/content hash (or, for creation, confirmed target absence) + proposed-content hash +
preview digest, expire after five minutes, and are consumed atomically under a process-wide
file-operation lock.

Before replacing a file, the backend generates a bounded preview/diff from the exact current bytes and
exact proposed bytes; the user sees the operation, Arabic-labelled target path and expiry, full-replacement
warning, and preview. **Before a file is created, the backend issues a pending action carrying a preview of
the complete proposed content (untruncated, up to the 200,000-byte limit); nothing — not even parent
folders — is written before confirmation, and the backend revalidates target absence at execution time.**
Preview content is returned only to the client holding that confirmation token,
never to the model, other clients, or logs. If post-write verification fails, rollback restores the old
bytes only when the current target still matches the exact state produced by the failed write; otherwise
the newer/external content is preserved and a structured `rollback_conflict`/`rollback_failed` result is
returned. No failure path reports success.

No new third-party dependencies. The existing chat, summarization, memory, web-search, application-launch,
conversation-reset, and model-fallback behavior is preserved. The client-side HITL banner is replaced as an
authority mechanism; it becomes a renderer for backend-issued pending actions. **File-operation settings
(create/delete permission) are session-scoped, memory-only state enforced exclusively by the backend: a
disabled permission makes the backend reject the operation with `operation_disabled` before any filesystem
contact, settings reset on New Chat and on process restart, and nothing is persisted. The auto-write and
auto-delete controls become functional permission toggles that can only permit or refuse an operation —
they can never waive confirmation — and the Auto Apps toggle is removed from the UI entirely (no
enforcement is added in this phase).**

---

## 2. Technical Context

| Item | Value |
|---|---|
| Language / runtime | Python 3.14.7 available in the reference environment; project code uses `from __future__ import annotations` where needed and remains Python 3.10+ compatible |
| Web framework | FastAPI + Uvicorn (already present; no version pin in `src/requirements.txt`) |
| Agent stack | `langgraph==1.2.11`, `langchain-core==1.6.2`, `langchain-groq==1.1.3`, `langchain-google-genai==4.4.0` |
| Validation / models | `pydantic==2.13.5`, `pydantic-settings==2.15.0` |
| Storage | Local filesystem; managed text files under `src/data/assistant_files/`; in-memory pending-confirmation store |
| Testing | `unittest` (`python -m unittest discover -s tests -v`); FastAPI `TestClient` already used |
| Target platform | Linux / WSL2; single process, single local user, no authentication |
| Project type | Single project: Python backend + static web client + CLI |
| Performance | 200,000-byte read/write boundary; every operation and rejection under 2 seconds (SC-008); bounded preview generation |
| Scale | One active conversation, one process; bounded pending-confirmation store; bounded preview size |
| Workspace | `src/data/assistant_files/` (absent today; provisioned at runtime, never by widening access) |
| Preview bound | Unified diff for inputs up to 64 KiB / 2,000 lines; otherwise a bounded before/after excerpt; output capped at 16 KiB / 400 lines |
| Deployment | One Uvicorn process/worker; startup fails closed with a clear diagnostic when a known multi-worker configuration is detected. Detection covers the known signals in §5.10 and is best-effort, not exhaustive. |
| New dependencies | **None proposed** |

### Existing code that this plan touches

| File | Current role | Planned change |
|---|---|---|
| `src/tools/device_control.py` | `open_application`, flat `read_data_file` over all of `src/data/` | Keep application launcher unchanged; **delete** the broad read tool and its `DATA_DIR`/extension/size constants |
| `src/tools/file_operations.py` | does not exist | New LangChain tool definitions (read/create/update/delete); the only `read_data_file` implementation |
| `src/file_ops/` | does not exist | New secure service package: path validation, workspace primitives, previews, confirmations, errors |
| `src/file_ops/preview.py` | does not exist | Backend-generated bounded preview/diff and digest |
| `src/helper/concurrency.py` | does not exist | Detect known multi-worker configuration and fail closed with a clear diagnostic |
| `src/tools/__init__.py` | exports device tools | Export `FILE_OPERATION_TOOLS`; import `read_data_file` only from `file_operations.py` |
| `src/agent/graph.py` | builds tool list | Add file tools; flow unchanged (`START → summarize → call_model ⇄ tools → END`); no duplicate read tool |
| `src/agent/state.py` | `AgentState` | Unchanged |
| `src/core.py` | conversation orchestration, global state | Generate/rotate a conversation session id; provision workspace; add `ask_detailed()` and confirmation wrappers while preserving `ask()` |
| `src/server.py` | `/chat`, `/new_chat`, static mount | Add pending-actions/preview field to `/chat`; add confirmation GET/POST routes; run fail-closed concurrency check at startup |
| `src/app.py` | CLI loop | Render pending confirmations + safe preview and read an explicit, separate confirmation line |
| `src/web/app.js` | keyword-based fake HITL banner | Backend-driven confirmation card, safe text-only preview, sessionStorage recovery; neutralize auto-write/auto-delete bypass |
| `src/web/index.html` | banner + guardrail toggles | Add preview/metadata elements; disable and relabel non-bypass toggles |
| `src/web/style.css` | styles | Confirmation card, preview, disabled toggle, and error states |
| `src/prompt/system_prompt.py` | tool list and rules | Document workspace-only file tools, remove broad `data/` wording, confirmation protocol, no-false-success rule |
| `src/requirements.txt` | dependencies | Unchanged |
| `src/controllers/model_router.py` | fallback order | **Unchanged** |

---

## 3. Requirement provenance

### 3.1 Confirmed requirements (source of truth)

These come from the clarified specification and are not re-opened by this plan.

| ID | Confirmed requirement | Spec refs |
|---|---|---|
| C-01 | Create, read, update, delete text files only inside `src/data/assistant_files/`; all other `src/data/` content stays inaccessible, including through the legacy read tool | FR-001, FR-003, Clarifications |
| C-02 | Paths are workspace-relative, forward-slash only; absolute, drive-letter, UNC, and `..` paths rejected even if they would resolve inside | FR-002, FR-006 |
| C-03 | Backend enforces containment before and after each operation; prompts and tool descriptions are not controls | FR-004, FR-023 |
| C-04 | No symlink is followed, including internal and dangling links; workspace must be a real directory or the system fails closed | FR-005 |
| C-05 | Only regular files; `.txt`, `.md`, `.json`, `.csv`; 200,000-byte limit; strict UTF-8; binary rejected | FR-007–FR-011 |
| C-06 | ~~Create needs no confirmation~~ **SUPERSEDED 2026-11-21 (Q-07):** creation requires explicit user confirmation with a preview of the complete proposed content; no filesystem change before confirmation; single-use, session-bound; target-absence revalidated immediately before creation; create over an existing file still fails `already_exists` at request time and again at confirmation time | FR-012, FR-016–FR-018, Clarifications 2026-11-21 |
| C-07 | Update replaces the whole file only after explicit confirmation that shows the target and a backend-generated preview/diff; absent target fails `not_found` and creates nothing | FR-013, FR-017, Q-04 |
| C-08 | Delete removes exactly one regular file only after explicit confirmation; no folder or recursive deletion | FR-015 |
| C-09 | Confirmation is backend-recorded/validated, distinct from model output, bound to operation + exact path + session + target identity/content state + proposed-content digest + preview digest, single-use, cancellable, 5-minute expiry | FR-016–FR-018, FR-029, FR-031 |
| C-10 | Every result is structured; every error has a stable code, message, offending input, and corrective hint; success is reported only after verification; rollback never overwrites newer external content | FR-019–FR-022 |
| C-11 | Agent must use the right tool, must not claim an unverified outcome, must not silently retry denied operations, and must preserve existing behavior and fallback order | FR-025–FR-027, FR-030 |
| C-12 | Auto-write/auto-delete toggles are disabled/relabelled and cannot bypass destructive confirmation; a client-side banner alone is not confirmation | FR-032, FR-033, FR-017, Q-01 |
| C-13 | Web UI and CLI both reach the same backend rules; if the UI flow is not delivered, the CLI flow must meet the same standard | FR-030, FR-033, SC-012 |
| C-14 | Update confirmation includes a backend-generated, bounded preview/diff from the exact current and proposed content; the preview is bound by digest, safely rendered as text, visible only to the token holder, and never logged or sent to the model | Q-04, new preview security requirements |
| C-15 | Before restoring old bytes after a failed write, the backend verifies the target still matches the exact state produced by the failed operation; if it changed, the newer content is preserved and `rollback_conflict`/`rollback_failed` is returned | New rollback-protection requirement |
| C-16 | The legacy `read_data_file` is workspace-scoped only; tool descriptions, system prompt, registration, and tests must prove there is no alternate read path, while preserving `.txt/.md/.json/.csv` and the 200,000-byte limit | FR-001, FR-003, new read-restriction requirement |
| C-17 | The backend operates as one process/worker; startup fails closed with a clear diagnostic when a known multi-worker configuration is detected. Detection is best-effort across the documented signals and is not claimed exhaustive | FR-029, SC-013, Q-03 |
| C-18 | File-operation settings are session-scoped: they belong to the current conversation, reset on New Chat, reset on process restart, and are never persisted to files, databases, cookies, or browser storage | FR-034, SC-017, SC-018, Q-08 |
| C-19 | Disabling a permission makes the backend reject that operation (`operation_disabled`) before any filesystem change or pending-action creation; frontend-only control is insufficient; create and delete are enforced server-side; update always requires confirmation regardless of toggles; read needs no confirmation | FR-035, SC-016, Q-09 |
| C-20 | The Auto Apps toggle is removed from the UI entirely — not left cosmetic or non-functional — and no Auto Apps enforcement is built in this phase | FR-036, SC-019, Q-10 |
| C-21 | The existing update/delete confirmation safety architecture is preserved: session isolation, identity validation, digest validation, single-use atomic claims, expiry, cancellation, and stale-target rejection must not be weakened | FR-037, SC-020, Q-11 |

### 3.2 Technical decisions made by this plan

| ID | Decision | Rationale | Research |
|---|---|---|---|
| TD-01 | Destructive confirmation is a **two-phase protocol**: the tool only records a pending action; a dedicated backend endpoint/CLI call executes it | A model tool call can never be the confirmation. Avoids blocking a chat turn while waiting for a human | R-01 |
| TD-02 | Pending actions live in a process-local, lock-protected store; tokens are 256-bit `secrets.token_urlsafe(32)` values, stored only as SHA-256 digests | No new dependency, no on-disk secret, fail-closed on restart | R-02 |
| TD-03 | Session = server-generated conversation epoch UUID, rotated on `init()` and `new_conversation()`; rotation invalidates all pending actions | Matches the existing single global conversation without adding multi-tenant identity | R-03 |
| TD-04 | Confirmation tokens are delivered to the client **out of band** (HTTP response field / CLI return value), never in model-visible tool output or chat history | Prevents tokens from entering prompts, summaries, or long-term memory | R-01 |
| TD-05 | All mutating filesystem operations are serialized by one process-wide lock; validation, target-state check, atomic replacement/deletion, and confirmation consumption happen inside it | Trivial proof of single-use and at-most-one-success; file operations are infrequent and ≤200 KB | R-04 |
| TD-06 | Filesystem primitives use directory file descriptors (`dir_fd`), `O_NOFOLLOW`, `O_EXCL`, `os.link` for create, `os.rename` for replace, `os.unlink` for delete, plus `fstat` identity checks | Removes check-to-use path re-resolution and closes the common TOCTOU/symlink-swap window | R-05 |
| TD-07 | Writes go to a same-directory temp file, are fsynced, then linked (create) or renamed (update); read-back verifies bytes, size, and inode identity | Atomic outcome; no partially written target | R-06 |
| TD-08 | Update retains the pre-write bytes in memory and performs a **guarded** rollback: restore only if the current target still matches the exact dev/inode/size/mode/mtime/hash produced by the failed write; otherwise preserve current content and return `rollback_conflict`/`rollback_failed` | Satisfies "previous content remains intact" without overwriting a newer external edit | research R-06, R-16 |
| TD-09 | Error taxonomy is a closed enum of stable codes; tools return a JSON envelope and never raise for expected failures | Model- and test-friendly; no false success | R-07 |
| TD-10 | Pending actions are superseded per (session, operation, path); duplicate identical requests do not create ambiguous tokens | Prevents confirmation stacking and wrong-token selection | R-02 |
| TD-11 | The web UI drives a backend-issued card; `autoWrite`/`autoDelete` become **functional permission toggles** whose state is sent to the backend and enforced server-side (they may only permit/refuse operations, never waive confirmation); `autoApps` is **removed from the UI** | FR-032, FR-034–FR-036 and Q-01/Q-09/Q-10; superseded 2026-11-21 (earlier: toggles disabled/relabelled, autoApps kept) | R-08 |
| TD-12 | CLI confirmation is a separate typed prompt (`confirm` / `cancel`) that calls the backend directly and never becomes a chat message; spoken confirmation is never accepted | Distinct user action; satisfies FR-017/FR-033 and Q-02 | R-09 |
| TD-13 | No new third-party packages; stdlib (`os`, `stat`, `secrets`, `hashlib`, `threading`, `unicodedata`, `difflib`, `contextlib`) only | Avoids dependency and supply-chain cost | R-10 |
| TD-14 | `/chat` keeps its existing request/response contract; pending actions are added as a nullable field with `response_model_exclude_none=True` | Existing `test_server.py` asserts the exact `{"reply": "hello"}` body | R-11 |
| TD-15 | Workspace is provisioned by `core.init()`; if it exists but is a symlink or non-directory, operations fail closed with `workspace_unavailable` | Required by FR-005; `src/data/*` is git-ignored, so runtime provisioning is the reliable path | R-12 |
| TD-16 | Preview/diff is generated by the backend from the exact stored current bytes and exact proposed bytes, capped at 16 KiB / 400 lines, and bound by `preview_digest` = SHA-256 of canonical preview metadata + both content digests | Q-04 and the preview security requirements; no client/model-generated preview | research R-15 |
| TD-17 | The legacy broad `read_data_file` implementation and its `DATA_DIR` constants are deleted; only the workspace-scoped implementation is registered, documented, and tested, with the existing extension/size rules retained in the workspace validator | Removes the alternate read path and prompt/tool confusion | research R-14 |
| TD-18 | Startup detects known multi-worker configuration (`WEB_CONCURRENCY`, `UVICORN_WORKERS`, `GUNICORN_CMD_ARGS`, `--workers`) and **fails closed** with a clear diagnostic instead of serving with invalid confirmation guarantees; detection is best-effort and not claimed exhaustive | Q-03; the in-memory store cannot be made cross-process safely without new infrastructure | research R-17 |
| TD-19 | `sessionStorage` stores only the token and safe metadata, never preview content; refresh revalidates with `GET /confirmations/{id}`, respects expiry, and never reissues a lost/consumed token | Q-05; avoids duplicating file content in browser storage and avoids capability proliferation | research R-18 |
| TD-20 | Failed-create cleanup compares the target against the create's `WrittenState`; removes only a matching target, otherwise preserves current content and returns `rollback_conflict`/`rollback_failed` | Symmetric with TD-08; satisfies FR-022 failed-create cleanup | research R-06, R-16 |
| TD-21 | Creation reuses the existing two-phase confirmation machinery with `operation="create"`: `create_request()` stores the exact proposed bytes, issues a pending action whose preview is the **complete proposed content** (untruncated), and `confirm()` executes the existing atomic create only after revalidating target absence under the operation lock | One confirmation protocol for all three mutating operations; no new store, no new endpoint shapes; satisfies Q-07/FR-012/FR-017 | Q-07 |
| TD-22 | A memory-only `FileOpSettings` object (at minimum `allow_create`, `allow_delete`, defaults `true`) lives beside the conversation session; `/chat` carries an optional `settings` field (omitted ⇒ defaults, preserving request compatibility); the service enforces the flags **before** path validation touches the filesystem; reset hooks run on `new_conversation()`/`/new_chat` and process start | Satisfies Q-08/Q-09 with zero persistence and a single enforcement point shared by web, CLI, and API | Q-08, Q-09 |
| TD-23 | The Auto Apps toggle is deleted from `index.html`/`app.js`/`style.css` (and its static assertions updated); no Auto Apps permission code is added anywhere | Q-10: a dead control must not remain, and enforcement is explicitly out of scope | Q-10 |
| TD-24 | The create-confirmation and settings changes touch only `create`/`request`/`confirm` branches and add new code paths; the update/delete claim, binding, digest, session, and rollback logic is modified only by additive `operation=="create"` dispatch, with the full pre-existing safety suite retained as an unchanged regression gate | Q-11/FR-037: preservation is enforced by SC-020 (existing assertions must pass unmodified) | Q-11 |

### 3.3 Assumptions carried into design

| ID | Assumption | Source / status |
|---|---|---|
| A-01 | Allowed types are `.txt`, `.md`, `.json`, `.csv`; limit 200,000 bytes; UTF-8 text only | Spec default, unresolved question 1 |
| A-02 | All symlinks are rejected, including internal links; deletion is permanent with no trash/undo | Spec default, unresolved question 2 |
| A-03 | Confirmation binds to the shared active conversation, not an individual tab/client; multi-client isolation is out of scope | Spec default, unresolved question 3 |
| A-04 | Whole-file replacement only; no append, rename, move, copy, or directory tools | Spec |
| A-05 | Single-user, localhost-only deployment with no authentication; server remains bound to `127.0.0.1` | Audit E-01, D-01 |
| A-06 | One Uvicorn worker/process is the supported deployment. The in-memory confirmation store and locks are not cross-process; a known unsupported configuration is detected and startup fails closed with a clear diagnostic. Detection is best-effort and not exhaustive | Q-03 confirmed; see RK-13 |
| A-07 | Existing model fallback order is preserved exactly: `openai/gpt-oss-120b`, `qwen/qwen3.8-27b`, `openai/gpt-oss-20b`, then `gemini-3.1-flash-lite` | Handoff §4 |
| A-08 | The project constitution is the unedited Spec Kit template and therefore imposes no additional enforceable gates | Verified 2026-10-21 |
| A-09 | The workspace may be provisioned at startup; its absence is not a reason to fall back to `src/data/` | Spec; handoff §8 |
| A-10 | `src/data/*` is git-ignored, so no placeholder file is committed inside the workspace | `.gitignore` verified |
| A-11 | Preview output is capped at 16 KiB / 400 lines; inputs over 64 KiB or 2,000 lines use a bounded before/after excerpt instead of a full unified diff. Truncation never weakens the digest binding to the full content | Q-04, preview security requirements |
| A-12 | The web UI is Arabic and RTL; paths and diff bodies are rendered LTR as plain text. The CLI remains English-language for operational clarity but shows the same operation/path/expiry details | Q-06 confirmed |
| A-13 | The preview is visible only to the client that holds the confirmation token; the single-user localhost model means this is not per-tab isolation | Q-04, A-03 |
| A-14 | A preview may contain sensitive content that the user is about to replace; it is never logged, stored in `sessionStorage`, or sent to the model | Preview security requirements |
| A-15 | Settings defaults are `allow_create = true`, `allow_delete = true`; there is no `allow_update` toggle (update always requires confirmation) and no `allow_read` concept (read is never gated) | FR-035, Q-09 |
| A-16 | Create previews are complete-content previews (no 16 KiB/400-line truncation) because the approved decision requires the user to see the entire proposed content; the bound is the existing 200,000-byte file limit | FR-012, FR-017, Q-07 |
| A-17 | Settings are transported in the chat request rather than a separate endpoint so a single atomic request carries message + settings; the existing `{"message": ...}` request shape remains valid (settings optional) | TD-22 |

---

## 4. Constitution Check

*Gate evaluated before Phase 0 and re-evaluated after Phase 1 design.*

`.specify/memory/constitution.md` still contains `[PROJECT_NAME]`, `[PRINCIPLE_1_NAME]`,
`[GOVERNANCE_RULES]`, and `[CONSTITUTION_VERSION]` placeholders. It defines **no** enforceable
principles, so there is no constitutional gate to satisfy or violate. This plan does not edit the
constitution.

| Gate | Result | Notes |
|---|---|---|
| Library-first / standalone modules | PASS (advisory) | New logic is isolated in `src/file_ops/` with no imports from `core` or `server`, so it is unit-testable in a temp directory |
| CLI interface | PASS (advisory) | CLI gains an explicit confirmation prompt with machine-actionable outcomes |
| Test-first | PASS (advisory) | Tests are planned before implementation in `tasks.md`; `unittest` remains the runner |
| Integration testing | PASS (advisory) | HTTP, CLI, and agent-tool integration scenarios are defined in `quickstart.md` |
| Simplicity / YAGNI | PASS (advisory) | No new dependencies, no database, no background workers, no auth subsystem |

**Post-design re-check**: PASS. The design adds one package, one tool module, three HTTP routes, and
small UI/CLI changes. No principle is violated. No Complexity Tracking entries are required.

---

## 5. Architecture

### 5.1 Component view

```
┌────────────────────────── clients ──────────────────────────┐
│  Web UI (app.js)                    CLI (app.py)            │
│  - Arabic pending card + preview     - prints pending prompt │
│  - text-only preview rendering       - safe terminal preview │
│  - POST /confirmations/{id}/...      - calls core.confirm()  │
└───────────────┬─────────────────────────────┬───────────────┘
                │ HTTP (JSON, same origin)     │ direct call
┌───────────────▼─────────────────────────────▼───────────────┐
│ FastAPI server.py                                            │
│  POST /chat ──► core.ask() ──► LangGraph ──► tools           │
│  POST /new_chat ──► core.new_conversation() (rotates epoch)  │
│  GET  /confirmations/{id}                                    │
│  POST /confirmations/{id}/confirm | /cancel                  │
│  startup: fail-closed multi-worker check                     │
└───────────────┬──────────────────────────────────────────────┘
                │
┌───────────────▼──────────────────────────────────────────────┐
│ src/file_ops/                                                │
│  service.py       orchestration + verification + rollback    │
│  preview.py       bounded diff/excerpt + preview digest      │
│  paths.py         pure path validation/normalization         │
│  workspace.py     dir_fd / O_NOFOLLOW atomic primitives      │
│  confirmations.py pending store + atomic claim + TTL         │
│  session.py       conversation epoch registry                │
│  errors.py        codes, messages, hints, result envelopes   │
└───────────────┬──────────────────────────────────────────────┘
                │
        src/data/assistant_files/  (real directory only)
```

### 5.2 Module responsibilities

| Module | Responsibility |
|---|---|
| `src/file_ops/errors.py` | `ErrorCode` enum, `ToolError`, `OperationResult`, `ok()`/`fail()` constructors, hint table |
| `src/file_ops/paths.py` | `normalize_relative_path()`, extension/size/UTF-8/content checks; no filesystem access |
| `src/file_ops/preview.py` | `PreviewArtifact`, bounded unified diff/before-after excerpt, canonical `preview_digest`, control-character-safe display helper |
| `src/file_ops/workspace.py` | Workspace root validation/provisioning; component walk with `dir_fd`; secure read/create/replace/delete; `TargetIdentity`/`WrittenState` capture; read-back verification |
| `src/file_ops/confirmations.py` | `PendingAction`, `ConfirmationStore`, TTL clock, atomic claim, supersede, terminal-outcome cache |
| `src/file_ops/session.py` | `ConversationSessions.current()`, `.rotate()`; thread-safe epoch |
| `src/file_ops/service.py` | `FileOperationsService`: request read/create/update/delete, confirm, cancel; owns the global operation lock; guarded rollback |
| `src/tools/file_operations.py` | Pydantic input schemas + `@tool` wrappers `read_data_file`, `create_data_file`, `update_data_file`, `delete_data_file`; the only read implementation |
| `src/helper/concurrency.py` | `detect_unsupported_worker_config()`; fail-closed startup diagnostic for known multi-worker configuration |
| `src/file_ops/__init__.py` | Lazily-created default service bound to `src/data/assistant_files`; test factory |

Dependency direction is one-way: `tools → service → workspace/paths/preview/confirmations/session`.
`file_ops` must not import `core`, `server`, or `agent`. `core` may import `file_ops`.

### 5.3 Workspace and path pipeline

Every operation runs the same ordered pipeline **before any filesystem change**:

1. **Type and shape**: string, 1–1024 UTF-8 bytes, no NUL/control/format characters, no backslash,
   no leading `/`, no `//`, no drive prefix (`^[A-Za-z]:`), no UNC prefix.
2. **Segments**: split on `/`; reject empty, `.`, `..`; each segment ≤ 255 bytes; no trailing space or
   trailing dot; reject Windows reserved device names (`CON`, `PRN`, `AUX`, `NUL`, `COM1-9`, `LPT1-9`);
   require NFC Unicode normalization.
3. **Extension**: final segment suffix lowercased must be in `.txt/.md/.json/.csv`.
4. **Workspace**: `lstat` root; must exist, be a directory, not be a symlink; `realpath` it once and
   treat that as the anchor.
5. **Component walk**: open root with `O_RDONLY|O_DIRECTORY|O_CLOEXEC`; for each parent segment open with
   `O_NOFOLLOW|O_DIRECTORY` relative to the current fd. Any `ELOOP`/non-directory/symlink → structured
   rejection. For create only, missing parents are created with `os.mkdir(..., dir_fd=...)` then opened
   with `O_NOFOLLOW`; an `EEXIST` race is re-opened, never trusted.
6. **Final entry**: `os.stat(name, dir_fd=fd, follow_symlinks=False)`; symlink → `symlink_violation`;
   non-regular → `not_a_regular_file`; then open `O_RDONLY|O_NOFOLLOW` and require `fstat` dev/inode to
   match the `lstat` result.
7. **Identity capture** for pending destructive actions: `(st_dev, st_ino, st_size, st_mtime_ns, st_mode)` plus
   `sha256` of the exact bytes and the normalized path.
8. **Preview capture** (update only): build the bounded preview/diff from the exact current bytes and
   exact proposed bytes, and compute `preview_digest` over canonical preview metadata + both content
   digests.
9. **Operation-time revalidation** repeats steps 4–8 under the global operation lock, immediately before
   create/replace/delete, and compares the stored target identity/hash, proposed-content hash, and
   preview digest.

Absolute workspace paths are never required from the user or the model.

### 5.4 Atomic write, delete, verification, preview, and protected rollback

**Create (two-phase since 2026-11-21 — request then confirmed execution)**

*Phase A — `create_request()` (no filesystem change, not even parent folders):*
1. Validate path/type/size/content exactly as before (steps 1–6 of the path pipeline).
2. Preliminary `lstat` of the target: if it already exists → `already_exists` (nothing pending is created).
3. Build a **complete proposed-content preview** (the exact proposed bytes as display-safe text; no
   truncation, bounded only by the 200,000-byte limit) and `preview_digest` over canonical metadata +
   proposed-content SHA-256.
4. Create the `PendingAction(operation="create")` with a fresh 256-bit token; supersede older pendings
   for the same `(session, "create", path)`; record the turn-scoped pending view.
5. Return `{"status": "confirmation_required", "operation": "create", ...}` — **no token, no content, no
   success claim** in the model-visible envelope.

*Phase B — `confirm()` executes (under the global operation lock):*
1. Atomic single-use claim with path/operation/digest assertions, exactly as for update/delete.
2. **Revalidate the target does not exist** immediately before creation (`lstat`/`O_EXCL` authoritative);
   if it now exists → `already_exists` (or `confirmation_invalid` when the pending was created against a
   vanished target — the already-exists outcome wins and no existing file is touched). No pending state may
   cause an overwrite.
3. Execute the existing atomic create below, with read-back verification and guarded failed-create cleanup.

*Atomic create (existing primitive, unchanged):*
1. Authoritative non-existence check is `O_EXCL`/`link`, not the preliminary `lstat`.
2. Write bytes to `.tmp-<32 hex>` in the target directory with `O_CREAT|O_EXCL|O_WRONLY|O_NOFOLLOW`, mode
   `0600`; loop on short writes; `fsync`; close.
3. `os.link(tmp, target, src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False)` → atomic no-overwrite.
   `EEXIST` → `already_exists`; temp is unlinked in `finally`.
4. `fsync` the directory; read back through the target name with `O_NOFOLLOW`; require exact byte
   equality, expected size, and matching dev/inode.
5. If verification fails after the target was linked, compare the current target against the `WrittenState`
   captured for this create. Remove the target only if it still matches that exact state, then verify
   absence. If the target is missing, changed, replaced, or a symlink, preserve the current content and
   return `rollback_conflict`/`rollback_failed`; never report success.

**Update**
1. Require a claimed confirmation whose stored target identity/hash, proposed-content hash, and preview
   digest still match at operation time; otherwise `stale_target`/`confirmation_invalid` with no change.
2. Read the current bytes (bounded) and retain them in memory for guarded rollback.
3. Write and fsync a temp file in the same directory; copy the original permission bits with `fchmod`.
4. Capture `WrittenState` from the temp fd: `(st_dev, st_ino, st_size, st_mtime_ns, st_mode)` plus
   `sha256` of the exact intended bytes. `rename` preserves this inode.
5. `os.rename(tmp, target, src_dir_fd=fd, dst_dir_fd=fd)`; `rename` replaces the directory entry without
   following a symlink.
6. Verify by reopening with `O_NOFOLLOW` and comparing bytes, size, dev/inode, mode/type, and hash; also
   re-check the workspace anchor is still a real directory.
7. On verification failure, run the **guarded rollback** below. Return `verification_failed` with
   `details.rolled_back: true` only if the old bytes were restored and verified. If the target changed,
   return `rollback_conflict` and preserve the current content. Never return success.

**Guarded rollback (never overwrite a newer/external file)**
1. Re-open the current target through the same directory fd with `O_NOFOLLOW`; require a regular file.
2. Compare the observed state against `WrittenState`: `st_dev`, `st_ino`, `st_size`, `st_mode`
   (regular file/type), `st_mtime_ns`, and `sha256 == written_state.content_sha256`. The hash and inode are
   authoritative for content; mtime/mode are additional external-change guards.
3. If the target is missing → `rollback_conflict` (`reason: target_missing`); do not recreate it.
4. If the target is a symlink or non-regular file → `rollback_conflict` (`reason: target_type_changed`);
   do not touch it.
5. If inode, size, mode/type, mtime, or hash differs → `rollback_conflict`
   (`reason: content_changed|inode_changed|state_changed`); do not write. Include
   `expected_written_sha256`, `observed_sha256`, and `rolled_back: false` in `details`.
6. Only if all state matches, write the old bytes to a temp file, fsync, `rename` over the target, fsync
   the directory, and verify the restored bytes/size/hash. Return `verification_failed` with
   `rolled_back: true`.
7. If the restore itself fails or its read-back does not match, return `rollback_failed` with
   `rolled_back: false`, the observed state, and no success claim. Clean up temp files.
8. A concurrent external writer can race the check-and-rename window; `rename` is not a compare-and-swap.
   Under the process lock this is not reachable by another assistant request, but an external process can
   still win. The design minimizes the window, verifies after restore, and reports honestly. This
   limitation must be documented (see RK-28).

**Delete**
1. Require a claimed confirmation with matching target identity/hash.
2. Re-check `S_ISREG` via `lstat`; reject folders/symlinks/devices.
3. `os.unlink(name, dir_fd=fd)`; verify absence with `lstat` → `ENOENT`; `fsync` the directory.
4. Confirmation and operation occur under the same operation lock, so no other file mutation can
   interleave.

**Read**
- Validate path/type/size, open `O_NOFOLLOW`, check regular file, read at most 200,001 bytes, reject
  overflow, decode strictly as UTF-8 (reject NUL bytes as binary), return exact content and byte size.
  No partial content is returned on decode failure. This is the only read implementation; the legacy
  broad reader is deleted, not wrapped.

**Preview/diff generation** (`src/file_ops/preview.py`)
- Inputs are the exact current bytes already read for the pending action and the exact proposed bytes;
  both are validated as UTF-8 before generation.
- If the combined input is ≤ 64 KiB and ≤ 2,000 lines, generate a unified diff with 3 context lines using
  stdlib `difflib`; otherwise generate a bounded before/after excerpt (first 20 and last 10 lines of each
  side) and mark `truncated: true`.
- Cap the serialized preview at 16 KiB / 400 lines. Truncate on a line boundary, append an explicit
  truncation marker, and keep the full-content digests unchanged.
- `preview_digest = sha256(canonical JSON of {kind, text, truncated, old_sha256, new_sha256,
  old_size_bytes, new_size_bytes, replace_entire_file})`.
- The preview always states `replace_entire_file: true` and warns that content not shown is still
  replaced (and, for delete, removed). Delete confirmations expose metadata only (path, size, hash
  prefix), not file content.
- Raw preview text is never inserted as HTML. The web UI uses `textContent`; the CLI escapes C0/ESC
  control characters before printing so file content cannot inject terminal control sequences.
- **Create preview (Q-07)**: for `operation="create"` the preview `kind` is `create`, the text is the
  complete proposed content (never truncated), `old_size_bytes` is `null`/absent, `new_size_bytes` is the
  proposed size, `replace_entire_file` is `false`, and `preview_digest` binds the proposed-content
  SHA-256. It obeys the same token-scoped delivery, privacy, and rendering rules as update previews.
- Preview text is not logged, not placed in tool results, not sent to the model, and not stored in
  `sessionStorage`.

### 5.5 Confirmation protocol

**Phase A — request (inside the agent tool)**
1. The model calls `create_data_file`, `update_data_file`, or `delete_data_file`.
2. For update/delete, the service validates path/target/content and captures the target identity; for
   create, it validates path/content and confirms preliminary target absence — **no filesystem change,
   including parent folders**.
3. For update, the service reads the exact current bytes, validates the exact proposed bytes, builds the
   bounded preview/diff, and computes `preview_digest`. For create, it builds the complete proposed-content
   preview and computes `preview_digest` over the proposed-content digest (TD-21).
4. It creates a `PendingAction` with a fresh 256-bit token; only the SHA-256 token digest is stored.
5. Any older pending action for the same `(session, operation, path)` is marked `superseded`.
6. The tool returns a model-readable envelope:
   `{"status": "confirmation_required", "operation": "...", "path": "...", "message": "..."}`.
   **No token, no preview/content, no success claim.**
7. `core.ask()` records the tokens of actions created during this turn in a thread-local list.
8. `POST /chat` returns `pending_actions` (token, operation, path, warning, expiry, and—for update—the
   browser-renderable preview and `preview_digest`; for create—the complete-content preview and
   `preview_digest`) with `response_model_exclude_none=True`; the CLI
   receives the same list from `core.ask_detailed()`. The model never sees this projection.

**Phase B — decision (never a model call)**
- `POST /confirmations/{id}/confirm`, `POST /confirmations/{id}/cancel`, or the CLI's typed
  `confirm`/`cancel`.
- Optional body fields `path`, `operation`, and `preview_digest` are compared to the stored action; a
  mismatch returns `confirmation_invalid` (`reason: path_mismatch|operation_mismatch|preview_mismatch`)
  and **does not consume** the action.
- Claim is atomic: `pending → claimed` under the store lock. Only the winner proceeds.
- The claimed action is executed under the global operation lock; the session id, target identity/hash,
  proposed-content hash, and preview digest are re-checked inside that lock. Session rotation clears all
  pending actions and takes the same lock, so a confirm racing a new conversation either completes fully
  before rotation or is rejected.
- Terminal states (`done`, `cancelled`, `expired`, `stale_target`, `rollback_conflict`,
  `rollback_failed`, `failed`) are retained in a bounded cache for five minutes so a retry after a lost
  response returns `confirmation_already_used` plus the prior outcome instead of executing twice.

**Binding table**

| Bound field | Source | Checked at claim | Checked at execution |
|---|---|---|---|
| Operation (`create`/`update`/`delete`) | tool call | yes | yes |
| Workspace-relative path | normalized input | yes | yes |
| Session epoch | `ConversationSessions.current()` | yes | yes |
| Target dev/inode/size/mtime/mode | request-time `lstat` (update/delete) | — | yes |
| Target SHA-256 | request-time read (update/delete) | — | yes |
| Target absence | request-time non-existence (create) | — | yes (`O_EXCL`/`lstat`) |
| Proposed content SHA-256 | request-time content (update/create) | — | yes |
| Preview digest | canonical preview metadata + both content digests | optional client assertion | yes |
| Issued-at / expiry (300 s) | monotonic + wall clock | yes | yes |
| Single-use state | store transition | yes | — |

**Failure semantics**

| Condition | Code | File state |
|---|---|---|
| No pending action / bad token | `confirmation_invalid` | unchanged |
| Expired | `confirmation_expired` | unchanged |
| Already consumed | `confirmation_already_used` (+ prior outcome) | unchanged by this request |
| Path, operation, or preview-digest mismatch | `confirmation_invalid` (`reason`) | unchanged; action remains usable |
| Target content/inode changed, replaced, or removed | `stale_target`/`not_found` | unchanged (action terminal) |
| Target comes to exist before a create confirmation executes | `already_exists` | existing file untouched (pending terminal) |
| Operation disabled by session settings | `operation_disabled` | unchanged; no pending created |
| User cancels | `confirmation_cancelled` | unchanged |
| New conversation started | `confirmation_invalid` | unchanged; pending cleared |
| Verification failure, old bytes restored | `verification_failed` (`rolled_back: true`) | previous content restored and verified |
| Verification failure, target changed before rollback | `rollback_conflict` (`rolled_back: false`) | newer/external content preserved; never overwritten |
| Verification failure, guarded restore failed | `rollback_failed` (`rolled_back: false`) | current content preserved as best effort; no success claim |

### 5.6 Error model

Closed set of stable codes (full table in [contracts/errors.md](./contracts/errors.md)):

`invalid_path`, `outside_workspace`, `symlink_violation`, `unsupported_type`, `file_too_large`,
`invalid_content`, `not_found`, `already_exists`, `not_a_regular_file`, `permission_denied`,
`confirmation_required`, `confirmation_cancelled`, `confirmation_invalid`, `confirmation_expired`,
`confirmation_already_used`, `stale_target`, `verification_failed`, `rollback_conflict`,
`rollback_failed`, `workspace_unavailable`, `unsupported_platform`, `operation_failed`,
and (since 2026-11-21) `operation_disabled` for settings-based rejections (FR-035).

Every failure envelope includes `code`, `message`, `path` (when applicable), `hint`, and optional
`details`. `details` never contains file content, only digests/counts/booleans and stable reason codes.
Messages and hints are user-facing; internal exception text and absolute paths are logged server-side
only, never returned.

### 5.7 Agent integration

- `src/tools/file_operations.py` defines four tools with explicit Pydantic schemas
  (`model_config = ConfigDict(extra="forbid")`). The only exported `read_data_file` implementation is
  here and is workspace-scoped.
- `src/tools/device_control.py` retains `open_application` and its whitelist. Its broad `read_data_file`
  implementation, `DATA_DIR`, extension list, and size constant are **deleted**; nothing wraps the old
  implementation. `src/tools/__init__.py` imports `read_data_file` only from `file_operations.py`, so
  existing imports keep working with the new semantics.
- No alternate read path may remain: no second `read_data_file` definition, no generic file-read helper
  exposed as a tool, no `Path.read_text`/`open()` over `src/data` in tool modules outside the workspace
  primitives. The read tool docstring/description and system prompt must name the managed workspace and
  must not advertise broad `data/` access. This is enforced by registration, AST/static checks, and
  black-box path tests.
- `src/agent/graph.py` builds
  `get_search_tools(settings) + DEVICE_CONTROL_TOOLS + FILE_OPERATION_TOOLS`; the graph topology and
  recursion limit are unchanged, and the tool list contains exactly one read tool.
- `src/prompt/system_prompt.py` adds the file tools and these rules:
  - all four tools operate **only** in the managed workspace `src/data/assistant_files/`; do not claim
    access to `src/data/`, the user profile, chat logs, or any other folder;
  - paths are relative to the managed workspace and use forward slashes;
  - `create_data_file`/`update_data_file`/`delete_data_file` results of `confirmation_required` mean
    **not done**; relay `operation_disabled` as a settings refusal with the actionable next step (enable
    the permission) and never claim a confirmation card will appear after a failed request;
  - tell the user to confirm by clicking the card or typing at the CLI prompt; never treat spoken "yes"
    as confirmation, do not claim they already confirmed, and do not retry the same call in the same turn;
  - never claim a file outcome without a verified tool result.
- `src/controllers/model_router.py` is untouched, preserving the configured fallback order (A-07).

### 5.8 HTTP contract changes

| Route | Change |
|---|---|
| `POST /chat` | **Request** gains an optional `settings` field (`{allow_create, allow_delete}`; omitted ⇒ defaults — existing clients stay valid). **Response** may include `pending_actions` (update items include the bounded preview/diff and `preview_digest`; create items include the complete-content preview and `preview_digest`); omitted when empty to preserve the existing body |
| `POST /new_chat` | Rotates the conversation epoch, clears pending actions, **and resets session settings to defaults** (via `core.new_conversation`) |
| `GET /confirmations/{confirmation_id}` | Metadata plus preview for an unexpired pending action (page-refresh recovery); 404 when unknown/terminal/expired; never reissues a token |
| `POST /confirmations/{confirmation_id}/confirm` | Accepts optional `path`, `operation`, and `preview_digest` assertions; operation allowlist is `create`/`update`/`delete`; claims and executes; structured success or error |
| `POST /confirmations/{confirmation_id}/cancel` | Claims and cancels; target unchanged |

Confirmation responses set `Cache-Control: no-store`. No CORS is enabled; JSON-only bodies; the server
stays bound to `127.0.0.1`. The preview is returned only to the request/client holding the token and is
never included in `/chat.reply`, tool results, model context, or logs. A lost or consumed confirmation
is never automatically reissued; the user must request the operation again.

### 5.9 UI and CLI flow

**Web**
1. Remove the keyword-based pre-chat `triggerHitlPrompt()` gate. It currently blocks create requests and
   is not backend authority.
2. On `/chat` response, enqueue `pending_actions`; render one Arabic (RTL) card showing operation,
   workspace-relative path, destructive warning, expiry countdown, and—for update—old/new byte sizes,
   the explicit "استبدال الملف بالكامل" (replace the entire file) warning, and the backend preview;
   **for create—the complete proposed content preview and proposed byte size, with a create-specific
   title/description**.
3. Render preview text with `textContent` only (never `innerHTML`), inside a `<pre dir="ltr">` with
   `white-space: pre-wrap`; never interpret file content as HTML, Markdown, or executable markup. Show a
   truncation notice when `truncated` is true and never fetch more content to fill it.
4. Persist only `{token, operation, path, expires_at, preview_digest}` in `sessionStorage`; never persist
   preview content. On refresh, discard entries whose `expires_at <= now`, then call
   `GET /confirmations/{id}` to revalidate/re-render. If the GET is 404/expired, remove the entry and
   show "expired"; no token is reissued.
5. Confirm sends `{path, operation, preview_digest}` so the backend rejects a stale/changed preview. A
   `confirmation_invalid`/`preview_mismatch` response prevents execution and asks the user to re-request.
6. Buttons disable immediately; double-clicks hit `confirmation_already_used` and display the prior
   outcome. A lost confirm response is retried manually with the **same** token only.
7. `toggleAutoWrite` and `toggleAutoDelete` become **functional permission toggles**: their state is sent
   with every `/chat` request as `settings {allow_create, allow_delete}`; a disabled permission surfaces
   the backend's `operation_disabled` error as an assistant message. They can only permit or refuse an
   operation — they never waive confirmation for create/update/delete. **`toggleAutoApps` and its
   `permissions.autoApps` state are deleted entirely** (TD-23): no markup, no listener, no dead state.
   `newChatBtn` clears stored confirmations **and resets both toggles to defaults** (matching the
   backend's New Chat settings reset).
8. Voice-call mode surfaces the card and requires an on-screen click (or typed CLI confirmation in the
   terminal); the assistant says confirmation is required. Spoken "نعم"/"yes"/"confirm" is never treated
   as approval and cannot call the confirmation endpoint.
9. Show the returned structured outcome as a system/assistant message; never style a failure or
   `rollback_conflict` as success, and state that the newer content was preserved.

**CLI**
1. The text loop calls `core.ask_detailed()`; the existing `core.ask()` remains for compatibility.
2. If pending actions exist, print operation, path, warning, expiry, and—for update—the bounded preview;
   **for create—the complete proposed-content preview**. Escape C0/ESC control characters and ANSI
   sequences before printing so file content cannot inject terminal control codes; do not write preview
   content to history or logs.
3. Read a **separate** line. Only the exact tokens `confirm` or `cancel` (case-insensitive) count;
   anything else, EOF, or `KeyboardInterrupt` is treated as cancellation with an explicit "no change was
   made" message.
4. The decision calls `core.confirm_action(token, decision, preview_digest)` directly — it is never sent
   to the model and never appended to conversation history.
5. Voice input may create the request, but confirmation is typed; spoken approval is never accepted. This
   is documented in CLI help and the quickstart.
6. If a confirm response is lost, retrying with the same token returns `confirmation_already_used` plus the
   prior outcome. The CLI never requests or auto-generates a replacement token.

### 5.10 Provisioning and lifecycle

- `core.init()` calls `file_ops.ensure_workspace()`, which creates `src/data/assistant_files/` with
  `mkdir(parents=True, exist_ok=True)` **only if** the path is absent, then verifies it is a real
  directory (not a symlink). Failure raises a structured `workspace_unavailable` error; there is no
  fallback to `src/data/`.
- `core.init()` and `core.new_conversation()` rotate the session epoch; `new_conversation` clears pending
  actions and their tokens.
- Pending actions are in memory only. Process restart invalidates them (fail closed); users simply
  re-request the operation.
- **Session settings lifecycle (FR-034)**: `FileOpSettings` is in-memory state owned by the backend,
  keyed to the current conversation. `core.new_conversation()` (and `POST /new_chat`) resets it to
  defaults alongside the session rotation and pending-action clear. Process start initializes defaults.
  Nothing in this feature reads or writes a settings file, database, cookie, `localStorage`, or
  `sessionStorage` entry; enforcement reads only the backend's current value.
- At server startup, `src/helper/concurrency.py` inspects `WEB_CONCURRENCY`, `UVICORN_WORKERS`,
  `GUNICORN_CMD_ARGS`, and `sys.argv` for a worker count > 1 (including `--workers N`/`--workers=N` and
  `-w N`). If a multi-worker configuration is detected, startup **fails closed** with a clear diagnostic
  stating that in-memory single-use/session-bound confirmation guarantees require exactly one worker. It
  must not serve in that configuration and must not attempt cross-process locking. Detection is best-effort
  across these known signals; it is not claimed to be exhaustive for arbitrary process managers, container
  entrypoints, or wrapper scripts, and the diagnostic must say so.
- No application data outside the workspace is read or modified by the new code; memory files and sound
  folders keep their existing paths and behavior. The legacy broad read path is deleted.

---

## 6. Project structure

### 6.1 Planning artifacts

```text
specs/001-secure-file-operations/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── checklists/
│   └── requirements.md
└── contracts/
    ├── tool-contracts.md
    ├── http-confirmation-api.md
    ├── cli-confirmation.md
    └── errors.md
```

### 6.2 Source layout (single project)

```text
src/
├── agent/
│   ├── graph.py                  # add FILE_OPERATION_TOOLS
│   ├── nodes.py                  # unchanged
│   └── state.py                  # unchanged
├── controllers/
│   └── model_router.py           # unchanged (fallback order preserved)
├── file_ops/                     # NEW
│   ├── __init__.py               # default service + test factory
│   ├── confirmations.py          # pending store, TTL, atomic claim
│   ├── errors.py                 # codes, envelopes, hints
│   ├── paths.py                  # pure validation
│   ├── preview.py                # bounded diff/excerpt + preview digest
│   ├── service.py                # orchestration, locks, verification, guarded rollback
│   ├── session.py                # conversation epochs
│   └── workspace.py              # dir_fd/O_NOFOLLOW primitives + WrittenState
├── helper/
│   └── concurrency.py            # NEW: multi-worker detection/fail-closed
├── prompt/
│   └── system_prompt.py          # tool + confirmation rules
├── tools/
│   ├── __init__.py               # exports
│   ├── device_control.py         # open_application only (broad reader deleted)
│   └── file_operations.py        # NEW tool schemas/wrappers; only read_data_file
├── web/
│   ├── app.js                    # backend-driven card, safe preview, sessionStorage
│   ├── index.html                # card + disabled non-bypass toggles
│   └── style.css                 # card/preview states
├── app.py                        # CLI confirmation prompt + safe preview
├── core.py                       # session/workspace/ask_detailed
├── server.py                     # confirmation routes + fail-closed startup check
└── data/
    └── assistant_files/          # runtime-provisioned, git-ignored
tests/
├── test_file_ops_paths.py        # NEW
├── test_file_ops_workspace.py    # NEW
├── test_file_ops_preview.py      # NEW
├── test_file_ops_confirmations.py# NEW
├── test_file_ops_service.py      # NEW
├── test_file_ops_rollback.py     # NEW: race + failure injection
├── test_file_ops_http.py         # NEW
├── test_file_ops_cli.py          # NEW
├── test_file_ops_agent.py        # NEW: registration/read-bypass/prompt
├── test_file_ops_support.py      # NEW: shared fixtures/helpers
├── test_file_ops_web_static.py   # NEW: web asset safety assertions
└── (existing regression tests unchanged)
```

**Structure decision**: keep the existing single-project layout. New security logic is isolated in
`src/file_ops/`; LangChain wrappers stay in `src/tools/` to match the current tool pattern. No new
service, database, container, or frontend build system is introduced.

---

## 7. Testing strategy (to be expanded into tasks)

### 7.1 Unit and property-style tables (`unittest`, no new dependency)
- Path validator: accepted nested paths and Unicode; rejected `..`, absolute, drive, UNC, backslash,
  empty segment, `.`, NUL, C0/C1 controls, overlong segment, trailing space/dot, reserved device name,
  disallowed extension, non-NFC.
- Content: empty file, 199,999/200,000/200,001 bytes, multi-byte UTF-8, lone surrogate, invalid UTF-8
  bytes, NUL-containing content.
- Regression: no code path can turn a relative path into an absolute or parent path.

### 7.2 Filesystem security
- Symlink final target, symlink parent, dangling symlink, symlink to inside workspace → rejected; target
  untouched.
- Folder/device/FIFO target → `not_a_regular_file`.
- Simulated swap between validation and operation (monkeypatched hook) → safe rejection or safe
  replacement of the entry, never an outside write.
- Atomicity: injected write/fsync/verification failure → no partial target; previous content restored and
  verified when the target still matches the failed-write state; temp files cleaned up.
- Failed-create cleanup: injected post-link verification failure → the new target is removed only if it
  still matches the create's `WrittenState`; external replacement/removal/symlink → `rollback_conflict`/
  `rollback_failed` and the current state is preserved.
- Guarded rollback: fail verification, then externally overwrite/replace/remove/chmod the target before
  rollback → `rollback_conflict`, newer/current contents preserved, no restore write occurs; symlink
  substitution → `rollback_conflict` (`target_type_changed`); restore failure → `rollback_failed` with
  `rolled_back: false`; injected barrier/race between rollback check and rename → no false success and no
  silent claim that newer content was restored.
- Permission denied via `chmod`/mock → `permission_denied`; workspace missing/symlink →
  `workspace_unavailable`.
- Platform primitive failures (`dir_fd`, `O_NOFOLLOW`, `os.link`, `rename` semantics) → fail closed with
  `unsupported_platform`, never fall back to path-based reads/writes.

### 7.3 Confirmation lifecycle
- No confirmation → unchanged; confirm → exactly one file changed and verified; cancel → unchanged.
- Expired (injected clock), reused, double-clicked, wrong path, wrong operation, after `new_chat` →
  rejected; no change.
- Target edited/replaced/removed after request → `stale_target`/`not_found`; no change.
- Preview binding: `preview_digest` mismatch → `confirmation_invalid` (`preview_mismatch`) with no change;
  changed proposed content, target content, or a superseded action cannot reuse the old preview/token.
- Preview size/content: bounded output and truncation marker; old/new sizes and hashes correct; delete
  preview exposes no content; raw preview never appears in tool results, model messages, or logs.
- Concurrency: N threads confirm the same token → exactly one success, N−1 rejected; update and delete
  tokens cannot cross-consume; updates to two paths do not corrupt each other.
- Confirmation tokens never appear in tool result payloads or model-visible messages.

### 7.4 HTTP, UI, and CLI integration
- `/chat` compatibility: exact `{"reply": "hello"}` when no pending actions; added field only when
  present.
- Confirm/cancel/get routes: status codes and structured bodies; `Cache-Control: no-store`; GET never
  reissues a token; expired/consumed actions return no preview.
- Preview rendering: web uses `textContent` (no `innerHTML`), displays `replace_entire_file`, sizes,
  expiry, Arabic labels, and truncation; CLI escapes control characters.
- CLI: confirm, cancel, ambiguous input, EOF, double confirm, preview-digest assertion; direct backend
  call (no model call); lost-response retry uses the same token.
- Web/CLI produce identical decisions for the same pending action; `sessionStorage` reload respects
  expiry and never auto-reissues.

### 7.5 Agent, read-path, and regression
- Tool registration/schemas and system-prompt rules.
- Exactly one `read_data_file` exists, imported from `src/tools/file_operations.py`; no broad
  `DATA_DIR`/legacy constants remain in `device_control.py`.
- Black-box read bypass attempts: `local_user.json`, `users/...`, `chats_sounds/...`, `../../.env`,
  `src/server.py`, absolute/UNC paths → rejected with no content; workspace reads still work.
- Tool descriptions/docstrings and system prompt mention the managed workspace and no longer advertise
  the old `data/` folder; AST/static test finds no alternate tool file-read implementation.
- Scripted tool-selection scenarios for save/read/update/delete/search/app/general chat (fake model).
- Full existing suite: `python -m unittest discover -s tests -v`; must stay at 100%.
- Model fallback order untouched: no diff in `src/controllers/model_router.py`; configuration tests
  remain green.

### 7.6 Performance and deployment
- 200,000-byte create/read/update/delete and all rejection paths under 2 seconds on the reference
  environment (SC-008).
- Preview generation stays bounded for 200,000-byte inputs (diff guard + output cap).
- Startup fail-closed test: simulated `WEB_CONCURRENCY=2`, `UVICORN_WORKERS=2`,
  `GUNICORN_CMD_ARGS=--workers 2`, and argv `--workers N`/`--workers=N`/`-w N` cause startup to fail with
  the clear single-worker diagnostic; normal startup proceeds. Detection is best-effort, not exhaustive.

### 7.7 Session settings and create confirmation (added 2026-11-21)
- Settings defaults (`allow_create`/`allow_delete` = true); disabled create/delete → `operation_disabled`
  with zero filesystem change and **no pending action created**; enforcement identical over web, CLI, and
  direct service calls; settings never influence read or the update-confirmation requirement.
- Settings reset on `new_conversation()`/`POST /new_chat`; reset on process restart (fresh service);
  no settings file/DB/browser-storage artifact is created anywhere (assert workspace and `src/data/`
  unchanged after settings traffic).
- Create lifecycle: request → pending with **complete** proposed-content preview + digest; confirm →
  exactly one file, bytes equal the previewed content, parent folders created only at execution; cancel →
  no file, no folders; single-use, expiry (injected clock), wrong path/operation/digest, session rotation,
  concurrent confirm (one winner), target-appeared-before-confirm → `already_exists` with the existing
  file untouched.
- Frontend contract: `/chat` request with/without `settings` both valid; Auto Apps markup/listener/state
  fully absent; create card branch renders the complete preview via `textContent`.
- Preservation gate (SC-020): the entire pre-existing update/delete confirmation suite runs with
  **unmodified assertions** and must pass.

---

## 8. Complexity Tracking

No constitution violations and no unjustified complexity. The design intentionally uses one global
operation lock instead of per-path locking: file operations are infrequent, bounded, and the simpler
lock makes single-use and at-most-one-success trivially auditable.

| Decision | Simpler alternative rejected because |
|---|---|
| Two-phase confirmation store | Blocking a tool call on a UI event holds `agent_lock`, risks deadlock/timeouts, and makes "user action" inseparable from the agent turn |
| `dir_fd` + `O_NOFOLLOW` primitives | Re-resolving absolute paths leaves a check-to-use race and is hard to prove against symlink swaps |
| Process-local store | A database/file-backed store adds dependencies and secret-at-rest concerns for a five-minute, single-user capability |

---

## 9. Risks and unresolved questions

### 9.1 Risks

`RK-*` identifiers are plan risks; research decisions use the separate `R-*` sequence.

| ID | Risk | Impact | Mitigation / status |
|---|---|---|---|
| RK-13 | In-memory confirmations and locks are per process; multiple Uvicorn workers would break single-use and session binding | High if misconfigured | Run one worker; startup detection of known `WEB_CONCURRENCY`/`UVICORN_WORKERS`/`GUNICORN_CMD_ARGS`/`--workers` signals fails closed with a clear diagnostic; detection is best-effort, not exhaustive; documented in quickstart |
| RK-14 | No authentication or CSRF protection; any local process/web page that can reach the port could attempt confirmation | Medium (localhost) | Keep `127.0.0.1`; 256-bit unguessable token; JSON-only; no CORS; `no-store`; security model documented |
| RK-15 | Residual rename race: `renameat` has no compare-and-swap. A local attacker could swap the entry between identity check and rename | Low (local attacker already has FS access) | Operation lock + `dir_fd` + no-follow + post-op identity/byte verification; rename cannot follow a symlink outside the directory |
| RK-16 | DrvFs/WSL semantics for `dir_fd`, `O_NOFOLLOW`, `os.link`, and `st_mtime_ns` may differ from ext4 | Medium | Implementation must include a startup/self-test probe; fail closed with `unsupported_platform` if primitives are unavailable. /tmp probe on 2026-10-21 passed; `/mnt/h` still needs verification |
| RK-17 | `mtime_ns` granularity may be coarse on some filesystems; identity also includes inode/size/hash so a same-size same-time edit is still caught by hash | Low | Hash is authoritative; identity fields are defense in depth |
| RK-18 | A valid-UTF-8 binary payload (no NUL) can pass the text check | Low | Reject NUL and require strict UTF-8; document that MIME sniffing is intentionally out of scope |
| RK-19 | The model may still phrase a pending action as completed despite prompt rules | Medium | Tool envelope is explicit; system prompt forbids it; UI/CLI shows only backend results; scripted agent tests; model behavior can never change file state |
| RK-20 | Confirmation token loss on page refresh if `sessionStorage` is unavailable | Low | Revalidate from `sessionStorage`; otherwise the action expires in five minutes and the user re-requests; no token is reissued and no unsafe fallback exists |
| RK-21 | Large file content (up to 200 KB) returned to the model can consume context | Low/Medium | Existing behavior already returned content; size limit unchanged; no silent truncation |
| RK-22 | `src/data/assistant_files/` is git-ignored and absent in fresh checkouts | Low | Runtime provisioning on `core.init()`; tests use temp workspaces |
| RK-23 | Existing tests assert exact `/chat` JSON and mock `server.ask` | Medium | Preserve `ask(str) -> str`; add `pending_actions` with `exclude_none`; side-channel `take_pending_actions()`; no test edits needed for compatibility |
| RK-24 | Voice input could be mistaken for confirmation | Medium | Confirmation is a separate typed/on-screen action; spoken "yes" never confirms |
| RK-25 | Rollback after a verification failure could itself fail (disk full) or encounter a changed target | Medium | Guarded rollback verifies the exact `WrittenState` first; changed/missing/symlink target → `rollback_conflict` with newer content preserved; restore failure → `rollback_failed`; never success |
| RK-26 | Preview/diff exposes file content to the browser or terminal and could leak through logs, model context, other clients, or HTML injection | High if mishandled | Backend-only generation; token-scoped response; never in tool/model/log/history/sessionStorage; bounded size; `textContent` rendering; terminal escape filtering; no delete preview |
| RK-27 | Large or pathological inputs make diff generation expensive or the preview unreadable | Low/Medium | Diff guard (64 KiB/2,000 lines) falls back to bounded excerpts; 16 KiB/400-line output cap; 200,000-byte input limit; performance test |
| RK-28 | Rollback's check-then-rename is not a portable compare-and-swap; an external process can modify the target in the race window | Medium (local FS access already implies high privilege) | Process-wide operation lock closes assistant-side races; minimize window; verify after restore; return `rollback_conflict`/`rollback_failed`; document platform limitation honestly |
| RK-29 | A stale import/duplicate wrapper could leave a broad `read_data_file` path after refactoring | High if missed | Delete the old implementation/constants; single import source; AST/registration test; black-box bypass tests; prompt/description checks |
| RK-30 | Preview truncation could mislead the user into thinking the rest of the file is unchanged | Medium | Explicit `replace_entire_file: true`, old/new sizes, truncation marker, and warning that hidden content is still replaced/deleted |

### 9.2 Carried unresolved product questions (non-blocking defaults)

1. **File types and size** — default `.txt/.md/.json/.csv`, 200,000 bytes.
2. **Symlinks and recoverability** — default reject all symlinks, permanent deletion, no trash/undo.
3. **Multi-client confirmation scope** — default bind to the active conversation, no per-client
   isolation, rotation invalidates pending actions.

### 9.3 Final product decisions (confirmed 2026-10-22)

| ID | Decision | Incorporated as |
|---|---|---|
| Q-01 | Disable and relabel auto-write/auto-delete so they cannot bypass confirmation | TD-11, §5.9, C-12 |
| Q-02 | Voice operations require an on-screen click or typed confirmation; spoken confirmation alone is never sufficient | TD-12, §5.9, C-09/C-12 |
| Q-03 | Single-process/single-worker backend; detect known multi-worker configuration and fail closed with a clear diagnostic | TD-18, A-06, §5.10, RK-13, C-17 |
| Q-04 | Show a backend-generated preview/diff before replacing an existing file, with digest binding and safe rendering | TD-16, C-14, §5.4/§5.5/§5.9, RK-26/RK-27/RK-30 |
| Q-05 | Use `sessionStorage` for refresh recovery, respect expiry, never automatically reissue a lost token | TD-19, C-09, §5.8/§5.9, RK-20 |
| Q-06 | Keep Arabic UI style and show operation, target path, and expiry details | A-12, §5.9, C-14 |

### 9.3b Approved decisions (confirmed 2026-11-21)

| ID | Decision | Incorporated as |
|---|---|---|
| Q-07 | File creation requires explicit user confirmation with a preview of the complete proposed content; no filesystem change before confirmation; single-use, session-bound; target absence revalidated immediately before creation | FR-012, FR-016–FR-018, C-06 (superseded), TD-21, §5.4/§5.5, SC-014/SC-015, amendment D below |
| Q-08 | Settings are session-scoped: current conversation only; reset on New Chat; reset on process restart; never persisted | FR-034, C-18, TD-22, §5.10, SC-017/SC-018 |
| Q-09 | Disabling a permission makes the backend reject the operation server-side (`operation_disabled`); frontend-only control insufficient; create/delete enforced server-side; update always confirmed regardless of toggles; read never confirmed | FR-035, C-19, TD-22, §5.6/§5.8, SC-016 |
| Q-10 | Auto Apps toggle removed from scope and from the UI — not cosmetic, not expanded into enforcement | FR-036, C-20, TD-23, §5.9, SC-019 |
| Q-11 | Preserve the existing update/delete confirmation architecture and all its safety guarantees | FR-037, C-21, TD-24, §7.7 preservation gate, SC-020 |

No decision remains open for approval; remaining items in §9.2 are product defaults that do not block
planning. *(Q-07…Q-11 close the 2026-11-21 owner review; no further approval question is pending for this
alignment work.)*

### 9.4 Specification amendments (applied 2026-10-22)

`spec.md` has been updated to incorporate the amendments below. The text reflects the applied
requirements; no requirement was weakened.

**A. FR-022 and US4 scenario 6 (applied — guarded rollback and failed-create cleanup)**

Original FR-022:

> A failed create or update MUST leave no partial file and MUST leave any previous file content unchanged.
> Failed operations must not be represented to the user as completed.

Applied replacement:

> A failed create or update MUST leave no partial file. If the target still matches the exact state
> produced by the failed operation, the system MUST restore and verify the previous file content; for a
> create, this means removing the newly created target only when it still matches the exact state produced
> by that create. If the target was modified, replaced, removed, or replaced by a symlink after the failed
> write, the system MUST NOT overwrite or delete that newer or externally modified content; it MUST
> preserve the current target and return a structured rollback-conflict/failure result. Failed operations
> must not be represented as completed.

Original US4 scenario 6:

> **Given** a simulated post-write verification mismatch, **When** the write completes, **Then** the
> response reports a verification failure, does not claim success, and the previous file content remains
> intact.

Applied replacement:

> **Given** a simulated post-write verification mismatch, **When** the write completes, **Then** the
> response reports a verification failure, does not claim success, and either restores and verifies the
> previous content or, if the target changed after the failed write, preserves the newer content and
> reports a structured rollback conflict.

**B. FR-017 preview/privacy clause (applied — Q-04 is a new normative requirement)**

Original FR-017 did not require a preview. Applied addition:

> For updates, the confirmation request MUST include a backend-generated, bounded preview/diff produced
> from the exact current target bytes and the exact proposed replacement bytes. The preview output MUST be
> capped at 16 KiB and 400 lines, whichever is reached first. Inputs exceeding 64 KiB or 2,000 lines MUST
> use a bounded before/after excerpt instead of a full unified diff; truncation MUST NOT weaken the digest
> binding to the full content. The confirmation MUST be bound to that preview and to both content digests.
> The preview MUST be returned only to the client presenting the confirmation capability and MUST NOT be
> included in model-visible tool output, model-visible messages, logs, conversation history, or
> `sessionStorage`. It MUST be rendered as non-executable text that cannot be interpreted as HTML or
> executable markup.

**C. FR-029 single-worker fail-closed clause (applied — post-analysis resolution A1)**

Applied addition:

> The backend MUST operate as a single process/worker. If startup detects a known multi-worker
> configuration, it MUST fail closed with a clear diagnostic instead of serving with invalid confirmation
> guarantees; detection is best-effort and MUST NOT be represented as exhaustive.

No spec change is required for the legacy-read restriction: FR-001/FR-003 already require workspace-only
access and forbid `data/users/`, `data/chats_sounds/`, source, configuration, and other locations. The plan
implements the removal of the alternate read path. FR-020's error list says "at least", so the added
`rollback_conflict`/`rollback_failed` codes are compatible; listing them in FR-020 is optional.

Post-analysis A2/A3 resolutions: the plan test layout now includes `tests/test_file_ops_support.py` and
`tests/test_file_ops_web_static.py`; task T063 is a targeted regression check and T067 is the single final
full-suite gate.

**D. Create confirmation reversal (applied 2026-11-21 — approved decisions Q-07…Q-11)**

Original FR-012:

> A create operation MUST create exactly one new file and MUST NOT require confirmation. If the target
> already exists, it MUST return an already-exists error and MUST NOT change the existing file.

Applied replacement (spec.md FR-012): creation MUST require explicit user confirmation with a preview of
the complete proposed content; the request phase MUST NOT modify the filesystem (including parent
folders); confirmation is single-use and session-bound; target absence is revalidated immediately before
creation; the already-exists rule is retained at request time and re-checked at confirmation time. The
2026-10-21 clarification answer "Creating a new file needs no extra confirmation" is marked superseded in
`spec.md` and retained only as history. FR-016, FR-017, FR-018, FR-025, FR-031, the US1/US5 scenarios,
the Confirmation-model and Update-semantics assumptions, and this plan's summary/§5.4/§5.5 were amended
to match. New FR-034…FR-037, SC-014…SC-020, C-18…C-21, TD-21…TD-24, and Q-07…Q-11 record the settings,
enforcement, Auto Apps removal, and preservation decisions. Existing update/delete requirements were not
weakened.

---

## 10. Phase plan

### Phase 0 — Research (complete)
`research.md` records decisions R-01…R-18 with rationale and rejected alternatives, including the
two-phase confirmation protocol, TOCTOU-safe primitives, atomic-write strategy, guarded rollback,
preview/diff security, single read path, error taxonomy, session model, UI/CLI authority, concurrency
warning, and dependency policy.

### Phase 1 — Design and contracts (complete)
- `data-model.md`: entities, fields, invariants, state machine, validation rules.
- `contracts/tool-contracts.md`: tool schemas and result envelopes.
- `contracts/http-confirmation-api.md`: endpoints, payloads, status/error mapping.
- `contracts/cli-confirmation.md`: prompt grammar and outcomes.
- `contracts/errors.md`: closed error-code table.
- `quickstart.md`: runnable validation scenarios.

### Phase 2 — Tasks (complete)
`/speckit.tasks` produced `tasks.md`. `/speckit.analyze` completed; implementation remains out of scope.

### Phase 3 — Alignment implementation (approved 2026-11-21; authorization pending)

Execution order for the approved decisions; tasks live in `tasks.md` Phase 9 (T073+). Documentation for
this phase is complete; **no implementation has started and none is authorized yet**.

1. **Session settings** — in-memory `FileOpSettings` beside the conversation session; defaults
   `allow_create`/`allow_delete = true`; reset on `new_conversation()` and process start; zero
   persistence (TD-22, FR-034, SC-017/SC-018).
2. **Create confirmation lifecycle** — `create_request()` + `operation="create"` confirm branch with
   complete-content preview, target-absence revalidation, single-use/session/digest binding; no filesystem
   change (including parent folders) before confirmation (TD-21, FR-012/FR-016–FR-018, SC-014/SC-015).
3. **Backend enforcement and API integration** — service-level permission gate returning
   `operation_disabled` before any filesystem contact or pending creation; optional `settings` field on
   `POST /chat`; confirm-operation allowlist extended to `create`; `/new_chat` resets settings (TD-22,
   FR-035, SC-016).
4. **Frontend integration** — functional create/delete permission toggles sent with `/chat`; backend
   error surfacing; Auto Apps markup/listener/state deleted; create confirmation card branch with the
   complete-content preview via `textContent`; New Chat resets toggles (TD-23, FR-036, SC-019).
5. **CLI and prompt consistency** — CLI prints the complete create preview and relays
   `operation_disabled`; system prompt documents create-confirmation and settings-refusal semantics and
   forbids promising a confirmation card after a failed request (FR-025/FR-026).
6. **Automated tests** — new settings/create suites plus updates to superseded assertions (see tasks.md
   Phase 9); tests written to fail before implementation.
7. **Regression and acceptance** — full-suite gate with the pre-existing update/delete safety suite
   unmodified (SC-020), quickstart scenarios extended with create confirm/cancel and settings checks,
   traceability re-audit for FR-034…FR-037/SC-014…SC-020.
8. **Sibling-document alignment (documentation-only; approved and completed 2026-11-21 — Phase 0b,
   tasks T093–T095)** — `contracts/tool-contracts.md` now specifies the two-phase create contract
   (full-content preview and explicit confirmation before **any** filesystem change, including
   parent-directory creation; target-absence revalidation; `operation_disabled`); `contracts/
   http-confirmation-api.md` covers `create`/`update`/`delete` in one allowlist and one lifecycle,
   plus the optional `/chat` `settings` field and settings reset on `/new_chat`; `quickstart.md`
   tests create preview/confirm/cancel/rejection-of-unconfirmed execution and the settings scenarios;
   `research.md` marks the R-08 `autoApps` clause superseded by Q-10 with the historical text kept;
   `data-model.md` gains `FileOperationSettings` (New Chat + process-restart reset, never persisted)
   and the create confirmation lifecycle. Documentation only — no implementation.

---

## 11. Review checklist

- [x] Spec and checklist re-read; handoff verified against the repository
- [x] No branch switch, reset, stash, revert, or history change
- [x] No application code, tests, dependencies, or configuration modified
- [x] Confirmed requirements, technical decisions, assumptions, and risks separated
- [x] Workspace boundary, symlink policy, traversal, and TOCTOU addressed
- [x] Update/delete confirmation is backend-authoritative, bound, single-use, cancellable, 5-minute
- [x] Concurrency and stale-target behavior specified
- [x] Atomic writes, guard-protected rollback, post-operation verification, and structured errors specified
- [x] Legacy broad `read_data_file` removed; single workspace-scoped path, prompt/description/test coverage specified
- [x] Update preview/diff generated from exact content, bounded, digest-bound, safely rendered, and privacy-scoped
- [x] Rollback and failed-create cleanup preserve newer/external content and report `rollback_conflict`/`rollback_failed`
- [x] Single-worker constraint enforced by fail-closed startup; detection best-effort; no silent multi-process claim
- [x] Final decisions Q-01…Q-06 incorporated; no open approval question
- [x] Required spec amendments applied to `spec.md` (FR-017 preview bounds/privacy, FR-022 failed-create cleanup, FR-029 fail-closed workers, US4 scenario 6)
- [x] Web UI and CLI both covered; client-side banner explicitly rejected as authority
- [x] Existing behavior and model fallback preserved
- [x] No new third-party dependencies
- [x] User authorized `/speckit.tasks`; implementation still requires separate authorization
- [x] `/speckit.analyze` findings reviewed
- [x] **2026-11-21 alignment:** approved decisions Q-07…Q-11 incorporated into `spec.md` and this plan;
      FR-012 reversed with amendment D preserving the original text as history
- [x] Create confirmation specified end-to-end (request → complete-content preview → single-use
      confirm with target-absence revalidation → verified create; cancel leaves nothing)
- [x] Session-scoped settings specified (New Chat reset, restart reset, zero persistence) with
      server-side `operation_disabled` enforcement and no confirmation bypass
- [x] Auto Apps toggle removal specified; no enforcement scope creep
- [x] Update/delete safety preservation recorded as FR-037/SC-020 with an unchanged-assertion
      regression gate
- [x] New requirements mapped to tasks and tests in `tasks.md` (FR-034…FR-037, SC-014…SC-020)
- [x] **2026-11-21 Phase 0b:** sibling documents aligned with the approved decisions —
      `contracts/tool-contracts.md` (two-phase create: full-content preview, no filesystem change
      including parent folders before confirmation), `contracts/http-confirmation-api.md`
      (create/update/delete allowlist and lifecycle), `quickstart.md` (create preview/confirm/cancel/
      reject-unconfirmed scenarios), `research.md` (Auto Apps decision superseded, history preserved),
      `data-model.md` (`FileOperationSettings` with session lifecycle); tasks T093–T095 added with
      scope and acceptance conditions; `checklists/requirements.md` untouched; documentation only

**Planning status**: ALIGNMENT DOCUMENTATION COMPLETE — spec, plan, tasks, and the sibling contracts/
quickstart/research/data-model documents are updated for the approved 2026-11-21 decisions; stop before
implementation. Implementation of Phase 3 (tasks.md Phase 9, sub-phases 1–7) requires separate owner
authorization.
