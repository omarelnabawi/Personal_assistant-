# Phase 0 Research: Secure File Operations

**Feature**: `001-secure-file-operations`
**Date**: 2026-10-21
**Revised**: 2026-10-22 — Q-01…Q-06 confirmed; preview/diff, single-read-path, and guarded-rollback
research added
**Revised**: 2026-11-21 — the R-08 clause "`autoApps` stays" is marked **superseded** by approved
decision Q-10 (Auto Apps removed from the UI); the historical research text is retained unchanged
**Sources**: `spec.md` (including 2026-10-21 clarifications and 2026-10-22 final decisions),
`docs/HANDOFF.md`, the current implementation, and a read-only filesystem-capability probe in
`/tmp/opencode`.

Format per decision: **Decision**, **Rationale**, **Alternatives considered**, **Residual risk**.

---

## R-01 — Confirmation is a two-phase backend protocol, not a blocking tool call

**Decision**
- `update_data_file` / `delete_data_file` only validate and record a pending action. They return
  `confirmation_required` and never change the target.
- A separate backend operation (`POST /confirmations/{id}/confirm|cancel` or the CLI's direct
  `core.confirm_action`) claims the pending action atomically and performs the operation.
- Confirmation tokens are delivered out of band in the HTTP response / CLI return value. They never
  appear in tool results, model messages, summaries, or long-term memory.

**Rationale**
- FR-017/FR-031 require a user action recorded by the backend. A tool call originates from the model, so
  it cannot be the confirmation, even if the model says "the user confirmed".
- The server serializes agent turns with `threading.Lock` in `src/server.py`. A tool that blocks waiting
  for a UI event would hold that lock, deadlock the confirmation endpoint, and fail whenever the user
  leaves the page.
- Out-of-band tokens keep the capability out of prompt context, reducing exfiltration and prompt-
  injection impact.

**Alternatives considered**
| Alternative | Why rejected |
|---|---|
| Tool result includes `confirmed: true` after a client-side approve click | Client state is not authority; violates FR-017 |
| Tool blocks on `threading.Event` until the user answers | Holds `agent_lock`; deadlock risk; poor timeout/UX; long-running tool node |
| Model re-calls the tool with a `confirmed=true` argument | Model-generated; explicitly forbidden by FR-017 |
| Separate confirm tool callable by the model | Same problem: a model can invoke it |

**Residual risk**: A local process that learns a token can confirm. Tokens are 256-bit and only returned
to the requesting client; no authentication exists (audit E-01), so this is bounded by the localhost
threat model.

---

## R-02 — Process-local pending store with hashed tokens and atomic claim

**Decision**
- `ConfirmationStore` holds `PendingAction` records in memory, keyed by `sha256(token)`.
- Tokens: `secrets.token_urlsafe(32)` (256 bits).
- Atomic `claim()` transitions `pending → claimed` under a `threading.Lock`; terminal outcomes are cached
  for five minutes for lost-response reconciliation.
- Per `(session, operation, path)`, a new request supersedes the previous pending action.
- Bounded: at most 8 pending per session and 128 terminal records; expired records are purged on access.

**Rationale**
- Five-minute capabilities do not justify a database or encrypted-at-rest store.
- Hash-at-rest avoids tokens in memory dumps/logs; the store only needs equality lookup.
- Superseding prevents ambiguous multiple tokens for one target and matches a single-user workflow.
- Restart invalidates confirmations, which fails closed.

**Alternatives considered**
| Alternative | Why rejected |
|---|---|
| SQLite/file-backed store | New operational surface; secret-at-rest problem; unnecessary for 5-minute records |
| Plaintext tokens in memory | Simpler, but needless exposure |
| Keep every action until expiry | Memory growth and stale-token confusion |
| Allow token reuse until expiry | Violates single-use (FR-018/FR-029) |

**Residual risk**: Multiple server processes each have their own store/lock (see R-13). Startup fails
closed on known multi-worker configuration (R-13/R-17); detection is best-effort.

---

## R-03 — Session identity is a server-generated conversation epoch

