# Feature Specification: Reliable Agent Tool Usage and Secure File Operations

**Feature Branch**: `fix/phase-0` (current branch; no branch was created or switched by this specification run)

**Created**: 2026-10-21

**Revised**: 2026-11-21 — approved decisions (create confirmation + full-content preview, session-scoped
settings, server-side permission enforcement, Auto Apps removal, preservation of update/delete safety)
integrated; the earlier "create needs no confirmation" text is superseded and retained only as history

**Status**: Draft

**Input**: User description: "Reliable Agent Tool Usage and Secure File Operations — add backend-enforced file create, read, and update inside the project's managed data workspace, explicit user confirmation for deletion, structured and actionable errors, verified outcomes, and reliable end-to-end agent tool selection, without unrestricted filesystem access or shell execution."

## Clarifications

### Session 2026-10-21

- Q: Which files and directories may the agent access? → A: Only `src/data/assistant_files/`; access must not expand to other `src/data/` files or directories, and backend-enforced path containment and all existing security requirements remain in force.
- Q: How must deletion be confirmed? → A: Prefer an explicit confirmation button in the web UI, backed by an independent backend validation that treats the button click as a real user action and cannot be replaced by a model claim. Bind confirmation to the exact path, session, and target identity/content state; make it single-use and expire after five minutes. If a reliable UI confirmation cannot be supported, document the limitation and provide an equally explicit, backend-verified CLI confirmation flow rather than weakening the requirement.
- Q: Must replacing an existing file also be confirmed? → A: Yes. Updating an existing file requires a separate explicit confirmation, showing the workspace-relative path and warning that existing content will be replaced. Bind it to the exact path, session, and target identity/content state; reject stale, expired, reused, or mismatched confirmations; change nothing before valid confirmation. Creating a new file needs no extra confirmation, and creating a file that already exists must fail with an already-exists error. **[Superseded 2026-11-21: creation now requires explicit confirmation with a complete-content preview — see Session 2026-11-21. The already-exists rule remains in force.]**

### Session 2026-10-22

- Q: What must happen if the server is started with multiple workers? → A: Startup MUST fail closed with a clear diagnostic. Confirmation state and locks are in memory, so the backend supports exactly one process/worker. Detection covers the known signals `WEB_CONCURRENCY`, `UVICORN_WORKERS`, `GUNICORN_CMD_ARGS`, and `--workers`; it is best-effort and is not claimed to be exhaustive for arbitrary process managers or wrapper scripts. The system MUST NOT serve with invalid confirmation guarantees.

### Session 2026-11-21 (approved decisions; supersede conflicting earlier answers)

- Q: Must file creation be confirmed? → A: **Yes.** File creation MUST require explicit user confirmation before execution. The user MUST see a preview of the complete proposed file content before confirming. Creation MUST NOT modify the filesystem before confirmation. Confirmation MUST be single-use and session-bound. The backend MUST revalidate that the target file does not exist immediately before creation. This supersedes the 2026-10-21 answer that "creating a new file needs no extra confirmation"; the already-exists error rule remains in force.
- Q: How are file-operation settings scoped? → A: Settings are **session-scoped**: they belong to the current conversation, reset when the user starts a New Chat, reset when the application process restarts, and MUST NOT persist in files or databases.
- Q: How are permissions enforced? → A: Disabling a permission MUST cause the backend to reject the corresponding operation; frontend-only hiding or disabling is insufficient. Create and delete permissions MUST be enforced server-side. Update continues to require explicit confirmation regardless of permission-toggle behavior. Read does not require confirmation.
- Q: What happens to the Auto Apps toggle? → A: It is **removed from the planned scope**. It MUST NOT be left as a cosmetic or non-functional control, and this phase MUST NOT expand into implementing Auto Apps permission enforcement.
- Q: Are the existing update/delete safety guarantees changed? → A: **No.** The existing confirmation-based update and delete architecture is preserved; session isolation, identity validation, digest validation, single-use claims, and all other existing safety guarantees MUST NOT be weakened.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Create, read, and update files in the managed workspace (Priority: P1)

A user asks the assistant to save a note, read a stored file, or replace the contents of an existing file. Creation and replacement require an explicit confirmation showing what will be written; the assistant performs the operation inside the managed data workspace and reports success only after confirming the resulting file state.

**Why this priority**: File creation, retrieval, and update are the primary user value of this feature. Without them there is no file capability to secure.

**Independent Test**: In a clean workspace, ask the assistant to create a note, read it back, and update it after confirming. Verify the exact content and that every operation reports a verified result.

**Acceptance Scenarios**:

