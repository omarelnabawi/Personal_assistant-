# Data Model: Secure File Operations

**Feature**: `001-secure-file-operations`
**Date**: 2026-10-21
**Revised**: 2026-10-22 — preview/diff, guarded create/update failure cleanup, and single-read-path entities added
**Revised**: 2026-11-21 — `FileOperationSettings` entity added (session-scoped, never persisted);
create joins the confirmation lifecycle (`PendingAction`, `PreviewArtifact.kind: create`,
`PendingActionView`); `operation_disabled` added (decisions Q-07…Q-09)
**Related**: [plan.md](./plan.md), [spec.md](./spec.md), [contracts/](./contracts/)

All entities are in-memory Python objects unless stated otherwise. Files on disk are the only durable
state. No new database, table, migration, or external service is introduced. `FileOperationSettings` is
session-scoped memory-only state and is never persisted (FR-034).

---

## 1. Entity overview

```
ConversationSession 1 ─── * PendingAction
                              │
                              ├── TargetIdentity (update/delete only)
                              ├── ProposedContent (update/create)
                              └── PreviewArtifact (update/create; create = complete content)

ConversationSession 1 ─── 1 FileOperationSettings   (session-scoped, memory-only, never persisted)

FileOperationRequest ──► FileOperationsService ──► FileOperationResult
                                   │
                                   ├── WrittenState (create/update failure, execution-time)
                                   └── ToolError (failure branch)

ManagedWorkspace (singleton root)
```

For `operation="create"` there is **no** `TargetIdentity`: the binding is the confirmed absence of the
target at request time, revalidated under the operation lock immediately before execution.

---

## 2. ManagedWorkspace

**Purpose**: The single permitted root for all agent file access.

| Field | Type | Rules |
|---|---|---|
| `root_path` | `pathlib.Path` | Default `src/data/assistant_files`; may be injected in tests |
| `resolved_path` | `pathlib.Path` | `realpath(root_path)`; computed at validation time |
| `exists` | `bool` | Created by `ensure_workspace()` only when absent |
| `is_real_directory` | `bool` | `lstat` says directory and not symlink |

**Invariants**
- `root_path` must not be a symlink, even if it resolves to a directory.
- `root_path` may not be created through a symlinked parent that escapes the project data directory;
  implementation validates the parent chain before creating.
- No fallback to `src/data/`, the repository root, the home directory, or a temp directory.
- The workspace is the **only** file-access root for agent tools. The legacy broad `read_data_file`
  implementation and its `src/data/` root are deleted; there is no second read path.
- `src/data/*` is git-ignored; the directory is created at runtime by `core.init()`.

**Failure**: `workspace_unavailable` when missing and uncreatable, not a directory, a symlink, or not
writable.

---

## 3. ConversationSession

**Purpose**: The "session" to which file-operation confirmations (create, update, delete) are bound.

| Field | Type | Rules |
|---|---|---|
| `session_id` | `str` (UUID4 hex) | Server-generated; never accepted from a client |
| `started_at` | `float` (epoch seconds) | Informational |
| `generation` | `int` | Monotonic; increments on rotation |

**Lifecycle**
- Created when `core.init()` runs (first turn or explicit CLI start).
- Rotated by `core.new_conversation()` and `/new_chat`.
- Rotation clears all `PendingAction` records for the previous session.
- Rotation also resets the session's `FileOperationSettings` to defaults (see §3b); a process restart
  re-initializes both.
- Process restart creates a new session; old in-memory actions are gone.

**Invariants**
- A confirmation is valid only if `action.session_id == sessions.current()`.
- No client-supplied session id is trusted for authorization.

---

## 3b. FileOperationSettings

**Purpose**: Session-scoped, backend-enforced permission toggles for file operations (FR-034, FR-035).

| Field | Type | Rules |
|---|---|---|
| `allow_create` | `bool` | Default `true`; when `false`, create requests fail with `operation_disabled` |
| `allow_delete` | `bool` | Default `true`; when `false`, delete requests fail with `operation_disabled` |

**Lifecycle**
- Initialized with defaults when the process/service starts — an application restart therefore always
  begins with settings at defaults (SC-018).