**Decision**
- `ConversationSessions` holds a UUID4 `current` epoch, protected by a lock.
- `core.init()` generates the first epoch; `core.new_conversation()` rotates it and clears pending
  actions.
- Pending actions and confirmation checks compare against the current epoch. Clients never supply a
  session id.

**Rationale**
- The app has one global conversation (`src/core.py`) and no auth (audit D-01/E-01). Inventing a client
  session token would not add isolation and would complicate the existing architecture.
- The spec explicitly defines "session" as the active assistant conversation and requires a new
  conversation to invalidate pending confirmations.
- Backend-owned epochs cannot be spoofed by the browser or model.

**Alternatives considered**
| Alternative | Why rejected |
|---|---|
| Client-generated `client_id` | Attacker-controlled; not authoritative |
| Per-tab session id | Spec default says conversation-scoped; multi-client isolation is out of scope |
| Derive from message count | Fragile; summaries and resets change history |

**Residual risk**: Tabs share one conversation and can see/consume each other's pending action if they
hold the same token (only the tab that received it does). Documented as out of scope.

---

## R-04 — One process-wide operation lock, not per-path locks

**Decision**
- `FileOperationsService` owns a single `threading.RLock` (`_operation_lock`) covering:
  workspace validation, target revalidation, confirmation claim finalization, temp write, rename/link,
  verification, rollback, and delete.
- Lock ordering is always: operation lock → store lock. Session rotation takes the operation lock before
  clearing pending actions.

**Rationale**
- File operations are rare and bounded by 200 KB; serialization costs milliseconds.
- A single lock makes the security invariants easy to audit: no two mutations interleave, and a
  confirmation cannot be consumed twice.
- Avoids lock-ordering bugs that per-path locks plus a store lock would introduce.

**Alternatives considered**
| Alternative | Why rejected |
|---|---|
| Per-path `Lock` map | More code, lock-lifecycle leaks, cross-path confirmations still need a global rule |
| No lock, rely on `O_EXCL`/rename | Does not solve confirmation double-consume or target-state check/execute atomicity |
| `asyncio.Lock` | Agent tools and `ask()` are synchronous; FastAPI runs sync handlers in a thread pool |

**Residual risk**: Throughput is serialized, acceptable for a single-user local assistant.

---

## R-05 — TOCTOU-safe filesystem primitives: `dir_fd` + `O_NOFOLLOW` + identity checks

**Decision**
- Open the workspace root once per operation as a directory fd.
- Walk parent components with `os.open(name, O_RDONLY|O_DIRECTORY|O_NOFOLLOW, dir_fd=parent_fd)`.
- `lstat` and `O_NOFOLLOW`-open the final entry; require `S_ISREG`; require `fstat` dev/inode to match.
- All create/replace/delete/link/unlink operations use the same parent fd.
- Reject any symlink component, including links that resolve inside the workspace and dangling links.
- The workspace root must be a real directory: `lstat` not a symlink, `S_ISDIR`, and its `realpath` is the
  anchor for post-operation containment checks.

**Rationale**
- Re-resolving an absolute path between validation and use is the classic symlink-swap race (spec US2
  scenario 7, edge cases). Directory fds anchor the operation to the directory inode that was validated.
- `O_NOFOLLOW` on the final open rejects a final-component symlink; `rename`/`unlink` do not follow
  symlinks and operate on the entry itself.
- Identity checks catch replacement between `lstat` and `open`.

**Alternatives considered**
| Alternative | Why rejected |
|---|---|
| `Path.resolve()` + `is_relative_to()` only | Resolve-then-use still races; follows links during validation |
| `realpath()` string prefix checks | Same race; prefix confusion on case-insensitive/Unicode-normalizing filesystems |
| `os.path.commonpath` only | Lexical, not filesystem-authoritative |
| chroot/container/namespace | Operationally heavy; outside feature scope |

**Residual risk**: A local attacker who can rename the workspace root can move it; the fd still points to
the validated directory inode, so writes stay in that inode, but the path may no longer name it. This is
detected by a post-operation anchor check and reported as `verification_failed`; a local attacker with
rename rights already has filesystem access. Rename itself is not compare-and-swap (plan RK-15).

