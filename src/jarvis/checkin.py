"""Assistant-initiated check-ins (feature 004).

``CheckinScheduler`` decides *when*: every N minutes of asleep time with
jitter, never in quiet hours, backing off when nobody answers.
``CheckinComposer`` decides *what*: a fresh line written by the model, never
an exact repeat of a recent one, with handwritten fallbacks.
"""

from __future__ import annotations

import random
from collections import deque
from datetime import datetime, time as dtime
from typing import Callable

from helper import logger

from .persona import Persona
from .text import normalize_utterance


def parse_quiet_hours(value: str | None) -> tuple[dtime, dtime] | None:
    """"01:00-09:00" -> (01:00, 09:00); "" / "off" / None -> None."""
    if not value or value.strip().lower() in ("off", "none", "no", "false"):
        return None
    start, end = value.split("-", 1)
    to_time = lambda s: datetime.strptime(s.strip(), "%H:%M").time()  # noqa: E731
    return to_time(start), to_time(end)


def in_quiet_hours(now: datetime, quiet: tuple[dtime, dtime] | None) -> bool:
    if quiet is None:
        return False
    start, end = quiet
    t = now.time()
    if start <= end:
        return start <= t < end
    return t >= start or t < end  # window crosses midnight, e.g. 23:00-07:00


class CheckinScheduler:
    def __init__(self, enabled: bool = True, interval_min: float = 30.0, jitter_min: float = 5.0,
                 max_interval_min: float = 120.0, quiet_hours: str | None = "01:00-09:00",
                 rng: random.Random | None = None, wall_clock: Callable[[], datetime] = datetime.now):
        self.enabled = enabled
        self.interval_s = interval_min * 60
        self.jitter_s = jitter_min * 60
        self.max_interval_s = max_interval_min * 60
        self.quiet = parse_quiet_hours(quiet_hours)
        self.rng = rng or random.Random()
        self.wall_clock = wall_clock
        self.unanswered = 0
        self.due_at: float | None = None

    def current_interval_s(self) -> float:
        return min(self.interval_s * (2 ** self.unanswered), self.max_interval_s)

    def restart(self, now_s: float) -> None:
        jitter = self.rng.uniform(-self.jitter_s, self.jitter_s) if self.jitter_s else 0.0
        self.due_at = now_s + max(60.0, self.current_interval_s() + jitter)

    def is_due(self, now_s: float) -> bool:
        if not self.enabled:
            return False
        if self.due_at is None:
            self.restart(now_s)
            return False
        if now_s < self.due_at:
            return False
        if in_quiet_hours(self.wall_clock(), self.quiet):
            self.restart(now_s)  # look again later instead of firing at night
            return False
        return True

    def after_checkin(self, answered: bool, now_s: float) -> None:
        self.unanswered = 0 if answered else self.unanswered + 1
        self.restart(now_s)

    def after_conversation(self, now_s: float) -> None:
        self.unanswered = 0
        self.restart(now_s)


def _time_of_day(now: datetime) -> str:
    h = now.hour
    if 5 <= h < 12:
        return "morning"
    if 12 <= h < 17:
        return "afternoon"
    if 17 <= h < 22:
        return "evening"
    return "late night"


class CheckinComposer:
    """Writes a new check-in line each time; remembers the last lines it used."""

    def __init__(self, persona: Persona, generate: Callable[[str], str] | None,
                 owner: str = "", history: int = 10,
                 wall_clock: Callable[[], datetime] = datetime.now):
        self.persona = persona
        self.generate = generate
        self.owner = owner
        self.recent: deque[str] = deque(maxlen=history)
        self.wall_clock = wall_clock

    def instruction(self, language: str, minutes_quiet: int) -> str:
        now = self.wall_clock()
        lang = "Egyptian Arabic (عامية مصرية)" if language == "ar" else "English"
        recent = "\n".join(f"- {line}" for line in self.recent) or "- (none yet)"
        return (
            "[Private note from the app. This is not a message from "
            f"{self.owner or 'him'}, and he cannot see it.]\n"
            f"You and {self.owner or 'him'} have not talked for about {minutes_quiet} minutes. "
            f"It is {_time_of_day(now)} ({now:%H:%M}).\n"
            f"Reach out to him first, in character, with ONE short spoken line (at most 15 words), "
            f"for example: checking if he is there, asking about something he told you earlier, "
            f"a sweet or playful thought, a light tease, or reminding him to rest, eat or drink "
            f"water. Pick an idea that fits the moment and what you know about him.\n"
            f"Language: {lang}.\n"
            f"It must be clearly different in wording and idea from these recent lines:\n{recent}\n"
            f"Output only the line itself: no quotes, no emojis, no explanations."
        )

    def compose(self, language: str, minutes_quiet: int) -> str:
        line = ""
        if self.generate is not None:
            try:
                line = self._clean(self.generate(self.instruction(language, minutes_quiet)))
            except Exception as exc:  # no network, provider down...
                logger.warning("[jarvis.checkin] compose failed: %s", type(exc).__name__)
        recent = {normalize_utterance(r) for r in self.recent}
        if not line or normalize_utterance(line) in recent or len(line) > 200:
            line = self.persona.fallback_line(language, list(self.recent), self.owner)
        self.recent.append(line)
        return line

    @staticmethod
    def _clean(text: str) -> str:
        line = (text or "").strip().splitlines()[0] if (text or "").strip() else ""
        return line.strip().strip('"').strip("“”«»'").strip()
