"""In-memory, single-use pending destructive confirmations."""

from __future__ import annotations

import hashlib
import secrets
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from .errors import ErrorCode, ToolError
from .preview import PreviewArtifact
from .workspace import TargetIdentity

TTL_SECONDS = 300
CONFIRMATION_TTL_SECONDS = TTL_SECONDS
MAX_PENDING_PER_SESSION = 8
MAX_TERMINAL_RECORDS = 128


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


@dataclass
class PendingAction:
    token_hash: str
    session: str
    operation: str
    path: str
    # None for create: no target exists yet (Q-07/FR-012).
    target: TargetIdentity | None
    old_bytes: bytes | None
    proposed_bytes: bytes | None
    proposed_sha256: str | None
    preview: PreviewArtifact | None
    preview_digest: str | None
    created_at: float
    expires_at: float
    state: str = "pending"
    claimed_at: float | None = None
    terminal_at: float | None = None
    outcome: dict[str, Any] | None = None
    superseded_by: str | None = None
    written_state: Any | None = None
    warning: str = ""

    @property
    def session_id(self) -> str:
        return self.session

    @property
    def new_content_sha256(self) -> str | None:
        return self.proposed_sha256

    @property
    def new_content_size(self) -> int | None:
        return len(self.proposed_bytes) if self.proposed_bytes is not None else None

    @property
    def new_content(self) -> bytes | None:
        return self.proposed_bytes


@dataclass
class PendingActionView:
    confirmation_id: str
    operation: str
    path: str
    warning: str
    expires_at: str
    replace_entire_file: bool
    # None for create: no target exists, so the fields are omitted from the
    # serialized view entirely (http-confirmation-api.md, create rules).
    target_size_bytes: int | None = None
    target_sha256_prefix: str | None = None
    new_size_bytes: int | None = None
    preview: dict[str, Any] | None = None
    preview_digest: str | None = None
    state: str = "pending"

    def as_dict(self, include_state: bool = False) -> dict[str, Any]:
        data: dict[str, Any] = {
            "confirmation_id": self.confirmation_id,
            "operation": self.operation,
            "path": self.path,
            "warning": self.warning,
            "expires_at": self.expires_at,
        }
        if self.target_size_bytes is not None:
            data["target_size_bytes"] = self.target_size_bytes
        if self.target_sha256_prefix is not None:
            data["target_sha256_prefix"] = self.target_sha256_prefix
        data["replace_entire_file"] = self.replace_entire_file
        if include_state:
            data["state"] = self.state
        if self.new_size_bytes is not None:
            data["new_size_bytes"] = self.new_size_bytes
        if self.preview is not None:
            data["preview"] = self.preview
        if self.preview_digest is not None:
            data["preview_digest"] = self.preview_digest
        return data