**Probe result (2026-10-21)**: On `/tmp/opencode`, Python 3.14.7 successfully used
`os.open(..., dir_fd=...)`, `O_NOFOLLOW` rejected a symlink with `ELOOP`, `os.rename(src_dir_fd=...,
dst_dir_fd=...)` replaced a file, `os.link(..., src_dir_fd=..., dst_dir_fd=..., follow_symlinks=False)`
created a no-overwrite link, and `st_mtime_ns` was available. `/mnt/h` (DrvFs) still needs an
implementation-time probe; the service must fail closed if a primitive is unsupported.

---

## R-06 — Atomic create/replace with temp file, fsync, link/rename, and verified rollback

**Decision**
- **Create**: write `.tmp-<hex>` with `O_CREAT|O_EXCL|O_WRONLY|O_NOFOLLOW` in the target directory,
  `fsync`, then `os.link(tmp, target, follow_symlinks=False)`; `EEXIST` → `already_exists`; unlink temp.
- **Update**: write temp, `fsync`, preserve mode via `fchmod`, `os.rename(tmp, target)` (atomic replace),
  fsync directory, read back.
- **Verification**: reopen target with `O_NOFOLLOW`, require expected size, byte-for-byte equality, and
  matching dev/inode; for delete, require `ENOENT`.
- **Rollback**: retain the pre-update bytes in memory; capture the exact `WrittenState` produced by the
  failed write (dev/inode/size/mtime/mode + intended SHA-256); before restoring, re-open with
  `O_NOFOLLOW` and require all authoritative fields to match. Restore and verify only on a match.
  Changed/missing/symlink target → `rollback_conflict` and preserve the current content; restore failure
  → `rollback_failed`. Never success.
- **Failed-create cleanup**: if the create linked the target but read-back verification fails, compare the
  current target against the create's `WrittenState`; unlink only when all authoritative fields match, then
  verify absence. Changed/missing/symlink target → preserve current content and return
  `rollback_conflict`/`rollback_failed`; never success.
- **Delete**: `lstat` regular-file check, `unlink`, `ENOENT` verification, fsync directory.

**Rationale**
- Writing directly to the target can leave a partial file if the process dies or the disk fills.
- `link` gives no-overwrite create semantics atomically; `rename` gives atomic whole-file replacement.
- FR-021/FR-022 require verified outcomes and no partial/false-success state.
- A blind rollback could overwrite a newer file created after the failed write. Checking the exact
  `WrittenState` protects external changes while still satisfying the normal "previous content remains
  intact" case.
- Rollback satisfies the edge case "verification mismatch leaves previous content intact" **except** when
  the target changed externally; then preserving the newer content takes precedence. This is reflected in
  the applied spec clarification in plan §9.4.

**Alternatives considered**
| Alternative | Why rejected |
|---|---|
| Write in place with `truncate` | Partial content visible; violates atomicity |
| `O_CREAT|O_EXCL` direct write | Leaves a partial target on failure |
| `rename` with no verification | Violates FR-021 |
| Backup copy retained after success | Adds storage/retention policy; out of scope |
| `fsync` every directory entry | Not required for logical correctness; directory fsync is done after mutation |

**Residual risk**: Power loss between rename and directory fsync may lose the name change on some
filesystems. Logical verification still passes in-process. Acceptable for a local assistant.

---

## R-07 — Closed error taxonomy and never-raise tool wrappers

**Decision**
- `ErrorCode` is a closed string enum. Every failure returns:
  `{ok: false, operation, path, error: {code, message, path, hint, details}}`.
- Every success returns `{ok: true, operation, path, status, verification, ...}`.
- Tools catch expected `OSError`/validation failures and return envelopes. Unexpected exceptions are
  logged server-side and returned as generic `operation_failed` with no absolute paths or stack traces.
- Content is never logged. Absolute workspace paths are not returned to the model.

**Rationale**
- FR-019/FR-020 require stable codes, messages, offending input, hints, and all listed classes.
- LangGraph `ToolNode` surfaces exceptions as tool errors that can abort or confuse the model; structured
  envelopes keep the agent loop predictable and testable.
- No false success: `ok` is set only after verification.

