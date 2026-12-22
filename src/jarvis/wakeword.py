"""Local wake word ("سلمى" / "Salma") with Vosk keyword spotting (feature 005).

Runs fully offline: the recognizer is restricted to a tiny grammar (the wake
word, look-alike words and "[unk]"), so it can only ever output those words,
and the audio never leaves the machine (Principle VIII).  ``vosk`` and the
model are optional: without them the assistant keeps waking on claps only.
"""

from __future__ import annotations

import json
import zipfile
from pathlib import Path
from typing import Callable

import numpy as np

from helper import logger

from .clap import WakeEvent

DEFAULT_MODEL = "vosk-model-small-en-us-0.15"
MODEL_URL = f"https://alphacephei.com/vosk/models/{DEFAULT_MODEL}.zip"
MODELS_DIR = Path(__file__).resolve().parent.parent / "data" / "models"  # git-ignored

# The small English model, restricted to this grammar, hears Egyptian "سلمى"
# as "salma".  Measured 2026-12-22 (specs/005-wake-word/research.md): adding
# look-alike words ("selma", "salmon") to the grammar made it *miss* the Arabic
# name, so the grammar is just the wake word and "[unk]".
DEFAULT_WORDS = ("salma",)
DISTRACTORS: tuple[str, ...] = ()


class WakeWordDetector:
    def __init__(self, recognizer_factory: Callable[[str], object], sample_rate: int = 16000,
                 words: tuple[str, ...] = DEFAULT_WORDS, threshold: float = 0.7,
                 distractors: tuple[str, ...] = DISTRACTORS):
        self.words = tuple(w.lower() for w in words)
        self.threshold = threshold
        self.sample_rate = sample_rate
        grammar = json.dumps(list(dict.fromkeys((*self.words, *distractors, "[unk]"))))
        self._factory = lambda: recognizer_factory(grammar)
        self._time_s = 0.0
        self._rec = self._factory()

    def reset(self) -> None:
        """Drop anything heard so far (after waking up or speaking)."""
        self._rec = self._factory()

    def process(self, frame: np.ndarray) -> WakeEvent | None:
        self._time_s += frame.size / self.sample_rate
        pcm = (np.clip(frame, -1.0, 1.0) * 32767).astype("<i2").tobytes()
        if not self._rec.AcceptWaveform(pcm):
            return None  # utterance not finished yet
        return self._check(json.loads(self._rec.Result() or "{}"))

    def _check(self, result: dict) -> WakeEvent | None:
        for word in result.get("result", []) or []:
            if word.get("word") in self.words and float(word.get("conf", 0.0)) >= self.threshold:
                self.reset()
                return WakeEvent(time_s=self._time_s, source="wake_word", peak=float(word["conf"]))
        return None


def ensure_model(models_dir: Path = MODELS_DIR, download: bool = True) -> Path | None:
    """Return the model folder, downloading it once (~40 MB) if allowed."""
    target = models_dir / DEFAULT_MODEL
    if (target / "am").exists() or (target / "conf").exists():
        return target
    if not download:
        return None
    import urllib.request

    models_dir.mkdir(parents=True, exist_ok=True)
    archive = models_dir / f"{DEFAULT_MODEL}.zip"
    print(f"Downloading the offline wake-word model once (~40 MB) to {models_dir} ...")
    urllib.request.urlretrieve(MODEL_URL, archive)
    with zipfile.ZipFile(archive) as zf:
        zf.extractall(models_dir)
    archive.unlink(missing_ok=True)
    return target


def build_wake_word(sample_rate: int, words: tuple[str, ...], threshold: float,
                    model_path: str | None = None, download: bool = True) -> WakeWordDetector | None:
    """A ready detector, or None (with a log line) when vosk/model are unavailable."""
    try:
        from vosk import KaldiRecognizer, Model, SetLogLevel
    except ImportError:
        logger.warning("[jarvis.wake] vosk is not installed; waking by claps only")
        return None
    try:
        SetLogLevel(-1)
        path = Path(model_path) if model_path else ensure_model(download=download)
        if path is None:
            logger.warning("[jarvis.wake] no wake-word model; waking by claps only")
            return None
        model = Model(str(path))
    except Exception as exc:
        logger.warning("[jarvis.wake] wake word unavailable (%s); waking by claps only",
                       type(exc).__name__)
        return None

    def factory(grammar: str):
        rec = KaldiRecognizer(model, sample_rate, grammar)
        rec.SetWords(True)
        return rec

    return WakeWordDetector(factory, sample_rate, words, threshold)
