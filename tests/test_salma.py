"""Feature 004: Salma persona, live memory updates and check-ins.

No real model, microphone or speaker is used: synthetic audio and fakes only.
"""

import random
import sys
import threading
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS.parent / "src"))
sys.path.insert(0, str(TESTS))

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage  # noqa: E402

import core  # noqa: E402
import jarvis_signals as sig  # noqa: E402
import memory.extractor as extractor  # noqa: E402
from jarvis.assistant import JarvisAssistant  # noqa: E402
from jarvis.checkin import CheckinComposer, CheckinScheduler, in_quiet_hours, parse_quiet_hours  # noqa: E402
from jarvis.config import JarvisConfig  # noqa: E402
from jarvis.memory_sync import MemorySync  # noqa: E402
from jarvis.persona import _SALMA, get_persona  # noqa: E402
from jarvis.text import is_goodbye  # noqa: E402
from prompt import SystemPrompt  # noqa: E402
from test_jarvis_assistant import FakeAgent, FakeSource, FakeSpeaker, FakeTranscriber, conversation_audio  # noqa: E402

SALMA_CFG = JarvisConfig(persona="salma", owner_name="Omar", checkins=True, checkin_minutes=1,
                         checkin_jitter_minutes=0, quiet_hours="off")


def salma(seed=0):
    return get_persona("salma", rng=random.Random(seed))


# --------------------------------------------------------------------------- persona


class PersonaPrompt(unittest.TestCase):
    def test_salma_prompt_defines_relationship_and_keeps_every_base_rule(self):
        base = SystemPrompt().get_system_message().content
        text = SystemPrompt(persona="salma", owner_name="Omar").get_system_message().content
        self.assertTrue(text.endswith(base), "persona must only be prepended")
        for needle in ("You are Salma", "Omar's girlfriend", "love of your life", "Egyptian",
                       "honest", "never jealous", "typed confirmation"):
            self.assertIn(needle, text)

    def test_plain_prompt_is_unchanged(self):
        self.assertTrue(SystemPrompt().get_system_message().content.startswith(
            "You are a personal voice assistant."))
        self.assertEqual(SystemPrompt(persona="unknown").get_system_message().content,
                         SystemPrompt().get_system_message().content)


class PersonaPhrases(unittest.TestCase):
    def test_greetings_never_repeat_back_to_back(self):
        # SC-001
        p = salma(1)
        lines = [p.say("greet", "ar", "Omar") for _ in range(100)]
        self.assertTrue(all(a != b for a, b in zip(lines, lines[1:])))
        self.assertGreater(len(set(lines)), 4)

    def test_owner_and_language(self):
        p = salma()
        for _ in range(20):
            self.assertNotIn("{owner}", p.say("greet", "ar", "Omar"))
            self.assertNotIn("{owner}", p.say("greet", "en", ""))
        en = {g.replace("{owner}", "Omar") for g in _SALMA["greet"]["en"]}
        self.assertIn(p.say("greet", "en", "Omar"), en)

    def test_fallback_line_avoids_recent(self):
        p = salma()
        all_ar = _SALMA["checkin"]["ar"]
        line = p.fallback_line("ar", avoid=all_ar[:-1])
        self.assertEqual(line, all_ar[-1])

    def test_persona_defaults_and_overrides(self):
        p = get_persona("salma")
        self.assertEqual((p.name, p.default_language), ("Salma", "ar"))
        self.assertTrue(p.voice_ar.startswith("ar-EG-SalmaNeural"))
        self.assertTrue(p.voice_en.startswith("en-US-AvaNeural"))
        self.assertEqual(get_persona("salma", name="Lulu").name, "Lulu")
        self.assertEqual(get_persona("jarvis").default_language, "en")
        with self.assertRaises(ValueError):
            get_persona("hal")

    def test_goodbye_with_her_name(self):
        names = get_persona("salma").name_variants
        for text in ("شكرا يا سلمى", "خلاص يا سلمى", "باي يا حبيبتي", "thanks Salma",
                     "تصبحي على خير"):
            self.assertTrue(is_goodbye(text, "Salma", names), text)
        self.assertFalse(is_goodbye("سلمى افتحي كروم", "Salma", names))


class ConfigDefaults(unittest.TestCase):
    def test_salma_turns_checkins_on_by_default(self):
        cfg = JarvisConfig.from_settings(SimpleNamespace(JARVIS_PERSONA="salma"))
        self.assertEqual((cfg.persona, cfg.checkins, cfg.checkin_minutes, cfg.quiet_hours),
                         ("salma", True, 30.0, "01:00-09:00"))
        off = JarvisConfig.from_settings(SimpleNamespace(JARVIS_PERSONA="salma", JARVIS_CHECKINS=False))
        self.assertFalse(off.checkins)
        self.assertFalse(JarvisConfig.from_settings(SimpleNamespace(JARVIS_PERSONA="jarvis")).checkins)

    def test_settings_default_persona_is_salma(self):
        from helper.config import Settings

        self.assertEqual(Settings.model_fields["JARVIS_PERSONA"].default, "salma")