- Reset to defaults by `core.new_conversation()` and `POST /new_chat`, alongside session rotation and
  pending-action clearing (SC-017).
- Lives in memory beside the conversation session. It is never written to files, databases, cookies,
  `localStorage`, or `sessionStorage` (FR-034).
- Arrives at the backend only via the optional `settings` field of `POST /chat`; the backend's current
  value is authoritative for every request over web, CLI, and direct API (FR-035).

**Invariants**
- Enforcement happens in the service **before** any filesystem access and before any pending action is
  created: a disabled operation returns `operation_disabled`, creates no card/prompt, and changes
  nothing (SC-016).
- Settings can only permit or refuse an operation; they never substitute for confirmation. Update always
  requires confirmation regardless of toggles; read requires no confirmation and is not gated.
- There is deliberately no `allow_update` and no `allow_read` field (plan A-15).
- No Auto Apps concept exists in this entity: it was removed from scope (FR-036).
- Two conversations cannot observe each other's settings; no client can set a value the backend did not
  receive on its own request.

---

## 4. FileOperationRequest

**Purpose**: The normalized input to the service; also the tool arguments.

| Field | Type | Required | Validation |
|---|---|---|---|
| `operation` | enum `read`, `create`, `update`, `delete` | yes | Must match the invoked tool; not user-supplied free text |
| `path` | `str` | yes | Workspace-relative, forward slashes, 1–1024 UTF-8 bytes |
| `content` | `str \| None` | create/update only | UTF-8, ≤200,000 encoded bytes, no NUL |
| `confirmation_id` | `str \| None` | no | Never accepted by tools; only by confirmation endpoints/CLI |

**Derived fields**
- `normalized_path` — result of `normalize_relative_path()`.
- `extension` — lowercased suffix; must be in `ALLOWED_EXTENSIONS`.
- `content_bytes` — `content.encode("utf-8")`; rejects lone surrogates.
- `content_sha256` — hex digest, for binding and verification.

**Invariants**
- `path` is never resolved against the current working directory.
- `path` never contains an absolute component; the workspace is the only base.
- The model cannot pass a confirmation token through a tool argument.
- Session settings are checked before validation reaches the filesystem; a disabled operation fails with
  `operation_disabled` and performs no filesystem access (FR-035).

---

## 5. TargetIdentity

**Purpose**: Bind a pending update/delete action to the exact file state observed at request time.
Create actions carry no `TargetIdentity`; their binding is confirmed target absence (§3b, §6).

| Field | Type | Source |
|---|---|---|
| `path` | `str` | Normalized workspace-relative path |
| `st_dev` | `int` | `os.stat(..., follow_symlinks=False)` |
| `st_ino` | `int` | Same |
| `st_size` | `int` | Same; must be ≤200,000 |
| `st_mtime_ns` | `int` | Same; best-effort, not the sole check |
| `st_mode` | `int` | Same; `S_ISREG` required |
| `content_sha256` | `str` (64 hex) | Exact bytes read through `O_NOFOLLOW` |
| `file_type` | `"regular"` | `S_ISREG` required |

**Invariants**
- Captured only after path/workspace validation.
- Re-captured and compared under the operation lock immediately before update/delete.
- Any mismatch → `stale_target`; no change.

**Notes**
- `st_mtime_ns` may be coarse on some filesystems; `sha256` is authoritative.
- A hard link to the same inode is considered the same target state; the path binding still restricts the
  operated entry. Hard-link creation is outside the agent's capabilities.

---

## 6. PendingAction

**Purpose**: A backend-recorded request awaiting an explicit user decision.

