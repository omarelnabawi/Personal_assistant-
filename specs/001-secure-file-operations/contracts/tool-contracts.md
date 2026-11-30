# Contract: Agent Tool Interface

**Feature**: `001-secure-file-operations`
**Consumers**: LangGraph `ToolNode`, the model, `tests/`
**Transport**: LangChain `@tool` with Pydantic argument schemas
**Revised**: 2026-11-21 — `create_data_file` is now two-phase (confirmation required with a
complete-content preview; no filesystem change before confirmation); `operation_disabled` added to the
failure set (decisions Q-07, Q-09)

These tools are the only new file capability exposed to the model. They never accept raw commands,
absolute paths, shell strings, or confirmation tokens.

---

## 1. Common rules

- Argument models set `extra="forbid"` so hallucinated fields fail before execution.
- All paths are workspace-relative, forward-slash, and validated by `src/file_ops/paths.py`.
- Tools never raise for expected validation/filesystem failures; they return a JSON-serializable
  envelope.
- Tool results never include a confirmation token, preview/diff, or file content for confirmation-gated
  requests (create, update, delete). The preview — a bounded diff/excerpt for update, the **complete**
  proposed content for create — is a **client projection** delivered out-of-band to the token holder.
- A tool result is the **only** source of truth for the model. The system prompt forbids claiming an
  outcome that is not present in a tool result.
- There is exactly one `read_data_file` implementation, in `src/tools/file_operations.py`. The legacy
  broad implementation and its `src/data/` root in `src/tools/device_control.py` are deleted, not
  wrapped. No alternate tool/helper may read files outside the managed workspace.

**Error envelope** (all tools):

```json
{
  "ok": false,
  "operation": "read|create|update|delete",
  "path": "notes/todo.md",
  "error": {
    "code": "invalid_path",
    "message": "The path is not valid.",
    "path": "../secrets.txt",
    "hint": "Use a path relative to the managed workspace, such as notes/todo.md.",
    "details": null
  }
}
```

The code list is closed; see [errors.md](./errors.md).

---

## 2. `read_data_file`

**Purpose**: Read one existing text file from the managed workspace.

**Argument schema**

```python
class ReadFileInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str = Field(
        description=(
            "Workspace-relative path using forward slashes, e.g. 'notes/todo.md'. "
            "Allowed extensions: .txt, .md, .json, .csv; maximum 200,000 bytes. No absolute "
            "paths, '..', backslashes, or symlinks."
        )
    )
```

**Success**

```json
{
  "ok": true,
  "operation": "read",
  "path": "notes/todo.md",
  "status": "succeeded",
  "content": "# Todo\n...",
  "size_bytes": 42,
  "verification": {"read_back": true, "size_bytes": 42, "utf8": true}
}
```

**Failures**: `invalid_path`, `outside_workspace`, `symlink_violation`, `unsupported_type`,
`file_too_large`, `not_found`, `not_a_regular_file`, `invalid_content` (non-UTF-8/NUL),
`permission_denied`, `workspace_unavailable`, `operation_failed`.

**Guarantees**
- Opens with `O_NOFOLLOW`; rejects symlinks and non-regular files.
- Never returns a partial or lossily decoded file.
- Never reads outside `src/data/assistant_files/`; it cannot read `local_user.json`, `users/`,
  `chats_sounds/`, source files, or `.env`.
- Preserves the legacy supported extensions (`.txt`, `.md`, `.json`, `.csv`) and the 200,000-byte limit.

**Compatibility and single-path rule**
- Replaces the legacy broad `read_data_file` from `src/tools/device_control.py`; that implementation,
  its `DATA_DIR`, extension constant, size constant, and input model are deleted.
- The exported name `read_data_file` is preserved for imports, but its semantics are now
  workspace-relative rather than a flat filename under all of `src/data/`.
- The tool docstring/description and system prompt must say "managed workspace" and must not advertise the
  old `data/` folder. Registration and AST/static tests assert exactly one read tool implementation.

---

## 3. `create_data_file`

