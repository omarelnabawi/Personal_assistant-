from typing import NotRequired

from langgraph.graph import MessagesState


class AgentState(MessagesState):
    """Short-term conversation state.

    ``summary`` holds the rolling summary as plain text instead of a
    SystemMessage inside ``messages``.  That keeps the message list bounded and
    lets ``call_model`` place the summary before the recent turns.
    """

    summary: NotRequired[str]