| Field | Type | Rules |
|---|---|---|
| `token_hash` | `str` (64 hex) | `sha256(token)`; plaintext token is never stored |
| `session_id` | `str` | Current conversation epoch at creation |
| `operation` | enum `create`, `update`, `delete` | All confirmation-gated operations (Q-07) |
| `path` | `str` | Normalized workspace-relative path |
| `target` | `TargetIdentity \| None` | update/delete only; for create it is `None` — the binding is confirmed target absence at request time, revalidated immediately before execution |
| `new_content_sha256` | `str \| None` | update/create; hash of proposed bytes |
| `new_content_size` | `int \| None` | update/create; bytes |
| `new_content` | `bytes \| None` | update/create; held in memory, never returned to the model |
| `preview` | `PreviewArtifact \| None` | update/create; bounded diff/excerpt (update) or complete proposed content (create) |
| `preview_digest` | `str \| None` | update/create; binds the exact preview metadata/content digests |
| `created_at` | `float` | Wall clock; used for expiry reporting |
| `expires_at` | `float` | `created_at + 300` seconds |
| `state` | enum | See state machine |
| `claimed_at` | `float \| None` | When `pending → claimed` |
| `terminal_at` | `float \| None` | When a terminal state was reached |
| `outcome` | `FileOperationResult \| None` | Recorded for lost-response reconciliation |
| `superseded_by` | `str \| None` | Token hash of the replacing action, if any |
| `written_state` | `WrittenState \| None` | Create/update execution; captured for guarded cleanup/rollback |

**Bounds**
- Maximum 8 pending actions per session.
- Maximum 128 terminal records retained; oldest purged first.
- Purge expired pending actions on access and on new action creation.

**State machine**

```
                 request
                    │
                    ▼
                ┌────────┐   cancel    ┌───────────┐
                │pending │────────────►│ cancelled │
                └───┬────┘             └───────────┘
        supersede   │  claim
        ┌───────────┘    │
        ▼                ▼
 ┌────────────┐    ┌──────────┐
 │ superseded │    │ claimed  │
 └────────────┘    └────┬─────┘
                        │ execute
          ┌─────────────┼──────────────┬──────────────┬──────────────────┐
          ▼             ▼              ▼              ▼                  ▼
      ┌──────┐   ┌────────────┐  ┌──────────┐  ┌──────────────────┐  ┌───────────────┐
      │ done │   │stale_target│  │  failed  │  │ rollback_conflict│  │ rollback_failed│
      └──────┘   └────────────┘  └──────────┘  └──────────────────┘  └───────────────┘
```

`verification_failed` is normally a `failed` outcome with `details.rolled_back: true`. If cleanup or
rollback itself cannot safely proceed, the action enters the dedicated terminal state `rollback_conflict`
(target changed/missing/type changed; current content preserved) or `rollback_failed` (guarded
cleanup/restore attempted but not verified; current content preserved). These are never recorded as
success.

- **pending** — valid until `expires_at`; can be confirmed, cancelled, or superseded.
- **claimed** — exclusively owned by one confirmation request; no other request may proceed.
- **done** — operation completed and verified.
- **cancelled** — user rejected; target unchanged.
- **superseded** — a newer action for the same `(session, operation, path)` replaced it.
- **stale_target** — target identity/content changed; no change made.
- **failed** — operation/verification failed; outcome records the error. Includes
  `verification_failed` with verified cleanup/rollback.
- **rollback_conflict** — verification failed and the current target no longer matches `WrittenState`;
  newer/external content remains untouched.
- **rollback_failed** — verification failed, `WrittenState` matched, but the guarded cleanup/restore
  failed or could not be verified; current content is preserved as best effort.
- **expired** — implicit transition when `now >= expires_at`; treated as terminal on access.

For `operation="create"`, execution first revalidates that the target is still absent (under the
operation lock). If the target now exists, the result is `already_exists`, the pending action goes
terminal with that outcome, and the existing file is untouched — no pending state may ever cause an
overwrite.

**Transitions are atomic** under `ConfirmationStore._lock`. Only `pending → claimed` grants execution.

---

## 7. ProposedContent (update/create)

| Field | Type | Rules |
|---|---|---|
| `bytes` | `bytes` | Strict UTF-8 encoding of the tool's `content`; ≤200,000 |
| `sha256` | `str` | Digest of `bytes` |
| `size` | `int` | `len(bytes)` |

**Invariants**
- Content is frozen at request time; a later model turn cannot alter what the user confirms.
- Raw content is never included in `PendingActionView`, tool results, logs, or chat history. Only the
  backend-generated `PreviewArtifact` may be shown to the token holder — a bounded diff/excerpt for
  update, the complete proposed content for create.
- On confirmation, the service verifies the stored digest before writing.

### 7.1 PreviewArtifact (update/create)

