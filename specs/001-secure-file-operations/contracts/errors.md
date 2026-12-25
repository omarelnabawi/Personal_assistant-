# Contract: Structured Errors

**Feature**: `001-secure-file-operations`
**Applies to**: agent tools, HTTP confirmation endpoints, CLI results

Every failure returns a stable code, a human-readable message, the offending path when known, and an
actionable hint. Internal exception text, stack traces, and absolute paths are logged server-side and
never returned. Content is never logged.

---

## 1. Envelope

```json
{
  "ok": false,
  "operation": "read|create|update|delete|confirm|cancel",
  "path": "notes/todo.md",
  "error": {
    "code": "invalid_path",
    "message": "The path is not valid.",
    "path": "../secrets.txt",
    "hint": "Use a workspace-relative path such as notes/todo.md.",
    "details": null
  }
}
```

- `path` at the top level is the normalized path when available; `error.path` is the offending input.
- `details` is optional and code-specific.

---

## 2. Code table

| Code | Meaning | Typical cause | User hint | HTTP |
|---|---|---|---|---|
| `invalid_path` | Path fails syntax/normalization rules | Empty, `..`, absolute, drive/UNC, backslash, control char, overlong segment, reserved name, non-NFC | "Use a relative path like notes/todo.md. Paths cannot contain '..', start with '/', or use backslashes." | 400 |
| `outside_workspace` | Resolved target would leave the managed workspace | `..` traversal, crafted symlink, workspace swap | "Only files inside the assistant workspace are available." | 403 |
| `symlink_violation` | A symlink was encountered | Final target is a link, parent is a link, dangling link | "Symlinks are not supported. Use a real file path inside the workspace." | 403 |
| `unsupported_type` | Extension not allowed | `.exe`, `.pdf`, no extension | "Allowed types: .txt, .md, .json, .csv." | 415 |
| `file_too_large` | Over 200,000 bytes | Large content or existing file | "The limit is 200,000 bytes. Shorten the file or split it." | 413 |
| `invalid_content` | Not valid UTF-8 text / contains NUL / lone surrogate | Binary file, corrupt encoding | "Files must be valid UTF-8 text without binary content." | 415 |
| `not_found` | Target does not exist | Read/update/delete of a missing file | "The file was not found. Create it first or check the path." | 404 |
| `already_exists` | Create target exists | Create over an existing file | "That file already exists. Use update to replace its content." | 409 |
| `not_a_regular_file` | Folder, device, socket, FIFO, etc. | Delete/update/read a directory | "Only regular files can be read, updated, or deleted. Folder operations are not supported." | 422 |
| `permission_denied` | OS permission failure | Read-only FS, ownership/mode | "The assistant does not have permission to modify this file. Check file permissions." | 403 |
| `operation_disabled` | Session settings disable the operation (added 2026-11-21) | `allow_create`/`allow_delete` is off for the current conversation | "File creation/deletion is disabled in the current conversation's settings. Enable it and try again." | 403 |
| `confirmation_required` | Destructive operation attempted without a valid confirmation | Create/update/delete without a pending action | "This action requires explicit confirmation in the interface." | 409 |
| `confirmation_cancelled` | User cancelled | Cancel button / `cancel` | "The action was cancelled. The file was not changed." | 409 |
| `confirmation_invalid` | Unknown, wrong session, mismatched path/operation/preview digest, superseded | Bad/old token, assertion mismatch | "This confirmation is no longer valid. Request the operation again." | 404/409 |
| `confirmation_expired` | Older than 300 seconds | User waited too long | "Confirmations expire after five minutes. Request the operation again." | 409 |
| `confirmation_already_used` | Already consumed | Double click, retry after success | "This confirmation was already used. Check the file state." | 409 |
| `stale_target` | Target changed/replaced/removed since request | Edit, replacement, deletion | "The file changed after the confirmation was requested. Review it and request the operation again." | 409 |
| `verification_failed` | Read-back mismatch or post-op check failed | Disk error, external interference | "The operation could not be verified. The previous content was restored when possible." | 422 |
| `rollback_conflict` | Rollback refused because the target no longer matches the failed write | External edit/replacement/removal/symlink after failed write | "The file changed after the failed operation, so the newer content was preserved. Review it before trying again." | 409 |
| `rollback_failed` | Guarded restore failed or could not be verified | Disk/permission error during restore | "The previous content could not be restored safely. The current file was preserved; review it before trying again." | 500 |
| `workspace_unavailable` | Workspace missing, a symlink, not a directory, or unwritable | Misconfigured workspace | "The assistant workspace is unavailable. Ensure src/data/assistant_files is a real, writable directory." | 500 |
| `unsupported_platform` | Required FS primitives unavailable | Filesystem lacks `dir_fd`/`O_NOFOLLOW` support | "This filesystem does not support the required secure file operations." | 500 |
| `operation_failed` | Unexpected failure | Unclassified `OSError`/bug | "The operation failed unexpectedly. No success was recorded." | 500 |