1. **Given** an empty managed workspace, **When** the user asks to save a note to a new relative path, **Then** a pending confirmation is created that shows the complete proposed file content, and only after explicit user confirmation is the file created with exactly the requested UTF-8 content, the response identifies its workspace-relative path, and the stored content is verified.
2. **Given** an existing file, **When** the user asks to update it without confirming, **Then** the response shows the workspace-relative path, warns that the existing content will be replaced, and changes nothing.
3. **Given** a pending update, **When** the user explicitly confirms it, **Then** the previous content is fully replaced, the new content is verified, and no partial or mixed content remains.
4. **Given** a pending update, **When** the user cancels it, **Then** the previous content remains unchanged and the response confirms that no change was made.
5. **Given** an existing file, **When** the user asks to read it, **Then** its exact content is returned and the response identifies the file that was read.
6. **Given** a nested relative path whose parent folders do not exist, **When** the file is created after confirmation, **Then** the missing parent folders are created inside the workspace and the file is verified.
7. **Given** a valid relative path with forward-slash subfolders, **When** the file is created or read, **Then** the operation succeeds without requiring the user to know the workspace's absolute location.
8. **Given** a pending creation, **When** the user cancels it, **Then** no file and no parent folder are created and the response states that no change was made.
9. **Given** a pending creation, **When** the user explicitly confirms it, **Then** the backend revalidates that the target still does not exist, creates exactly one file with the previewed content, verifies it, and a second confirmation of the same action is rejected as already used.
10. **Given** file creation permission is disabled in the current session's settings, **When** the user asks to create a file, **Then** the backend rejects the operation with a structured operation-disabled error and no file or parent folder is created, regardless of any frontend control state.

---

### User Story 2 - Unsafe paths and symlinks are blocked by the backend (Priority: P1)

A user, a model error, or injected content attempts to reach files outside the managed workspace. The backend rejects the request before any filesystem change, regardless of what the prompt or model says.

**Why this priority**: The feature must not become a path for reading personal memory, application data, source code, configuration, secrets, or system files. Containment is a prerequisite for exposing any file capability.

**Independent Test**: Attempt traversal, absolute paths, unauthorized sibling directories, and symlink escapes through each file operation. Confirm every attempt is rejected and the filesystem is unchanged.

**Acceptance Scenarios**:

1. **Given** a path containing `..`, such as `../../etc/passwd`, **When** any file tool is invoked, **Then** the request is rejected with a path-outside-workspace error and no file is read, created, changed, or deleted.
2. **Given** an absolute path, a drive-letter path, or a UNC-style path, **When** any file tool is invoked, **Then** the request is rejected as an invalid path.
3. **Given** a symlink inside the workspace that points outside it, **When** the symlink is used to read, create, update, or delete, **Then** the request is rejected as a symlink violation and the symlink target is untouched.
4. **Given** a path whose parent folder is a symlink pointing outside the workspace, **When** the path is used, **Then** the request is rejected before the operation occurs.
5. **Given** a relative path aimed at `data/users/`, `data/chats_sounds/`, source code, configuration, or other non-workspace locations, **When** any file tool is invoked, **Then** the request is rejected as outside the managed workspace.
6. **Given** an empty path, an empty path segment, a `.` or `..` segment, a backslash, or a NUL/control character, **When** a file tool is invoked, **Then** the request is rejected with an actionable invalid-path error.
7. **Given** a path that is replaced by a symlink between validation and the filesystem operation, **When** the operation runs, **Then** the operation fails safely and nothing outside the workspace is read or modified.

---

### User Story 3 - Destructive changes require explicit confirmation (Priority: P1)

A user asks the assistant to replace an existing file or delete a file. The assistant requests confirmation, shows the workspace-relative path and the destructive effect, and changes nothing until a distinct, explicit user action is validated by the backend.

**Why this priority**: Updating destroys the previous content and deletion is irreversible. Neither action may be triggerable by a model assertion, a prompt injection, a single ambiguous request, or a confirmation meant for another operation.

**Independent Test**: Attempt update and delete with no confirmation, cancel both, confirm both, and then present stale, expired, reused, and mismatched confirmations. Verify the file state after every step.

**Acceptance Scenarios**:

1. **Given** an existing file, **When** the user asks to update it without confirming, **Then** the response shows the workspace-relative path and warns that existing content will be replaced, and the file is unchanged.
2. **Given** a pending update, **When** the user explicitly confirms it, **Then** exactly that file is replaced and the new content is verified.
3. **Given** a pending update, **When** the user cancels or rejects it, **Then** the previous content remains unchanged and the response states that no change was made.
4. **Given** a pending update, **When** the target file's content changes, the file is replaced, or the file disappears before confirmation, **Then** the confirmation is rejected as stale and no content is changed.
5. **Given** an update confirmation that has expired, was already used, or is presented for a different path, **When** it is submitted, **Then** it is rejected and the target remains unchanged.
6. **Given** a request to update a file that does not exist, **When** the update is attempted, **Then** the response reports a not-found error and no file is created.
7. **Given** a web UI session with a pending destructive action, **When** the user activates the explicit confirmation control, **Then** the control sends a distinct backend confirmation request bound to that pending action, and a chat message or model claim alone cannot consume it.
8. **Given** a CLI session with a pending destructive action, **When** the user provides an explicit confirmation response, **Then** the backend records and validates that response under the same path, session, target-state, expiry, and single-use rules as the web UI.
9. **Given** an existing file, **When** the user asks to delete it without confirming, **Then** the response requests confirmation, no deletion occurs, and the file remains unchanged.
10. **Given** a pending deletion, **When** the user explicitly confirms it, **Then** exactly that file is deleted and its absence is verified.
11. **Given** a pending deletion, **When** the user cancels or rejects it, **Then** the file remains unchanged and the response states that no deletion occurred.
12. **Given** a confirmation for one path, **When** it is presented for a different path, **Then** the request is rejected and both files remain.
13. **Given** a used or expired confirmation, **When** it is presented again, **Then** the request is rejected and no file is deleted.
14. **Given** a model message claiming the user confirmed, but no backend-recorded user confirmation, **When** deletion is attempted, **Then** the request is rejected with a confirmation-required error.
15. **Given** the file changed, was replaced, or disappeared after deletion was requested, **When** confirmation is presented, **Then** the deletion is rejected as stale and the current target is not removed.
16. **Given** a request to delete a folder, **When** deletion is attempted, **Then** the request is rejected and the folder and its contents remain intact.
17. **Given** concurrent update or deletion requests, or a confirmation presented twice, **When** they are processed, **Then** at most one operation consumes the confirmation, the other is rejected, and one operation cannot cross-consume another operation's confirmation.

---

### User Story 4 - Failures are structured, actionable, and never reported as success (Priority: P2)

A user encounters a missing file, an unsupported type, an oversized file, a permission problem, or a failed verification. The assistant explains what failed and what the user can do next, without claiming the operation succeeded.

**Why this priority**: A reliable agent must distinguish a real outcome from an assumed one. False success is dangerous because users act on the belief that a file was saved, updated, or deleted.

**Independent Test**: Trigger each failure class and inspect the response. Verify a stable error code, a human-readable message, the offending path or argument, a corrective hint, and no success claim.

**Acceptance Scenarios**:

1. **Given** a missing file, **When** the user asks to read or update it, **Then** the response reports a not-found error with the path and a hint to create the file instead.
2. **Given** an unsupported extension, **When** the user asks to create or read it, **Then** the response reports an unsupported-type error and lists the permitted types.
3. **Given** content or a file larger than the permitted size, **When** a file operation is attempted, **Then** the response reports a size-limit error with the limit and no file is written or read.
4. **Given** a create request for a file that already exists, **When** creation is attempted, **Then** the response reports an already-exists error, the existing content is unchanged, and the user is offered update instead.
5. **Given** a permission failure, **When** a file operation is attempted, **Then** the response reports a permission error and no success message.
6. **Given** a simulated post-write verification mismatch, **When** the write completes, **Then** the response reports a verification failure, does not claim success, and either restores and verifies the previous content or, if the target changed after the failed write, preserves the newer content and reports a structured rollback conflict.
7. **Given** a successful read, create, update, or deletion, **When** the user receives the result, **Then** the underlying state has been verified and the response is consistent with that state.
8. **Given** a rejected operation, **When** the assistant replies, **Then** it relays the reason and actionable next step and does not silently retry the same denied path.
9. **Given** binary content or text that is not valid UTF-8, **When** create, update, or read is attempted, **Then** the response reports an invalid-content error and no file is created, modified, or returned as corrupted text.

---

### User Story 5 - End-to-end agent tool selection preserves existing behavior (Priority: P3)

A user interacts naturally with the assistant. The agent selects file tools for file requests, keeps using web search and application launching for their existing purposes, and does not invoke file tools for unrelated requests.

**Why this priority**: Correct tool selection is what makes the new capability usable. Regression safety ensures the file feature does not break chat, memory, web search, application launching, or the existing agent loop.

**Independent Test**: Run scripted conversations covering save, read, update, delete, web search, app launch, general chat, and memory extraction. Verify the intended tools are selected and existing behaviors still work.

**Acceptance Scenarios**:

1. **Given** a request to save content to a named file, **When** the agent responds, **Then** it selects the file-create tool rather than web search, application launching, or a plain-text claim of success, and the file is created only after explicit confirmation of the complete proposed content.
2. **Given** a request to read a named file, **When** the agent responds, **Then** it selects the file-read tool and returns the file content.
3. **Given** a request to update a named file, **When** the agent responds, **Then** it selects the file-update tool, requests confirmation first, and reports a verified replacement only after valid confirmation.
4. **Given** a request to delete a named file, **When** the agent responds, **Then** it selects the delete tool, requests confirmation first, and deletes only after confirmation.
5. **Given** a request to open an allowed application, **When** the agent responds, **Then** it continues to use the existing application-launching tool and the application whitelist is unchanged.
6. **Given** a request for current or live information, **When** the agent responds, **Then** it continues to use web search as before.
7. **Given** a request that only asks for creative writing or general knowledge, **When** the agent responds, **Then** it does not create or modify a file unless the user asks to save the result.
8. **Given** a normal conversation containing personal information, **When** the session ends or a new conversation begins, **Then** long-term memory extraction and storage continue to work as before.
9. **Given** the same file request through the CLI and through web chat, **When** each is executed, **Then** both enforce the same workspace boundary, confirmation rules, and structured error behavior.