**Alternatives considered**
| Alternative | Why rejected |
|---|---|
| Raise `ValueError` from Pydantic validators | Pydantic validation strings are not stable codes and lack hints |
| Return plain strings like the legacy tool | Not machine-readable; FR-019/FR-020 fail |
| HTTP-style exceptions inside the service | Couples service to FastAPI; CLI needs the same semantics |

**Residual risk**: The model can still paraphrase an error incorrectly; prompt rules + tests reduce it.

---

## R-08 — Web UI becomes a renderer of backend-issued actions

**Decision**
- Remove the keyword-based `triggerHitlPrompt()` gate before `/chat`.
- Render `pending_actions` from the backend in the existing Arabic/RTL banner, with operation, path,
  destructive warning, expiry, and—for update—old/new sizes, the explicit whole-file-replacement warning,
  and the bounded preview/diff.
- Render preview with `textContent` inside a `<pre dir="ltr">`; never use `innerHTML` for file content.
- Persist only `{token, operation, path, expires_at, preview_digest}` in `sessionStorage`; revalidate via
  `GET /confirmations/{id}` on refresh, discard expired entries, and never reissue a token.
- Send `preview_digest` (plus path/operation) with confirm; reject a stale/changed preview without
  consuming the action.
- Disable buttons while a request is in flight; handle `already_used` idempotently; on a lost response,
  retry only with the same token.
- `autoWrite`/`autoDelete` are disabled and labelled "التأكيد مطلوب دائمًا"; `autoApps` stays.
  **[SUPERSEDED 2026-11-21 by approved decision Q-10 — see `plan.md` §9.3b and `spec.md` FR-036:
  `autoWrite`/`autoDelete` become functional, backend-enforced permission toggles (Q-09) and the
  `autoApps` control is removed from the UI entirely, not left cosmetic (Q-10). This historical
  research text is retained unchanged for context.]**
- Voice mode requires a click; spoken "yes"/"نعم" is never confirmation.

**Rationale**
- The current banner resolves locally and then sends the original chat message; it is not backend
  verification (handoff §6, audit D-04). It must not be presented as authority.
- The keyword check also blocks harmless create requests and misses delete/update semantics entirely.
- FR-032 forbids bypass toggles; disabling them preserves the visual layout while removing false
  security.

**Alternatives considered**
| Alternative | Why rejected |
|---|---|
| Keep the client banner and add a confirm endpoint in parallel | Two competing flows; the old one would still gate on keywords and mislead users |
| Remove the toggles silently | User-visible behavior change without explanation |
| Block `/chat` on a modal promise | Same deadlock/authority problems as R-01 |

**Residual risk**: Users may expect the toggles to still work; relabelling plus docs mitigates.

---

## R-09 — CLI confirmation is explicit, separate, and backend-validated

**Decision**
- `core.ask_detailed(question)` returns `(reply, pending_actions)`; `core.ask()` remains unchanged.
- After printing a pending action (operation, path, expiry, and bounded preview for update), the CLI reads
  a separate line and accepts only `confirm` or `cancel` (case-insensitive). Anything else, EOF, or
  interrupt cancels with an explicit no-change message.
- The decision calls `core.confirm_action(token, decision, preview_digest)` directly; it is never appended
  to the model conversation.
- Preview text is control-character escaped before terminal output so file content cannot inject ANSI/OSC
  sequences.
- Voice-triggered destructive requests still require the typed confirmation prompt; spoken approval is
  not accepted.
- A lost response is retried manually with the same token; no replacement token is generated.

**Rationale**
- FR-017/FR-033: the CLI response must be recorded and validated under the same rules. Sending
  "confirm" as a chat message would let the model interpret or fabricate it.
- Exact tokens avoid ambiguous natural-language approvals.

**Alternatives considered**
| Alternative | Why rejected |
|---|---|
| Treat the next chat message as confirmation if it contains "yes"/"نعم" | Ambiguous; model could be prompted into it; not bound to a token |
| Add a `--yes` flag / environment bypass | Violates FR-032-style no-bypass and is unsafe by default |
| Spoken "confirm" as approval | Accidental/ambient audio risk; no screen binding |