**Purpose**: Request creation of exactly one new text file. **Does not touch the filesystem in this
call — not even parent directories.** *(Revised 2026-11-21 per Q-07/FR-012: creation requires explicit
confirmation with a preview of the complete proposed content; this supersedes the earlier
immediate-create, no-confirmation contract. The already-exists rule remains in force.)*

**Argument schema**

```python
class CreateFileInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str = Field(description="New workspace-relative path, e.g. 'notes/todo.md'.")
    content: str = Field(description="Full UTF-8 text content to write.")
```

**Result — confirmation required** (the only success-shaped outcome of this call):

```json
{
  "ok": true,
  "operation": "create",
  "path": "notes/todo.md",
  "status": "confirmation_required",
  "confirmation_required": true,
  "message": "Creating a file requires explicit confirmation. A preview of the complete proposed content is available in the interface. Nothing has been created yet; do not claim the file was created.",
  "verification": {"target_absent": true}
}
```

**Confirmed success** — produced only by `POST /confirmations/{id}/confirm` or the CLI typed `confirm`,
never by this tool call:

```json
{
  "ok": true,
  "operation": "create",
  "path": "notes/todo.md",
  "status": "succeeded",
  "size_bytes": 42,
  "verification": {"read_back": true, "bytes_match": true, "inode_stable": true}
}
```

**Failures**: all read failures plus `already_exists` (target exists at request time **or** at
confirmation time — no modification either way), `operation_disabled` (session settings disable create;
checked before any filesystem access), `file_too_large` (content >200,000 bytes), `invalid_content`
(surrogates/NUL), and parent-path errors.

**Guarantees**
- **No filesystem change before valid confirmation**: the request phase performs no write and no temp
  file, and creates **no parent directories**; missing parent folders are created only during confirmed
  execution, inside the workspace, and only for create.
- The pending action binds a preview of the **complete proposed content** (untruncated, bounded only by
  the 200,000-byte limit) plus its `preview_digest`; it is delivered only to the token holder and never
  appears in this tool result.
- Confirmation is single-use, session-bound, cancellable, and expires after five minutes — the same
  lifecycle as update/delete (FR-016–FR-018).
- Target absence is revalidated under the operation lock immediately before execution; a target that
  appears in the meantime returns `already_exists` and the existing file is untouched. No pending state
  may ever cause an overwrite.
- Atomic no-overwrite via `O_EXCL` temp + `os.link`; a race on an existing target returns
  `already_exists`.
- Read-back byte comparison before reporting success.
- On failure no partial target file remains; the temp file is removed.

**Expected model behavior**
1. Call the tool.
2. If the result is `confirmation_required`, tell the user the path and that a preview of the complete
   proposed content is waiting for their confirmation; ask them to review and confirm in the interface.
3. Do not claim the file was created. Do not call the tool again for the same path in the same turn.
4. If the result is `operation_disabled`, relay it as a settings refusal with the actionable next step
   (enable file creation) and never promise that a confirmation card will appear.
5. If it returns `already_exists`, offer `update_data_file` instead of retrying.

**Model guidance** (system prompt): use this only when the user asks to save new content; a
`confirmation_required` result means **nothing exists yet** — creation happens only after explicit user
confirmation of the complete-content preview.

---

## 4. `update_data_file`

**Purpose**: Request replacement of an existing file. **Does not change the file in this call.**

**Argument schema**

```python
class UpdateFileInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str = Field(description="Existing workspace-relative file path.")
    content: str = Field(description="New full content that will replace the existing content.")
```

**Result — confirmation required** (the only success-shaped outcome of this call):

```json
{
  "ok": true,
  "operation": "update",
  "path": "notes/todo.md",
  "status": "confirmation_required",
  "confirmation_required": true,
  "message": "Replacing an existing file requires explicit confirmation. The entire existing file will be replaced. A preview is available in the interface. Ask the user to confirm there; do not claim the file was updated.",
  "verification": {"target_present": true, "target_sha256": "…64 hex…"}
}
```