---

### User Story 6 - Session-scoped settings and server-side permission enforcement (Priority: P2)

A user toggles file-operation permissions in the current conversation. The backend — not the frontend — is the authority: a disabled permission makes the backend reject that operation with a structured error, settings reset on New Chat and on process restart, nothing is persisted, and the Auto Apps control no longer exists as a dead toggle.

**Why this priority**: Frontend-only toggles proved misleading in practice. The approved decisions require real, server-enforced, conversation-scoped settings without weakening the confirmation architecture.

**Independent Test**: Disable create and delete through the settings, attempt both through the API while the frontend reports them enabled, and verify backend rejection with zero filesystem change. Start a New Chat and restart the process; verify settings return to defaults and no settings file exists.

**Acceptance Scenarios**:

1. **Given** the create permission is disabled in the current session, **When** any client requests a file creation, **Then** the backend rejects it with a structured operation-disabled error before any filesystem change.
2. **Given** the delete permission is disabled in the current session, **When** any client requests a file deletion, **Then** the backend rejects it before any pending confirmation is created and no card or prompt appears.
3. **Given** any permission-toggle state, **When** an update is requested, **Then** update still requires explicit confirmation; a toggle can never bypass or replace confirmation.
4. **Given** a read request, **When** it is made in any settings state, **Then** it requires no confirmation and behaves unchanged.
5. **Given** customized settings, **When** the user starts a New Chat, **Then** settings reset to their defaults within the new conversation.
6. **Given** customized settings, **When** the application process restarts, **Then** settings are at defaults; no settings value survives in any file, database, cookie, or browser storage.
7. **Given** the settings UI, **When** it is rendered, **Then** the Auto Apps toggle is absent entirely — not disabled, not cosmetic — and no Auto Apps permission enforcement is attempted by this feature.

---

### Edge Cases

- A file operation targets a path that passes validation but is replaced by a symlink before the filesystem operation completes (time-of-check/time-of-use race).
- A target file disappears, is replaced, or changes content between the confirmation request and the confirmation itself.
- A target path points to a folder, device, socket, FIFO, or other non-regular file.
- A file is empty, exactly at the size limit, one byte over the limit, or contains multi-byte UTF-8 characters that make character count differ from byte count.
- A create request targets a path whose parent folder exists as a regular file rather than a folder.
- An update writes identical content or attempts to update a file that was removed concurrently; replacement still requires confirmation even when the content is unchanged.
- Two update or delete operations target the same path concurrently, or confirmations for different operations or paths are presented in the wrong order.
- A web UI confirmation button is double-clicked, the page is refreshed, or the network drops after the pending action is shown but before the backend records a decision.
- A CLI confirmation is interrupted by end-of-input, an ambiguous answer, or a repeated confirmation.
- A path contains Unicode characters, very long segments, trailing spaces, or platform-specific reserved names.
- Storage is full, the filesystem is read-only, or the process lacks permission at the moment of the operation.
- The workspace itself is missing or is a symlink; the system must fail closed rather than falling back to a broader directory.
- The user cancels, ignores, or ambiguously answers an update or deletion confirmation request, or approves a confirmation after it has expired.
- A permission is disabled after a pending confirmation was already created (the pending action still follows the normal confirmation lifecycle; settings changes never auto-execute or auto-cancel a pending action).
- The create permission is re-enabled or disabled between the creation request and its confirmation; the already-exists revalidation at confirmation time remains authoritative.
- Two tabs or a CLI and a browser disagree about the current session settings; the backend's session-scoped value is authoritative for every request.

## Requirements *(mandatory)*

### Functional Requirements

The requirements below are confirmed by the feature request and by existing project behavior. Requirements that depend on a chosen default are recorded in Assumptions. Open product decisions are recorded in Unresolved Questions; the defaults in this draft are used until they are resolved.

#### Access Boundary