class ConfirmationStore:
    def __init__(self, clock=time.time) -> None:
        self._lock = threading.RLock()
        self._clock = clock
        self._actions: dict[str, PendingAction] = {}

    def _purge(self) -> None:
        now = self._clock()
        for action in list(self._actions.values()):
            if action.state == "pending" and now >= action.expires_at:
                action.state = "expired"
                action.terminal_at = now
        terminals = [a for a in self._actions.values() if a.state != "pending"]
        if len(terminals) > MAX_TERMINAL_RECORDS:
            terminals.sort(key=lambda a: a.terminal_at or 0)
            for action in terminals[: len(terminals) - MAX_TERMINAL_RECORDS]:
                self._actions.pop(action.token_hash, None)
        pending_by_session: dict[str, list[PendingAction]] = {}
        for action in self._actions.values():
            if action.state == "pending":
                pending_by_session.setdefault(action.session, []).append(action)
        for actions in pending_by_session.values():
            if len(actions) <= MAX_PENDING_PER_SESSION:
                continue
            actions.sort(key=lambda a: a.created_at)
            for action in actions[: len(actions) - MAX_PENDING_PER_SESSION]:
                action.state = "superseded"
                action.terminal_at = now

    def create(
        self,
        session: str,
        operation: str,
        path: str,
        target: TargetIdentity | None,
        old_bytes: bytes | None = None,
        proposed_bytes: bytes | None = None,
        proposed_sha256: str | None = None,
        preview: PreviewArtifact | None = None,
        preview_digest: str | None = None,
    ) -> tuple[str, PendingAction]:
        with self._lock:
            self._purge()
            token = secrets.token_urlsafe(32)
            token_hash = _token_hash(token)
            now = self._clock()
            for existing in self._actions.values():
                if (
                    existing.state == "pending"
                    and existing.session == session
                    and existing.operation == operation
                    and existing.path == path
                ):
                    existing.state = "superseded"
                    existing.terminal_at = now
                    existing.superseded_by = token_hash
            if operation == "update":
                warning = (
                    "The entire existing file will be replaced. Content not shown in the preview is "
                    "still replaced."
                )
            elif operation == "create":
                warning = (
                    "A new file will be created with exactly the content shown in the preview. "
                    "Nothing exists yet."
                )
            else:
                warning = "This will permanently delete exactly this file. This cannot be undone."
            action = PendingAction(
                token_hash=_token_hash(token),
                session=session,
                operation=operation,
                path=path,
                target=target,
                old_bytes=old_bytes,
                proposed_bytes=proposed_bytes,
                proposed_sha256=proposed_sha256,
                preview=preview,
                preview_digest=preview_digest,
                created_at=now,
                expires_at=now + TTL_SECONDS,
                warning=warning,
            )
            self._actions[action.token_hash] = action
            return token, action

    def view(self, token: str, action: PendingAction, state: str | None = None) -> PendingActionView:
        return PendingActionView(
            confirmation_id=token,
            operation=action.operation,
            path=action.path,
            warning=action.warning,
            expires_at=_iso(action.expires_at),
            target_size_bytes=action.target.st_size if action.target is not None else None,
            target_sha256_prefix=(
                action.target.content_sha256[:12] if action.target is not None else None
            ),
            replace_entire_file=action.operation == "update",
            new_size_bytes=len(action.proposed_bytes) if action.proposed_bytes is not None else None,
            preview=action.preview.as_dict() if action.preview is not None else None,
            preview_digest=action.preview_digest,
            state=state or action.state,
        )

    def _lookup(self, token: str) -> PendingAction:
        action = self._actions.get(_token_hash(token))
        if action is None:
            raise ToolError(ErrorCode.CONFIRMATION_INVALID, details={"reason": "unknown"})
        return action

    def get(self, token: str, session: str) -> PendingAction:
        with self._lock:
            self._purge()
            action = self._lookup(token)
            if action.session != session:
                raise ToolError(ErrorCode.CONFIRMATION_INVALID, details={"reason": "session_mismatch"})
            if action.state == "expired":
                raise ToolError(ErrorCode.CONFIRMATION_EXPIRED)
            if action.state == "superseded":
                raise ToolError(ErrorCode.CONFIRMATION_INVALID, details={"reason": "superseded"})
            if action.state != "pending":
                raise ToolError(
                    ErrorCode.CONFIRMATION_ALREADY_USED,
                    details={"reason": action.state, "prior_result": action.outcome},
                )
            if self._clock() >= action.expires_at:
                action.state = "expired"
                action.terminal_at = self._clock()
                raise ToolError(ErrorCode.CONFIRMATION_EXPIRED)
            return action

    def claim(
        self,
        token: str,
        session: str,
        path: str | None = None,
        operation: str | None = None,
        preview_digest: str | None = None,
    ) -> PendingAction:
        with self._lock:
            self._purge()
            action = self._lookup(token)
            if action.session != session:
                raise ToolError(ErrorCode.CONFIRMATION_INVALID, details={"reason": "session_mismatch"})
            if action.state == "expired":
                raise ToolError(ErrorCode.CONFIRMATION_EXPIRED, path=action.path)
            if action.state in {
                "claimed",
                "done",
                "cancelled",
                "expired",
                "stale_target",
                "rollback_conflict",
                "rollback_failed",
                "failed",
            }:
                raise ToolError(
                    ErrorCode.CONFIRMATION_ALREADY_USED,
                    path=action.path,
                    details={"reason": action.state, "prior_result": action.outcome},
                )
            if action.state == "superseded":
                raise ToolError(
                    ErrorCode.CONFIRMATION_INVALID,
                    path=action.path,
                    details={"reason": "superseded"},
                )
            if action.state != "pending":
                raise ToolError(
                    ErrorCode.CONFIRMATION_INVALID,
                    path=action.path,
                    details={"reason": action.state},
                )
            if self._clock() >= action.expires_at:
                action.state = "expired"
                action.terminal_at = self._clock()
                raise ToolError(ErrorCode.CONFIRMATION_EXPIRED, path=action.path)
            if path is not None and path != action.path:
                raise ToolError(
                    ErrorCode.CONFIRMATION_INVALID,
                    path=action.path,
                    details={"reason": "path_mismatch"},
                    status_code=409,
                )
            if operation is not None and operation != action.operation:
                raise ToolError(
                    ErrorCode.CONFIRMATION_INVALID,
                    path=action.path,
                    details={"reason": "operation_mismatch"},
                    status_code=409,
                )
            if preview_digest is not None and preview_digest != action.preview_digest:
                raise ToolError(
                    ErrorCode.CONFIRMATION_INVALID,
                    path=action.path,
                    details={"reason": "preview_mismatch"},
                    status_code=409,
                )
            action.state = "claimed"
            action.claimed_at = self._clock()
            return action

    def cancel(self, token: str, session: str) -> PendingAction:
        action = self.claim(token, session)
        with self._lock:
            action.state = "cancelled"
            action.terminal_at = self._clock()
            action.outcome = {
                "ok": True,
                "operation": "cancel",
                "path": action.path,
                "status": "cancelled",
                "message": "No change was made.",
            }
            return action

    def complete(self, action: PendingAction, state: str, outcome: dict[str, Any]) -> None:
        with self._lock:
            action.state = state
            action.terminal_at = self._clock()
            action.outcome = outcome

    def clear_session(self, session: str) -> None:
        with self._lock:
            now = self._clock()
            for action in self._actions.values():
                if action.session == session and action.state == "pending":
                    action.state = "superseded"
                    action.terminal_at = now

    def pending_count(self, session: str | None = None) -> int:
        with self._lock:
            self._purge()
            return sum(
                1
                for action in self._actions.values()
                if action.state == "pending" and (session is None or action.session == session)
            )