# --------------------------------------------------------------------------- memory


class CoreMemoryHooks(unittest.TestCase):
    def setUp(self):
        self._messages = list(core.state.get("messages", []))
        self._name = core.USER_NAME
        core.USER_NAME = "Omar"
        core.state["messages"] = [SystemMessage(content="persona+base")]

    def tearDown(self):
        core.state["messages"] = self._messages
        core.USER_NAME = self._name

    def test_apply_memory_inserts_then_replaces_one_message(self):
        core.state["messages"].append(HumanMessage(content="hi"))
        core.apply_memory({"current_role": "AI engineer"})
        core.apply_memory({"current_role": "AI engineer", "additional_notes": {"exam": "Monday"}})
        memory = [m for m in core.state["messages"] if m.id == core.MEMORY_MESSAGE_ID]
        self.assertEqual(len(memory), 1)
        self.assertIs(core.state["messages"][1], memory[0])
        self.assertIn("Monday", memory[0].content)
        self.assertIn("Omar", memory[0].content)

    def test_add_assistant_message(self):
        core.add_assistant_message("عمر حبيبي، إنت هنا؟")
        core.add_assistant_message("  ")
        self.assertEqual(core.state["messages"][-1].content, "عمر حبيبي، إنت هنا؟")
        self.assertIsInstance(core.state["messages"][-1], AIMessage)
        self.assertEqual(len(core.state["messages"]), 2)

    def test_update_memory_does_not_count_a_conversation(self):
        with mock.patch.object(core, "_initialized", True), \
                mock.patch.object(core, "extract_and_merge", return_value={"personal_info": {}}) as em:
            core.update_memory([HumanMessage(content="x")])
        self.assertIs(em.call_args.kwargs["count_conversation"], False)

    def test_compose_line_uses_private_system_note_and_no_tools(self):
        core.state["messages"] += [HumanMessage(content="I have an exam tomorrow"),
                                   AIMessage(content="", tool_calls=[{"name": "t", "args": {}, "id": "1"}]),
                                   AIMessage(content="Good luck habibi")]
        with mock.patch.object(core, "_initialized", True), \
                mock.patch.object(core, "get_working_chat", return_value=AIMessage(content=" Hi love ")) as chat:
            self.assertEqual(core.compose_line("write one line"), "Hi love")
        prompt = chat.call_args.args[1]
        self.assertIsInstance(prompt[-1], SystemMessage)
        self.assertEqual(prompt[-1].content, "write one line")
        self.assertIsNone(chat.call_args.kwargs["tools"])
        self.assertFalse(any(getattr(m, "tool_calls", None) for m in prompt))


class ExtractorCounter(unittest.TestCase):
    def run_extract(self, **kw):
        stored = {"conversation_count": 4, "personal_info": {"name": "Omar"}}
        extracted = SimpleNamespace(model_dump=lambda **_: {"additional_notes": {"exam": "Monday"}})
        with mock.patch.object(extractor, "get_user_info", return_value=stored), \
                mock.patch.object(extractor, "get_working_chat_structured", return_value=extracted) as chat, \
                mock.patch.object(extractor, "save_user_info") as save:
            extractor.extract_and_merge("u1", [HumanMessage(content="exam on Monday")], None, **kw)
        return save.call_args.args[1], chat.call_args.args[1][0].content

    def test_background_update_keeps_counter(self):
        record, _ = self.run_extract(count_conversation=False)
        self.assertEqual(record["conversation_count"], 4)
        self.assertEqual(record["personal_info"]["additional_notes"], {"exam": "Monday"})

    def test_final_save_counts(self):
        record, prompt = self.run_extract()
        self.assertEqual(record["conversation_count"], 5)
        self.assertIn("life", prompt)  # FR-007: life events are asked for


