---

description: "Task list for feature implementation"
---

# Tasks: Reliable Agent Tool Usage and Secure File Operations

**Input**: Design documents from `/specs/001-secure-file-operations/`

**Prerequisites**: `plan.md`, `spec.md`, `research.md`, `data-model.md`, `contracts/`, `quickstart.md`

> **Spec-alignment notice (2026-11-21, Phase 0 — documentation only):** The approved decisions
> Q-07…Q-11 reversed the "create needs no confirmation" rule and added session-scoped settings with
> server-side permission enforcement and Auto Apps removal (see `spec.md` Session 2026-11-21,
> `plan.md` §10 Phase 3, and amendment D). `Phase 9` below (T073+) contains the new tasks for that
> alignment; **no Phase 9 implementation has started and none is authorized yet.** Tasks whose text
> conflicts with the new requirements (T014/T017/T018/T019/T021/T024 create-immediate aspects;
> T037/T041/T042 disabled-toggle and Auto Apps assertions; T046 settings reset; T060 prompt wording)
> are marked **superseded** inline — their coverage is extended by Phase 9, not deleted. The
> 2026-10-26 evidence below describes the code as it exists today; the pre-existing update/delete
> safety suite must keep passing **unmodified** (SC-020), while superseded create/toggle assertions
> will intentionally change when Phase 9 is authorized.
>
> **Phase 0b (2026-11-21, second documentation-only pass):** the sibling documents
> `contracts/tool-contracts.md`, `contracts/http-confirmation-api.md`, `quickstart.md`, `research.md`,
> and `data-model.md` were aligned with the same approved decisions (tasks **T093–T095**, Phase 9
> sub-phase 8 — documentation only, completed; see below). `checklists/requirements.md` was explicitly
> out of scope and remains untouched.
>
> **Implementation checkpoint (updated 2026-10-26):** Feature code is present in the dirty worktree. The single final full-suite gate (T067) passed **163/163** on 2026-10-26 (`... -m unittest discover -s tests -v`, exit 0, 12.416 s; feature suite **119/119**), completing T069 (measured 200,000-byte timings: every operation ≤ ~5 ms median, cycle max 20.6 ms, 3 runs each), T060 (system-prompt assertions), T061 (compiled-graph registration tests), T071 (FR-001…FR-033/SC-001…SC-013 audit: all 46 requirements mapped, no uncovered requirement), and T072 (plan reviewed; `/speckit.implement` not run). Earlier verified states remain: IT-01 regression **7/7** (fails 7/7 when the old thread-local projection is emulated), T063 modules, and a live real-model HTTP quickstart **17/17** confirmation checks plus Tavily search, explorer launch, and memory extraction on 2026-10-22. Owner decisions are implemented: T064 IDs were verified live and `.env.example` updated; T066 keeps `pygame` removed; `sessionStorage` Option B removes token persistence and refresh recovery. Browser/voice checks remain blocked, so T041/T068 are not complete. The default `python` on this host resolves to a different environment without the project dependencies; use the explicit environment interpreter. Nothing was committed or pushed. See `docs/audit/session-checkpoint.md` §17 for re-integration and the follow-up.

**Tests**: REQUIRED for this feature. Every security boundary, confirmation transition, preview property,
rollback path, and read-path restriction must have an automated test or an explicit manual validation step
in `quickstart.md` where automation is not practical.

**Organization**: Tasks are grouped by user story. Foundational tasks build the shared security primitives;
each story phase then delivers an independently testable increment.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: `[US1]` … `[US6]` for user-story phases only
- Every task includes an exact file path

## Path Conventions

Single project: `src/`, `tests/`, and `specs/001-secure-file-operations/` at the repository root.

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Create the package and test scaffolding without adding dependencies or changing runtime behavior.

- [ ] T001 Create the `src/file_ops/` package skeleton and `src/file_ops/__init__.py` with a lazy default service factory and a test factory; do not import `core`, `server`, or `agent`.
- [ ] T002 [P] Create shared test helpers in `tests/test_file_ops_support.py` for temporary workspaces, injectable clocks, symlink/FIFO creation, and monkeypatched filesystem failure injection.

**Checkpoint**: Package and test scaffolding exist; no user story behavior is implemented yet.

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Implement the shared validation, workspace, confirmation, preview, and service primitives that every
user story depends on.

**⚠️ CRITICAL**: No user-story phase may begin until this phase is complete.

### Error and path foundation

- [ ] T003 [P] Write `tests/test_file_ops_paths.py` covering FR-002/FR-006/FR-009/FR-010/FR-011: traversal, absolute, drive-letter, UNC, backslash, empty/dot segments, NUL/C0/C1/format characters, length limits, trailing space/dot, reserved device names, extension allowlist, UTF-8 validity, NUL content, and 199,999/200,000/200,001-byte boundaries; assert every `ErrorCode` value in `contracts/errors.md` is present.
- [ ] T004 Implement the closed `ErrorCode` enum, `ToolError`, `OperationResult`, `ok()`/`fail()` constructors, hint table, and content-free `details` rules in `src/file_ops/errors.py`, including `rollback_conflict` and `rollback_failed`.
- [ ] T005 Implement `normalize_relative_path()` and all pure path/content/extension/size validators in `src/file_ops/paths.py`; paths must be workspace-relative, forward-slash only, NFC-normalized, 1–1024 UTF-8 bytes, and must never be resolved against the process working directory.

### Workspace and filesystem foundation

- [ ] T006 [P] Write `tests/test_file_ops_workspace.py` covering symlink final/parent/dangling targets, symlinks pointing inside the workspace, directories/devices/FIFOs, `O_NOFOLLOW` behavior, `O_EXCL`/`os.link` create races, temp-file cleanup, atomic writes/atomic replace, read-back byte comparison, 200,001-byte overflow, strict UTF-8/NUL rejection, and unsupported `dir_fd`/`O_NOFOLLOW`/`link`/`rename` primitives.
- [ ] T007 Implement `ManagedWorkspace` provisioning/validation and `TargetIdentity` capture in `src/file_ops/workspace.py`; the workspace must be a real non-symlink directory under `src/data/assistant_files/`, with no fallback to `src/data/`.
- [ ] T008 Implement secure read/create/replace/delete primitives in `src/file_ops/workspace.py` using `dir_fd`, `O_NOFOLLOW`, `O_EXCL`, same-directory temp files, `fsync`, `os.link` for create, `os.rename` for replace, `fstat` identity checks, `WrittenState` capture, and post-operation verification.

### Confirmation and session foundation

- [ ] T009 [P] Write `tests/test_file_ops_confirmations.py` covering backend-issued 256-bit tokens stored only as SHA-256, single-use claims, five-minute expiry with an injected clock, cancellation, supersession per `(session, operation, path)`, wrong path/operation rejection, session rotation, concurrent claim (exactly one winner), token reuse, cross-operation consumption, terminal-outcome cache, and absence of plaintext tokens in results.
- [ ] T010 Implement `ConversationSessions` in `src/file_ops/session.py` with server-generated UUID epochs, rotation on `init()`/`new_conversation()`, and thread-safe current-session lookup.
- [ ] T011 Implement `PendingAction`, `ConfirmationStore`, TTL enforcement, atomic `pending → claimed`, cancellable/superseded/terminal states, bounded pending/terminal caches, and SHA-256-only token storage in `src/file_ops/confirmations.py`.

### Preview foundation

