import json
import threading
from dataclasses import dataclass, field
from pathlib import Path
from datetime import datetime

from langchain_core.messages import HumanMessage, SystemMessage
from file_ops import get_service

# -------------------------------------

from helper import get_settings, logger
from agent import build_graph
from prompt import SystemPrompt
from controllers import extract_text
from memory import get_user_info, extract_and_merge, get_or_create_user_id, get_or_ask_name

# -------------------------------------
# Orchestration is initialised explicitly by the entry points (app.py /
# server.py) instead of at import time.  Importing this module must never
# block on stdin or create folders on disk.

RECURSION_LIMIT = 25

settings = None
graph = None
sys_prompt = SystemPrompt()

BASE_DIR = Path(__file__).resolve().parent

USER_ID = None
USER_NAME = ""
record: dict = {}
state: dict = {"messages": []}
folder_path: Path | None = None

_initialized = False
_turn_local = threading.local()


@dataclass
class TurnResult:
    reply: str
    pending_actions: list[dict] = field(default_factory=list)


def begin_turn() -> str:
    """Start a new turn and return its opaque id.

    The id travels with the graph invocation so tools running on a worker
    thread can attach their pending views to this turn.  Abandoned empty
    projections are discarded; non-empty turns stay addressable by their own
    id until consumed, so overlapping turns cannot lose one another's views.
    """

    _turn_local.pending = []
    return get_service().begin_turn()


def take_pending_actions() -> list[dict]:
    """Return pending-action views created during the most recent turn."""

    pending = list(getattr(_turn_local, "pending", []))
    _turn_local.pending = []
    return pending


def get_file_service():
    return get_service()


def _initial_messages(personal_info: dict, name: str = "") -> list:
    """Build the protected system context for a fresh conversation."""
    info = dict(personal_info or {})

    # D-02: the name captured at first launch lives at the record top level;
    # make sure it reaches the model even if the extractor never saw it.
    if name and not info.get("name"):
        info["name"] = name

    messages = [sys_prompt.get_system_message()]
    if info:
        messages.append(SystemMessage(content=f"""
Known information about the user from previous conversations (use this to answer accurately, don't say you're unsure if the info is here):
{json.dumps(info, ensure_ascii=False, indent=2)}
"""))
    else:
        logger.info("No personal_info stored for this user yet")
    return messages


def _make_sound_folder(conversation_count: int) -> Path:
    now = datetime.now().strftime("%d%m%Y_%H%M%S")
    path = BASE_DIR / "data" / "chats_sounds" / f"{conversation_count}_{now}"
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_sound_folder() -> Path:
    """Return the current session's recording folder, creating it lazily."""
    global folder_path
    if folder_path is None:
        folder_path = _make_sound_folder(record.get("conversation_count", 0))
    return folder_path


def init(interactive: bool = False, create_sound_folder: bool = False) -> dict:
    """Load config, identity and memory, then prepare a fresh conversation.

    ``interactive`` enables the one-time "what is your name?" prompt (CLI only).
    """
    global settings, graph, USER_ID, USER_NAME, record, folder_path, _initialized

    if settings is None:
        settings = get_settings()
    if graph is None:
        graph = build_graph(settings)
    if USER_ID is None:
        USER_ID = get_or_create_user_id()

    USER_NAME = get_or_ask_name(USER_ID, prompt=input if interactive else None)
    record = get_user_info(USER_ID)

    state.clear()
    state.update({"messages": _initial_messages(record.get("personal_info", {}), USER_NAME)})

    folder_path = _make_sound_folder(record.get("conversation_count", 0)) if create_sound_folder else None

    # File operations are only valid inside the managed workspace.  Provision
    # and validate it during explicit startup rather than at import time.
    service = get_service()
    service.ensure_workspace()
    service.reset_session()
    begin_turn()

    _initialized = True
    return record


def _ensure_initialized() -> None:
    if not _initialized:
        init()


def is_initialized() -> bool:
    return _initialized


def ask_detailed(question: str) -> TurnResult:
    """Run one turn and return the reply plus any confirmation-required views.

    The pending-action views contain a one-time token and a bounded preview;
    they are for the trusted HTTP/CLI projection only.  They are never included
    in the model-visible tool result.
    """

    _ensure_initialized()
    turn_id = begin_turn()

    if not question or not question.strip():
        get_service().take_pending_views(turn_id)
        return TurnResult(reply="")

    # B-07: invoke on a candidate list so a failed turn never pollutes the
    # real conversation history.
    candidate = {**state, "messages": list(state["messages"]) + [HumanMessage(content=question)]}
    result = graph.invoke(
        candidate,
        config={
            "recursion_limit": RECURSION_LIMIT,
            "configurable": {"file_turn_id": turn_id},
        },
    )

    state.update(result)
    reply = extract_text(state["messages"][-1])
    views = get_service().take_pending_views(turn_id)
    pending = [view.as_dict() for view in views]
    _turn_local.pending = list(pending)
    return TurnResult(reply=reply, pending_actions=pending)


def ask(question: str) -> str:
    """Backward-compatible string-only entry point used by existing callers."""

    result = ask_detailed(question)
    _turn_local.pending = list(result.pending_actions)
    return result.reply


def confirm_action(
    token: str,
    decision: str = "confirm",
    preview_digest: str | None = None,
    path: str | None = None,
    operation: str | None = None,
) -> dict:
    """Execute or cancel a pending action through the backend confirmation API."""

    _ensure_initialized()
    return get_service().confirm(
        token,
        decision=decision,
        preview_digest=preview_digest,
        path=path,
        operation=operation,
    )


def cancel_action(token: str) -> dict:
    _ensure_initialized()
    return get_service().cancel(token)


def get_confirmation(token: str) -> dict:
    _ensure_initialized()
    return get_service().get_confirmation(token)


def finish_conversation():
    """Save long-term memory at the end of the session.

    Empty sessions (only the system prompt) do not bump the conversation
    counter or call the extraction model.
    """
    _ensure_initialized()

    has_conversation = any(m.type in ("human", "ai") for m in state["messages"])
    if not has_conversation:
        return get_user_info(USER_ID)

    return extract_and_merge(USER_ID, state["messages"], settings)


def new_conversation():
    """Save long-term memory, then start a fresh conversation and sound folder."""
    global folder_path

    _ensure_initialized()

    try:
        saved_record = finish_conversation()
    except Exception:
        logger.exception("Failed to save memory while starting a new conversation")
        saved_record = get_user_info(USER_ID)

    # Keep the same dict object so modules that imported `state` see the reset
    state.clear()
    state.update({
        "messages": _initial_messages(
            saved_record.get("personal_info", {}), USER_NAME
        )
    })

    folder_path = (
        _make_sound_folder(saved_record.get("conversation_count", 0))
        if folder_path is not None
        else None
    )

    # Rotate the conversation epoch and invalidate every pending confirmation.
    get_service().reset_session()
    begin_turn()
    return saved_record
