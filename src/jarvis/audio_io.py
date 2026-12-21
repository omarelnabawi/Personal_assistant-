"""Microphone and speaker adapters (sounddevice is imported lazily, FR-018)."""

from __future__ import annotations

import queue
from typing import Iterator

import numpy as np

from helper import logger


def _sd():
    import sounddevice as sd  # raises OSError when PortAudio is missing

    return sd


def _device(value):
    """Settings give devices as strings; sounddevice wants an int index or a name."""
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return value


def list_devices() -> str:
    return str(_sd().query_devices())


class MicSource:
    """Pushes fixed-size mono frames from the default (or chosen) microphone into a queue.

    Frames live only in this bounded queue; older frames are dropped when it is
    full, and ``flush()`` discards everything heard while Jarvis was speaking.
    """

    def __init__(self, sample_rate: int, frame_len: int, device=None, max_frames: int = 500):
        self.sample_rate = sample_rate
        self.frame_len = frame_len
        self.device = _device(device)
        self._queue: queue.Queue[np.ndarray] = queue.Queue(maxsize=max_frames)
        self._stream = None
        self._running = False

    def _callback(self, indata, frames, time_info, status):
        if status:
            logger.debug("[jarvis.mic] %s", status)
        frame = np.array(indata[:, 0], dtype=np.float32, copy=True)
        try:
            self._queue.put_nowait(frame)
        except queue.Full:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                pass
            self._queue.put_nowait(frame)

    def start(self) -> "MicSource":
        sd = _sd()
        self._stream = sd.InputStream(
            samplerate=self.sample_rate, channels=1, dtype="float32",
            blocksize=self.frame_len, device=self.device, callback=self._callback,
        )
        self._stream.start()
        self._running = True
        return self

    def stop(self) -> None:
        self._running = False
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None
        self.flush()

    def __enter__(self) -> "MicSource":
        return self.start()

    def __exit__(self, *exc) -> None:
        self.stop()

    def flush(self) -> None:
        while True:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                return

    def frames(self) -> Iterator[np.ndarray]:
        while self._running:
            try:
                yield self._queue.get(timeout=1.0)
            except queue.Empty:
                logger.warning("[jarvis.mic] no audio for 1 s; is the microphone available?")


class SoundDevicePlayer:
    def __init__(self, device=None):
        self.device = _device(device)

    def __call__(self, samples: np.ndarray, sample_rate: int) -> None:
        sd = _sd()
        sd.play(samples, samplerate=sample_rate, device=self.device)
        sd.wait()