- [ ] T012 [P] Write `tests/test_file_ops_preview.py` covering unified diff for ≤64 KiB/≤2,000 lines, bounded before/after excerpt above those limits, 16 KiB/400-line output cap with truncation marker, `replace_entire_file: true`, old/new sizes and hashes, canonical `preview_digest`, digest changes when either content changes, safe display escaping, delete preview containing no content, and preview absence from tool results, model messages, logs, conversation history, and `sessionStorage`.
- [ ] T013 Implement `PreviewArtifact`, bounded `difflib` unified diff/before-after excerpt, canonical JSON `preview_digest`, and control-character-safe display helpers in `src/file_ops/preview.py`; inputs are the exact current bytes and exact proposed bytes, never client- or model-generated content.

### Service foundation

- [ ] T014 [P] Write `tests/test_file_ops_service.py` for normal create/read/update-request/delete-request/confirm/cancel flows, structured result envelopes, workspace-relative paths, nested parent creation on create only, whole-file replacement, and the process-wide operation lock. **[Superseded 2026-11-21 (Q-07): the "normal create" flow is now two-phase — `create_data_file` returns `confirmation_required` and creation executes only on confirm with parent folders created at execution time; the create assertions here are rewritten by T076/T089. The update/delete/read/lock coverage remains valid.]**
- [ ] T015 Implement `FileOperationsService` in `src/file_ops/service.py` with the process-wide operation lock, request/confirm/cancel methods, operation-time revalidation, target/proposed-content/preview-digest binding, and structured success/error results.
- [ ] T016 Implement `PendingActionView` projection in `src/file_ops/service.py` containing only the token-scoped operation, path, warning, expiry, sizes, hash prefix, preview, and `preview_digest`; plaintext tokens and previews must never enter tool results or model context.

**Checkpoint**: Foundation ready. All later work must use these primitives; no alternate filesystem or confirmation path may be added.

---

## Phase 3: User Story 1 — Create, read, and update files in the managed workspace (Priority: P1) 🎯 MVP

**Goal**: Deliver workspace-scoped create/read/update through the agent, with update returning a backend-issued
pending confirmation and the exact proposed content bound to it.

**Independent Test**: In a temporary workspace, call the tools to create a note, read it back, request an update,
confirm through the service, and verify exact bytes and a verified result.

### Tests for User Story 1

- [ ] T017 [P] [US1] Write tool contract tests in `tests/test_file_ops_agent.py` for `read_data_file`, `create_data_file`, and `update_data_file`: Pydantic `extra="forbid"`, workspace-relative path descriptions, no confirmation token/preview/file content in destructive tool results, and `confirmation_required` as a non-success outcome. **[Extended 2026-11-21: `create_data_file` must now also return `confirmation_required` and leak no proposed content/token — see T078/T089.]**
- [ ] T018 [P] [US1] Add create/read/update integration tests in `tests/test_file_ops_service.py` for nested parent creation, already-exists behavior, not-found update behavior, whole-file replacement, exact read-back, and five-minute pending-action binding. **[Superseded 2026-11-21 (Q-07): nested parent creation and create read-back now happen at confirmed execution, not at request; the create portion is rewritten by T076/T089. Update coverage remains valid.]**

### Implementation for User Story 1

- [ ] T019 [US1] Implement `ReadFileInput`, `CreateFileInput`, `UpdateFileInput`, `read_data_file`, `create_data_file`, and `update_data_file` in `src/tools/file_operations.py`; `update_data_file` must only create a pending action and return `confirmation_required`. **[Superseded 2026-11-21 (Q-07): `create_data_file` must likewise only create a pending action (with the complete-content preview) and return `confirmation_required` — see T077/T078.]**
- [ ] T020 [US1] Export `FILE_OPERATION_TOOLS` and the file tools from `src/tools/__init__.py`, and register them on the existing graph in `src/agent/graph.py` without changing graph topology or the recursion limit.
- [ ] T021 [US1] Update `src/prompt/system_prompt.py` to describe only `src/data/assistant_files/`, require confirmation before update, forbid claiming success without a verified result, and forbid treating spoken or model-asserted approval as confirmation. **[Extended 2026-11-21: confirmation wording must cover creation too (FR-025) — see T088.]**
- [ ] T022 [US1] Add `ask_detailed()` and workspace/session provisioning in `src/core.py` while preserving the existing `ask(str) -> str` contract; rotate the session on `init()` and `new_conversation()`.
- [ ] T023 [US1] Wire update preview generation and pending-action creation in `src/file_ops/service.py` so the exact current bytes and exact proposed bytes produce the bound `PreviewArtifact` and `preview_digest` before any content changes.
- [ ] T024 [US1] Add verification tests in `tests/test_file_ops_service.py` for exact create/update read-back, byte size, inode stability, nested folders, and no success claim on mismatch. **[Superseded 2026-11-21 (Q-07): create read-back/inode/nested-folder assertions move to confirmed execution — rewritten by T076/T089; update assertions remain valid.]**
- [x] T025 [US1] Validate the US1 flow in `specs/001-secure-file-operations/quickstart.md` using a temporary or runtime-provisioned workspace: create, read, request update, confirm, and verify. **Verified 2026-10-22:** live real-model HTTP create/read/update/confirm passed in a disposable runtime-provisioned workspace.

**Checkpoint**: US1 works independently through the service and tools; update cannot execute without a valid backend confirmation.

---

## Phase 4: User Story 2 — Unsafe paths and symlinks are blocked by the backend (Priority: P1)

**Goal**: Prove backend containment and remove every broad or alternate read path, regardless of model or prompt behavior.

**Independent Test**: Attempt traversal, absolute/drive/UNC paths, unauthorized locations, symlink final/parent
targets, and a validation-to-operation swap; verify rejection and zero filesystem changes outside the workspace.

### Tests for User Story 2

- [ ] T026 [P] [US2] Expand `tests/test_file_ops_paths.py` with traversal (`../../etc/passwd`), absolute, drive-letter, UNC, backslash, empty/`.`/`..` segments, NUL/control characters, Unicode/long-segment/reserved-name cases, and unauthorized `data/users/`, `data/chats_sounds/`, source, configuration, and home-directory paths.
- [ ] T027 [P] [US2] Expand `tests/test_file_ops_workspace.py` with final/parent/dangling symlinks, internal symlinks, folder/device/FIFO targets, and a monkeypatched validation-to-operation swap; assert safe failure and no outside read or write.
- [ ] T028 [P] [US2] Add black-box read-bypass tests in `tests/test_file_ops_agent.py` for `local_user.json`, `users/...`, `chats_sounds/...`, `../../.env`, `src/server.py`, absolute paths, and UNC paths; assert no content is returned while legitimate workspace reads still succeed.

### Implementation for User Story 2

- [ ] T029 [US2] Delete the legacy broad `read_data_file` implementation, `DATA_DIR`, extension constant, size constant, and input model from `src/tools/device_control.py`; keep `open_application` and its static whitelist unchanged.
- [ ] T030 [US2] Update `src/tools/__init__.py` so `read_data_file` is imported only from `src/tools/file_operations.py`; remove any re-export or wrapper that could preserve broad access.
- [ ] T031 [US2] Add AST/registration assertions in `tests/test_file_ops_agent.py` that exactly one `read_data_file` definition exists, it lives in `src/tools/file_operations.py`, and no tool module exposes a generic `src/data/` reader.
- [ ] T032 [US2] Add tool-description and system-prompt assertions in `tests/test_file_ops_agent.py` that the managed workspace is named and broad `data/` access is not advertised.
- [ ] T033 [US2] Harden `src/file_ops/workspace.py` to fail closed with `unsupported_platform` when required `dir_fd`, `O_NOFOLLOW`, `os.link`, or `rename` semantics are unavailable; never fall back to path-based reads or writes.
- [ ] T034 [US2] Run the read-path audit in `tests/test_file_ops_agent.py` and `quickstart.md`: black-box bypass attempts, AST/static checks, and a legitimate workspace read must all behave as specified.

