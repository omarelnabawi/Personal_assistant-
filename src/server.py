import mimetypes
import re
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

# -------------------------------------

import core
from core import (
    ask,
    begin_turn,
    cancel_action,
    confirm_action,
    finish_conversation,
    get_confirmation,
    new_conversation,
    take_pending_actions,
)
from file_ops.errors import ErrorCode, ToolError
from file_ops.paths import normalize_relative_path
from helper import logger
from helper.concurrency import enforce_single_worker
from metrics import get_metrics_service

# -------------------------------------

WEB_DIR = Path(__file__).resolve().parent / "web"

# Fail closed before the app can serve if a known multi-worker configuration
# is present.  The in-memory confirmation store is process-local.
enforce_single_worker()

# الـ state واحد ومشترك، فنمنع طلبين يعدّلوا عليه في نفس الوقت
# (مثلًا كتابة رسالة أثناء مكالمة صوتية)
agent_lock = threading.Lock()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Re-check at actual startup as well as import time.  Detection is
    # best-effort for the documented signals only.
    enforce_single_worker()
    try:
        core.init()
    except Exception:
        logger.exception("Failed to initialize the assistant at startup")
        raise
    yield
    # عند إيقاف السيرفر: احفظ الذاكرة طويلة المدى (لو فيه محادثة فعلية)
    if core.is_initialized():
        logger.info("Server shutting down, saving conversation memory...")
        try:
            finish_conversation()
        except Exception:
            logger.exception("Failed to save conversation memory on shutdown")


app = FastAPI(lifespan=lifespan)


@app.exception_handler(RequestValidationError)
async def _validation_error(_request: Request, _exc: RequestValidationError):
    """Return the feature's stable 400 envelope instead of FastAPI's 422."""

    error = ToolError(
        ErrorCode.INVALID_PATH,
        message="The request is malformed.",
        details={"reason": "request_validation"},
    )
    return _json(error.envelope("confirm"), 400)


class FileSettingsField(BaseModel):
    """Optional session settings transported with /chat (FR-034/FR-035).

    Each key defaults to True, so a partial object leaves every unspecified
    permission at its default (allowed) state.
    """

    allow_create: bool = True
    allow_delete: bool = True


class ChatRequest(BaseModel):
    message: str
    settings: FileSettingsField | None = None


class ChatResponse(BaseModel):
    reply: str
    pending_actions: list[dict[str, Any]] | None = None


class ConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str | None = None
    operation: str | None = None
    preview_digest: str | None = Field(default=None, max_length=128)


class CancelRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _json(result: dict[str, Any], status_code: int = 200) -> JSONResponse:
    """Return a JSON response that browsers and proxies must not cache."""

    return JSONResponse(
        content=result,
        status_code=status_code,
        headers={
            "Cache-Control": "no-store",
            "Pragma": "no-cache",
            "X-Content-Type-Options": "nosniff",
        },
    )


def _error_status(result: dict[str, Any]) -> int:
    from file_ops.errors import ErrorCode, HTTP_STATUS

    error = result.get("error") or {}
    code = error.get("code")
    details = error.get("details") or {}
    # Unknown/wrong-session/expired-removed tokens are 404; assertion
    # mismatches are 409 and must not consume the action.
    if code == ErrorCode.CONFIRMATION_INVALID.value:
        if details.get("reason") in {"path_mismatch", "operation_mismatch", "preview_mismatch"}:
            return 409
        return 404
    try:
        return HTTP_STATUS.get(ErrorCode(code), 500)
    except ValueError:
        return 500


# def عادية مش async: ask() بتحجب (بتستنى الموديل)،
# وFastAPI بيشغّلها في thread pool فالسيرفر مش بيتعلّق
@app.post("/chat", response_model=ChatResponse, response_model_exclude_none=True)
def chat(req: ChatRequest):
    text = req.message.strip()
    if not text:
        raise HTTPException(status_code=400, detail="Empty message")

    try:
        with agent_lock:
            # FR-034/FR-035: store this conversation's settings before the
            # agent runs, so every tool call in the turn observes them.
            # An omitted settings field means the contract defaults
            # (http-confirmation-api §1): both operations allowed.
            settings = req.settings or FileSettingsField()
            service = core.get_file_service()
            service.file_settings.set_allow_create(settings.allow_create)
            service.file_settings.set_allow_delete(settings.allow_delete)
            begin_turn()
            reply = ask(text)
            pending = take_pending_actions()
    except Exception as e:
        logger.error(f"[/chat] agent failed: {e}")
        raise HTTPException(status_code=500, detail="Agent error")

    return _json(
        ChatResponse(
            reply=reply if isinstance(reply, str) else str(reply),
            pending_actions=pending or None,
        ).model_dump(exclude_none=True)
    )


@app.post("/new_chat")
def new_chat():
    try:
        with agent_lock:
            new_conversation()
            begin_turn()
    except Exception as e:
        logger.error(f"[/new_chat] failed: {e}")
        raise HTTPException(status_code=500, detail="Could not start a new conversation")
    return {"status": "ok"}