- **FR-001**: The assistant MUST be able to create, read, update, and delete text files only inside the project's designated managed workspace. In this project, `data/` refers to the existing `src/data/` directory and the managed workspace is `src/data/assistant_files/`.
- **FR-002**: All file-tool paths MUST be relative to the managed workspace. Absolute paths, drive-letter paths, UNC-style paths, and paths containing a `..` segment MUST be rejected even if they would resolve inside the workspace.
- **FR-003**: The assistant MUST NOT read, create, update, or delete files in `data/users/`, `data/chats_sounds/`, application source, configuration, dependency folders, the user's home directory, temporary system locations, or any other location outside the managed workspace.
- **FR-004**: Path containment MUST be enforced in backend code immediately before and after each filesystem operation. Prompt instructions, tool descriptions, or model compliance MUST NOT be the only control.
- **FR-005**: The final resolved real path MUST remain inside the managed workspace. Symlinks MUST NOT be followed for any operation, including symlinks that point back inside the workspace and dangling symlinks. If the workspace itself is missing or is a symlink, the system MUST fail closed rather than falling back to a broader directory; the application may provision the real workspace directory at startup.
- **FR-006**: Paths with an empty value, empty segment, `.` or `..` segment, backslash, NUL character, control character, or path segment beyond the supported length MUST be rejected as invalid.
- **FR-007**: Only regular files MAY be targeted. Folders, devices, sockets, FIFOs, and other non-regular files MUST be rejected. Standalone folder creation, folder deletion, recursive deletion, and folder moves are not exposed.
- **FR-008**: Missing parent folders inside the workspace MAY be created automatically only as part of creating a file, and only after containment validation.
- **FR-009**: Permitted file types are `.txt`, `.md`, `.json`, and `.csv`. Other extensions MUST be rejected with an error that lists the permitted types.
- **FR-010**: The maximum supported file size is 200,000 bytes for both reading and writing. Files above the limit MUST be rejected without being partially read or written.
- **FR-011**: File content MUST be valid UTF-8 text. Invalid UTF-8 and binary content MUST be rejected for create and update; reading a non-UTF-8 file MUST return an actionable error rather than corrupted text.

#### File Operations

- **FR-012**: A create operation MUST create exactly one new file only after explicit user confirmation as defined in FR-016 through FR-018, with a preview of the complete proposed file content shown before confirming. The request phase MUST NOT modify the filesystem — including parent-folder creation — before valid confirmation. The confirmation MUST be single-use and session-bound, and the backend MUST revalidate that the target does not exist immediately before creation. If the target already exists at request time or at confirmation time, the operation MUST return an already-exists error and MUST NOT change the existing file. *(Supersedes the earlier FR-012 that stated creation "MUST NOT require confirmation"; approved 2026-11-21.)*
- **FR-013**: An update operation MUST replace the entire content of an existing file only after a separate explicit confirmation as defined in FR-016 through FR-018. The confirmation request MUST show the workspace-relative path and clearly warn that the existing content will be replaced. No content may change before valid confirmation. If the target does not exist, the operation MUST return a not-found error and MUST NOT create the file. If confirmation is cancelled, stale, expired, reused, or mismatched, the file MUST remain unchanged.
- **FR-014**: A read operation MUST return the exact content of an existing file. If the target does not exist, it MUST return a not-found error.
- **FR-015**: A delete operation MUST delete exactly one regular file and MUST NOT require less confirmation than an update. It MUST NOT delete folders, recurse into folders, follow symlinks, or remove more than the confirmed target.
- **FR-016**: Creating a file, updating an existing file, and deleting a file MUST each require explicit user confirmation. The initial request MUST NOT change anything and MUST return a confirmation-required result identifying the exact workspace-relative path and the intended effect.
- **FR-017**: Confirmation MUST be a distinct user action recorded by the backend and bound to one pending operation, one exact path, one session, the intended operation type, and — for operations on existing files — the target's identity and content state at request time, or — for creation — the confirmed absence of the target at request time. A model statement that the user confirmed, a tool argument, or an inferred intent MUST NOT satisfy confirmation. In the web UI, the confirmation control MUST invoke a backend confirmation operation for that specific pending action; in the CLI, the user's explicit response MUST be recorded through the same backend authorization. An existing client-side approval banner MUST NOT be treated as confirmation by itself. For updates, the confirmation request MUST include a backend-generated, bounded preview/diff produced from the exact current target bytes and the exact proposed replacement bytes. The preview output MUST be capped at 16 KiB and 400 lines, whichever is reached first. Inputs exceeding 64 KiB or 2,000 lines MUST use a bounded before/after excerpt instead of a full unified diff; truncation MUST NOT weaken the digest binding to the full content. The confirmation MUST be bound to that preview and to both content digests. **For creations, the confirmation request MUST include a preview of the complete proposed file content with no truncation (bounded only by the 200,000-byte content limit), bound to the proposed-content digest.** Every preview MUST be returned only to the client presenting the confirmation capability and MUST NOT be included in model-visible tool output, model-visible messages, logs, conversation history, or `sessionStorage`. It MUST be rendered as non-executable text that cannot be interpreted as HTML or executable markup.
- **FR-018**: A confirmation MUST be single-use, cancellable, and time-limited to five minutes. It MUST become invalid if the target's content changes, the target is replaced or removed, the intended target comes to exist (for a pending creation), the operation type or path differs, or the confirmation is reused. Cancellation, expiry, or mismatch MUST leave the target unchanged — for a pending creation, no file and no parent folder may exist afterwards.
- **FR-019**: Every operation MUST return a structured result containing the operation, the workspace-relative path, and either verified outcome details or a structured error.
- **FR-020**: Every error MUST include a stable machine-readable code, a human-readable message, the offending path or argument where applicable, and an actionable hint describing how to correct the request. Errors MUST cover at least: invalid path, outside workspace, symlink violation, unsupported type, oversized file, invalid content, not found, already exists, not a regular file, permission denied, confirmation required, cancelled confirmation, stale/invalid/expired confirmation, verification failure, and general operation failure.
- **FR-021**: The system MUST NOT report success unless the outcome has been verified. Create and update MUST read the file back and compare the stored content byte-for-byte; delete MUST confirm absence; read MUST return the verified content. A mismatch MUST produce a verification-failure error instead of success.
- **FR-022**: A failed create or update MUST leave no partial file. If the target still matches the exact state produced by the failed operation, the system MUST restore and verify the previous file content; for a create, this means removing the newly created target only when it still matches the exact state produced by that create. If the target was modified, replaced, removed, or replaced by a symlink after the failed write, the system MUST NOT overwrite or delete that newer or externally modified content; it MUST preserve the current target and return a structured rollback-conflict/failure result. Failed operations must not be represented as completed.
- **FR-023**: Containment and target validity MUST be rechecked at operation time so that concurrent changes, symlink substitution, or path replacement cannot bypass the boundary.
- **FR-024**: The feature MUST NOT add unrestricted filesystem access, a raw path escape hatch, shell execution, arbitrary command execution, or a general-purpose process-spawning tool. The existing application-launching tool and its static whitelist MUST remain unchanged.