**Residual risk**: A user may type `confirm` intending something else; the prompt names the exact path and
effect, and any non-exact input cancels.

---

## R-10 — No new dependencies

**Decision**: Use only the standard library plus already-pinned packages. No `filelock`, `atomicwrites`,
`aiofiles`, `portalocker`, `pytest`, `hypothesis`, `python-magic`, `chardet`, or `watchdog`.

**Rationale**
- The needed primitives (`os`, `stat`, `secrets`, `hashlib`, `threading`, `unicodedata`, `difflib`,
  `json`, `contextlib`) are stdlib.
- Strict UTF-8 decoding plus NUL rejection covers the text/binary boundary; MIME detection is out of
  scope and would add a dependency with ambiguous guarantees.
- `unittest` is the project's established runner (README, `tests/`), and FastAPI's `TestClient` is
  already used.

**Alternatives considered**
| Alternative | Why rejected |
|---|---|
| `filelock` for cross-process locking | Single-process deployment; new dependency |
| `atomicwrites` | Its guarantees are weaker than the explicit link/rename design |
| `pytest` | Changes the test runner and adds a dependency; existing suite is `unittest` |
| `charset-normalizer` | Would silently decode non-UTF-8; spec requires rejection |

**Residual risk**: Valid-UTF-8 binary content without NUL bytes is indistinguishable from text; documented.

---

## R-11 — Backward-compatible `/chat` response

**Decision**
- `server.chat()` continues to call `server.ask(text)` so existing mocks/tests work.
- `core.ask()` stores tokens of actions created during the turn in a thread-local list.
- The route appends `pending_actions` when non-empty and uses `response_model_exclude_none=True`, so the
  empty case remains exactly `{"reply": "..."}`.

**Rationale**
- `tests/test_server.py` asserts `response.json() == {"reply": "hello"}` and patches `server.ask`.
  Preserving both avoids editing existing tests during implementation.
- A thread-local side channel is safe because turns are serialized by `agent_lock`; it also avoids a
  magic `str` subclass.

**Alternatives considered**
| Alternative | Why rejected |
|---|---|
| Change `ask()` to return a dataclass | Breaks existing tests and CLI callers |
| Always include `pending_actions: []` | Breaks exact-response test |
| Make the route call `ask_detailed()` | Patched `server.ask` is bypassed; test executes the real agent |
| Encode tokens in the reply text | Leaks capabilities into chat history |

**Residual risk**: If a future refactor removes `agent_lock`, the thread-local still isolates turns; if a
turn creates actions and then fails, its pending actions are still valid until expiry. Consider clearing
turn-created actions on exceptions during implementation.

---

## R-12 — Workspace provisioning and fail-closed behavior

**Decision**
- Default workspace: `Path(__file__).resolve().parent.parent / "data" / "assistant_files"` from
  `src/file_ops/__init__.py`, i.e. `src/data/assistant_files/`.
- `ensure_workspace()` creates it only when absent; verifies it is a real directory and not a symlink.
- Any failure raises/returns `workspace_unavailable`; there is no fallback to `src/data/` or any other
  directory.
- `src/data/*` is git-ignored, so the directory is runtime state, not a committed placeholder.

**Rationale**
- FR-005 requires fail-closed behavior and allows startup provisioning.
- Current `src/data/` already holds `local_user.json`, `users/`, and `chats_sounds/`; a fallback would
  expose personal data.

**Alternatives considered**
| Alternative | Why rejected |
|---|---|
| Require the user to create the directory manually | Poor UX; a missing workspace would look like a bug |
| Fall back to `src/data/` | Violates the confirmed boundary |
| Commit `.gitkeep` | `src/data/*` is ignored; would require changing user `.gitignore` and Git state |
| Create at import time | Violates the project's no-import-side-effects convention (B-11) |

**Residual risk**: A workspace created with unexpected ownership/permissions will fail at operation time
with `permission_denied`; the error hint tells the user what to fix.

---

## R-13 — Single-process deployment constraint

