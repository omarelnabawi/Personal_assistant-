"""High-level file-operation service and confirmation execution."""

from __future__ import annotations

import logging
import threading
import uuid
from pathlib import Path
from typing import Any

from .confirmations import ConfirmationStore, PendingAction, PendingActionView
from .errors import ErrorCode, ToolError, ok
from .paths import decode_content, normalize_relative_path, sha256_bytes, validate_content
from .preview import build_create_preview, build_preview
from .session import ConversationSessions, sessions as default_sessions
from .settings import FileOperationSettings
from .workspace import ManagedWorkspace, TargetIdentity

logger = logging.getLogger(__name__)

# Process-wide lock: confirmation execution and filesystem mutations must not
# interleave across service instances or worker threads.
_PROCESS_OPERATION_LOCK = threading.RLock()

_WARNING_UPDATE = (
    "The entire existing file will be replaced. Content not shown in the preview is still replaced."
)
_WARNING_DELETE = "This will permanently delete exactly this file. This cannot be undone."


class _TurnProjection:
    """Thread-safe projection of pending views across turns.

    LangGraph's ``ToolNode`` executes tools on a worker thread, so a
    thread-local projection loses every view recorded by a tool.  Turns are
    therefore identified by an opaque id that ``core`` passes through the graph
    config; tools return it to ``record``.  Each ``take`` consumes exactly one
    turn, so overlapping turns and different conversation sessions cannot see
    or consume one another's pending actions.
    Direct service callers that do not open a turn keep the previous behaviour:
    views attach to the session's active turn (or a lazily created session
    turn) and are consumed by ``take`` without an explicit id.
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._by_turn: dict[str, tuple[str, list[PendingActionView]]] = {}
        self._active: dict[str, str] = {}

    def begin(self, session: str) -> str:
        turn_id = uuid.uuid4().hex
        with self._lock:
            # Drop abandoned empty turns for this session (for example the
            # outer begin_turn() that /chat performs before ask()).  Turns
            # that already hold views stay addressable by their own id, so an
            # overlapping turn cannot lose or consume them.
            for existing_id, (owner, views) in list(self._by_turn.items()):
                if owner == session and not views:
                    self._by_turn.pop(existing_id, None)
            self._by_turn[turn_id] = (session, [])
            self._active[session] = turn_id
        return turn_id

    def record(self, view: PendingActionView, session: str, turn_id: str | None = None) -> None:
        with self._lock:
            if turn_id is not None:
                # An explicit id is authoritative: recreate the turn if a
                # concurrent begin pruned it while it was still empty.
                entry = self._by_turn.get(turn_id)
                if entry is None or entry[0] != session:
                    entry = (session, [])
                target = turn_id
            else:
                # Legacy/direct call without a turn id: attach to the
                # session's active turn, creating a session-scoped one if
                # necessary, so take() without an id still works.
                target = self._active.get(session)
                entry = self._by_turn.get(target) if target is not None else None
                if entry is None or entry[0] != session:
                    target = f"session:{session}"
                    entry = (session, [])
                    self._active[session] = target
            views = [
                existing
                for existing in entry[1]
                if not (
                    existing.operation == view.operation and existing.path == view.path
                )
            ]
            views.append(view)
            self._by_turn[target] = (session, views)

    def take(self, session: str, turn_id: str | None = None) -> list[PendingActionView]:
        with self._lock:
            target = turn_id if turn_id is not None else self._active.get(session)
            if target is None:
                return []
            entry = self._by_turn.pop(target, None)
            if self._active.get(session) == target:
                self._active.pop(session, None)
            if entry is None or entry[0] != session:
                return []
            return list(entry[1])

    def clear_session(self, session: str) -> None:
        with self._lock:
            stale = [
                turn for turn, (owner, _views) in self._by_turn.items() if owner == session
            ]
            for turn in stale:
                self._by_turn.pop(turn, None)
            self._active.pop(session, None)


class FileOperationsService:
    def __init__(
        self,
        workspace: ManagedWorkspace | None = None,
        store: ConfirmationStore | None = None,
        sessions: ConversationSessions | None = None,
        root: str | Path | None = None,
        root_path: str | Path | None = None,
    ) -> None:
        if workspace is None and (root is not None or root_path is not None):
            workspace = ManagedWorkspace(root=root, root_path=root_path)
        self.workspace = workspace or ManagedWorkspace()
        self.store = store or ConfirmationStore()
        self.sessions = sessions or default_sessions
        # Conversation-scoped, memory-only permission settings (FR-034).
        # Owned by the service — never by a module-level singleton — so a
        # fresh service construction (process restart) always starts at
        # defaults and one conversation can never observe another's values.
        self._file_settings = FileOperationSettings()
        self._operation_lock = _PROCESS_OPERATION_LOCK
        self._turn = _TurnProjection()

    # ------------------------------------------------------------------
    # Turn bookkeeping
    # ------------------------------------------------------------------
    def begin_turn(self) -> str:
        """Open a turn for the current session and return its opaque id."""

        return self._turn.begin(self.sessions.current())

    def record_view(
        self,
        view: PendingActionView,
        *,
        session: str | None = None,
        turn_id: str | None = None,
    ) -> None:
        # A newer request for the same session/operation/path supersedes the
        # earlier one in the store; mirror that in this turn's projection.
        self._turn.record(
            view,
            session if session is not None else self.sessions.current(),
            turn_id,
        )

    def take_pending_views(self, turn_id: str | None = None) -> list[PendingActionView]:
        return self._turn.take(self.sessions.current(), turn_id)

    def take_pending_actions(self, turn_id: str | None = None) -> list[dict[str, Any]]:
        return [view.as_dict() for view in self.take_pending_views(turn_id)]

    def ensure_workspace(self) -> None:
        self.workspace.ensure()

    # ------------------------------------------------------------------
    # Session settings (FR-034, memory-only)
    # ------------------------------------------------------------------
    @property
    def file_settings(self) -> FileOperationSettings:
        """Permission settings scoped to the current conversation.

        In-memory only; reset to defaults by :meth:`reset_session` and never
        persisted (FR-034).  Enforcement happens in :meth:`_require_enabled`.
        """
        return self._file_settings

    def _require_enabled(self, operation: str) -> None:
        """FR-035/SC-016: raise ``operation_disabled`` before any path or FS work.

        Only ``create`` and ``delete`` are gated.  Read, update (request and
        confirm), and cancel are never affected by a toggle, so this helper
        deliberately no-ops for every other operation.
        """

        if operation == "create":
            allowed = self._file_settings.allow_create
        elif operation == "delete":
            allowed = self._file_settings.allow_delete
        else:
            return
        if not allowed:
            raise ToolError(
                ErrorCode.OPERATION_DISABLED,
                details={"operation": operation},
            )

    def reset_session(self) -> str:
        with self._operation_lock:
            old = self.sessions.current()
            new = self.sessions.rotate()
            self.store.clear_session(old)
            self._turn.clear_session(old)
            # New conversation epoch => settings back to defaults (SC-017),
            # alongside the existing rotation and pending-action clear.
            self._file_settings.reset()
            self.begin_turn()
            return new

    # ------------------------------------------------------------------
    # Basic operations
    # ------------------------------------------------------------------
    def _error_result(self, error: ToolError, operation: str, path: str | None = None) -> dict[str, Any]:
        if error.path is None:
            error.path = path
        return error.envelope(operation)

    def read(self, raw_path: str) -> dict[str, Any]:
        path: str | None = None
        try:
            path = normalize_relative_path(raw_path)
            with self._operation_lock:
                content, size, _identity = self.workspace.read(path)
            return ok(
                "read",
                path,
                content=content,
                size_bytes=size,
                verification={"read_back": True, "size_bytes": size, "utf8": True},
            )
        except ToolError as exc:
            return self._error_result(exc, "read", path)
        except Exception:
            logger.exception("Unexpected read failure for %s", path)
            return self._error_result(ToolError(ErrorCode.OPERATION_FAILED, path=path), "read", path)

    def create(self, raw_path: str, content: str) -> dict[str, Any]:
        path: str | None = None
        try:
            # Gate first: even an invalid path must not be touched when the
            # operation is disabled for this conversation (FR-035).
            self._require_enabled("create")
            path = normalize_relative_path(raw_path)
            data = validate_content(content)
            self.workspace.ensure()
            with self._operation_lock:
                size, written = self.workspace.create(path, data)
            return ok(
                "create",
                path,
                size_bytes=size,
                verification={
                    "read_back": True,
                    "bytes_match": True,
                    "inode_stable": True,
                },
            )
        except ToolError as exc:
            return self._error_result(exc, "create", path)
        except Exception:
            logger.exception("Unexpected create failure for %s", path)
            return self._error_result(ToolError(ErrorCode.OPERATION_FAILED, path=path), "create", path)

    def _capture(self, path: str) -> tuple[bytes, TargetIdentity]:
        self.workspace.ensure()
        with self._operation_lock:
            return self.workspace.capture_target(path)

    def create_request(
        self, raw_path: str, content: str, *, turn_id: str | None = None
    ) -> dict[str, Any]:
        """Request creation of a brand-new file as a pending confirmation.

        Phase 9 (Q-07/FR-012): this call performs no write and creates no
        parent directories — not even the workspace target's parents.  The
        filesystem is touched only by a later successful
        :meth:`confirm`, which revalidates target absence under the
        operation lock immediately before executing the atomic create
        primitive.
        """

        path: str | None = None
        try:
            # Gate before path normalization and any filesystem access (FR-035).
            self._require_enabled("create")
            path = normalize_relative_path(raw_path)
            proposed = validate_content(content)
            self.workspace.ensure()
            # Target-absence check: NOT_FOUND (missing target or missing
            # parent segment) is the normal request path; anything else
            # means something already exists there.
            with self._operation_lock:
                try:
                    self.workspace.capture_target(path)
                except ToolError as exc:
                    if exc.code == ErrorCode.NOT_FOUND:
                        pass  # absent: the expected case
                    elif exc.code == ErrorCode.FILE_TOO_LARGE:
                        # An existing oversized target still means "exists".
                        raise ToolError(ErrorCode.ALREADY_EXISTS, path=path) from exc
                    else:
                        raise  # parent-path/symlink/permission errors propagate
                else:
                    raise ToolError(ErrorCode.ALREADY_EXISTS, path=path)
            preview = build_create_preview(proposed)
            with self._operation_lock:
                session = self.sessions.current()
                token, action = self.store.create(
                    session=session,
                    operation="create",
                    path=path,
                    target=None,
                    proposed_bytes=proposed,
                    proposed_sha256=sha256_bytes(proposed),
                    preview=preview,
                    preview_digest=preview.digest,
                )
            view = self.store.view(token, action)
            self.record_view(view, session=session, turn_id=turn_id)
            return ok(
                "create",
                path,
                status="confirmation_required",
                confirmation_required=True,
                message=(
                    "Creating a file requires explicit confirmation. A preview of the complete proposed "
                    "content is available in the interface. Nothing has been created yet; do not claim "
                    "the file was created."
                ),
                verification={"target_absent": True},
            )
        except ToolError as exc:
            return self._error_result(exc, "create", path)
        except Exception:
            logger.exception("Unexpected create request failure for %s", path)
            return self._error_result(ToolError(ErrorCode.OPERATION_FAILED, path=path), "create", path)

    def update_request(
        self, raw_path: str, content: str, *, turn_id: str | None = None
    ) -> dict[str, Any]:
        path: str | None = None
        try:
            path = normalize_relative_path(raw_path)
            proposed = validate_content(content)
            old_bytes, target = self._capture(path)
            preview = build_preview(old_bytes, proposed)
            with self._operation_lock:
                session = self.sessions.current()
                token, action = self.store.create(
                    session=session,
                    operation="update",
                    path=path,
                    target=target,
                    old_bytes=old_bytes,
                    proposed_bytes=proposed,
                    proposed_sha256=sha256_bytes(proposed),
                    preview=preview,
                    preview_digest=preview.digest,
                )
            view = self.store.view(token, action)
            self.record_view(view, session=session, turn_id=turn_id)
            return ok(
                "update",
                path,
                status="confirmation_required",
                confirmation_required=True,
                message=(
                    "Replacing an existing file requires explicit confirmation. The entire existing file "
                    "will be replaced. A preview is available in the interface. Ask the user to confirm "
                    "there; do not claim the file was updated."
                ),
                verification={
                    "target_present": True,
                    "target_sha256": target.content_sha256,
                    "preview_digest": preview.digest,
                    "replace_entire_file": True,
                },
            )
        except ToolError as exc:
            return self._error_result(exc, "update", path)
        except Exception:
            logger.exception("Unexpected update request failure for %s", path)
            return self._error_result(ToolError(ErrorCode.OPERATION_FAILED, path=path), "update", path)

    def delete_request(self, raw_path: str, *, turn_id: str | None = None) -> dict[str, Any]:
        path: str | None = None
        try:
            # Gate before path normalization and any filesystem access (FR-035).
            self._require_enabled("delete")
            path = normalize_relative_path(raw_path)
            _old_bytes, target = self._capture(path)
            with self._operation_lock:
                session = self.sessions.current()
                token, action = self.store.create(
                    session=session,
                    operation="delete",
                    path=path,
                    target=target,
                    old_bytes=None,
                    proposed_bytes=None,
                    proposed_sha256=None,
                    preview=None,
                    preview_digest=None,
                )
            view = self.store.view(token, action)
            self.record_view(view, session=session, turn_id=turn_id)
            return ok(
                "delete",
                path,
                status="confirmation_required",
                confirmation_required=True,
                message=(
                    "Deleting a file requires explicit confirmation. The file is unchanged. Ask the user "
                    "to confirm in the interface; do not claim the file was deleted."
                ),
                verification={"target_present": True, "target_sha256": target.content_sha256},
            )
        except ToolError as exc:
            return self._error_result(exc, "delete", path)
        except Exception:
            logger.exception("Unexpected delete request failure for %s", path)
            return self._error_result(ToolError(ErrorCode.OPERATION_FAILED, path=path), "delete", path)

    # ------------------------------------------------------------------
    # Confirmation lifecycle
    # ------------------------------------------------------------------
    def get_confirmation(self, token: str) -> dict[str, Any]:
        try:
            session = self.sessions.current()
            action = self.store.get(token, session)
            view = self.store.view(token, action, state="pending")
            return view.as_dict(include_state=True)
        except ToolError as exc:
            return self._error_result(exc, "confirm")

    def confirm(self, token: str, decision: str = "confirm", preview_digest: str | None = None,
                path: str | None = None, operation: str | None = None) -> dict[str, Any]:
        if decision == "cancel":
            return self.cancel(token)
        try:
            session = self.sessions.current()
            # FR-035: settings are checked BEFORE the token is claimed, so a
            # disabled confirmation consumes nothing — the pending action
            # stays confirmable after the setting is re-enabled.  The
            # read-only lookup applies the same session/expiry/supersession
            # validation claim() would; claim() then re-checks atomically.
            action = self.store.get(token, session)
            self._require_enabled(action.operation)
            action = self.store.claim(
                token,
                session,
                path=path,
                operation=operation,
                preview_digest=preview_digest,
            )
        except ToolError as exc:
            return self._error_result(exc, "confirm")

        with self._operation_lock:
            if self.sessions.current() != action.session:
                outcome = self._error_result(
                    ToolError(ErrorCode.CONFIRMATION_INVALID, details={"reason": "session_rotated"}),
                    "confirm",
                    action.path,
                )
                self.store.complete(action, "failed", outcome)
                return outcome
            try:
                if action.operation == "create":
                    if action.proposed_bytes is None or action.proposed_sha256 is None:
                        raise ToolError(ErrorCode.OPERATION_FAILED, path=action.path)
                    if (
                        sha256_bytes(action.proposed_bytes) != action.proposed_sha256
                        or (
                            action.preview is not None
                            and action.preview_digest != action.preview.digest
                        )
                    ):
                        raise ToolError(
                            ErrorCode.CONFIRMATION_INVALID,
                            path=action.path,
                            details={"reason": "content_digest_mismatch"},
                        )
                    # Target-absence revalidation under the operation lock,
                    # immediately before execution (FR-012): a target that
                    # appeared since the request returns already_exists and
                    # is never overwritten.  No parent directories exist
                    # yet; workspace.create makes them atomically.
                    try:
                        self.workspace.capture_target(action.path)
                    except ToolError as exc:
                        if exc.code == ErrorCode.NOT_FOUND:
                            pass  # absent — exactly what this action binds
                        elif exc.code == ErrorCode.FILE_TOO_LARGE:
                            raise ToolError(
                                ErrorCode.ALREADY_EXISTS, path=action.path
                            ) from exc
                        else:
                            raise  # symlink/dir/permission on the appeared target
                    else:
                        raise ToolError(ErrorCode.ALREADY_EXISTS, path=action.path)
                    size, written = self.workspace.create(action.path, action.proposed_bytes)
                    action.written_state = written
                    outcome = ok(
                        "create",
                        action.path,
                        size_bytes=size,
                        verification={
                            "read_back": True,
                            "bytes_match": True,
                            "inode_stable": True,
                        },
                    )
                elif action.operation == "update":
                    if action.proposed_bytes is None or action.old_bytes is None:
                        raise ToolError(ErrorCode.OPERATION_FAILED, path=action.path)
                    if (
                        action.proposed_sha256 != sha256_bytes(action.proposed_bytes)
                        or sha256_bytes(action.old_bytes) != action.target.content_sha256
                        or (
                            action.preview is not None
                            and action.preview_digest != action.preview.digest
                        )
                    ):
                        raise ToolError(
                            ErrorCode.CONFIRMATION_INVALID,
                            path=action.path,
                            details={"reason": "content_digest_mismatch"},
                        )
                    size, written = self.workspace.replace(
                        action.path,
                        action.proposed_bytes,
                        action.old_bytes,
                        action.target,
                    )
                    action.written_state = written
                    outcome = ok(
                        "update",
                        action.path,
                        size_bytes=size,
                        verification={
                            "read_back": True,
                            "bytes_match": True,
                            "inode_stable": True,
                            "previous_sha256": sha256_bytes(action.old_bytes),
                            "written_sha256": written.content_sha256,
                        },
                    )
                elif action.operation == "delete":
                    self.workspace.delete(action.path, action.target)
                    outcome = ok(
                        "delete",
                        action.path,
                        verification={"absent": True},
                    )
                else:
                    raise ToolError(ErrorCode.OPERATION_FAILED, path=action.path)
                self.store.complete(action, "done", outcome)
                return outcome
            except ToolError as exc:
                state = {
                    ErrorCode.VERIFICATION_FAILED: "failed",
                    ErrorCode.ROLLBACK_CONFLICT: "rollback_conflict",
                    ErrorCode.ROLLBACK_FAILED: "rollback_failed",
                    ErrorCode.STALE_TARGET: "stale_target",
                    ErrorCode.NOT_FOUND: "stale_target",
                }.get(exc.code, "failed")
                outcome = self._error_result(exc, action.operation, action.path)
                self.store.complete(action, state, outcome)
                return outcome
            except Exception:
                logger.exception("Unexpected confirmation failure for %s", action.path)
                outcome = self._error_result(
                    ToolError(ErrorCode.OPERATION_FAILED, path=action.path),
                    action.operation,
                    action.path,
                )
                self.store.complete(action, "failed", outcome)
                return outcome

    def cancel(self, token: str) -> dict[str, Any]:
        try:
            session = self.sessions.current()
            action = self.store.cancel(token, session)
            return {
                "ok": True,
                "operation": "cancel",
                "path": action.path,
                "status": "cancelled",
                "message": "No change was made.",
            }
        except ToolError as exc:
            return self._error_result(exc, "cancel")

    def pending_count(self) -> int:
        return self.store.pending_count(self.sessions.current())

    # Compatibility aliases for the request/confirmation vocabulary used by
    # the plan and tests.
    request_create = create_request
    request_update = update_request
    request_delete = delete_request
    confirm_action = confirm
    cancel_action = cancel
