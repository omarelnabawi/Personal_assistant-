from langchain_core.messages import SystemMessage, RemoveMessage, HumanMessage
#--------------

from agent import AgentState
from controllers import get_working_chat, extract_text

#--------------


def _messages_with_summary(state: AgentState) -> list:
    """Return the prompt order: system context -> summary -> recent turns."""
    messages = state["messages"]
    summary = (state.get("summary") or "").strip()
    if not summary:
        return messages

    system_messages = [m for m in messages if m.type == "system"]
    conversational_messages = [m for m in messages if m.type != "system"]
    summary_message = SystemMessage(
        content=f"Summary of the previous conversation: {summary}"
    )
    return system_messages + [summary_message] + conversational_messages


def summarize_if_needed(state: AgentState, settings) -> AgentState:
    """Condense old conversation turns into one rolling summary.

    - Triggers on the number of *conversation* messages, so the summary itself
      can never re-trigger summarisation forever (B-04).
    - The summary is stored as plain text in ``AgentState.summary`` and is
      merged with any previous summary; it is not appended to ``messages``, so
      it cannot end up after the newest user question.
    - The original system prompt and injected personal context are never
      summarised or deleted.
    """
    messages = state["messages"]
    conversational_messages = [m for m in messages if m.type != "system"]

    if len(conversational_messages) <= settings.MAX_MESSAGES:
        return {}

    keep_recent = max(int(settings.KEEP_RECENT), 0)
    if keep_recent >= len(conversational_messages):
        return {}

    old_messages = (
        conversational_messages[:-keep_recent]
        if keep_recent
        else conversational_messages
    )
    recent_messages = conversational_messages[-keep_recent:] if keep_recent else []

    # Never start the kept window with a ToolMessage whose AI tool-call was
    # summarised away: providers reject an orphan tool result.
    while recent_messages and recent_messages[0].type == "tool":
        old_messages.append(recent_messages.pop(0))

    if not old_messages:
        return {}

    previous_summary = (state.get("summary") or "").strip()
    conversation_text = "\n".join(
        f"{m.type}: {extract_text(m)}" for m in old_messages
    )
    if previous_summary:
        conversation_text = (
            f"Summary of even older messages:\n{previous_summary}\n\n"
            f"Messages to merge into the summary:\n{conversation_text}"
        )

    summary_prompt = [
        HumanMessage(content=f"""
            Summarize this conversation in a short paragraph, keeping the most important information.
            Write the summary in the same language the conversation was mostly conducted in:
            {conversation_text}
            """)
    ]
    summary_response = get_working_chat(
        settings, summary_prompt, tools=None, stage="summarization"
    )

    delete_messages = [
        RemoveMessage(id=m.id) for m in old_messages if getattr(m, "id", None)
    ]
    return {
        "messages": delete_messages,
        "summary": extract_text(summary_response),
    }


def call_model(state: AgentState, settings, tools, stage="Call Model") -> AgentState:
    messages = _messages_with_summary(state)
    response = get_working_chat(settings, messages, tools, stage=stage)
    return {"messages": [response]}