**Purpose**: Show the user a bounded, exact, backend-generated view of the whole-file replacement and
bind approval to it.

| Field | Type | Rules |
|---|---|---|
| `kind` | enum `unified_diff`, `bounded_excerpt`, `create` | `create` for creation previews (Q-07) |
| `text` | `str` | update: backend-generated from exact current + proposed bytes, ≤16 KiB / 400 lines. create: the **complete** proposed content, never truncated (≤200,000 bytes) |
| `truncated` | `bool` | True when output was capped or a bounded excerpt was used; **always `false` for `kind: create`** |
| `context_lines` | `int` | 3 for unified diff; absent for `create` |
| `old_size_bytes` | `int \| None` | Exact current size; **null/absent for `create`** (no target exists) |
| `new_size_bytes` | `int` | Exact proposed size |
| `old_sha256` | `str \| None` | Exact current bytes digest; **null/absent for `create`** |
| `new_sha256` | `str` | Exact proposed bytes digest |
| `replace_entire_file` | `bool` | `true` for update (content not shown is still replaced); `false` for `create` |
| `digest` | `str` (64 hex) | SHA-256 of canonical metadata + content digests; same value as `PendingAction.preview_digest` |

**Generation rules**
- Inputs are already validated as UTF-8; for update the current bytes were read through `O_NOFOLLOW`.
- Combined input ≤64 KiB and ≤2,000 lines → unified diff with 3 context lines (`difflib`).
- Otherwise → bounded before/after excerpt (first 20 and last 10 lines of each side), `truncated: true`.
- Output is capped at 16 KiB / 400 lines; truncation occurs on a line boundary with an explicit marker.
- `digest = sha256(canonical JSON{kind, text, truncated, old_sha256, new_sha256, old_size_bytes,
  new_size_bytes, replace_entire_file})`.
- **Create previews (Q-07)**: `kind: "create"`, `text` is the complete proposed content,
  `truncated` is always `false`, old-side fields are absent, and
  `digest = sha256(canonical JSON{kind: "create", text, truncated: false, new_sha256, new_size_bytes,
  replace_entire_file: false})`. The only bound is the 200,000-byte content limit — the user must see
  the entire proposed file before confirming (FR-012/FR-017).

**Invariants**
- Never generated by the model or client.
- Never included in tool results, model messages, logs, conversation history, or `sessionStorage`.
- Only returned in the token-scoped `/chat`/GET projection.
- Rendered as text only (`textContent`; CLI control-character escaping); never HTML/Markdown.
- Delete confirmations expose metadata only, not content.
- Create previews are never truncated; update previews may be, with the digests still binding the
  full content.

### 7.2 WrittenState (create/update failure)

**Purpose**: Identify the exact file state produced by the failed create or update so cleanup/rollback
never overwrites or deletes a newer or externally modified file.

| Field | Type | Source |
|---|---|---|
| `st_dev` | `int` | `fstat` on the temp fd after write/fsync; rename preserves inode |
| `st_ino` | `int` | Same |
| `st_size` | `int` | Same; must equal proposed size |
| `st_mtime_ns` | `int` | Same; external-change guard, may be coarse |
| `st_mode` | `int` | Same; regular file/mode |
| `content_sha256` | `str` (64 hex) | SHA-256 of the exact intended bytes |
| `captured_at` | `float` | Monotonic timestamp |

**Cleanup/rollback decision**

| Current target after failed create/update | Action |
|---|---|
| Missing | `rollback_conflict` (`target_missing`); do not recreate |
| Symlink / non-regular | `rollback_conflict` (`target_type_changed`); do not touch |
| dev/inode/size/mode/mtime/hash differ from `WrittenState` | `rollback_conflict` (`content_changed`/`inode_changed`/`state_changed`); preserve current content |
| All authoritative fields match (update) | write old bytes via temp+fsync+rename, verify, then `verification_failed` with `rolled_back: true` |
| All authoritative fields match (create) | unlink the newly created target, verify absence, then `verification_failed` with `rolled_back: true` |
| Cleanup/restore fails or verification mismatches | `rollback_failed` with `rolled_back: false`; preserve current content |

