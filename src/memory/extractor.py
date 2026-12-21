from langchain_core.messages import HumanMessage
import json

#-------------------------------

from controllers import get_working_chat_structured, deep_merge_personal_info, extract_text
from helper import logger
from memory import get_user_info, save_user_info
from models import PersonalInfo

#------------------------------

def extract_and_merge(user_id: str, messages: list, settings, count_conversation: bool = True):
    """Extract long-term memory and persist it.

    Extraction is best-effort: a provider/structured-output failure must not
    lose the session counter or the previously stored profile (B-06).

    ``count_conversation=False`` is for updates in the middle of a long voice
    session (feature 004); only the final save counts the conversation.
    """
    record = get_user_info(user_id)
    existing_personal_info = record.get("personal_info", {})

    conversation_text = "\n".join(
        f"{m.type}: {extract_text(m)}" for m in messages if m.type in ("human", "ai")
    )

    if not conversation_text.strip():
        return record

    prompt = [
        HumanMessage(content=f"""
Currently stored user information (JSON):
{json.dumps(existing_personal_info, ensure_ascii=False)}

Stored display name: {record.get("name") or "unknown"}

New conversation:
{conversation_text}

Update the information: Add any new details about the user (name, job, education, interests, or any permanent personal details),
modify anything that has changed, and retain any existing information that remains valid.
Also keep, in additional_notes, important things happening in the user's life that are worth remembering later
(upcoming exams, trips, plans, health, family news, projects, things he cares about), with dates when he gave them.
Do not store small talk, and do not store anything the assistant said about itself.
Return the output as JSON only, without any additional explanation.
""")
    ]

    extracted_dict: dict = {}
    try:
        extracted: PersonalInfo = get_working_chat_structured(settings, prompt, PersonalInfo)
        extracted_dict = extracted.model_dump(exclude_none=True)
    except Exception as exc:  # noqa: BLE001 - memory extraction is best-effort
        logger.error(f"Memory extraction failed, keeping the previous profile: {exc}")

    merged_info = (
        deep_merge_personal_info(existing_personal_info, extracted_dict)
        if extracted_dict
        else existing_personal_info
    )

    record["personal_info"] = merged_info
    if count_conversation:
        record["conversation_count"] = record.get("conversation_count", 0) + 1

    try:
        save_user_info(user_id, record)
    except Exception as exc:  # noqa: BLE001
        logger.error(f"Could not save user profile for {user_id}: {exc}")

    return record