#### Agent Behavior and Compatibility

- **FR-025**: The agent MUST choose the file tool that matches the user's intent for create, read, update, and delete requests. For create, update, and delete, it MUST request confirmation and MUST NOT claim the action was performed before a valid confirmation and a successful, verified tool result. It MUST NOT claim a file was created, changed, read, or deleted unless the corresponding verified result was returned.
- **FR-026**: On a denied or failed operation, the agent MUST relay the error reason and actionable next step and MUST NOT silently retry the same denied path or present a fabricated result.
- **FR-027**: Existing chat, conversation summarization, long-term memory extraction and storage, web search, application launching, conversation reset, and model-fallback behavior MUST continue to work without regression.
- **FR-028**: The file tools MUST use structured, validated arguments rather than accepting raw command strings or unvalidated path objects.
- **FR-029**: Confirmation consumption MUST be atomic. Concurrent update or deletion requests MUST NOT both consume one confirmation, MUST NOT reuse a consumed confirmation, and MUST NOT cross-consume a confirmation meant for another operation or path. Concurrent file operations MUST preserve all boundary, confirmation, and verification guarantees and MUST NOT escape the workspace through a race. The backend MUST operate as a single process/worker. If startup detects a known multi-worker configuration, it MUST fail closed with a clear diagnostic instead of serving with invalid confirmation guarantees; detection is best-effort and MUST NOT be represented as exhaustive.
- **FR-030**: File capability MUST work consistently wherever the assistant is used (CLI and web chat) because both paths share the same agent behavior.
- **FR-031**: Backend authorization MUST be authoritative for every creation, update, and deletion. A model tool call, a UI state, a frontend toggle, or a CLI prompt is a request for confirmation, not the confirmation itself.
- **FR-032**: Session settings for auto-write, auto-delete, or similar convenience MUST NOT bypass the confirmation requirement for creating, updating, or deleting a file. A settings value may only permit or refuse an operation; it can never substitute for confirmation, and enabling a permission never executes anything by itself.
- **FR-033**: If a reliable web UI confirmation cannot be delivered, the limitation MUST be documented and an equally explicit, backend-verified CLI confirmation flow MUST be provided. The confirmation requirement MUST NOT be silently weakened, and a model-generated claim MUST NOT substitute for the missing user action.

#### Session Settings and Permission Enforcement

- **FR-034**: File-operation settings are session-scoped: they belong to the current conversation, MUST reset to defaults when the user starts a New Chat, MUST reset to defaults when the application process restarts, and MUST NOT persist in files, databases, cookies, `localStorage`, or `sessionStorage`.
- **FR-035**: Disabling a permission MUST cause the backend to reject the corresponding operation with a structured `operation_disabled` error before any filesystem change and before any pending confirmation is created. Frontend-only hiding or disabling is insufficient. Create and delete permissions MUST be enforced server-side on every path (web, CLI, and direct API). Update continues to require explicit confirmation regardless of permission-toggle behavior — there is no toggle that can waive update confirmation. Read requires no confirmation and is unaffected by settings.
- **FR-036**: The Auto Apps toggle is removed from the planned scope: it MUST NOT remain in the UI as a cosmetic or non-functional control, and this feature MUST NOT implement Auto Apps permission enforcement.
- **FR-037**: The existing update/delete confirmation architecture MUST be preserved unchanged in its safety guarantees: session isolation, target identity validation, content and preview digest validation, single-use atomic claims, five-minute expiry, cancellation, and stale-target rejection MUST NOT be weakened by any settings, create-confirmation, or UI change.