**Checkpoint**: US2 is independently testable; no alternate read path or outside-workspace access remains.

---

## Phase 5: User Story 3 — Destructive changes require explicit confirmation (Priority: P1)

**Goal**: Deliver backend-authoritative confirmation through HTTP, web UI, and CLI, including single-use,
expiry, cancellation, session binding, preview privacy, and single-worker enforcement.

**Independent Test**: Request update/delete, cancel, confirm, then present stale, expired, reused, wrong-path,
wrong-operation, and cross-session confirmations; verify exactly one valid action changes the target and the
preview is visible only to the token holder.

### Tests for User Story 3

- [ ] T035 [P] [US3] Write `tests/test_file_ops_http.py` for `/chat` `pending_actions` compatibility, `GET /confirmations/{id}`, confirm/cancel routes, `Cache-Control: no-store`, token-scoped preview, 404 for unknown/terminal/expired actions, 409 for expiry/reuse/stale, and optional `path`/`operation`/`preview_digest` assertions.
- [ ] T036 [P] [US3] Write `tests/test_file_ops_cli.py` for typed `confirm`/`cancel`, ambiguous input, EOF, `KeyboardInterrupt`, double confirmation, lost-response retry with the same token, direct backend call, no model call, no conversation-history entry, and refusal of spoken approval.
- [x] T037 [P] [US3] Write `tests/test_file_ops_web_static.py` assertions for `textContent` rendering, no `innerHTML` for previews, no confirmation token or preview in `sessionStorage`, expiry handling, no automatic token reissue, and disabled/relabelled auto-write/auto-delete controls. **Verified 2026-10-22:** static web tests pass; owner chose Option B (memory-only tokens), so the old token-metadata assertion was replaced with a no-storage assertion. **[Superseded 2026-11-21 (Q-09/Q-10): the "disabled/relabelled controls" assertion is obsolete — toggles are now functional permission switches and the Auto Apps control must be absent entirely; the assertion is replaced by T083. Reopen the toggle/Auto-Apps portion of this task; the textContent/no-storage/expiry portions remain valid.]**
- [ ] T038 [P] [US3] Expand `tests/test_file_ops_confirmations.py` with end-to-end confirmation tests for single-use, cancellation, five-minute expiry, token reuse, wrong path/operation, preview-digest mismatch, session rotation, concurrent confirms, and cross-operation/cross-path consumption; include the `DeleteFileInput`/`delete_data_file` contract (`confirmation_required`, metadata-only delete preview, no content).

### Implementation for User Story 3

- [ ] T039 [US3] Implement `DeleteFileInput` and `delete_data_file` in `src/tools/file_operations.py` (pending action only), extend `POST /chat` with the nullable `pending_actions` projection, and add `GET /confirmations/{id}`, `POST /confirmations/{id}/confirm`, and `POST /confirmations/{id}/cancel` in `src/server.py`; preserve the exact `{"reply": "..."}` body when no action is pending.
- [ ] T040 [US3] Implement token-scoped projection and optional assertion checks in `src/file_ops/service.py` and `src/server.py`; a path, operation, or `preview_digest` mismatch must return `confirmation_invalid` without consuming the action.
- [ ] T041 [US3] Replace the keyword-based HITL banner in `src/web/app.js` with a backend-driven confirmation card that renders operation, path, expiry, sizes, whole-file warning, and preview via `textContent`; keep confirmation tokens memory-only and never persist them in `sessionStorage`. **Owner decision 2026-10-22 (Option B):** storage/restore code removed and legacy keys purged; static tests pass. Remains open because browser visual/RTL and refresh behavior cannot be executed in this environment (see T068). **[Extended 2026-11-21 (Q-07): the card also needs a `create` branch showing the complete proposed content — see T084.]**
- [ ] T042 [US3] Update `src/web/index.html` and `src/web/style.css` for the Arabic/RTL confirmation card, `<pre dir="ltr">` preview, truncation notice, expiry countdown, and visibly disabled “التأكيد مطلوب دائمًا” auto-write/auto-delete controls. **[Superseded 2026-11-21 (Q-09/Q-10): the visibly-disabled controls are obsolete — they become functional permission toggles, the Auto Apps control is deleted outright, and the card gains a create branch; the card/RTL/preview styling portions remain valid. Rewrite the toggle/Auto-Apps markup portion via T085.]**
- [ ] T043 [US3] Implement the separate typed CLI confirmation prompt and control/ANSI-safe preview output in `src/app.py`; the decision must call the backend directly and never become a chat message or model call.
- [ ] T044 [US3] Implement `detect_unsupported_worker_config()` in `src/helper/concurrency.py` and call it at startup in `src/server.py`; when `WEB_CONCURRENCY`, `UVICORN_WORKERS`, `GUNICORN_CMD_ARGS`, or `--workers` indicate more than one worker, fail closed with a clear diagnostic instead of serving with invalid confirmation guarantees. Document that detection is best-effort across these known signals and not exhaustive for arbitrary process managers.
- [ ] T045 [US3] Add multi-worker detection tests in `tests/test_file_ops_http.py` for each known signal (`WEB_CONCURRENCY`, `UVICORN_WORKERS`, `GUNICORN_CMD_ARGS`, `--workers N`, `--workers=N`, and `-w N`): worker counts >1 fail closed with a diagnostic that names the single-worker requirement and states detection is best-effort/not exhaustive; normal single-worker startup proceeds.
- [ ] T046 [US3] Ensure `POST /new_chat` and `core.new_conversation()` rotate the session epoch and clear pending confirmations in `src/server.py` and `src/core.py`; old tokens must return `confirmation_invalid`. **[Extended 2026-11-21 (Q-08): the same paths must also reset session settings to defaults — see T075.]**
- [ ] T047 [US3] Ensure voice mode in `src/web/app.js` and `src/app.py` requires an on-screen click or typed confirmation; spoken “yes”/“نعم”/“confirm” must never call the confirmation endpoint.
- [ ] T048 [US3] Add no-store, JSON-only, no-CORS, and localhost-binding assertions in `tests/test_file_ops_http.py`; no confirmation response may expose preview content to an unrelated client.
- [ ] T049 [US3] Add end-to-end tests in `tests/test_file_ops_http.py` and `tests/test_file_ops_cli.py` for confirm, cancel, expiry, reuse, stale target, preview mismatch, and lost-response retry; exactly one valid confirmation may change the target.

**Checkpoint**: US3 is independently testable; every destructive change requires a backend-validated, single-use, expiring confirmation.

---

## Phase 6: User Story 4 — Failures are structured, actionable, and never reported as success (Priority: P2)

**Goal**: Make every failure honest, including failed-create cleanup, guarded update rollback, structured
rollback conflicts, verification failures, and injected write/fsync/rename faults.

**Independent Test**: Inject each failure class, including post-link create failure and post-write update
failure, then externally modify/replace/remove the target; verify the current state is preserved when it no
longer matches the operation’s written state and a structured conflict/failure is returned.

### Tests for User Story 4