**Decision**: The backend must run as one process/worker. At startup, inspect `WEB_CONCURRENCY`,
`UVICORN_WORKERS`, `GUNICORN_CMD_ARGS`, and `sys.argv` for worker counts > 1 (including `--workers N`,
`--workers=N`, and `-w N`). If detected, startup **fails closed** with a clear diagnostic. Do not attempt
cross-process locking. Detection is best-effort across these known signals and is not claimed exhaustive.

**Rationale**
- Locks and pending actions are in-process. Multiple workers would allow two processes to confirm the same
  token and would lose session rotation coherence.
- The current `uvicorn server:app` usage is single-process.
- A warning is honest and visible; failing closed prevents serving with invalid guarantees.
- Detection is best-effort: known environment/argv forms are covered, but arbitrary wrappers may hide the
  worker count. The diagnostic must not claim exhaustive detection.

**Alternatives considered**
| Alternative | Why rejected |
|---|---|
| File/SQLite-backed cross-process store with OS locks | Significant complexity for a single-user local app |
| Sticky sessions | Does not solve two workers handling the same client across requests |
| Warn but continue | Would serve with invalid single-use/session guarantees; a warning is not enforcement |
| Ignore configuration | Silently invalidates single-use guarantees |

**Residual risk**: Detection cannot see every wrapper/container configuration. A misconfigured multi-worker
deployment that hides its worker count may still start; the fail-closed diagnostic covers known signals and
the limitation is documented. See R-17.

---

## R-14 — One read path: remove the legacy broad `read_data_file`

**Decision**
- Delete the legacy `read_data_file` implementation, `DATA_DIR`, extension list, size constant, and input
  model from `src/tools/device_control.py`. `device_control.py` retains only `open_application` and its
  whitelist.
- Define the only `read_data_file` in `src/tools/file_operations.py`, backed by the workspace service.
  Keep the tool name for compatibility, but change its semantics to workspace-relative only.
- `src/tools/__init__.py` imports the tool only from `file_operations.py`; there is no wrapper around the
  old implementation.
- Preserve the existing supported extensions (`.txt`, `.md`, `.json`, `.csv`) and 200,000-byte limit.
- Update the tool docstring/description and `src/prompt/system_prompt.py` so they state the managed
  workspace boundary and never advertise `src/data/`, `local_user.json`, `users/`, or chat/sound folders.
- Add registration/AST/static tests and black-box bypass attempts for `local_user.json`, `users/...`,
  `chats_sounds/...`, `../../.env`, source files, absolute and UNC paths.

**Rationale**
- The legacy function reads any `.txt/.md/.json/.csv` under `src/data/`, including personal data outside
  the managed workspace. Leaving it reachable would bypass the entire feature boundary (FR-001/FR-003).
- Keeping the name avoids breaking imports/model expectations, while replacing the implementation (not
  wrapping it) prevents an alternate path.
- Prompt/tool-description correctness matters because the model may otherwise promise access it does not
  have or select the wrong tool.

**Alternatives considered**
| Alternative | Why rejected |
|---|---|
| Change `DATA_DIR` to `assistant_files` and keep the old function | Still a second implementation and likely a second registration path; harder to prove no bypass |
| Keep the old function but reject paths outside the workspace at call time | Leaves broad-read code and constants that can be re-enabled by mistake; tool descriptions stay misleading |
| Add a separate `read_assistant_file` and leave `read_data_file` | Two read tools confuse the model and preserve the bypass |
| Broad read for "trusted" prompt paths | Prompts/tool inputs are model-controlled, not trusted |

**Residual risk**: A future refactor could reintroduce a duplicate tool. The registration/AST/static tests
are the regression guard; any new file-read tool requires an explicit plan change.

---

## R-15 — Backend-generated, digest-bound preview/diff

**Decision**
- Generate the preview in `src/file_ops/preview.py` from the exact current bytes read for the pending
  action and the exact proposed bytes. Never accept a client- or model-generated preview.
- For inputs up to 64 KiB / 2,000 lines, emit a unified diff with 3 context lines via stdlib `difflib`.
  For larger inputs, emit a bounded before/after excerpt (first 20 and last 10 lines of each side).
- Cap output at 16 KiB / 400 lines; truncate on a line boundary, mark `truncated: true`, and keep the
  full-content digests unchanged.
