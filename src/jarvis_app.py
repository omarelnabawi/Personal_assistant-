"""Jarvis entry point (feature 003).

    python src/jarvis_app.py                 # clap twice to wake, talk, it answers
    python src/jarvis_app.py --calibrate     # show sound levels and detected claps
    python src/jarvis_app.py --text          # type instead of speaking (no microphone)
    python src/jarvis_app.py --list-devices  # list audio devices
    python src/jarvis_app.py --once          # handle one wake, then exit
"""

from __future__ import annotations

import argparse
import sys
import time


def parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Jarvis: clap twice and talk.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--calibrate", action="store_true", help="show levels and detected claps")
    mode.add_argument("--text", action="store_true", help="type instead of speaking")
    mode.add_argument("--list-devices", action="store_true", help="list audio devices and exit")
    parser.add_argument("--once", action="store_true", help="exit after one wake cycle")
    parser.add_argument("--mute-voice", action="store_true", help="print replies, do not speak")
    parser.add_argument("--input-device", default=None, help="microphone index or name")
    parser.add_argument("--output-device", default=None, help="speaker index or name")
    return parser.parse_args(argv)


def _make_player(device):
    """Return a playback function, or None when no audio output is available."""
    try:
        from jarvis.audio_io import SoundDevicePlayer, _sd

        _sd()
        return SoundDevicePlayer(device)
    except (ImportError, OSError) as exc:
        print(f"Audio output unavailable ({type(exc).__name__}); replies will be text only.")
        return None


def run_calibration(cfg, device=None, seconds: float | None = None) -> None:
    from jarvis.audio_io import MicSource
    from jarvis.clap import ClapDetector

    def on_clap(clap):
        print(f"  CLAP  t={clap.time_s:6.2f}s  peak={clap.peak:.3f}  flatness={clap.flatness:.2f}")

    detector = ClapDetector(cfg, on_clap=on_clap)
    print("Calibrating. Clap twice to test; Ctrl+C to stop.")
    print("Tip: set JARVIS_CLAP_MIN_PEAK a bit below your clap peaks and well above 'floor'.")
    started = time.monotonic()
    last_print = 0.0
    with MicSource(cfg.sample_rate, cfg.frame_len, device) as mic:
        for frame in mic.frames():
            event = detector.process(frame)
            if event is not None:
                print(f"*** DOUBLE CLAP -> wake (peak {event.peak:.3f}) ***")
            now = time.monotonic() - started
            if now - last_print >= 0.25:
                last_print = now
                bar = "#" * min(50, int(detector.last_level * 200))
                print(f"level {detector.last_level:.3f}  floor {detector.noise_floor:.4f}  "
                      f"threshold {detector.threshold:.3f} |{bar}")
            if seconds is not None and now >= seconds:
                return


def text_loop(assistant, read=None, memory_every: int = 3) -> None:
    """Typed conversation with the same assistant; memory is synced every few turns."""
    read = read or input
    print(f"{assistant.name} text mode. Type 'exit' to quit.")
    turns = 0
    while True:
        try:
            text = read("You: ").strip()
        except EOFError:
            return
        if text.lower() in ("exit", "quit"):
            return
        if not text:
            continue
        from jarvis.text import detect_language

        assistant.language = detect_language(text, assistant.language)
        assistant._apply_memory()
        if not assistant.respond(text):
            return
        turns += 1
        if memory_every and turns % memory_every == 0:
            assistant._sync_memory()


def _utf8_console() -> None:
    """Arabic and emoji must not crash printing on a Windows code-page console."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def main(argv=None) -> int:
    args = parse_args(argv)
    _utf8_console()

    if args.list_devices:
        from jarvis.audio_io import list_devices

        try:
            print(list_devices())
        except (ImportError, OSError) as exc:
            print(f"Audio is unavailable: {exc}")
            return 1
        return 0

    from helper import get_settings, logger
    from jarvis.config import JarvisConfig

    settings = get_settings()
    input_device = args.input_device or settings.JARVIS_INPUT_DEVICE
    output_device = args.output_device or settings.JARVIS_OUTPUT_DEVICE

    if args.calibrate:
        try:
            run_calibration(JarvisConfig.from_settings(settings), input_device)
        except KeyboardInterrupt:
            print()
        except (ImportError, OSError) as exc:
            print(f"Microphone unavailable: {exc}")
            return 1
        return 0

    import app
    import core
    from jarvis.assistant import CoreAgent, JarvisAssistant
    from jarvis.checkin import CheckinComposer, CheckinScheduler
    from jarvis.memory_sync import MemorySync
    from jarvis.persona import get_persona
    from jarvis.stt import build_transcriber
    from jarvis.tts import build_speaker

    cfg = JarvisConfig.from_settings(settings)
    persona = get_persona(cfg.persona, cfg.name or None)
    # The plain "jarvis" persona uses the original assistant prompt.
    core.init(interactive=True, persona=persona.key if persona.key != "jarvis" else None)
    owner = core.USER_NAME or ""
    cfg = JarvisConfig.from_settings(settings, owner_name=owner)
    player = None if args.mute_voice else _make_player(output_device)
    speaker = build_speaker(cfg, settings, player, persona)
    memory = MemorySync(update=core.update_memory, apply=core.apply_memory)
    common = dict(
        confirm_handler=app._handle_pending_actions, persona=persona,
        memory=memory, snapshot=core.memory_snapshot,
    )

    try:
        if args.text:
            assistant = JarvisAssistant(cfg, None, None, CoreAgent(), speaker, play=None, **common)
            text_loop(assistant)
        else:
            from jarvis.audio_io import MicSource

            try:
                mic = MicSource(cfg.sample_rate, cfg.frame_len, input_device).start()
            except (ImportError, OSError) as exc:
                print(f"Microphone unavailable ({exc}). Try --text mode.")
                return 1
            try:
                checkins = CheckinScheduler(
                    enabled=cfg.checkins, interval_min=cfg.checkin_minutes,
                    jitter_min=cfg.checkin_jitter_minutes, max_interval_min=cfg.checkin_max_minutes,
                    quiet_hours=cfg.quiet_hours,
                )
                composer = CheckinComposer(persona, generate=core.compose_line, owner=owner)
                wake_word = None
                if cfg.wake_word:
                    from jarvis.wakeword import build_wake_word

                    wake_word = build_wake_word(
                        cfg.sample_rate,
                        tuple(w.strip() for w in cfg.wake_words.split(",") if w.strip()),
                        cfg.wake_word_threshold, settings.JARVIS_WAKE_WORD_MODEL,
                    )
                assistant = JarvisAssistant(
                    cfg, mic, build_transcriber(settings), CoreAgent(), speaker, play=player,
                    checkins=checkins, composer=composer, wake_word=wake_word, **common,
                )
                when = (f" She checks in about every {cfg.checkin_minutes:g} min "
                        f"(quiet hours {cfg.quiet_hours})." if cfg.checkins else "")
                how = f"Clap twice or say \"{persona.name}\"" if wake_word else "Clap twice"
                print(f"{persona.name} is asleep. {how} to wake her up.{when} Ctrl+C to quit.")
                assistant.run(max_wakes=1 if args.once else None)
            finally:
                mic.stop()
    except KeyboardInterrupt:
        print("\nGoodbye.")
    finally:
        memory.wait(timeout=30)  # let a background update finish before the final save
        try:
            core.finish_conversation()
        except Exception:
            logger.exception("Failed to save conversation memory on exit")
    return 0


if __name__ == "__main__":
    sys.exit(main())
