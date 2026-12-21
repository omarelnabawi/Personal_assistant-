"""The Jarvis state machine: sleep → wake → listen → think → speak → follow-up → sleep."""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from typing import Callable, Iterator, Protocol

import numpy as np

from helper import logger

from .clap import ClapDetector, WakeEvent
from .config import JarvisConfig
from .dsp import chime
from .stt import Transcriber
from .text import detect_language, is_goodbye, make_speakable, phrase
from .tts import Speaker
from .vad import EndpointDetector


class JarvisState(str, enum.Enum):
    SLEEPING = "sleeping"
    WAKING = "waking"
    LISTENING = "listening"
    THINKING = "thinking"
    SPEAKING = "speaking"
    STOPPED = "stopped"


class AudioSource(Protocol):
    def frames(self) -> Iterator[np.ndarray]: ...
    def flush(self) -> None: ...


@dataclass
class AgentReply:
    reply: str
    pending_actions: list[dict] = field(default_factory=list)


class Agent(Protocol):
    def ask(self, text: str) -> AgentReply: ...


class CoreAgent:
    """Adapter over the existing agent (core.ask_detailed): tools, memory and
    confirmation rules stay exactly as they are (FR-007)."""

    def ask(self, text: str) -> AgentReply:
        import core

        result = core.ask_detailed(text)
        return AgentReply(reply=result.reply, pending_actions=list(result.pending_actions))


class JarvisAssistant:
    def __init__(
        self,
        cfg: JarvisConfig,
        source: AudioSource | None,
        transcriber: Transcriber | None,
        agent: Agent,
        speaker: Speaker,
        play: Callable[[np.ndarray, int], None] | None = None,
        confirm_handler: Callable[[list[dict]], None] | None = None,
        on_state: Callable[[JarvisState], None] | None = None,
        output: Callable[[str], None] = print,
    ):
        self.cfg = cfg
        self.source = source
        self.transcriber = transcriber
        self.agent = agent
        self.speaker = speaker
        self.play = play
        self.confirm_handler = confirm_handler
        self.on_state = on_state
        self.output = output
        self.clap = ClapDetector(cfg)
        self.language = "en"
        self.state = JarvisState.SLEEPING
        self._stop = False

    # ------------------------------------------------------------------ helpers

    def _set_state(self, state: JarvisState) -> None:
        if state != self.state:
            logger.info("[jarvis] %s -> %s", self.state.value, state.value)
            self.state = state
            if self.on_state is not None:
                self.on_state(state)

    def _chime(self, kind: str) -> None:
        if not (self.cfg.chimes and self.play):
            return
        try:
            self.play(chime(kind, self.cfg.sample_rate), self.cfg.sample_rate)
        except Exception as exc:
            logger.warning("[jarvis] chime failed: %s", type(exc).__name__)

    def _say(self, text: str, language: str) -> None:
        self._set_state(JarvisState.SPEAKING)
        self.output(f"{self.cfg.name}: {text}")
        self.speaker.speak(make_speakable(text, language), language)
        if self.source is not None:
            self.source.flush()  # half-duplex: never analyse our own voice (FR-013)

    def stop(self) -> None:
        self._stop = True

    # ------------------------------------------------------------------ main loop

    def run(self, max_wakes: int | None = None) -> int:
        """Sleep until a double clap, hold a conversation, repeat. Returns wakes handled."""
        if self.source is None:
            raise RuntimeError("run() needs an audio source; use respond() for text mode")
        wakes = 0
        self._set_state(JarvisState.SLEEPING)
        for frame in self.source.frames():
            if self._stop:
                break
            event = self.clap.process(frame)
            if event is None:
                continue
            self.handle_wake(event)
            wakes += 1
            if self._stop or (max_wakes is not None and wakes >= max_wakes):
                break
        self._set_state(JarvisState.STOPPED)
        return wakes

    def handle_wake(self, event: WakeEvent) -> None:
        self._set_state(JarvisState.WAKING)
        self._chime("wake")
        self._say(phrase("greet", self.language, self.cfg.owner_name), self.language)
        try:
            self.converse(self.cfg.listen_timeout_s)
        finally:
            self._chime("sleep")
            self.clap.reset()
            if self.source is not None:
                self.source.flush()
            self._set_state(JarvisState.SLEEPING)

    def converse(self, first_timeout_s: float) -> None:
        timeout = first_timeout_s
        while not self._stop:
            self._set_state(JarvisState.LISTENING)
            vad = EndpointDetector(self.cfg, initial_floor=self.clap.noise_floor)
            utterance = vad.capture(self.source.frames(), start_timeout_s=timeout)
            if utterance is None:
                return  # silence for the whole window: back to sleep (FR-011)

            self._set_state(JarvisState.THINKING)
            try:
                transcript = self.transcriber.transcribe(utterance.samples, utterance.sample_rate)
            except Exception as exc:
                logger.warning("[jarvis] transcription failed: %s", type(exc).__name__)
                self._say(phrase("didnt_catch", self.language), self.language)
                timeout = self.cfg.follow_up_s
                continue

            text = transcript.text.strip()
            if not text:
                timeout = self.cfg.follow_up_s
                continue
            self.output(f"You: {text}")  # console only; transcripts are never logged (FR-019)
            self.language = transcript.language or detect_language(text, self.language)

            if not self.respond(text):
                return
            timeout = self.cfg.follow_up_s

    def respond(self, text: str) -> bool:
        """Handle one user utterance. Returns False when the user said goodbye."""
        if is_goodbye(text, self.cfg.name):
            self._say(phrase("goodbye", self.language), self.language)
            return False

        self._set_state(JarvisState.THINKING)
        try:
            reply = self.agent.ask(text)
        except Exception:
            logger.exception("[jarvis] agent turn failed")
            self._say(phrase("error", self.language), self.language)
            return True

        if reply.reply.strip():
            reply_lang = detect_language(reply.reply, self.language)
            self._say(reply.reply, reply_lang)

        if reply.pending_actions:
            # Speech is never consent (Principle I): announce, then hand over
            # to the typed console confirmation.
            self._say(phrase("confirm_needed", self.language), self.language)
            if self.confirm_handler is not None:
                self.confirm_handler(reply.pending_actions)
            if self.source is not None:
                self.source.flush()
        return True