- Always include `replace_entire_file: true`, old/new byte sizes, and a warning that content not shown is
  still replaced (and, for delete, removed).
- Compute `preview_digest = sha256(canonical JSON of {kind, text, truncated, old_sha256, new_sha256,
  old_size_bytes, new_size_bytes, replace_entire_file})`.
- Bind the pending action to target identity/hash, proposed-content hash, and `preview_digest`. Confirm
  may assert `preview_digest`; mismatch → `confirmation_invalid` (`preview_mismatch`) without consuming.
- Return the preview only in the token-scoped `/chat`/GET projection. Never include it in tool results,
  model messages, logs, conversation history, or `sessionStorage`.
- Web renders via `textContent`; CLI escapes C0/ESC/ANSI sequences. Delete confirmations expose metadata
  only, not content.

**Rationale**
- Q-04 requires the user to see what will be replaced; a path-only warning is too easy to approve blindly.
- A backend-generated preview from exact bytes, bound by digest, prevents a client from approving one
  content while the backend executes another.
- Bounded output avoids context/memory/UI blowups for the 200,000-byte maximum and pathological diffs.
- Text-only rendering prevents HTML/script injection from file content; terminal escaping prevents ANSI
  control injection.

**Alternatives considered**
| Alternative | Why rejected |
|---|---|
| Client-side diff/fetch of file content | Client is not authority; adds a second read path and leakage surface |
| Full file content in the confirmation response | Violates "preview size bounded"; unnecessary exposure |
| No truncation, full diff | Pathological inputs can be huge/slow; hides the full-replacement warning |
| `innerHTML` with escaped content | Escaping mistakes are common; `textContent` is unambiguous |
| Store preview in `sessionStorage` | Duplicates sensitive content in browser storage; GET revalidation is safer |
| Preview delete content too | Not required by Q-04; increases exposure |

**Residual risk**: A bounded/truncated preview may omit a changed region. The explicit whole-file warning,
sizes, and truncation marker mitigate; the confirmation still binds the full content digest. Sensitive
content is visible to the token holder (the user) but not to other clients/logs.

---

## R-16 — Guarded rollback: never overwrite newer/external content

**Decision**
- Capture `WrittenState` from the temp fd used for the update:
  `(st_dev, st_ino, st_size, st_mtime_ns, st_mode)` + SHA-256 of the intended bytes. Rename preserves
  the inode.
- On post-write verification failure, re-open the current target with `O_NOFOLLOW` and require:
  regular file, same dev/inode, same size, same mode/type, same mtime, and hash equal to
  `WrittenState.content_sha256`.
- Missing target → `rollback_conflict` (`target_missing`), do not recreate.
- Symlink/non-regular replacement → `rollback_conflict` (`target_type_changed`), do not touch.
- Inode/size/mode/mtime/hash mismatch → `rollback_conflict`
  (`content_changed`/`inode_changed`/`state_changed`), preserve current content, include
  expected/observed hashes and `rolled_back: false`.
- Match → restore old bytes via temp + fsync + rename + directory fsync + read-back verification; return
  `verification_failed` with `rolled_back: true` only on verified success.
- Restore failure/mismatch → `rollback_failed` with `rolled_back: false`, current state, no success claim.
- Tests inject external overwrite/replace/delete/chmod/symlink and a barrier race between the rollback
  check and rename. A check-then-rename race remains possible for external writers; `rename` is not a
  portable compare-and-swap. Document this limitation honestly.

**Rationale**
- The new requirement explicitly forbids overwriting a newer or externally modified file during rollback.
  Checking the exact failed-write state is the only way to distinguish "our failed write" from "someone
  else's newer content".
- Returning structured conflict/failure keeps the user and model from believing the old content is back
  when it is not.

**Specification tension (reported, not silently changed)**
- FR-022 says a failed update MUST leave any previous file content unchanged. If the target was changed
  externally after the failed write, restoring the old bytes would destroy the newer content. This plan
  treats the new "never overwrite newer content" requirement as authoritative and preserves current
  content, returning `rollback_conflict`.
- Required spec amendment: qualify FR-022 and US4 scenario 6 for the external-change case. Exact wording
  is in plan §9.4; `spec.md` is not edited here.

