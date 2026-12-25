"""Memory-only, conversation-scoped file-operation permission settings.

Implements FR-034/FR-035 and data-model section 3b: two boolean permission
flags that live beside the conversation session state inside the service,
reset to defaults on every session rotation, and never persisted anywhere.

This module deliberately contains no serialization, storage, cookie, or
database hooks of any kind: the public surface is exactly the two flag
properties, their setters, and ``reset()``.
"""

from __future__ import annotations

import threading


class FileOperationSettings:
    """Thread-safe in-memory permission flags for the current conversation.

    Defaults are ``allow_create=True`` and ``allow_delete=True`` (FR-034).
    A fresh instance — i.e. a fresh service/process start — always begins at
    defaults (SC-018).  ``reset()`` restores the defaults and is called by
    ``FileOperationsService.reset_session()`` on every New Chat / epoch
    rotation (SC-017).
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._allow_create = True
        self._allow_delete = True

    @property
    def allow_create(self) -> bool:
        with self._lock:
            return self._allow_create

    @property
    def allow_delete(self) -> bool:
        with self._lock:
            return self._allow_delete

    def set_allow_create(self, value: bool) -> None:
        with self._lock:
            self._allow_create = bool(value)

    def set_allow_delete(self, value: bool) -> None:
        with self._lock:
            self._allow_delete = bool(value)

    def reset(self) -> None:
        """Restore both flags to their defaults (conversation rotation)."""
        with self._lock:
            self._allow_create = True
            self._allow_delete = True