---

## 3. Mapping rules

- `..` is rejected as `outside_workspace` when it is clearly an escape attempt; other malformed paths
  are `invalid_path`. Both are rejected before any filesystem access.
- `ELOOP`, `S_ISLNK`, or a symlink component → `symlink_violation`.
- `ENOENT` on read/update/delete → `not_found`; on create, `ENOENT` for a parent is handled by creating
  parents (create only).
- `confirmation_invalid` uses 404 for unknown/expired-removed/wrong-session tokens and 409 for
  path/operation/preview assertion mismatches; neither consumes the action.
- `EEXIST` on create/link → `already_exists` (also checked at create-confirmation time, before any write).
- Session settings checked **before** any filesystem access → `operation_disabled`
  (`details.operation = "create"|"delete"`); no pending action is created for a disabled operation.
- `EACCES`/`EPERM` → `permission_denied`.
- `ENOTDIR` on a component → `not_a_regular_file` (or `invalid_path` when the input names an existing
  file as a parent).
- `EISDIR` → `not_a_regular_file`.
- `ENOSPC`/`EDQUOT` → `operation_failed` with `details.reason = "no_space"`; no partial target.
- Post-write verification mismatch where the old bytes are restored and verified → `verification_failed`
  with `details.rolled_back = true`.
- Target missing/changed/type-changed before rollback → `rollback_conflict` with
  `details.rolled_back = false` and stable `reason` (`target_missing`, `target_type_changed`,
  `content_changed`, `inode_changed`, `state_changed`); current content is preserved.
- Guarded restore attempted but failed/unverified → `rollback_failed` with `details.rolled_back = false`;
  current content is preserved as best effort.
- Any other `OSError` → `operation_failed`; log the errno server-side.

---

## 4. Stability requirements

- Codes are part of the contract; renaming a code is a breaking change.
- `message` and `hint` are user-facing and may be reworded without a contract change.
- Tools must return an envelope for every expected failure; they must not raise for validation or
  filesystem errors.
- HTTP endpoints use the same code set; the HTTP status is a transport hint, not the authority.
- No failure path may return `ok: true`.
- `verification_failed` must include `details.rolled_back` (`true`/`false`) for update.
- `rollback_conflict`/`rollback_failed` must include `details.rolled_back = false`, a stable `reason`
  where applicable, and expected/observed hashes; they must never imply success or restored old content.
- `confirmation_invalid` for `preview_mismatch` must not consume the action.
- `confirmation_already_used` may include `prior_result` for lost-response reconciliation; the target is
  not modified by the repeated request.
- `details` never contains file content, proposed content, preview text, or tokens.

---

## 5. Logging

- Server logs include operation, code, normalized path, and errno where applicable.
- Never log file content, proposed content, preview/diff text, tokens, token hashes, or secret
  configuration.
- Absolute paths may be logged server-side for diagnosis but are not returned to clients.
- Rollback logs include the error code, stable reason, and digest prefixes only—never the current or old
  file bytes.
