"""Sample the PC only while something is asking for readings."""

from __future__ import annotations

import sys
import threading
import time
from collections.abc import Callable
from functools import lru_cache
from typing import Any

from helper import logger

SAMPLE_SECONDS = 1.5
IDLE_SECONDS = 6.0

Snapshot = dict[str, Any]


def _windows_reader() -> Callable[[], Snapshot]:
    from .windows import WindowsReader

    return WindowsReader().read


class MetricsService:
    """Share one background sampler between the page and the assistant."""

    def __init__(
        self,
        reader_factory: Callable[[], Callable[[], Snapshot]] | None = None,
        *,
        interval: float = SAMPLE_SECONDS,
        idle: float = IDLE_SECONDS,
    ) -> None:
        if reader_factory is None and sys.platform == "win32":
            reader_factory = _windows_reader
        self._reader_factory = reader_factory
        self._interval = interval
        self._idle = idle
        self._state = threading.Condition()
        self._latest: Snapshot | None = None
        self._asked = 0.0
        self._running = False

    @property
    def supported(self) -> bool:
        return self._reader_factory is not None

    def latest(self) -> Snapshot | None:
        """Return the newest snapshot, or ``None`` while the first is taken."""

        if not self.supported:
            return None
        with self._state:
            self._asked = time.monotonic()
            if not self._running:
                self._running = True
                threading.Thread(target=self._run, name="metrics", daemon=True).start()
            return self._latest

    def wait(self, timeout: float = 5.0) -> Snapshot | None:
        """Like :meth:`latest`, but wait for the first snapshot."""

        snapshot = self.latest()
        if snapshot is not None or not self.supported:
            return snapshot
        with self._state:
            self._state.wait_for(lambda: self._latest is not None or not self._running, timeout)
            return self._latest

    def _run(self) -> None:
        read: Callable[[], Snapshot] | None = None
        while True:
            snapshot = None
            try:
                if read is None:
                    read = self._reader_factory()
                snapshot = read()
            except Exception as exc:  # noqa: BLE001 - the page must show "unavailable", not die
                logger.warning(f"[metrics] reading failed: {type(exc).__name__}")
            with self._state:
                self._latest = snapshot
                if time.monotonic() - self._asked > self._idle:
                    # Nobody is looking.  Never serve this snapshot later as new.
                    self._latest = None
                    self._running = False
                self._state.notify_all()
                if not self._running:
                    return
            time.sleep(self._interval)


@lru_cache(maxsize=1)
def get_metrics_service() -> MetricsService:
    return MetricsService()
