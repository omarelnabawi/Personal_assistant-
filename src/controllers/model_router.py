import copy

from langchain_groq import ChatGroq
from groq import BadRequestError, RateLimitError, APIError
from langchain_google_genai import ChatGoogleGenerativeAI
#---------------------------------
from helper import logger
#---------------------------------


def _log_usage(response, stage: str) -> None:
    """Best-effort usage telemetry.

    Never let a provider-specific usage shape break a successful call (B-08).
    """
    try:
        usage = getattr(response, "usage_metadata", None) or {}
        output_tokens = usage.get("output_tokens") or 0
        details = usage.get("output_token_details") or {}
        reasoning_tokens = details.get("reasoning") or 0

        if output_tokens:
            logger.info(
                f"[{stage}] Reasoning ratio: "
                f"{reasoning_tokens / output_tokens * 100:.1f}%"
            )
        else:
            logger.debug(f"[{stage}] No output token usage metadata available")
    except Exception as exc:  # noqa: BLE001 - telemetry must never raise
        logger.debug(f"[{stage}] Could not log usage metadata: {exc}")


def _try_groq(settings, formatted_prompt, tools=None, stage="unknown"):
    last_error = None
    formatted_prompt = sanitize_messages(formatted_prompt)
    for model_name in settings.fallback_models_list:
        try:
            chat = ChatGroq(
                model=model_name,
                temperature=settings.Model_TEMPERATURE,
                max_tokens=settings.Model_MAX_TOKENS,
                api_key=settings.GROQ_API_KEY.get_secret_value(),
                reasoning_effort="low",
                reasoning_format="hidden",
                timeout=getattr(settings, "MODEL_REQUEST_TIMEOUT", 60.0),
            )

            if tools:
                chat = chat.bind_tools(tools)

            response = chat.invoke(formatted_prompt)
            logger.info(f"[{stage}] Model Run successfuly : {model_name} (Groq) ✅")
            _log_usage(response, stage)
            return response
        except (BadRequestError, RateLimitError, APIError) as e:
            logger.warning(f"[{stage}] فشل {model_name}: {e}")
            last_error = e
            continue
    raise RuntimeError(f"[{stage}] problem in Gtoq ❌: {last_error}")


def _try_gemini(settings, formatted_prompt, tools=None, stage="unknown"):
    formatted_prompt = sanitize_messages(formatted_prompt)
    try:
        chat = ChatGoogleGenerativeAI(
            model=settings.GEMINI_FALLBACK_MODEL,
            temperature=settings.Model_TEMPERATURE,
            google_api_key=settings.GOOGLE_API_KEY.get_secret_value(),
            request_timeout=getattr(settings, "MODEL_REQUEST_TIMEOUT", 60.0),
        )
        if tools:
            chat = chat.bind_tools(tools)

        response = chat.invoke(formatted_prompt)
    except Exception as e:
        raise RuntimeError(f"[{stage}] Gemini fallback failed: {e}") from e

    logger.info(f"[{stage}] Model Run successfuly : {settings.GEMINI_FALLBACK_MODEL} ✅")
    return response


def get_working_chat(settings, formatted_prompt, tools=None, stage="unknown"):
    try:
        return _try_groq(settings, formatted_prompt, tools, stage)
    except RuntimeError as groq_error:
        logger.warning(f"[{stage}] Groq فشلت بالكامل، بنحوّل لـ Gemini... ({groq_error})")
        return _try_gemini(settings, formatted_prompt, tools=tools, stage=stage)


def extract_text(message) -> str:
    """Return plain text from a model message.

    Most providers return ``content`` as a string, but some (e.g. Google
    Gemini via langchain-google-genai) return a list of content blocks.
    """
    if message is None:
        return ""

    text = getattr(message, "text", None)
    if isinstance(text, str) and text:
        return text

    content = getattr(message, "content", message)
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and block.get("type") == "text":
                parts.append(str(block.get("text", "")))
        return "".join(parts)
    if content is None:
        return ""
    return str(content)


def get_working_chat_structured(settings, formatted_prompt, schema, stage="extract New Data"):
    last_error = None
    formatted_prompt = sanitize_messages(formatted_prompt)
    for model_name in settings.fallback_models_list:
        try:
            chat = ChatGroq(
                model=model_name,
                temperature=settings.Model_TEMPERATURE,
                max_tokens=settings.Model_MAX_TOKENS,
                api_key=settings.GROQ_API_KEY.get_secret_value(),
                reasoning_effort="low",
                reasoning_format="hidden",
                timeout=getattr(settings, "MODEL_REQUEST_TIMEOUT", 60.0),
            )
            structured_chat = chat.with_structured_output(schema, method="json_schema")
            response = structured_chat.invoke(formatted_prompt)
            logger.info(f"[{stage}] Model Extraction success : {model_name} (Groq) ✅")
            return response
        except (BadRequestError, RateLimitError, APIError) as e:
            logger.warning(f"[{stage}] فشل {model_name}: {e}")
            last_error = e
            continue

    groq_error = RuntimeError(
        f"[{stage}] كل موديلات Groq فشلت في الاستخراج المنظم. آخر خطأ: {last_error}"
    )
    logger.warning(f"{groq_error} — switching to Gemini structured output...")
    return _try_gemini_structured(settings, formatted_prompt, schema, stage)


def _try_gemini_structured(settings, formatted_prompt, schema, stage="extract New Data"):
    try:
        chat = ChatGoogleGenerativeAI(
            model=settings.GEMINI_FALLBACK_MODEL,
            temperature=settings.Model_TEMPERATURE,
            google_api_key=settings.GOOGLE_API_KEY.get_secret_value(),
            request_timeout=getattr(settings, "MODEL_REQUEST_TIMEOUT", 60.0),
        )
        structured_chat = chat.with_structured_output(schema, method="json_schema")
        response = structured_chat.invoke(formatted_prompt)
    except Exception as e:
        raise RuntimeError(f"[{stage}] Gemini structured output failed: {e}") from e

    logger.info(f"[{stage}] Model Extraction success : {settings.GEMINI_FALLBACK_MODEL} ✅")
    return response


def clean_text(text):
    if isinstance(text, str):
        return text.encode("utf-8", errors="ignore").decode("utf-8")
    return text


def _sanitize_content(content):
    if isinstance(content, str):
        return clean_text(content)
    if isinstance(content, list):
        cleaned = []
        for block in content:
            if isinstance(block, dict) and isinstance(block.get("text"), str):
                cleaned.append({**block, "text": clean_text(block["text"])})
            else:
                cleaned.append(block)
        return cleaned
    return content


def _sanitize_message(message):
    if not hasattr(message, "content"):
        return message

    content = _sanitize_content(message.content)
    if hasattr(message, "model_copy"):
        return message.model_copy(update={"content": content})

    clone = copy.copy(message)
    clone.content = content
    return clone


def sanitize_messages(messages):
    """Return sanitized copies without mutating the caller's messages (D-10)."""
    if isinstance(messages, list):
        return [_sanitize_message(m) for m in messages]
    return messages