class MemorySyncWorker(unittest.TestCase):
    def test_runs_in_background_and_applies_on_main_thread(self):
        applied, threads = [], []

        def update(snapshot):
            threads.append(threading.current_thread().name)
            return {"personal_info": {"n": len(snapshot)}}

        sync = MemorySync(update, applied.append)
        sync.schedule([1, 2, 3])
        sync.wait(5)
        self.assertEqual(threads, ["memory-sync"])
        self.assertEqual(applied, [])            # nothing touches the context by itself
        self.assertTrue(sync.apply_pending())
        self.assertEqual(applied, [{"n": 3}])
        self.assertFalse(sync.apply_pending())

    def test_newest_snapshot_is_processed_after_a_running_update(self):
        gate, seen = threading.Event(), []

        def update(snapshot):
            seen.append(len(snapshot))
            gate.wait(5)
            return {"personal_info": {"n": len(snapshot)}}

        sync = MemorySync(update, lambda info: None)
        sync.schedule([1])
        sync.schedule([1, 2])
        sync.schedule([1, 2, 3])                 # supersedes [1, 2]
        gate.set()
        for _ in range(100):
            if not sync.busy:
                break
            threading.Event().wait(0.02)
        self.assertEqual(seen, [1, 3])
        self.assertEqual(sync.updates, 2)

    def test_failure_is_counted_and_harmless(self):
        def update(snapshot):
            raise RuntimeError("model down")

        sync = MemorySync(update, lambda info: None)
        sync.schedule([1])
        sync.wait(5)
        self.assertEqual(sync.failures, 1)
        self.assertFalse(sync.apply_pending())


class MemoryDuringVoiceSession(unittest.TestCase):
    def test_update_after_conversation_and_clap_detection_keeps_running(self):
        # SC-003: the second double clap is handled while the first update still runs.
        gate = threading.Event()
        applied = []

        def update(snapshot):
            gate.wait(10)
            return {"personal_info": {"exam": "Monday"}}

        sync = MemorySync(update, applied.append)
        audio = np.concatenate([conversation_audio(1.0, tail_s=10), conversation_audio(1.0, tail_s=10)])
        stt = FakeTranscriber(("I have an exam Monday", "en"), ("hi again", "en"))
        agent = FakeAgent("Good luck!", "Hey!")
        jarvis = JarvisAssistant(JarvisConfig(owner_name="Omar"), FakeSource(audio), stt, agent,
                                 FakeSpeaker(), output=lambda s: None, memory=sync,
                                 snapshot=lambda: ["snapshot"])
        self.assertEqual(jarvis.run(), 2)
        self.assertTrue(sync.busy)                 # first update still blocked...
        self.assertEqual(agent.questions, ["I have an exam Monday", "hi again"])  # ...yet both handled
        gate.set()
        sync.wait(5)
        self.assertTrue(sync.apply_pending())
        self.assertEqual(applied[-1], {"exam": "Monday"})

    def test_no_update_when_nobody_spoke(self):
        sync = mock.Mock()
        audio = np.concatenate([sig.double_clap(0.35, 0.6, lead_s=1, tail_s=10)])
        jarvis = JarvisAssistant(JarvisConfig(), FakeSource(audio), FakeTranscriber(), FakeAgent(),
                                 FakeSpeaker(), output=lambda s: None, memory=sync, snapshot=list)
        jarvis.run()
        sync.schedule.assert_not_called()
        sync.apply_pending.assert_called_once()    # applied at wake time


# --------------------------------------------------------------------------- check-ins


class Scheduler(unittest.TestCase):
    def make(self, **kw):
        kw.setdefault("quiet_hours", "off")
        return CheckinScheduler(interval_min=30, jitter_min=0, rng=random.Random(0), **kw)

    def test_due_after_interval(self):
        s = self.make()
        self.assertFalse(s.is_due(0))
        self.assertFalse(s.is_due(30 * 60 - 1))
        self.assertTrue(s.is_due(30 * 60))

    def test_jitter_stays_in_range(self):
        for seed in range(20):
            s = CheckinScheduler(interval_min=30, jitter_min=5, quiet_hours="off", rng=random.Random(seed))
            s.restart(0)
            self.assertTrue(25 * 60 <= s.due_at <= 35 * 60)

    def test_quiet_hours(self):
        night = datetime(2026, 12, 22, 3, 0)
        s = self.make(quiet_hours="01:00-09:00", wall_clock=lambda: night)
        s.is_due(0)
        self.assertFalse(s.is_due(31 * 60))
        self.assertGreater(s.due_at, 31 * 60)     # postponed, not fired
        self.assertTrue(in_quiet_hours(datetime(2026, 1, 1, 23, 30), parse_quiet_hours("23:00-07:00")))
        self.assertFalse(in_quiet_hours(datetime(2026, 1, 1, 12, 0), parse_quiet_hours("23:00-07:00")))
        self.assertIsNone(parse_quiet_hours("off"))

    def test_backoff_and_reset(self):
        s = self.make()
        s.after_checkin(answered=False, now_s=0)
        self.assertEqual(s.due_at, 60 * 60)
        s.after_checkin(answered=False, now_s=0)
        self.assertEqual(s.due_at, 120 * 60)
        s.after_checkin(answered=False, now_s=0)
        self.assertEqual(s.due_at, 120 * 60)      # capped at 2 h
        s.after_conversation(now_s=0)
        self.assertEqual(s.due_at, 30 * 60)

    def test_disabled(self):
        s = self.make(enabled=False)
        self.assertFalse(s.is_due(10 ** 6))