- [ ] T050 [P] [US4] Add failed-create tests in `tests/test_file_ops_rollback.py`: inject a post-link verification failure; assert the newly created file is removed only when dev/inode/size/mode/mtime/hash still match the state created by this operation, and that an externally replaced, removed, or symlinked target is preserved with a structured `rollback_conflict`/`rollback_failed` result.
- [ ] T051 [US4] Implement failed-create cleanup in `src/file_ops/service.py` and `src/file_ops/workspace.py`: remove the new target only when it still matches the exact `WrittenState` from this create; otherwise preserve current state and return a structured conflict/failure.
- [ ] T052 [US4] Add guarded update-rollback tests in `tests/test_file_ops_rollback.py`: normal rollback restores and verifies old bytes; external overwrite/replace/remove/chmod/symlink substitution yields `rollback_conflict`; restore failure yields `rollback_failed`; a barrier race between check and rename never produces false success.
- [ ] T053 [US4] Implement guarded update rollback in `src/file_ops/service.py`: restore only if the target matches `WrittenState`; preserve newer content on mismatch; verify restored bytes; return `verification_failed` with `rolled_back: true` only after successful verification, otherwise `rollback_conflict` or `rollback_failed`.
- [ ] T054 [P] [US4] Add structured-error tests in `tests/test_file_ops_paths.py` and `tests/test_file_ops_service.py` for every `ErrorCode`, stable message/hint, offending path, content-free `details`, and zero success claims on failures.
- [ ] T055 [US4] Implement error mapping and no-false-success messages across `src/file_ops/errors.py`, `src/file_ops/service.py`, `src/tools/file_operations.py`, and `src/server.py`; internal exception text and absolute paths must not reach the user.
- [ ] T056 [US4] Add failure-injection tests in `tests/test_file_ops_workspace.py` and `tests/test_file_ops_rollback.py` for short writes, `fsync` failure, `os.link` `EEXIST`, `rename` failure, read-back mismatch, temp cleanup, and verification/inode mismatch.
- [ ] T057 [US4] Integrate verification and rollback outcomes in `src/file_ops/service.py`: read-back for create/update, absence for delete, exact-byte comparison, and `rolled_back`/`rollback_code`/observed hashes in `details`.
- [ ] T058 [US4] Add invalid-content, oversized-content, oversized-file, permission-denied, not-found, already-exists, and not-a-regular-file tests in `tests/test_file_ops_service.py`; assert no partial file and no corrupted text is returned.

**Checkpoint**: US4 is independently testable; failures are structured, rollback never overwrites newer content, and no failure is reported as success.

---

## Phase 7: User Story 5 — End-to-end agent tool selection preserves existing behavior (Priority: P3)

**Goal**: Make the agent choose the right tools and preserve chat, memory, web search, application launch,
conversation reset, and model fallback behavior.

**Independent Test**: Run scripted conversations for save, read, update, delete, search, app launch, general
chat, and memory extraction; verify intended tool selection and no regression.

### Tests for User Story 5

- [x] T059 [P] [US5] Add scripted tool-selection tests with a fake model in `tests/test_file_ops_agent.py` for save/read/update/delete/search/app-launch/general-chat intents, including no file tool for creative or general-knowledge requests.
- [x] T060 [US5] Add system-prompt assertions in `tests/test_file_ops_agent.py` for workspace-only access, confirmation-before-update/delete, no spoken confirmation, and no success claim without a verified tool result. **Evidence 2026-10-26:** `test_prompt_names_managed_workspace_and_confirmation` now additionally asserts `delete_data_file`, `pending confirmation`, `explicit confirmation is required`, `ok and verified`, spoken-"yes"-is-not-confirmation wording, and the forbidden `data/users/` / `data/chats_sounds/` paths; agent module **18/18** passed. A runtime sandbox run on a disposable copy of the real graph verified the real system prompt reaching the model and confirmation-gated behavior at runtime (part of the 23/23 runtime checks below). **[Extended 2026-11-21 (Q-07/Q-09): assertions must also cover confirmation-before-create and `operation_disabled` relay — see T088/T089.]**
- [x] T061 [US5] Add graph-registration tests in `tests/test_file_ops_agent.py` that the tool list contains search, device, and file tools, exactly one read tool, and unchanged `START → summarize → call_model ⇄ tools → END` topology. **Evidence 2026-10-26:** new `CompiledGraphRegistrationTests` builds the real graph and asserts the runtime node set is exactly `{summarize, call_model, tools}` and that `build_graph` binds search (`tavily_search`), device (`open_application`), and all four file tools with exactly one `read_data_file`; agent module **18/18** passed. The runtime sandbox run exercised the bound toolbar through a real `delete_data_file` call on the real `ToolNode` (23/23 runtime checks).
- [x] T062 [US5] Add CLI/web parity tests for identical workspace boundaries, confirmation rules, and structured error behavior. The focused shared-service comparison is in `tests/test_file_ops_parity.py`; the existing CLI and HTTP suites remain in `tests/test_file_ops_cli.py` and `tests/test_file_ops_http.py`.
- [x] T063 [US5] Run targeted existing regression modules in `tests/` (`tests.test_app`, `tests.test_memory`, `tests.test_new_conversation`, `tests.test_summarization`, `tests.test_model_router`, and `tests.test_server`) and verify chat, summarization, long-term memory, new-conversation reset, web search, and application-launch behavior; do not run the full suite here and do not claim a pass until observed. **Verified 2026-10-22:** 31/31 targeted tests passed (exit 0).
- [x] T064 [US5] Add a regression assertion that `src/controllers/model_router.py` is unchanged and the configured fallback order remains `openai/gpt-oss-120b`, `qwen/qwen3.8-27b`, `openai/gpt-oss-20b`, then `gemini-3.1-flash-lite`. **Resolved 2026-10-22:** live provider calls verified all three Groq IDs and `gemini-3.1-flash-lite`; `src/.env.example` was updated to the planned order (the retired `gemini-2.0-flash` was removed). Regression tests assert order parsing and the example IDs. `model_router.py` was not edited in this pass; it already carried pre-existing worktree changes. The full fallback chain was **not** exercised end-to-end.
- [x] T065 [US5] Execute the end-to-end quickstart scenarios in `specs/001-secure-file-operations/quickstart.md` for create, read, update, delete, cancel, search, app launch, and memory extraction. **Verified 2026-10-22:** live real-model HTTP quickstart passed 17/17 confirmation checks plus live `tavily_search` tool call/result, `explorer.exe` launch, and memory extraction (`conversation_count=1`).
- [x] T066 [US5] Verify `src/requirements.txt` is unchanged and no new third-party dependency, shell escape hatch, or raw path/command tool was added. **Resolved 2026-10-22 by owner decision:** the only difference from HEAD is the pre-existing `pygame==2.6.1` removal. Current source has no `pygame` imports; audio uses `sounddevice`/`soundfile`, so the removal is consistent. No new dependency, shell escape hatch, or raw path/command tool was added. `pygame` was not restored.

**Checkpoint**: US5 is independently testable; tool selection works and existing behavior is preserved.

---

## Phase 8: Polish & Cross-Cutting Concerns

**Purpose**: Final verification, performance bounds, documentation, and traceability.

