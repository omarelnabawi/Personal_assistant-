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
from .checkin import CheckinComposer, CheckinScheduler
from .memory_sync import MemorySync
from .persona import Persona, get_persona
from .text import detect_language, is_goodbye, make_speakable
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

    def note_assistant_message(self, text: str) -> None:
        """Record a line the assistant said on its own (check-in) in the history."""
        import core

        core.add_assistant_message(text)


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
        persona: Persona | None = None,
        memory: MemorySync | None = None,
        snapshot: Callable[[], list] | None = None,
        checkins: CheckinScheduler | None = None,
        composer: CheckinComposer | None = None,
        wake_word=None,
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
        self.persona = persona or get_persona(cfg.persona, cfg.name)
        self.memory = memory
        self.snapshot = snapshot
        self.checkins = checkins
        self.composer = composer
        self.wake_word = wake_word  # optional WakeWordDetector (feature 005)
        self.clap = ClapDetector(cfg)
        self.language = self.persona.default_language
        self.state = JarvisState.SLEEPING
        self.now_s = 0.0          # audio time: frames read x frame length
        self.last_talk_s = 0.0    # when the user last spoke (audio time)
        self._stop = False

    @property
    def name(self) -> str:
        return self.persona.name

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
        self.output(f"{self.name}: {text}")
        self.speaker.speak(make_speakable(text, language), language)
        if self.source is not None:
            self.source.flush()  # half-duplex: never analyse our own voice (FR-013)

    def _line(self, key: str, language: str | None = None) -> tuple[str, str]:
        lang = language or self.language
        return self.persona.say(key, lang, self.cfg.owner_name), lang

    def _frames(self):
        """Read the shared source and keep audio time; used by every consumer."""
        step = self.cfg.frame_s
        for frame in self.source.frames():
            self.now_s += step
            yield frame

    def _sync_memory(self) -> None:
        if self.memory is not None and self.snapshot is not None:
            self.memory.schedule(self.snapshot())

    def _apply_memory(self) -> None:
        if self.memory is not None:
            self.memory.apply_pending()

    def stop(self) -> None:
        self._stop = True

    # ------------------------------------------------------------------ main loop

    def run(self, max_wakes: int | None = None) -> int:
        """Sleep until a double clap or the wake word (or a check-in is due), converse, repeat.

        Returns the number of conversations the user started.
        """
        if self.source is None:
            raise RuntimeError("run() needs an audio source; use respond() for text mode")
        wakes = 0
        self._set_state(JarvisState.SLEEPING)
        for frame in self._frames():
            if self._stop:
                break
            event = self.clap.process(frame)
            if self.wake_word is not None:
                heard = self.wake_word.process(frame)
                event = event or heard
            if event is not None:
                logger.info("[jarvis] wake by %s", event.source)
                self.handle_wake(event)
                wakes += 1
                if self._stop or (max_wakes is not None and wakes >= max_wakes):
                    break
            elif self.checkins is not None and self.checkins.is_due(self.now_s):
                self.handle_checkin()
        self._set_state(JarvisState.STOPPED)
        return wakes

    def handle_wake(self, event: WakeEvent) -> None:
        self._apply_memory()
        self._set_state(JarvisState.WAKING)
        self._chime("wake")
        self._say(*self._line("greet"))
        spoke = 0
        try:
            spoke = self.converse(self.cfg.listen_timeout_s)
        finally:
            self._go_to_sleep(spoke)
            if self.checkins is not None:
                self.checkins.after_conversation(self.now_s)

    def handle_checkin(self) -> None:
        """Reach out first (feature 004): chime, a fresh line, then listen."""
        self._apply_memory()
        self._set_state(JarvisState.WAKING)
        minutes = int(max(0.0, self.now_s - self.last_talk_s) // 60)
        language = self.language
        if self.composer is not None:
            line = self.composer.compose(language, minutes)
        else:
            line = self.persona.fallback_line(language, [], self.cfg.owner_name)
        note = getattr(self.agent, "note_assistant_message", None)
        if note is not None:
            note(line)
        self._chime("wake")  # audible before any listening (Principle VIII)
        self._say(line, detect_language(line, language))
        spoke = 0
        try:
            spoke = self.converse(self.cfg.checkin_listen_s)
        finally:
            self._go_to_sleep(spoke)
            if self.checkins is not None:
                self.checkins.after_checkin(answered=spoke > 0, now_s=self.now_s)

    def _go_to_sleep(self, spoke: int) -> None:
        self._chime("sleep")
        self.clap.reset()
        if self.wake_word is not None:
            self.wake_word.reset()
        if self.source is not None:
            self.source.flush()
        if spoke:
            self._sync_memory()  # in the background; the clap detector keeps running
        self._set_state(JarvisState.SLEEPING)

    def converse(self, first_timeout_s: float) -> int:
        """Listen and answer until silence or goodbye. Returns how many times the user spoke."""
        timeout = first_timeout_s
        spoke = 0
        while not self._stop:
            self._set_state(JarvisState.LISTENING)
            vad = EndpointDetector(self.cfg, initial_floor=self.clap.noise_floor)
            utterance = vad.capture(self._frames(), start_timeout_s=timeout)
            if utterance is None:
                return spoke  # silence for the whole window: back to sleep (FR-011)

            self._set_state(JarvisState.THINKING)
            try:
                transcript = self.transcriber.transcribe(utterance.samples, utterance.sample_rate)
            except Exception as exc:
                logger.warning("[jarvis] transcription failed: %s", type(exc).__name__)
                self._say(*self._line("didnt_catch"))
                timeout = self.cfg.follow_up_s
                continue

            text = transcript.text.strip()
            if not text:
                timeout = self.cfg.follow_up_s
                continue
            spoke += 1
            self.last_talk_s = self.now_s
            self.output(f"You: {text}")  # console only; transcripts are never logged (FR-019)
            self.language = transcript.language or detect_language(text, self.language)

            if not self.respond(text):
                return spoke
            timeout = self.cfg.follow_up_s
        return spoke

    def respond(self, text: str) -> bool:
        """Handle one user utterance. Returns False when the user said goodbye."""
        if is_goodbye(text, self.name, self.persona.name_variants):
            self._say(*self._line("goodbye"))
            return False

        self._set_state(JarvisState.THINKING)
        try:
            reply = self.agent.ask(text)
        except Exception:
            logger.exception("[jarvis] agent turn failed")
            self._say(*self._line("error"))
            return True

        if reply.reply.strip():
            reply_lang = detect_language(reply.reply, self.language)
            self._say(reply.reply, reply_lang)

        if reply.pending_actions:
            # Speech is never consent (Principle I): announce, then hand over
            # to the typed console confirmation.
            self._say(*self._line("confirm_needed"))
            if self.confirm_handler is not None:
                self.confirm_handler(reply.pending_actions)
            if self.source is not None:
                self.source.flush()
        return True
