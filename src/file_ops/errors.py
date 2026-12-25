"""Structured error model for secure file operations.

The error codes in this module are part of the public contract in
``specs/001-secure-file-operations/contracts/errors.md``.  Keep them stable.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class ErrorCode(str, Enum):
    INVALID_PATH = "invalid_path"
    OUTSIDE_WORKSPACE = "outside_workspace"
    SYMLINK_VIOLATION = "symlink_violation"
    UNSUPPORTED_TYPE = "unsupported_type"
    FILE_TOO_LARGE = "file_too_large"
    INVALID_CONTENT = "invalid_content"
    NOT_FOUND = "not_found"
    ALREADY_EXISTS = "already_exists"
    NOT_A_REGULAR_FILE = "not_a_regular_file"
    PERMISSION_DENIED = "permission_denied"
    OPERATION_DISABLED = "operation_disabled"
    CONFIRMATION_REQUIRED = "confirmation_required"
    CONFIRMATION_CANCELLED = "confirmation_cancelled"
    CONFIRMATION_INVALID = "confirmation_invalid"
    CONFIRMATION_EXPIRED = "confirmation_expired"
    CONFIRMATION_ALREADY_USED = "confirmation_already_used"
    STALE_TARGET = "stale_target"
    VERIFICATION_FAILED = "verification_failed"
    ROLLBACK_CONFLICT = "rollback_conflict"
    ROLLBACK_FAILED = "rollback_failed"
    WORKSPACE_UNAVAILABLE = "workspace_unavailable"
    UNSUPPORTED_PLATFORM = "unsupported_platform"
    OPERATION_FAILED = "operation_failed"


# User-facing messages and hints.  These may be reworded without changing the
# stable ``ErrorCode`` values above.
MESSAGES: dict[ErrorCode, tuple[str, str]] = {
    ErrorCode.INVALID_PATH: (
        "The path is not valid.",
        "Use a relative path like notes/todo.md. Paths cannot contain '..', start with '/', or use backslashes.",
    ),
    ErrorCode.OUTSIDE_WORKSPACE: (
        "The path is outside the assistant workspace.",
        "Only files inside the assistant workspace are available.",
    ),
    ErrorCode.SYMLINK_VIOLATION: (
        "Symbolic links are not supported.",
        "Symlinks are not supported. Use a real file path inside the workspace.",
    ),
    ErrorCode.UNSUPPORTED_TYPE: (
        "That file type is not supported.",
        "Allowed types: .txt, .md, .json, .csv.",
    ),
    ErrorCode.FILE_TOO_LARGE: (
        "The file is too large.",
        "The limit is 200,000 bytes. Shorten the file or split it.",
    ),
    ErrorCode.INVALID_CONTENT: (
        "The file content is not valid UTF-8 text.",
        "Files must be valid UTF-8 text without binary content.",
    ),
    ErrorCode.NOT_FOUND: (
        "The file was not found.",
        "The file was not found. Create it first or check the path.",
    ),
    ErrorCode.ALREADY_EXISTS: (
        "That file already exists.",
        "That file already exists. Use update to replace its content.",
    ),
    ErrorCode.NOT_A_REGULAR_FILE: (
        "Only regular files are supported.",
        "Only regular files can be read, updated, or deleted. Folder operations are not supported.",
    ),
    ErrorCode.PERMISSION_DENIED: (
        "Permission was denied.",
        "The assistant does not have permission to modify this file. Check file permissions.",
    ),
    ErrorCode.OPERATION_DISABLED: (
        "This file operation is disabled in the current conversation's settings.",
        "File creation/deletion is disabled in the current conversation's settings. Enable it and try again.",
    ),
    ErrorCode.CONFIRMATION_REQUIRED: (
        "This action requires explicit confirmation.",
        "This action requires explicit confirmation in the interface.",
    ),
    ErrorCode.CONFIRMATION_CANCELLED: (
        "The action was cancelled.",
        "The action was cancelled. The file was not changed.",
    ),
    ErrorCode.CONFIRMATION_INVALID: (
        "This confirmation is no longer valid.",
        "This confirmation is no longer valid. Request the operation again.",
    ),
    ErrorCode.CONFIRMATION_EXPIRED: (
        "This confirmation has expired.",
        "Confirmations expire after five minutes. Request the operation again.",
    ),
    ErrorCode.CONFIRMATION_ALREADY_USED: (
        "This confirmation was already used.",
        "This confirmation was already used. Check the file state.",
    ),
    ErrorCode.STALE_TARGET: (
        "The file changed after the confirmation was requested.",
        "The file changed after the confirmation was requested. Review it and request the operation again.",
    ),
    ErrorCode.VERIFICATION_FAILED: (
        "The operation could not be verified.",
        "The operation could not be verified. The previous content was restored when possible.",
    ),
    ErrorCode.ROLLBACK_CONFLICT: (
        "The file changed after the failed operation.",
        "The file changed after the failed operation, so the newer content was preserved. Review it before trying again.",
    ),
    ErrorCode.ROLLBACK_FAILED: (
        "The previous content could not be restored safely.",
        "The previous content could not be restored safely. The current file was preserved; review it before trying again.",
    ),
    ErrorCode.WORKSPACE_UNAVAILABLE: (
        "The assistant workspace is unavailable.",
        "The assistant workspace is unavailable. Ensure src/data/assistant_files is a real, writable directory.",
    ),
    ErrorCode.UNSUPPORTED_PLATFORM: (
        "This filesystem does not support secure file operations.",
        "This filesystem does not support the required secure file operations.",
    ),
    ErrorCode.OPERATION_FAILED: (
        "The operation failed unexpectedly.",
        "The operation failed unexpectedly. No success was recorded.",
    ),
}


@dataclass
class ToolError(Exception):
    """Expected, structured file-operation error."""

    code: ErrorCode
    message: str | None = None
    path: str | None = None
    hint: str | None = None
    details: dict[str, Any] | None = None
    operation: str | None = None
    status_code: int | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.code, ErrorCode):
            self.code = ErrorCode(self.code)
        default_message, default_hint = MESSAGES[self.code]
        if self.message is None:
            self.message = default_message
        if self.hint is None:
            self.hint = default_hint
        super().__init__(self.message)

    @property
    def http_status(self) -> int:
        return self.status_code or HTTP_STATUS.get(self.code, 500)

    def envelope(self, operation: str | None = None) -> dict[str, Any]:
        return {
            "ok": False,
            "operation": operation or self.operation,
            "path": self.path,
            "error": {
                "code": self.code.value,
                "message": self.message,
                "path": self.path,
                "hint": self.hint,
                "details": self.details,
            },
        }


HTTP_STATUS: dict[ErrorCode, int] = {
    ErrorCode.INVALID_PATH: 400,
    ErrorCode.OUTSIDE_WORKSPACE: 403,
    ErrorCode.SYMLINK_VIOLATION: 403,
    ErrorCode.UNSUPPORTED_TYPE: 415,
    ErrorCode.FILE_TOO_LARGE: 413,
    ErrorCode.INVALID_CONTENT: 415,
    ErrorCode.NOT_FOUND: 404,
    ErrorCode.ALREADY_EXISTS: 409,
    ErrorCode.NOT_A_REGULAR_FILE: 422,
    ErrorCode.PERMISSION_DENIED: 403,
    ErrorCode.OPERATION_DISABLED: 403,
    ErrorCode.CONFIRMATION_REQUIRED: 409,
    ErrorCode.CONFIRMATION_CANCELLED: 409,
    ErrorCode.CONFIRMATION_INVALID: 404,
    ErrorCode.CONFIRMATION_EXPIRED: 409,
    ErrorCode.CONFIRMATION_ALREADY_USED: 409,
    ErrorCode.STALE_TARGET: 409,
    ErrorCode.VERIFICATION_FAILED: 422,
    ErrorCode.ROLLBACK_CONFLICT: 409,
    ErrorCode.ROLLBACK_FAILED: 500,
    ErrorCode.WORKSPACE_UNAVAILABLE: 500,
    ErrorCode.UNSUPPORTED_PLATFORM: 500,
    ErrorCode.OPERATION_FAILED: 500,
}


# Content-free details rules (contracts/errors.md §4): ``details`` never
# holds file content, proposed content, preview text, or tokens.  This map
# declares the exact keys each code may carry; ``operation_disabled`` is
# content-free and names only which operation is disabled.
DETAILS_ALLOWED: dict[ErrorCode, frozenset[str]] = {
    ErrorCode.OPERATION_DISABLED: frozenset({"operation"}),
}


class OperationResult(dict):
    """JSON-serializable result envelope with a few convenience accessors."""

    @property
    def ok(self) -> bool:
        return bool(self.get("ok"))

    @property
    def code(self) -> str | None:
        return ((self.get("error") or {}).get("code"))

    def as_dict(self) -> dict[str, Any]:
        return dict(self)


# The data model calls this a FileOperationResult; the envelope is the same
# object at the service/tool/HTTP boundary.
FileOperationResult = OperationResult


def ok(operation: str, path: str | None, status: str = "succeeded", **fields: Any) -> OperationResult:
    result: OperationResult = OperationResult(
        {
            "ok": True,
            "operation": operation,
            "path": path,
            "status": status,
        }
    )
    result.update(fields)
    return result


def fail(error: ToolError, operation: str | None = None) -> OperationResult:
    return OperationResult(error.envelope(operation))