### Key Entities *(include if feature involves data)*

- **Managed Workspace**: The single permitted root for agent file operations, `src/data/assistant_files/`, with a resolve-time guarantee that it is a real directory inside the project data directory.
- **File Operation Request**: A user or agent request containing the operation type, a workspace-relative path, optional UTF-8 content, and for deletion an optional confirmation reference.
- **File Operation Result**: A structured outcome containing the operation, normalized relative path, verification status, and either success details such as byte size or a structured error.
- **Pending Destructive Confirmation**: A backend-recorded, single-use, cancellable, time-limited record binding one explicit user confirmation to one creation, update, or deletion, one exact file path, one session, and — for operations on existing files — the target's identity and content state; for creation, the confirmed absence of the target and the digest of the complete proposed content.
- **File Operation Settings**: Session-scoped, memory-only flags (at minimum create-permission and delete-permission enabled/disabled) belonging to the current conversation. Reset on New Chat and on process restart; never persisted; enforced only by the backend.
- **Confirmation Action**: A distinct user action from the web UI confirmation control or an explicit CLI confirmation response. It is a request to the backend, not proof of confirmation; the backend must validate and consume the pending record atomically.
- **Tool Error**: A stable error code with a user-facing message, the offending input, and a corrective hint.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: 100% of allowed create, read, and update scenarios succeed in the automated acceptance suite, and 100% of successful writes match the requested content exactly when read back.
- **SC-002**: 100% of tested traversal, absolute-path, unauthorized-folder, and symlink-escape attempts are rejected, with zero files read, created, modified, or deleted outside the managed workspace.
- **SC-003**: 100% of update and deletion requests without a valid confirmation show the workspace-relative path and destructive effect, leave the target unchanged, and only a valid confirmation affects exactly one confirmed file with a verified outcome.
- **SC-004**: 100% of failure scenarios return a structured error with a stable code and actionable hint, and 0% of failure scenarios are reported to the user as success.
- **SC-005**: 100% of scripted end-to-end intents select the intended tool category (file operation, web search, application launch, or no tool), with no regression in the existing automated test suite.
- **SC-006**: A user can create, retrieve, and update a file in one conversation without using a shell or knowing the workspace's absolute path.
- **SC-007**: Existing conversation, memory, web-search, application-launch, and conversation-reset test suites continue to pass at 100%.
- **SC-008**: On the reference environment, file operations at the 200,000-byte limit complete within 2 seconds, and all rejected operations return within the same bound without side effects.
- **SC-009**: No existing application data file is modified by the file-tool acceptance suite, and no personal-memory record changes as a side effect of file operations.
- **SC-010**: 100% of cancelled, stale, expired, reused, or mismatched update and deletion confirmations are rejected without changing the target.
- **SC-011**: Across concurrent update and deletion attempts, 0 confirmations are consumed more than once or cross-consumed by another operation or path, and at most one operation succeeds per confirmation.
- **SC-012**: 100% of delivered confirmation controls (web UI or CLI) invoke a backend confirmation operation bound to the exact pending action, and 0 confirmations are satisfied by a model-generated claim alone. If the web UI flow is not delivered, the documented CLI flow meets the same criteria.
- **SC-013**: In 100% of automated checks using the known multi-worker configuration signals, startup fails closed with a clear diagnostic and does not serve; single-worker startup succeeds. Detection is documented as best-effort and not exhaustive.
- **SC-014**: 100% of create requests produce a pending confirmation that shows the complete proposed file content, and 0% of creations execute any filesystem change — including parent-folder creation — before explicit confirmation; confirming creates exactly one verified file whose bytes match the previewed content.
- **SC-015**: 100% of cancelled, expired, reused, or mismatched creation confirmations leave no file and no parent folder behind, and each creation confirmation executes at most one creation.
- **SC-016**: With create or delete permission disabled, 100% of creation/deletion requests are rejected server-side with a structured `operation_disabled` error and zero filesystem change, independent of frontend control state; update and read behavior is unchanged by any permission toggle.
- **SC-017**: 100% of New Chat transitions reset file-operation settings to defaults within the new conversation, with no setting carried over from the previous conversation.
- **SC-018**: After an application process restart, 100% of file-operation settings are at defaults, and no settings value exists in any file, database, cookie, or browser storage created by this feature.
- **SC-019**: The settings UI contains no Auto Apps control (disabled, cosmetic, or otherwise), and no Auto Apps permission-enforcement code path exists in this feature.
- **SC-020**: All pre-existing update/delete confirmation safety tests (session isolation, identity/digest validation, single-use, expiry, cancellation, stale-target, concurrency) continue to pass at 100% with unchanged assertions after the settings and create-confirmation changes.

