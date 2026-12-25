"""Secure, workspace-scoped file operations."""

from __future__ import annotations

import threading

from .confirmations import (
    CONFIRMATION_TTL_SECONDS,
    MAX_PENDING_PER_SESSION,
    MAX_TERMINAL_RECORDS,
    ConfirmationStore,
    PendingAction,
    PendingActionView,
)
from .errors import (
    HTTP_STATUS,
    ErrorCode,
    FileOperationResult,
    OperationResult,
    ToolError,
    fail,
    ok,
)
from .paths import (
    ALLOWED_EXTENSIONS,
    MAX_FILE_BYTES,
    MAX_PATH_BYTES,
    MAX_SEGMENT_BYTES,
    decode_content,
    normalize_relative_path,
    sha256_bytes,
    validate_content,
    validate_path,
)
from .preview import PreviewArtifact, build_create_preview, build_preview, preview_digest, safe_display_text
from .service import FileOperationsService
from .session import ConversationSession, ConversationSessions, sessions
from .settings import FileOperationSettings
from .workspace import DEFAULT_WORKSPACE, ManagedWorkspace, TargetIdentity, WrittenState

_service: FileOperationsService | None = None
_service_lock = threading.Lock()


def get_service() -> FileOperationsService:
    global _service
    with _service_lock:
        if _service is None:
            _service = FileOperationsService()
        return _service


def set_service(service: FileOperationsService | None) -> None:
    """Replace the process singleton (used by tests and controlled setup)."""

    global _service
    with _service_lock:
        _service = service


__all__ = [
    "ALLOWED_EXTENSIONS",
    "CONFIRMATION_TTL_SECONDS",
    "HTTP_STATUS",
    "MAX_PENDING_PER_SESSION",
    "MAX_TERMINAL_RECORDS",
    "MAX_FILE_BYTES",
    "MAX_PATH_BYTES",
    "MAX_SEGMENT_BYTES",
    "ConfirmationStore",
    "ConversationSession",
    "ConversationSessions",
    "ErrorCode",
    "FileOperationResult",
    "FileOperationSettings",
    "FileOperationsService",
    "ManagedWorkspace",
    "OperationResult",
    "PendingAction",
    "PendingActionView",
    "DEFAULT_WORKSPACE",
    "PreviewArtifact",
    "TargetIdentity",
    "ToolError",
    "WrittenState",
    "build_create_preview",
    "build_preview",
    "decode_content",
    "fail",
    "get_service",
    "normalize_relative_path",
    "ok",
    "preview_digest",
    "safe_display_text",
    "sessions",
    "set_service",
    "sha256_bytes",
    "validate_content",
    "validate_path",
]
