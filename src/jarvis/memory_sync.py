"""Keep long-term memory up to date during a long voice session (feature 004).

After each conversation the profile is re-extracted on a worker thread, so the
microphone loop never waits for the model.  The result is applied to the live
agent context later, on the main thread, by ``apply_pending()`` (no shared
mutation across threads).
"""

from __future__ import annotations

import threading
from typing import Callable

from helper import logger

UpdateFn = Callable[[list], dict]       # messages snapshot -> saved record
ApplyFn = Callable[[dict], None]        # personal_info -> None (main thread)


class MemorySync:
    def __init__(self, update: UpdateFn, apply: ApplyFn):
        self._update = update
        self._apply = apply
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._queued: list | None = None
        self._pending: dict | None = None
        self._running = False  # guarded by _lock; set/cleared inside the lock
        self.updates = 0
        self.failures = 0

    @property
    def busy(self) -> bool:
        with self._lock:
            return self._running

    def schedule(self, snapshot: list) -> None:
        """Update memory from ``snapshot`` in the background.

        If an update is already running, the newest snapshot is queued and
        processed right after it (older queued snapshots are superseded).
        """
        with self._lock:
            if self._running:
                self._queued = list(snapshot)
                return
            self._running = True
            self._thread = threading.Thread(
                target=self._worker, args=(list(snapshot),), name="memory-sync", daemon=True
            )
            self._thread.start()

    def _worker(self, snapshot: list) -> None:
        while snapshot is not None:
            try:
                record = self._update(snapshot)
                info = (record or {}).get("personal_info") or {}
                with self._lock:
                    self._pending = info
                    self.updates += 1
                logger.info("[jarvis.memory] profile updated in the background")
            except Exception as exc:  # best effort: never break the voice loop
                with self._lock:
                    self.failures += 1
                logger.warning("[jarvis.memory] update failed: %s", type(exc).__name__)
            with self._lock:
                snapshot, self._queued = self._queued, None
                if snapshot is None:
                    self._running = False

    def apply_pending(self) -> bool:
        """Apply the latest finished update to the live context. Main thread only."""
        with self._lock:
            info, self._pending = self._pending, None
        if info is None:
            return False
        try:
            self._apply(info)
        except Exception as exc:
            logger.warning("[jarvis.memory] could not apply update: %s", type(exc).__name__)
            return False
        return True

    def wait(self, timeout: float | None = None) -> None:
        thread = self._thread
        if thread is not None:
            thread.join(timeout)