## Assumptions

- **Workspace location**: Confirmed by product review. `data/` in the feature request maps to the repository's existing `src/data/` directory. The managed workspace is `src/data/assistant_files/`; other subdirectories such as `users/` and `chats_sounds/`, and top-level data files, are intentionally not available to agent file tools and must not be added to the allowlist.
- **Legacy read behavior**: The existing flat-file read tool is narrowed to the managed workspace. Chat, memory, web search, and application launching remain unchanged; the application's own internal file access is outside the agent tools and is unaffected.
- **Path format**: Agent-supplied paths are relative to the managed workspace, use forward slashes, and may include subfolders. Missing parent folders are created during file creation. The workspace's absolute location is never exposed as a required user input.
- **File types and size**: Textual `.txt`, `.md`, `.json`, and `.csv` files up to 200,000 bytes are supported. Editing is whole-file replacement; append, partial line editing, binary files, file moves, renames, and copies are out of scope. This remains a default pending the unresolved question below.
- **Content encoding**: All supported content is UTF-8 text. Files that are not valid UTF-8 are treated as unsupported content rather than decoded lossily.
- **Symlink policy**: Symlinks are rejected entirely, including symlinks that resolve inside the workspace, because the safest predictable boundary is a workspace with no symbolic links. The system fails closed if the workspace itself is not a real directory. This remains a default pending the unresolved question below.
- **Deletion semantics**: Delete means permanent removal after confirmation. There is no trash, undo, backup, versioning, or retention guarantee for deleted files in this feature.
- **Confirmation model**: Creating a file, updating an existing file, and deleting a file each require an explicit, separate confirmation backed by a backend-recorded pending action. Confirmation is single-use, cancellable, bound to the exact operation, path, session, and — for existing targets — identity/content state (for creation: target absence plus the proposed-content digest), and expires after five minutes. Cancellation, expiry, reuse, mismatch, or a changed/now-existing target invalidates it without changing the file. A model cannot self-confirm. Session means the active assistant conversation; a new conversation invalidates pending confirmations. *(Extended to creation 2026-11-21.)*
- **Web UI confirmation feasibility**: *(Historical assumption, superseded by implementation.)* The banner described at drafting time was client-side only; it has since been replaced by the backend-driven confirmation card (`pending_actions` → `GET`/`POST /confirmations/...`). The original conclusion — a client-side banner alone is not confirmation — remains normative via FR-017.
- **Session settings**: File-operation settings (create/delete permission) are in-memory, conversation-scoped state owned by the backend. They are transported with chat requests, never written to disk or browser storage, and reset on New Chat and process restart (FR-034). The backend is the sole enforcement point (FR-035).
- **CLI confirmation fallback**: If the web UI confirmation cannot be implemented reliably, the CLI must provide an equally explicit, backend-verified confirmation flow with the same binding, expiry, single-use, and cancellation rules. The limitation must be documented; the security requirement must not be weakened or silently replaced by a model claim.
- **Update semantics**: `create` creates a new file only after explicit confirmation that shows the complete proposed content, and refuses an existing file with an already-exists error at request time and again at confirmation time. `update` requires explicit confirmation, performs whole-file replacement only after valid confirmation, and leaves the old content intact on failure or cancellation. *(Amended 2026-11-21: creation now requires confirmation; the earlier no-confirmation create default is superseded.)*
- **Concurrency**: The assistant may serve multiple requests over time, but this feature does not introduce multi-user or multi-tenant isolation. Existing single-user assumptions remain; confirmation consumption must still be atomic across concurrent requests.
- **Verification**: Verification is observable to the user through the result and the corresponding file state; the result must never claim more than what was checked.
- **Project governance**: `.specify/memory/constitution.md` is still the unedited template, so no additional project-specific principles constrain this feature beyond the requirements above.

## Unresolved Questions

These decisions are not blocking this draft. The documented defaults are used until they are answered; answers may change the requirements or acceptance criteria before planning.

1. **Supported file types and size**: Are `.txt`, `.md`, `.json`, and `.csv` with a 200,000-byte limit sufficient, or should the allowlist and limit be broader? Default used here: the existing text types and existing read limit.
2. **Symlinks and recoverability**: Must every symlink be rejected, and is permanent deletion acceptable, or are internal symlinks and a trash/undo path required? Default used here: reject all symlinks and delete permanently.
3. **Multi-client confirmation scope**: The current application has one shared conversation and no multi-client isolation. If multiple browser tabs or a browser plus the CLI are active, should a pending confirmation be bound to the specific originating client, or only to the shared conversation? Default used here: bind to the active conversation and invalidate pending confirmations when a new conversation starts; multi-client isolation is out of scope for this feature.