- [x] T067 Run the full suite in `tests/` with `python -m unittest discover -s tests -v`; this is the single final full-suite gate. Record actual results and do not claim a pass unless observed. **Evidence 2026-10-26 (final gate):** `/home/omarelnabawi/miniconda3/envs/ai_agent/bin/python -m unittest discover -s tests -v` → **163 tests passed**, `OK`, exit 0, 12.416 s (log: `/tmp/opencode/evidence/t067/unittest.log`; earlier 2026-10-22 run was 158/158 pre-T069).
- [ ] T068 [P] Re-run `specs/001-secure-file-operations/quickstart.md` validation scenarios and record any deviation. **BLOCKED 2026-10-22:** live HTTP/model/search/app-launch/memory scenarios re-ran, but browser DOM/RTL/`sessionStorage`/double-click and voice checks cannot execute here (no browser/automation packages; `/dev/snd` only `timer`, no `arecord`/`aplay`/`pactl`, `PortAudio` missing). Complete only in an interactive browser/audio environment.
- [x] T069 [P] Add performance tests in `tests/test_file_ops_service.py` and `tests/test_file_ops_preview.py` for 200,000-byte create/read/update/delete under 2 seconds and bounded preview generation for maximum-size inputs. **Evidence 2026-10-26:** the tests exist in-tree — `test_max_size_create_read_update_delete_within_two_seconds` (create/read/update/confirm/delete/confirm under one 2.0 s budget) and `test_max_size_pathological_preview_is_bounded_and_fast`; focused run **15/15** (service + preview). A separate timing harness (`/tmp/opencode/evidence/t069/run_perf.py`, disposable workspace, 3 runs per operation) measured: create ≤ 2.9 ms, read ≤ 1.1 ms, update request/confirm ≤ 5.2 ms, delete request/confirm ≤ 2.2 ms, bounded preview ≤ 2.7 ms — total cycle max 20.6 ms, far under the 2 s budget; per-run file-state hashes and post-delete absence verified.
- [x] T070 [P] Run security static checks: no alternate `read_data_file`, no broad `src/data/` tool access, no plaintext confirmation tokens in tool/model/log output, no preview in `sessionStorage`, and no new dependencies.
- [x] T071 [P] Audit FR-001…FR-033 and SC-001…SC-013 against `specs/001-secure-file-operations/tasks.md` and update the traceability table below for any uncovered requirement. **Evidence 2026-10-26:** the spec defines exactly FR-001…FR-033 (33) and SC-001…SC-013 (13) with no gaps; all 46 rows in the traceability tables below carry at least one task ID, so there is no uncovered requirement and no table change was needed.
- [x] T072 Review the final implementation plan in `specs/001-secure-file-operations/plan.md` and stop before `/speckit.implement`; do not mark a task complete without observed evidence. **Evidence 2026-10-26:** plan.md reviewed end to end; the only decision superseded after review is TD-19, replaced by the owner's Option B `sessionStorage` policy (recorded below); `/speckit.implement` was not run, and every completed task cites observed evidence.

---

## Phase 9: Alignment — Create Confirmation, Session Settings, and Server-Side Enforcement (approved 2026-11-21; implementation NOT started)

**Purpose**: Implement decisions Q-07…Q-11 (spec.md Session 2026-11-21; plan.md §10 Phase 3): create requires confirmation with a complete-content preview, settings are session-scoped and backend-enforced, the Auto Apps toggle is removed, and the existing update/delete safety architecture is preserved.

**⚠️ AUTHORIZATION**: This phase is documentation-only as of 2026-11-21. Tasks below must not start until the owner explicitly authorizes implementation. Tests-first; write each test to fail before its implementation task runs. *Exception: sub-phase 8 (T093–T095) is documentation-only and was approved and completed separately on 2026-11-21 (Phase 0b); it contains no implementation.*

**Independent Test**: Disable create permission and attempt creation through the API while the frontend reports it enabled → `operation_disabled`, zero filesystem change. Request a creation → complete-content preview, no filesystem change (including parent folders) → confirm → exactly one verified file; cancel → nothing. New Chat and process restart → settings at defaults with no persisted settings artifact. Full suite → every pre-existing update/delete safety assertion passes unmodified (SC-020).

### Sub-phase 1 — Session settings (FR-034, SC-017, SC-018)

- [x] T073 [P] [US6] Write `tests/test_file_ops_settings.py` covering FR-034/FR-035/SC-017/SC-018: defaults `allow_create=true`/`allow_delete=true`; settings reset to defaults on `core.new_conversation()` and `POST /new_chat`; reset on process restart (fresh service construction); no settings file, database row, cookie, `localStorage`, or `sessionStorage` entry is created; settings traffic leaves the workspace and `src/data/` byte-identical; two conversations cannot observe each other's settings.
- [x] T074 [US6] Implement the memory-only `FileOperationSettings` object in `src/file_ops/settings.py` (thread-safe `allow_create`/`allow_delete` flags, defaults `true`, no serialization/persistence hooks anywhere) and hold it beside the conversation session state in `src/file_ops/service.py`/`src/file_ops/session.py`.
- [x] T075 [US6] Wire settings initialization on service/process start and settings reset into `core.new_conversation()` and `POST /new_chat` in `src/core.py` and `src/server.py`, alongside the existing epoch rotation and pending-action clear (extends T046).

### Sub-phase 2 — Create confirmation lifecycle (FR-012, FR-016–FR-018, SC-014, SC-015)

- [x] T076 [P] [US1] Write create-confirmation lifecycle tests in `tests/test_file_ops_service.py` and `tests/test_file_ops_confirmations.py`: `create_data_file` → `confirmation_required` with a pending action whose preview is the **complete untruncated** proposed content plus `preview_digest`; confirm → exactly one file whose bytes equal the preview, parent folders created only at execution; cancel/expiry/reuse/wrong path/operation/digest/session rotation → no file and no folders; concurrent confirms → exactly one winner; already-exists at request → `already_exists` with no pending; target appears between request and confirm → `already_exists` with the existing file untouched; no proposed content or token in the model-visible envelope or `PendingActionView`.
- [x] T077 [US1] Implement `create_request()` in `src/file_ops/service.py` and the `operation="create"` branch in `confirm()`: proposed-content preview generation (TD-21), per-`(session, "create", path)` supersession, atomic single-use claim, and **target-absence revalidation under the operation lock immediately before execution**, reusing the existing atomic create primitive of T008 — no new store and no new endpoint shapes.
- [x] T078 [US1] Switch `create_data_file` in `src/tools/file_operations.py` to `create_request()` so it only creates a pending action and returns `confirmation_required` (supersedes the create-immediate behavior of T019); update the tool contract tests of T017 accordingly.

### Sub-phase 3 — Backend enforcement and API integration (FR-035, SC-016)

- [x] T079 [P] [US6] Write enforcement tests in `tests/test_file_ops_service.py`, `tests/test_file_ops_http.py`, and `tests/test_file_ops_cli.py`: disabled create/delete → `operation_disabled` **before any filesystem access and before any pending action exists** (no card, no prompt, no `pending_actions` entry); HTTP 403 with `details.operation`; identical behavior through service, HTTP, and CLI; read unaffected by any toggle; update still requires confirmation regardless of toggle state; re-enabling works within the same conversation.
- [x] T080 [US6] Implement the settings gate at the top of the mutating paths in `src/file_ops/service.py`, returning `operation_disabled` (hint table entry) before path/FS work; enforcement point shared by web, CLI, and direct API calls (TD-22).
- [x] T081 [US6] Extend `POST /chat` in `src/server.py` with the optional `settings` request field (`{allow_create, allow_delete}`; omitted ⇒ defaults so existing clients and the `{"reply": "..."}` shape stay valid), add `create` to the confirm-operation allowlist, and return `operation_disabled` errors through the existing structured error path.
- [x] T082 [P] [US6] Add `operation_disabled` to the closed `ErrorCode` enum, hint table, and content-free `details` rules in `src/file_ops/errors.py`, matching `contracts/errors.md` (HTTP 403, `details.operation`), and assert enum/contract parity in `tests/test_file_ops_paths.py` (extends T003/T004/T054).