@app.get("/confirmations/{token}")
def get_pending_confirmation(token: str):
    result = get_confirmation(token)
    if result.get("ok") is False:
        # GET is recovery/status only. Unknown, consumed, cancelled, expired,
        # or previous-session tokens are always a 404 so the client discards
        # its stored metadata and asks the user to request the operation again.
        error_code = ((result.get("error") or {}).get("code"))
        status = 404 if error_code in {
            "confirmation_invalid",
            "confirmation_expired",
            "confirmation_already_used",
        } else _error_status(result)
        # FastAPI's HTTPException shape is preserved for GET errors so the
        # client can discard stored metadata and read the standard envelope.
        return _json({"detail": result}, status)
    return _json(result)


@app.post("/confirmations/{token}/confirm")
def confirm_pending_action(token: str, req: ConfirmRequest | None = None):
    request = req or ConfirmRequest()

    # Optional assertions are validated before the token is claimed.  A
    # malformed assertion is a 400 invalid_path, not a token mismatch.
    if request.path is not None:
        try:
            normalize_relative_path(request.path)
        except ToolError:
            malformed = ToolError(
                ErrorCode.INVALID_PATH,
                message="The confirmation assertion is malformed.",
                details={"reason": "invalid_path_assertion"},
            )
            return _json(malformed.envelope("confirm"), 400)
    if request.operation is not None and request.operation not in {"create", "update", "delete"}:
        malformed = ToolError(
            ErrorCode.INVALID_PATH,
            message="The confirmation assertion is malformed.",
            details={"reason": "invalid_operation_assertion"},
        )
        return _json(malformed.envelope("confirm"), 400)
    if request.preview_digest is not None and not re.fullmatch(
        r"[0-9a-fA-F]{64}", request.preview_digest
    ):
        malformed = ToolError(
            ErrorCode.INVALID_PATH,
            message="The confirmation assertion is malformed.",
            details={"reason": "invalid_preview_digest_assertion"},
        )
        return _json(malformed.envelope("confirm"), 400)

    result = confirm_action(
        token,
        decision="confirm",
        path=request.path,
        operation=request.operation,
        preview_digest=request.preview_digest,
    )
    if result.get("ok") is False:
        return _json(result, _error_status(result))
    return _json(result)


@app.post("/confirmations/{token}/cancel")
def cancel_pending_action(token: str, req: CancelRequest | None = None):
    result = cancel_action(token)
    if result.get("ok") is False:
        return _json(result, _error_status(result))
    return _json(result)


_LOCAL_HOSTS = {"127.0.0.1", "localhost"}


@app.get("/metrics")
def metrics(request: Request):
    """Return the PC's live readings to a page on this machine only."""

    # A website can point its own name at 127.0.0.1; its Host header gives it away.
    if request.url.hostname not in _LOCAL_HOSTS:
        return _json({"error": "forbidden_host"}, 403)
    service = get_metrics_service()
    if not service.supported:
        return _json({"state": "unsupported"})
    snapshot = service.latest()
    if snapshot is None:
        return _json({"state": "starting"})
    return _json({"state": "ok", **snapshot})


# Windows takes file types from the registry, where another program may have
# changed them.  Browsers refuse scripts and WebAssembly with a wrong type.
for _type, _suffix in (
    ("text/javascript", ".js"),
    ("text/javascript", ".mjs"),
    ("application/wasm", ".wasm"),
    ("font/woff2", ".woff2"),
):
    mimetypes.add_type(_type, _suffix)

# The page and its tracking worker may talk to this server only, so camera
# frames cannot leave the machine even if a bundled library tried to send them.
_PAGE_POLICY = (
    "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; media-src 'self' blob:; object-src 'none'; base-uri 'none'; "
    "form-action 'self'; frame-ancestors 'none'"
)


class _WebFiles(StaticFiles):
    async def get_response(self, path: str, scope):
        response = await super().get_response(path, scope)
        response.headers["Content-Security-Policy"] = _PAGE_POLICY
        response.headers["Cache-Control"] = "no-cache"  # revalidate, so updates show at once
        return response


# لازم يكون آخر سطر: الـ mount على "/" بياخد أي مسار مش متعرّف قبله
app.mount("/", _WebFiles(directory=WEB_DIR, html=True), name="web")


def _uvicorn_launch_kwargs() -> dict[str, Any]:
    """Return the supported options for the manual localhost entry point.

    Confirmation tokens are bearer capabilities carried in request paths.
    Uvicorn's access log would persist those paths, and therefore the tokens,
    in plaintext; disable it by default.  Reverse-proxy and infrastructure
    logs are outside this application's control.
    """

    return {
        "host": "127.0.0.1",
        "port": 8000,
        "workers": 1,
        "access_log": False,
    }


if __name__ == "__main__":  # pragma: no cover - manual localhost entry point
    import uvicorn

    # Localhost only.  Secure file operations are single-user and must not be
    # exposed on a network interface by default.
    uvicorn.run("server:app", **_uvicorn_launch_kwargs())