**Invariants**
- The comparison is against `WrittenState`, not the request-time target state.
- `st_mtime_ns` may be coarse; hash/inode are authoritative for content, while mode/mtime are additional
  external-change guards.
- A check-to-rename race with an external writer cannot be fully eliminated portably; the result is a
  structured conflict/failure, never a false success. See plan RK-28 and research R-16.

---

## 8. FileOperationResult

**Success envelope** (tool and HTTP):

| Field | Type | Notes |
|---|---|---|
| `ok` | `true` | Only after verification |
| `operation` | enum | `read`/`create`/`update`/`delete` |
| `path` | `str` | Normalized workspace-relative path |
| `status` | enum | `succeeded`, `confirmation_required`, `cancelled` (cancel response) |
| `verification` | object | See below |
| `content` | `str \| None` | Read only |
| `size_bytes` | `int \| None` | Read/create/update |
| `confirmation_required` | `bool` | create/update/delete requests only |
| `message` | `str` | Human-readable, no absolute paths |

**Verification object**

| Operation | Fields |
|---|---|
| read | `read_back: true`, `size_bytes`, `utf8: true` |
| create | `read_back: true`, `bytes_match: true`, `inode_stable: true` |
| update | `read_back: true`, `bytes_match: true`, `inode_stable: true`, `previous_sha256`, `written_sha256` |
| delete | `absent: true` |
| confirmation_required | `target_present: true`, `target_sha256` (update/delete only), `target_absent: true` (create only), `preview_digest` (update/create), `replace_entire_file` (update only) |
| rollback | `rolled_back: bool`, `rollback_code`, `expected_written_sha256`, `observed_sha256`, `reason` |

**Failure envelope**

| Field | Type | Notes |
|---|---|---|
| `ok` | `false` | |
| `operation` | enum | |
| `path` | `str \| None` | Normalized when validation reached that point |
| `error.code` | `ErrorCode` | Stable enum |
| `error.message` | `str` | User-facing, no internals |
| `error.path` | `str \| None` | Offending path |
| `error.hint` | `str` | Actionable correction |
| `error.details` | `object \| None` | e.g. `limit_bytes`, `allowed`, `reason`, `rolled_back`, `expected_written_sha256`, `observed_sha256`; never file content |

---

## 9. PendingActionView (HTTP/CLI projection)

Never includes the token hash or unbounded raw proposed content; only the bounded, backend-generated
preview may be shown.

| Field | Type | Notes |
|---|---|---|
| `confirmation_id` | `str` | The plaintext token; returned once to the requesting client |
| `operation` | enum | `create`, `update`, or `delete` |
| `path` | `str` | Workspace-relative |
| `warning` | `str` | update: "The entire existing file will be replaced. Content not shown is still replaced." create: "A new file will be created with exactly the content shown in the preview. Nothing exists yet." |
| `expires_at` | `str` (ISO-8601 UTC) | 5 minutes after creation |
| `target_size_bytes` | `int \| None` | Current file size; **absent for `create`** (no target) |
| `target_sha256_prefix` | `str \| None` | First 12 hex chars for display/reconciliation only; **absent for `create`** |
| `replace_entire_file` | `bool` | True for update; drives the explicit whole-file warning; `false`/absent for create |
| `new_size_bytes` | `int \| None` | update/create; proposed size |
| `preview` | `PreviewArtifact \| None` | update/create; complete proposed content for create, bounded diff/excerpt for update |
| `preview_digest` | `str \| None` | update/create; client assertion for confirm |

**Invariants**
- The token appears only in the `/chat` response or CLI return, and in the confirmation URL path.
- It is not logged, not included in tool messages, and not persisted server-side in plaintext.
- `preview` is token-scoped and never stored in `sessionStorage`; it is re-fetched via the GET endpoint
  after refresh, subject to expiry.
- A create item's `preview` carries the complete proposed content; it obeys the same token-scoped
  delivery, privacy, and rendering rules as update previews (never in tool output, model messages,
  logs, history, or browser storage).
- `target_sha256_prefix` is display-only; the full digest and preview digest are checked server-side.

---

## 10. ToolError codes (summary)

Full table with HTTP mapping: [contracts/errors.md](./contracts/errors.md).

