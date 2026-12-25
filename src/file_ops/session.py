"""Process-local conversation epoch registry."""

from __future__ import annotations

import threading
import time
import uuid


class ConversationSessions:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._current = uuid.uuid4().hex
        self._generation = 1
        self._started_at = time.time()

    @property
    def session_id(self) -> str:
        return self.current()

    @property
    def generation(self) -> int:
        with self._lock:
            return self._generation

    @property
    def started_at(self) -> float:
        with self._lock:
            return self._started_at

    def current(self) -> str:
        with self._lock:
            return self._current

    def rotate(self) -> str:
        with self._lock:
            self._current = uuid.uuid4().hex
            self._generation += 1
            self._started_at = time.time()
            return self._current

    rotate_session = rotate


sessions = ConversationSessions()


# Data-model compatibility name for the process-local conversation epoch.
ConversationSession = ConversationSessions
