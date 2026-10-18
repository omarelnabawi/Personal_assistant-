import json
from pathlib import Path
from datetime import datetime

from langchain_core.messages import HumanMessage, SystemMessage

# -------------------------------------

from helper import get_settings, logger
from agent import build_graph
from prompt import SystemPrompt
from memory import get_user_info, extract_and_merge, get_or_create_user_id, get_or_ask_name

# -------------------------------------
# الحاجات اللي بتشتغل مرة واحدة وقت تحميل الملف

settings = get_settings()
graph = build_graph(settings)
sys_prompt = SystemPrompt()

BASE_DIR = Path(__file__).resolve().parent

USER_ID = get_or_create_user_id()
USER_NAME = get_or_ask_name(USER_ID)
record = get_user_info(USER_ID)

conversation_id = record["conversation_count"]
now = datetime.now().strftime("%d%m%Y_%H%M%S")
folder_path = BASE_DIR / "data" / "chats_sounds" / f"{conversation_id}_{now}"
folder_path.mkdir(parents=True, exist_ok=True)

# -------------------------------------

state = {"messages": [sys_prompt.get_system_message()]}

personal_info = record.get("personal_info", {})

if personal_info:
    context_message = SystemMessage(content=f"""
Known information about the user from previous conversations (use this to answer accurately, don't say you're unsure if the info is here):
{json.dumps(personal_info, ensure_ascii=False, indent=2)}
""")
    state["messages"].append(context_message)
else:
    logger.info("No personal_info stored for this user yet")

# -------------------------------------


def ask(question: str) -> str:
    state["messages"].append(HumanMessage(content=question))
    result = graph.invoke(state, config={"recursion_limit": 10})
    # تحديث نفس الـ dict من جوه بدل ما نعمل state = ... من جديد،
    # عشان أي ملف عمل "from core import state" يشوف التحديث
    state.update(result)
    return state["messages"][-1].content


def finish_conversation():
    """بتحفظ الذاكرة طويلة المدى في آخر المحادثة."""
    return extract_and_merge(USER_ID, state["messages"], settings)