`invalid_path`, `outside_workspace`, `symlink_violation`, `unsupported_type`, `file_too_large`,
`invalid_content`, `not_found`, `already_exists`, `not_a_regular_file`, `permission_denied`,
`operation_disabled`, `confirmation_required`, `confirmation_cancelled`, `confirmation_invalid`,
`confirmation_expired`, `confirmation_already_used`, `stale_target`, `verification_failed`,
`rollback_conflict`, `rollback_failed`, `workspace_unavailable`, `unsupported_platform`,
`operation_failed`.

---

## 11. Validation rules (authoritative table)

| Rule | Applies to | Result on failure |
|---|---|---|
| Path is a string of 1–1024 UTF-8 bytes | all | `invalid_path` |
| No NUL, C0/C1 control, or Unicode format (Cf) characters | all | `invalid_path` |
| No backslash, leading `/`, `//`, drive prefix, UNC prefix | all | `invalid_path` |
| No empty, `.`, or `..` segment | all | `invalid_path` / `outside_workspace` for `..` |
| Segment ≤255 UTF-8 bytes | all | `invalid_path` |
| No trailing space or dot; no reserved device name | all | `invalid_path` |
| NFC Unicode normalization | all | `invalid_path` |
| Extension in `.txt/.md/.json/.csv` (case-insensitive) | all | `unsupported_type` |
| Workspace is a real, non-symlink directory | all | `workspace_unavailable` |
| No symlink in any component, including final and dangling | all | `symlink_violation` |
| Target is a regular file | read/update/delete | `not_a_regular_file` |
| Target exists | read/update/delete | `not_found` |
| Target does not exist | create (request time) | `already_exists` |
| Session settings permit the operation (checked first, before any filesystem access) | create/delete | `operation_disabled`; no filesystem change, no pending action |
| Content is a string encodable as UTF-8 without surrogates | create/update | `invalid_content` |
| Content has no NUL byte | create/update | `invalid_content` |
| Encoded content ≤200,000 bytes | create/update | `file_too_large` |
| File size ≤200,000 bytes | read | `file_too_large` |
| File decodes as strict UTF-8 | read | `invalid_content` |
| Valid pending confirmation for this session/op/path/target (update/delete) or confirmed target absence (create) | create/update/delete | `confirmation_required` / `confirmation_invalid` |
| Confirmation not expired | confirm | `confirmation_expired` |
| Confirmation unused and not cancelled/superseded | confirm | `confirmation_already_used` / `confirmation_invalid` |
| Target identity and hash still match (update/delete) | confirm | `stale_target` |
| Target still absent (create) | confirm | `already_exists`; existing file untouched |
| Client `preview_digest` matches stored preview (when supplied) | confirm | `confirmation_invalid` (`preview_mismatch`) |
| Target still matches `WrittenState` before cleanup/rollback | create/update failure | `rollback_conflict`; preserve current content |
| Guarded restore verifies old bytes, or create cleanup verifies absence | create/update failure | `rollback_failed` on mismatch; never success |

---

## 12. Workspace-relative path examples

| Input | Result |
|---|---|
| `notes.txt` | valid |
| `projects/2026/todo.md` | valid (parents created on create only) |
| `notes/ملاحظات.md` | valid (NFC required) |
| `../users/x.json` | rejected: `outside_workspace`/`invalid_path` |
| `/etc/passwd` | rejected: `invalid_path` |
| `C:\Windows\win.ini` | rejected: `invalid_path` |
| `\\\\server\\share\\x.txt` | rejected: `invalid_path` |
| `a//b.txt` | rejected: `invalid_path` |
| `a/./b.txt` | rejected: `invalid_path` |
| `a/../b.txt` | rejected: `outside_workspace` |
| `folder/` | rejected: `invalid_path` |
| `.hidden.txt` | valid (not a path segment issue) |
| `CON.txt` | rejected: reserved name |
| `notes.exe` | rejected: `unsupported_type` |
| `notes.txt ` | rejected: trailing space |
| `data/users.json` | valid as a path under the workspace; it resolves to `assistant_files/data/users.json`, not `src/data/users.json` |

The last example is important: containment is defined by the resolved workspace anchor, not by matching
the string `data/`.