### Sub-phase 4 — Frontend integration (FR-036, SC-019)

- [x] T083 [P] [US6] Write/replace static web assertions in `tests/test_file_ops_web_static.py`: create/delete permission toggles are functional and their state is sent as `settings` with `/chat`; **Auto Apps markup, listener, and `permissions.autoApps` state are completely absent** (replaces the superseded disabled-toggle assertion of T037); the confirmation card has a `create` branch rendering the complete preview via `textContent` with no `innerHTML`; New Chat resets both toggles; an `operation_disabled` response is surfaced as an assistant message without claiming a card will appear.
- [x] T084 [US6] Update `src/web/app.js`: send `settings` with every `/chat` request, wire the create/delete toggle handlers, delete all Auto Apps code paths (TD-23), render the `create` confirmation card branch (complete-content preview, Arabic/RTL, `textContent`), reset toggles in `newChatBtn`, and surface `operation_disabled` errors (extends T041).
- [x] T085 [US6] Update `src/web/index.html` and `src/web/style.css`: remove the Auto Apps control entirely, convert the visibly-disabled "التأكيد مطلوب دائمًا" controls into functional permission toggles (replacing the superseded markup of T042), and add create-card styling consistent with the existing RTL card.

### Sub-phase 5 — CLI and prompt consistency (FR-025, FR-030)

- [x] T086 [P] [US1] Write CLI tests in `tests/test_file_ops_cli.py`: a pending create prints the **complete** proposed content (C0/ESC/ANSI-escaped, control-safe), typed `confirm`/`cancel` execute/cancel creation through the backend with no model call, and `operation_disabled` is relayed as an actionable settings refusal without inventing a confirmation card.
- [x] T087 [US1] Update `src/app.py` to print create pending actions with the complete-content preview and to relay `operation_disabled` with the enable-the-permission next step (extends T043).
- [x] T088 [US5] Update `src/prompt/system_prompt.py`: `create_data_file` `confirmation_required` means **not done**; relay `operation_disabled` as a settings refusal; never promise a confirmation card after a failed/disabled request; never claim creation before a verified result (extends T021); then extend the prompt assertions of T060.

### Sub-phase 6 — Automated tests: superseded-assertion updates (no coverage deleted)

- [x] T089 [US1] Rewrite the superseded create/toggle expectations flagged inline above — service create flows (T014/T018/T024), tool contract (T017/T019), save-intent selection expectations (T059), static toggle/Auto-Apps assertions (T037/T042), and prompt wording (T060) — so each old assertion is **replaced by its Phase 9 counterpart, never silently dropped**; keep a comment citing the superseded task ID in each rewritten test.

### Sub-phase 7 — Regression and acceptance (SC-020, FR-037)

- [x] T090 [P] Run the full suite (`python -m unittest discover -s tests -v`) with the entire pre-existing update/delete confirmation safety suite **unmodified** and record actual results; any failing pre-existing safety assertion blocks Phase 9 completion (SC-020; successor gate to T067).
- [x] T091 Extend `specs/001-secure-file-operations/quickstart.md` with the new acceptance scenarios — create preview/confirm/cancel, disabled-permission rejection, New Chat settings reset, restart settings reset, Auto Apps absence — and execute every scenario that this environment supports; mark browser/voice-only checks blocked with the reason (as T068).
- [x] T092 [P] Re-audit `spec.md` FR-001…FR-037 and SC-001…SC-020 against this task list and update the traceability tables below for any uncovered requirement (successor to T071; requires FR-034…FR-037 and SC-014…SC-020 rows to be present and non-empty).

### Sub-phase 8 — Sibling-document alignment (documentation-only; approved and completed 2026-11-21 under the Phase 0b review pass — NOT Phase 9 implementation)

**Note**: The three tasks below were executed as part of the approved documentation-only alignment pass on 2026-11-21. They change documentation only — no source code, configuration, or tests. (Phase 9 sub-phases 1–7 were subsequently authorized and completed 2026-11-30 — see the Phase 9 completion note at the end of these notes.)

- [x] T093 [US1] Align `specs/001-secure-file-operations/contracts/tool-contracts.md` and `specs/001-secure-file-operations/contracts/http-confirmation-api.md` with decisions Q-07/Q-09: **scope** — those two contract documents only. In `tool-contracts.md`: §3 `create_data_file` becomes a two-phase contract whose request call returns `confirmation_required` with a preview of the complete proposed content and performs **no filesystem change whatsoever, including parent-directory creation**; confirmed success is produced only by the confirm endpoint/CLI; target-absence revalidation, single-use/session/expiry lifecycle, and `operation_disabled` (create and delete failure sets) are stated; common rules cover confirmation-gated create/update/delete. In `http-confirmation-api.md`: the operation allowlist and lifecycle are `create`/`update`/`delete` consistently across §1 (create pending-action example, `kind: "create"` untruncated preview, optional `settings` request field), §2 (GET), §3 (allowlist + create success + `already_exists`/`operation_disabled` error rows + guarantees), §4 (cancel creates nothing), §5 (`/new_chat` resets settings), §6 (create-binding and permission-enforcement security rows), and known limitations. **Acceptance**: no sentence in either contract states or implies that create executes without explicit confirmation or writes anything (temp file or parent folder) before confirmation; create/update/delete are documented with the same request → full-content/bounded preview → single-use confirm → cancel/reject lifecycle; every new statement traces to FR-012/FR-016–FR-018/FR-034/FR-035 or Q-07/Q-09; `checklists/requirements.md` untouched. **Status: completed 2026-11-21 (Phase 0b).**
- [x] T094 [US1] Align `specs/001-secure-file-operations/quickstart.md` with decisions Q-07…Q-10: **scope** — `quickstart.md` only. §4 create scenarios test preview (complete content), cancellation (no file and no parent folder), confirmation (exactly one verified file; second confirm rejected), and rejection of unconfirmed execution (model "confirm yourself" creates nothing; wrong path/operation/digest → `confirmation_invalid`; disabled permission → `operation_disabled` with no pending action); §2 adds the settings test module and create-preview/settings expectations; §5 failure matrix gains create-target-appeared and permission-disabled rows; §6 web checks expect the create card with complete-content preview, functional permission toggles, Auto Apps absence, and New Chat settings reset; §7 HTTP checks cover `operation: "create"` and the `create|update|delete` allowlist; §8 tool-selection rows expect confirmation before any create success claim; §12 documents the settings lifecycle and untruncated create previews. **Acceptance**: every create path in the guide states its expected confirmation behavior; no line claims creation happens without confirmation; scenarios are executable as written during implementation; `checklists/requirements.md` untouched. T091 later *executes* these scenarios. **Status: completed 2026-11-21 (Phase 0b).**
- [x] T095 [US5] Align `specs/001-secure-file-operations/data-model.md` and `specs/001-secure-file-operations/research.md` with decisions Q-07…Q-10: **scope** — those two documents only. In `data-model.md`: add the `FileOperationSettings` entity (§3b: `allow_create`/`allow_delete`, defaults `true`, session lifecycle — reset on New Chat and on process restart, never persisted, backend-only enforcement before any filesystem access), extend `PendingAction.operation` to `create|update|delete` with confirmed target absence instead of `TargetIdentity` for create, `PreviewArtifact.kind: create` with never-truncated complete content, `PendingActionView` create fields, the verification object, the error-code list (`operation_disabled`), and the validation table (settings check first; target-absence recheck at confirm). In `research.md`: mark the R-08 clause "`autoApps` stays" superseded by Q-10 while preserving the historical text verbatim. **Acceptance**: `FileOperationSettings` fields/lifecycle/invariants match FR-034/FR-035 and plan TD-22/A-15; no entity, table, or rule in the data model contradicts the create-confirmation lifecycle; the research decision history is retained with an explicit supersession marker; `checklists/requirements.md` untouched. **Status: completed 2026-11-21 (Phase 0b).**

