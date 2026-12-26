from langgraph.graph import StateGraph, START, END
from tools import get_search_tools, DEVICE_CONTROL_TOOLS, FILE_OPERATION_TOOLS, SYSTEM_STATUS_TOOLS
from langgraph.prebuilt import ToolNode, tools_condition
from functools import partial

#-----------------

from agent import AgentState, call_model, summarize_if_needed

#----------------


def build_graph(settings):
    tools = (
        get_search_tools(settings)
        + DEVICE_CONTROL_TOOLS
        + SYSTEM_STATUS_TOOLS
        + FILE_OPERATION_TOOLS
    )

    workflow = StateGraph(AgentState)

    workflow.add_node("summarize", partial(summarize_if_needed, settings=settings))
    workflow.add_node("call_model", partial(call_model, settings=settings, tools=tools))
    workflow.add_node("tools", ToolNode(tools))

    workflow.add_edge(START, "summarize")
    workflow.add_edge("summarize", "call_model")
    workflow.add_conditional_edges(
        "call_model",
        tools_condition,
        {
            "tools": "tools",
            END: END,
        },
    )
    workflow.add_edge("tools", "call_model")

    return workflow.compile()