**Failures**: `not_found` (does not create), `invalid_path`, `outside_workspace`, `symlink_violation`,
`unsupported_type`, `file_too_large`, `invalid_content`, `not_a_regular_file`, `permission_denied`,
`workspace_unavailable`, `operation_failed`.

**Guarantees**
- Captures target identity + SHA-256 and proposed content SHA-256 at request time.
- Generates a backend preview/diff from the exact current and proposed bytes and binds it with
  `preview_digest`; the preview is returned only to the client projection, never in this tool result.
- Creates a single-use pending confirmation bound to operation, path, session, target state,
  proposed-content digest, and preview digest.
- Returns no token or preview; the HTTP layer/CLI delivers them to the client.
- Does not change the file, even when the proposed content equals the current content.
- A newer request for the same `(session, operation, path)` supersedes the older pending action.

**Expected model behavior**
1. Call the tool.
2. If the result is `confirmation_required`, tell the user the path and that the entire existing content
   will be replaced, and ask them to review the preview and confirm in the interface.
3. Do not claim the update happened. Do not call the tool again for the same path in the same turn.
4. A later turn may state the verified outcome only if a verified result is provided by the system.
5. Never describe the preview or contents unless the system provides a verified result; do not ask the
   user to treat spoken "yes" as confirmation.

---

## 5. `delete_data_file`

**Purpose**: Request deletion of exactly one regular file. **Does not delete in this call.**

**Argument schema**

```python
class DeleteFileInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str = Field(description="Existing workspace-relative file path to delete.")
```

**Result — confirmation required**:

```json
{
  "ok": true,
  "operation": "delete",
  "path": "notes/old.md",
  "status": "confirmation_required",
  "confirmation_required": true,
  "message": "Deleting a file requires explicit confirmation. The file is unchanged. Ask the user to confirm in the interface; do not claim the file was deleted.",
  "verification": {"target_present": true, "target_sha256": "…64 hex…"}
}
```

**Failures**: `not_found`, `not_a_regular_file` (folders, devices, sockets, FIFOs),
`invalid_path`, `outside_workspace`, `symlink_violation`, `permission_denied`, `operation_disabled`
(session settings disable delete; checked before any filesystem access or pending-action creation),
`workspace_unavailable`, `operation_failed`.

**Guarantees**
- Never deletes a folder, never recurses, never follows a symlink.
- Binds the pending action to the target identity and content hash.
- No deletion occurs before a valid confirmation.
- Session settings are enforced in the backend first: when `allow_delete` is off the tool returns
  `operation_disabled` and creates no pending action at all.
- The confirmation exposes metadata only (path, size, hash prefix); no file content preview is returned.

---

## 6. Registration

```python
# src/tools/__init__.py
from .device_control import DEVICE_CONTROL_TOOLS, open_application
from .file_operations import (
    FILE_OPERATION_TOOLS,
    read_data_file,
    create_data_file,
    update_data_file,
    delete_data_file,
)

# src/agent/graph.py
tools = get_search_tools(settings) + DEVICE_CONTROL_TOOLS + FILE_OPERATION_TOOLS
```

`DEVICE_CONTROL_TOOLS` becomes `[open_application]`; the application whitelist and subprocess behavior
are unchanged. The broad `read_data_file` and its constants are removed, not re-exported from
`device_control.py`.

**Single-read-path assertions**
- The registered tool list contains exactly one tool named `read_data_file`.
- The registered read tool is defined/exported only by `src/tools/file_operations.py`; AST/static tests
  assert no other definition or broad `src/data/` read implementation exists.
- Tool descriptions/docstrings mention the managed workspace, not a broad `data/` folder.

---

## 7. Non-goals

- No append, patch, partial edit, move, rename, copy, or directory tool.
- No shell, subprocess, or raw path escape hatch.
- No ability for a tool to confirm its own pending action.
- No preview/diff, content, or token in tool output; the preview is a token-scoped client projection.
- No alternate read path, legacy wrapper, or broad `src/data/` access.
- No changes to `tavily_search` or `open_application`.