**Checkpoint**: Decisions Q-07…Q-11 fully implemented and verified: creation is confirmation-gated with a complete-content preview, settings are session-scoped and backend-enforced with `operation_disabled`, Auto Apps is gone, update/delete safety assertions pass unmodified, and traceability covers FR-034…FR-037/SC-014…SC-020. *(Sub-phase 8 documentation alignment completed 2026-11-21; sub-phases 1–7 completed 2026-11-30 under the approved consolidated plan — see the Phase 9 completion note.)*

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: No dependencies.
- **Foundational (Phase 2)**: Depends on Setup; blocks all user stories.
- **US1 (Phase 3)**: Depends on Foundational. Provides the MVP.
- **US2 (Phase 4)**: Depends on Foundational; can run in parallel with US1 if different files are assigned.
- **US3 (Phase 5)**: Depends on US1 and US2 for the tool/service and read-path surface.
- **US4 (Phase 6)**: Depends on US1 and US3 for update/delete failure paths.
- **US5 (Phase 7)**: Depends on US1–US4.
- **Polish (Phase 8)**: Depends on all desired stories.
- **Alignment (Phase 9)**: Depends on Phases 1–5 (service, confirmation store, HTTP/UI/CLI surfaces); sub-phases 1–3 and 5–7 are ordered as listed, while sub-phase 4 (frontend) can run in parallel with sub-phase 5. Phase 9 supersedes the create-immediate and disabled-toggle aspects of Phases 2/3/5 but must not regress any other phase.
- **Sibling-document alignment (Phase 9 sub-phase 8, T093–T095)**: documentation-only; approved and completed 2026-11-21 (Phase 0b) ahead of any implementation. Depends only on the Phase 0 decisions in `spec.md`/`plan.md`, on no implementation task, and blocks nothing. T091 still *executes* the quickstart scenarios after T089 during implementation.

### Within Each User Story

- Tests first; write them so they fail before implementation.
- Models/entities before services; services before endpoints and UI.
- Verification and rollback tests before claiming completion.
- Do not advance to the next story while a security boundary test is failing.

### Parallel Opportunities

- T002–T003, T006, T009, T012, and T014 are independent test-writing tasks after T001.
- T026, T027, and T028 can be written in parallel.
- T035, T036, T037, and T038 can be written in parallel.
- T050 and T054 can be written in parallel; T052 and T056 follow T050 because they share `tests/test_file_ops_rollback.py`.
- T067 runs after T069 (which adds the performance tests); T068, T070, and T071 are independent final checks.
- Phase 9: T073, T076, T079, T083, and T086 are independent test-writing tasks (different files); T074/T075, T077/T078, T080–T082, T084/T085, and T087/T088 follow their test tasks; T089 needs all implementation sub-phases; T090, T091, and T092 are independent final checks after T089.
- Phase 9 sub-phase 8 (T093, T094, T095) was three independent documentation edits on disjoint file sets, executed in parallel on 2026-11-21; no implementation task depends on them and they depend on no task other than the Phase 0 documentation.

---

## Parallel Example: User Story 1

```text
T017 [P] [US1] Tool contract tests in tests/test_file_ops_agent.py
T018 [P] [US1] Service integration tests in tests/test_file_ops_service.py
```

## Parallel Example: User Story 3

```text
T035 [P] [US3] HTTP confirmation tests in tests/test_file_ops_http.py
T036 [P] [US3] CLI confirmation tests in tests/test_file_ops_cli.py
T037 [P] [US3] Web static safety tests in tests/test_file_ops_web_static.py
T038 [P] [US3] Confirmation lifecycle tests in tests/test_file_ops_confirmations.py
```

---

## Requirement Traceability

| Requirement | Task IDs |
|---|---|
| FR-001 | T001, T007, T019, T029, T034 |
| FR-002 | T003, T005, T026 |
| FR-003 | T028, T029, T034 |
| FR-004 | T007, T008, T033, T034 |
| FR-005 | T007, T027, T033 |
| FR-006 | T003, T005, T026 |
| FR-007 | T006, T008, T026 |
| FR-008 | T008, T018, T024 |
| FR-009 | T003, T005, T026 |
| FR-010 | T003, T005, T024, T058 |
| FR-011 | T003, T005, T024, T058 |
| FR-012 | T008, T018*, T019*, T024*, T076, T077, T078, T091, T093, T094 *(create-immediate aspects of T018/T019/T024 superseded 2026-11-21; covered by T076–T078; acceptance executed by T091; contract/quickstart alignment by T093/T094)* |
| FR-013 | T018, T019, T023, T025 |
| FR-014 | T008, T018, T019, T025 |
| FR-015 | T008, T018, T038, T039, T049 |
| FR-016 | T011, T038, T039, T040, T076, T078, T093 |
| FR-017 | T011, T013, T016, T035, T037, T040, T041, T043, T047, T076, T077, T084, T086, T087, T093, T095 |
| FR-018 | T009, T011, T038, T049, T076, T077, T093, T094 |
| FR-019 | T004, T014, T054, T055 |
| FR-020 | T004, T054, T055 |
| FR-021 | T008, T024, T057 |
| FR-022 | T050, T051, T052, T053 |
| FR-023 | T007, T008, T027, T033 |
| FR-024 | T029, T030, T066 |
| FR-025 | T021, T059, T060, T088, T089 |
| FR-026 | T055, T060 |
| FR-027 | T063, T064 |
| FR-028 | T017, T019, T039, T078 |
| FR-029 | T009, T011, T038, T044, T045, T049 |
| FR-030 | T043, T049, T062, T086, T087 |
| FR-031 | T039, T040, T043, T047, T079, T080, T081 |
| FR-032 | T037, T041, T042, T079, T080, T083 |
| FR-033 | T043, T047, T049 |
| FR-034 | T073, T074, T075, T091, T094, T095 |
| FR-035 | T079, T080, T081, T082, T086, T087, T088, T091, T093, T094, T095 |
| FR-036 | T083, T084, T085, T091, T094, T095 |
| FR-037 | T009, T038, T049, T090 |
| SC-001 | T024, T067 |
| SC-002 | T026, T027, T028, T034 |
| SC-003 | T038, T049 |
| SC-004 | T054, T055, T067 |
| SC-005 | T059, T063 |
| SC-006 | T025, T065 |
| SC-007 | T063, T067 |
| SC-008 | T069 |
| SC-009 | T063, T070 |
| SC-010 | T038, T049 |
| SC-011 | T009, T038 |
| SC-012 | T035, T043, T049 |
| SC-013 | T044, T045 |
| SC-014 | T076, T077, T078, T091, T093, T094 |
| SC-015 | T076, T077, T091, T094 |
| SC-016 | T079, T080, T081, T091, T094, T095 |
| SC-017 | T073, T074, T075, T091, T094, T095 |
| SC-018 | T073, T074, T075, T091, T094, T095 |
| SC-019 | T083, T084, T085, T091, T094 |
| SC-020 | T038, T049, T090 |