class Composer(unittest.TestCase):
    def test_new_line_each_time_with_recent_lines_in_the_prompt(self):
        prompts = []
        lines = iter(["عمر حبيبي، إنت هنا؟", "«وحشتني، بتعمل إيه؟»"])
        c = CheckinComposer(salma(), lambda p: prompts.append(p) or next(lines), owner="Omar",
                            wall_clock=lambda: datetime(2026, 12, 22, 21, 0))
        self.assertEqual(c.compose("ar", 30), "عمر حبيبي، إنت هنا؟")
        self.assertEqual(c.compose("ar", 30), "وحشتني، بتعمل إيه؟")
        self.assertIn("- عمر حبيبي، إنت هنا؟", prompts[1])
        self.assertIn("Egyptian Arabic", prompts[0])
        self.assertIn("evening", prompts[0])
        self.assertIn("not a message from Omar", prompts[0])

    def test_exact_repeat_falls_back_to_unused_handwritten_line(self):
        c = CheckinComposer(salma(), lambda p: "عمر حبيبي، إنت هنا؟")
        first = c.compose("ar", 30)
        second = c.compose("ar", 30)
        self.assertNotEqual(first, second)
        self.assertIn(second, _SALMA["checkin"]["ar"])

    def test_model_failure_uses_fallback(self):
        def boom(prompt):
            raise ConnectionError("offline")

        c = CheckinComposer(salma(), boom)
        self.assertIn(c.compose("en", 30), _SALMA["checkin"]["en"])


class CheckinInTheLoop(unittest.TestCase):
    def run_session(self, audio, stt, agent, composer_lines=("حبيبي، إنت هنا؟",)):
        lines = iter(composer_lines)
        persona = salma()
        scheduler = CheckinScheduler(interval_min=1, jitter_min=0, quiet_hours="off")
        composer = CheckinComposer(persona, lambda p: next(lines))
        speaker, chimes = FakeSpeaker(), []
        agent.notes = []
        agent.note_assistant_message = agent.notes.append
        jarvis = JarvisAssistant(SALMA_CFG, FakeSource(audio), stt, agent, speaker,
                                 play=lambda s, sr: chimes.append(1), output=lambda s: None,
                                 persona=persona, checkins=scheduler, composer=composer)
        wakes = jarvis.run()
        return jarvis, speaker, chimes, scheduler, wakes

    def test_checkin_then_answer_starts_a_conversation(self):
        # 61 s of quiet -> check-in -> Omar answers -> normal turn
        audio = np.concatenate([sig.silence(61), sig.silence(0.5, seed=3), sig.speech_like(1.2),
                                sig.silence(20, seed=4)])
        stt = FakeTranscriber(("أيوه يا قلبي أنا هنا", "ar"))
        agent = FakeAgent("وحشتني! كنت فين؟")
        jarvis, speaker, chimes, scheduler, wakes = self.run_session(audio, stt, agent)
        self.assertEqual(wakes, 0)                                  # not a clap wake
        self.assertEqual(speaker.said[0], ("حبيبي، إنت هنا؟", "ar"))  # Arabic voice
        self.assertEqual(agent.notes, ["حبيبي، إنت هنا؟"])           # FR-011
        self.assertEqual(agent.questions, ["أيوه يا قلبي أنا هنا"])
        self.assertGreaterEqual(len(chimes), 2)                     # audible before listening
        self.assertEqual(scheduler.unanswered, 0)

    def test_unanswered_checkin_backs_off(self):
        audio = sig.silence(61 + 15 + 5)
        jarvis, speaker, chimes, scheduler, _ = self.run_session(audio, FakeTranscriber(), FakeAgent())
        self.assertEqual(len(speaker.said), 1)
        self.assertEqual(scheduler.unanswered, 1)
        self.assertAlmostEqual(scheduler.due_at - jarvis.now_s, 120, delta=16)

    def test_clap_before_checkin_restarts_the_timer(self):
        audio = np.concatenate([conversation_audio(1.0, tail_s=10), sig.silence(30)])
        stt = FakeTranscriber(("hi", "en"))
        jarvis, speaker, chimes, scheduler, wakes = self.run_session(audio, stt, FakeAgent("hey"))
        self.assertEqual(wakes, 1)
        self.assertEqual(len(speaker.said), 2)     # greeting + reply, no check-in yet
        self.assertGreater(scheduler.due_at, 40)


if __name__ == "__main__":
    unittest.main()
