import core
from file_ops.preview import safe_display_text
from helper import logger


def _print_confirmation(action: dict) -> None:
    print("\n=== FILE ACTION REQUIRES CONFIRMATION ===")
    print(f"Operation: {action.get('operation')}")
    print(f"Path: {action.get('path')}")
    # Create views carry no existing target: only print sizes that exist.
    if action.get("target_size_bytes") is not None:
        print(f"Current size: {action.get('target_size_bytes')} bytes")
    if action.get("new_size_bytes") is not None:
        print(f"Proposed size: {action.get('new_size_bytes')} bytes")
    if action.get("target_sha256_prefix") is not None:
        print(f"Target SHA-256 prefix: {action.get('target_sha256_prefix')}")
    print(f"Expires at: {action.get('expires_at')}")
    warning = action.get("warning") or ""
    if warning:
        print(f"Warning: {safe_display_text(warning)}")
    preview = action.get("preview") or {}
    is_create = action.get("operation") == "create"
    if preview.get("text"):
        # A create preview holds the complete proposed content (never
        # truncated); an update preview is the bounded replacement diff.
        label = (
            "--- complete proposed content (not model-visible) ---"
            if is_create
            else "--- bounded preview (not model-visible) ---"
        )
        print(label)
        print(safe_display_text(preview["text"]))
        if preview.get("truncated"):
            print("[preview truncated; the entire file will still be replaced]")
    elif is_create:
        print("[complete proposed content; nothing exists yet]")
    print("Type 'confirm' to proceed or 'cancel' to leave the file unchanged:")


def _handle_pending_actions(actions: list[dict]) -> None:
    """Prompt for each pending action with a separate typed decision.

    The decision never becomes a chat message and is never sent to the model.
    """

    for action in actions:
        _print_confirmation(action)
        try:
            decision = input("> ").strip().lower()
        except (KeyboardInterrupt, EOFError):
            core.confirm_action(action.get("confirmation_id", ""), decision="cancel")
            print("No change was made.")
            raise

        if decision not in {"confirm", "cancel"}:
            decision = "cancel"

        result = core.confirm_action(
            action.get("confirmation_id", ""),
            decision=decision,
            preview_digest=action.get("preview_digest"),
            path=action.get("path"),
            operation=action.get("operation"),
        )
        if result.get("ok"):
            if result.get("status") == "cancelled":
                print("Cancelled. No change was made.")
            else:
                print(f"Verified: {result.get('operation')} completed after confirmation.")
        else:
            error = result.get("error") or {}
            print(f"Not completed: {error.get('message') or 'operation failed'}")
            if error.get("hint"):
                print(f"Hint: {safe_display_text(error['hint'])}")
            if error.get("code") == "operation_disabled":
                print(
                    "Next step: enable the permission in the conversation settings "
                    "and request the operation again."
                )


def _ask_text_turn(question: str) -> str:
    # ``core.ask`` is the compatibility entry point and stores pending-action
    # views for this turn; collect them immediately for the typed prompt.
    reply = core.ask(question)
    print("Answer:", reply)
    _handle_pending_actions(core.take_pending_actions())
    return reply


def next_turn_number() -> int:
    folder = core.get_sound_folder()
    return len(list(folder.glob("recording*_user.wav"))) + 1


def _load_voice():
    """Import the voice stack lazily so text-only usage does not need PortAudio."""
    from voice import record_and_transcribe, audio_to_speech

    return record_and_transcribe, audio_to_speech


def main() -> None:
    core.init(interactive=True, create_sound_folder=True)

    try:
        Q = input("Enter your question: ")
        while Q != "exit":
            i = next_turn_number()

            if Q in ("record", "rec&res"):
                try:
                    record_and_transcribe, audio_to_speech = _load_voice()
                except (ImportError, OSError) as exc:
                    print(f"Voice is unavailable: {exc}")
                    print("Install PortAudio/sounddevice, or keep using text mode.")
                    Q = input("Enter your question: ")
                    continue

                if Q == "record":
                    Q = record_and_transcribe(i=i, folder_path=core.get_sound_folder())
                    print("Voiceover:\n", Q)

                else:  # rec&res
                    user_text = record_and_transcribe(i=i, folder_path=core.get_sound_folder())
                    print("Voiceover:\n", user_text)

                    if not user_text or not user_text.strip():
                        print("Didn't catch that, please try again.")
                        Q = input("Enter your question: ")
                        continue
                    if user_text.strip().lower() == "exit":
                        break

                    agent_reply = core.ask(user_text)
                    print("Answer:", agent_reply)
                    audio_to_speech(i=i, folder_path=core.get_sound_folder(), prompt=agent_reply)
                    # Voice input may create a pending confirmation, but a
                    # spoken "yes" is never accepted. The typed prompt below is
                    # the only confirmation for this voice-originated action.
                    _handle_pending_actions(core.take_pending_actions())
                    Q = input("Enter your question: ")
                    continue

            if not Q or not Q.strip():
                Q = input("Enter your question: ")
                continue
            if Q.strip().lower() == "exit":
                break

            _ask_text_turn(Q)
            Q = input("Enter your question: ")

    except (KeyboardInterrupt, EOFError):
        print("\nGoodbye.")
    finally:
        # B-06: always persist memory, even if the session was interrupted.
        try:
            core.finish_conversation()
        except Exception:
            logger.exception("Failed to save conversation memory on exit")


if __name__ == "__main__":
    main()