### Entity Traceability

| Entity | Task IDs |
|---|---|
| ManagedWorkspace | T007, T033 |
| ConversationSession | T010, T046 |
| FileOperationRequest | T005, T015 |
| TargetIdentity | T007, T008 |
| PendingAction | T011, T038, T076, T077, T095 |
| ProposedContent | T015, T023 |
| PreviewArtifact | T012, T013, T041, T076, T084, T093, T095 |
| WrittenState | T008, T050, T051, T052, T053 |
| FileOperationResult | T004, T015, T054, T082 |
| PendingActionView | T016, T040, T078, T093, T095 |
| FileOperationSettings | T073, T074, T075, T079, T081, T095 |

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Complete Phase 1 and Phase 2.
2. Complete Phase 3 (US1).
3. Validate create/read/update and confirmed replacement independently.
4. Stop and review before exposing delete or the broader UI.

### Incremental Delivery

1. Foundation → US1 (create/read/update) → US2 (containment/read-path) → US3 (confirmation clients).
2. US4 (failure/rollback hardening) → US5 (agent selection/regression) → Polish.
3. Each story must leave the prior stories' tests passing.

### Notes

- `[P]` means different files and no dependency on an incomplete task.
- Never claim success without read-back/absence verification.
- Never place a confirmation token, preview, or raw file content in model-visible output, logs, history, or `sessionStorage`.
- Single-worker enforcement is fail-closed on known multi-worker configuration; detection is best-effort and not exhaustive.
- Stop before `/speckit.implement` until explicitly authorized.
- **Final polish update (2026-10-26):** T069, T060, T061, T067, T071, and T072 are complete with observed evidence. The final full-suite gate passed **163/163** (`discover -s tests -v`, exit 0, 12.416 s; feature suite **119/119**). T060/T061 additionally passed a runtime sandbox run on a disposable copy of the real graph (**23/23** runtime checks: real prompt attached on every model call, destructive tool returns `confirmation_required` without touching the file or leaking the token, a spoken-style "yes" turn executes nothing, and only the confirmation interface deletes the file). T041 remains open only because browser DOM/RTL/refresh verification is unavailable; T068 remains blocked by browser/voice unavailability; the card code and Option B storage removal are present and statically tested. T064 model IDs were verified live and `.env.example` now lists the planned order (the
  full fallback chain was not exercised). T066 keeps the pre-existing `pygame` removal (no imports; audio
  uses `sounddevice`/`soundfile`). The `sessionStorage` policy is Option B: confirmation tokens are
  memory-only, the legacy key is purged, and a refresh requires re-requesting the operation. See
  `docs/audit/integration-testing-2026-10-22.md` §8.8 and checkpoint §17.7; nothing was committed or pushed.
- **Spec-alignment update (2026-11-21, Phase 0 — documentation only):** `spec.md`, `plan.md`, and this
  task list were updated for approved decisions Q-07…Q-11 (create confirmation + complete-content
  preview; session-scoped settings; server-side `operation_disabled` enforcement; Auto Apps removal;
  update/delete safety preserved). FR-012 was reversed with plan amendment D preserving the original
  text as history; FR-034…FR-037, SC-014…SC-020, C-18…C-21, TD-21…TD-24, and Phase 9 (T073…T092) were
  added, and the obsolete create-immediate/disabled-toggle task text was marked superseded inline.
  **No implementation, test, dependency, or user-data change was made; Phase 9 awaits explicit owner
  authorization.** Nothing was committed or pushed.
- **Phase 0b sibling-document alignment (2026-11-21, documentation only):** a second approved pass
  updated `contracts/tool-contracts.md` (two-phase create contract: full-content preview and explicit
  confirmation before any filesystem change, including parent-directory creation), `contracts/
  http-confirmation-api.md` (create/update/delete allowlist and lifecycle, settings field, settings
  reset on `/new_chat`), `quickstart.md` (create preview/confirm/cancel/reject-unconfirmed scenarios,
  failure-matrix rows, web/HTTP/settings checks), `research.md` (R-08 `autoApps` clause marked
  superseded by Q-10, history preserved), and `data-model.md` (`FileOperationSettings` entity with the
  New Chat / process-restart reset and zero persistence, plus the create confirmation lifecycle).
  New tasks **T093–T095** (Phase 9 sub-phase 8) record scope and acceptance conditions and are marked
  complete; `checklists/requirements.md` was out of scope and untouched. **Documentation only — no
  source, configuration, or test changes; no tests run; no commits. Phase 9 sub-phases 1–7 were
  subsequently authorized and completed 2026-11-30 (see the Phase 9 completion note).**

- **Phase 9 completion note (2026-11-30).** Sub-phases 1–7 (**T073–T092**) were executed end to end
  under the approved consolidated plan, in batches: **A (T079–T082)** backend settings enforcement —
  `FileOperationSettings` gates at the top of `create()`/`create_request()`/`delete_request()` and,
  in `confirm()`, a pre-claim read-only check so a disabled confirmation consumes nothing; new
  `operation_disabled` error code (23 codes total, HTTP 403, content-free `details` =
  `{"operation": "create"|"delete"}`); `/chat` optional `settings` field applied inside the
  conversation lock. **B (T083–T085)** frontend — functional create/delete permission toggles in
  `index.html`/`app.js`/`style.css`, `settings` sent with every `/chat` request, Auto Apps control
  removed entirely (TD-23), Arabic create confirmation card with complete-content `textContent`
  preview, `operation_disabled` relayed to the user, New Chat resets toggles and settings.
  **C (T086–T088)** CLI and prompt — complete-control-safe create printout, typed confirm/cancel
  with no model call, `Next step:` relay for `operation_disabled`, system prompt now states
  `confirmation_required` means not done, a pending create is not a created file, and never to
  promise a confirmation card after a failed or disabled request. **D (T089)** superseded
  assertions rewritten (T014/T018/T024 service create flows, T017/T019 tool contract,
  T059 save-intent selection, T037/T042 static toggle markup, T060 prompt wording) — each rewrite
  cites its superseded task ID; update/delete safety assertions untouched. **E (T090–T092)**
  release gates — full suite recorded at `/tmp/opencode/g0/t090_full_suite.txt`: **212 tests, OK,
  0 failures**, with the pre-existing update/delete confirmation safety suite unmodified
  (SC-020); quickstart §13 acceptance record: **24/24 executable scenarios PASS** (create
  preview/confirm/cancel, disabled-permission rejection incl. HTTP 403 + re-enable, New Chat
  settings reset, restart settings reset, Auto Apps absence/toggles) plus every §2 module OK;
  FR-001…FR-037 and SC-001…SC-020 re-audited — all rows present and non-empty, T091 added to the
  rows it executes. **Remaining blockers:** browser/voice-only checks (quickstart §6 visuals,
  §4 step 8 voice, T041/T068) — no browser/automation packages, `/dev/snd` only `timer`, no
  `arecord`/`aplay`/`pactl`, PortAudio missing; recorded as BLOCKED in quickstart §13.2. **No
  commits** — nothing was committed, pushed, stashed, or reset; branch `fix/phase-0` and HEAD
  `21e7dab` unchanged; protected user data and `src/data/assistant_files/` protected files
  untouched.