**Alternatives considered**
| Alternative | Why rejected |
|---|---|
| Unconditional restore of old bytes | Deletes a newer external edit and violates the new requirement |
| No rollback at all | Fails FR-022's normal failure case and leaves the failed write in place |
| Keep a permanent backup file | Adds retention/storage policy and a new data-exposure surface |
| Lock the file with `flock` | Advisory; external editors may not honor it; not a portable guarantee |
| `renameat2(RENAME_EXCHANGE)`/CAS via ctypes | Availability/portability/complexity; not justified; still not a full external-writer guarantee |

**Residual risk**: An external writer can win the check-to-rename window. The operation lock prevents
assistant-side interleaving; the window is minimized and restore is verified. The result is never a false
success. On filesystems without the required `dir_fd`/`O_NOFOLLOW`/`link` semantics, operations fail
closed with `unsupported_platform`; `/mnt/h` (DrvFs) still needs an implementation-time probe.

---

## R-17 — Startup detection of unsupported worker configuration

**Decision**
- Add `src/helper/concurrency.py` with `detect_unsupported_worker_config()`.
- Inspect `WEB_CONCURRENCY`, `UVICORN_WORKERS`, `GUNICORN_CMD_ARGS`, and `sys.argv` for values > 1,
  including `--workers N`, `--workers=N`, and `-w N`.
- On server startup, **fail closed** with a clear diagnostic if detected: multi-worker mode invalidates
  single-use, session-bound confirmation guarantees; exactly one worker is required.
- Do not serve in that configuration and do not implement cross-process locks.
- Detection is best-effort across these known signals; do not claim it is exhaustive for arbitrary process
  managers, container entrypoints, or wrapper scripts.
- Unit-test detection with mocked env/argv; document the supported command in quickstart.

**Rationale**
- The in-memory store/locks cannot provide single-use or session binding across processes.
- Failing closed is truthful; serving with a warning would still invalidate the security guarantees.
- Detection is cheap and has no runtime dependency.

**Alternatives considered**
| Alternative | Why rejected |
|---|---|
| Warn but continue | Serves with invalid single-use/session guarantees; a warning is not enforcement |
| Cross-process store | New infrastructure/dependency; out of scope |
| Rely on documentation alone | Easy to miss; fail-closed startup is enforceable |

**Residual risk**: Some launchers hide worker configuration. The fail-closed check covers common
Uvicorn/Gunicorn forms, but cannot be exhaustive; deployment remains single-user/localhost.

---

## R-18 — `sessionStorage` recovery without token reissue

**Decision**
- Store only `{confirmation_id, operation, path, expires_at, preview_digest}` in `sessionStorage`; never
  store preview content or file content.
- On page load, discard entries with `expires_at <= now`; otherwise `GET /confirmations/{id}` to
  revalidate and re-render. The server also enforces expiry.
- Never automatically reissue a lost, expired, or consumed token. No reissue endpoint exists.
- If the GET returns 404/expired/consumed, remove the entry and show "expired"/"already used"; the user
  must re-request the operation.
- If a confirm response is lost, the UI/CLI may retry manually with the same token; the server returns
  `confirmation_already_used` plus the prior outcome.
- `newChatBtn` clears stored confirmations.

**Rationale**
- `sessionStorage` survives refresh but not tab close and is scoped to the tab; it avoids long-lived
  `localStorage` capability storage.
- Reissuing a token on GET would turn a token-loss/reload path into capability proliferation and could
  bypass single-use expectations.
- Revalidation preserves the original binding and expiry.

**Alternatives considered**
| Alternative | Why rejected |
|---|---|
| `localStorage` | Persists beyond the session; larger exposure window |
| Server reissues on GET | Creates new capabilities without a new user request; violates "no automatic reissue" |
| Keep token only in memory | Refresh loses the action; poor UX though safe |
| Auto-retry confirm on load | Can surprise the user and duplicate execution attempts |

**Residual risk**: If `sessionStorage` is unavailable/cleared, the confirmation is unrecoverable; it expires
and the user re-requests. This is fail-closed.
