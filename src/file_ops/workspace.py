"""Secure filesystem primitives anchored at the managed workspace."""

from __future__ import annotations

import errno
import os
import secrets
import stat
import time
from dataclasses import dataclass
from pathlib import Path

from .errors import ErrorCode, ToolError
from .paths import (
    MAX_FILE_BYTES,
    decode_content,
    normalize_relative_path,
    sha256_bytes,
    split_path,
)

DEFAULT_WORKSPACE = Path(__file__).resolve().parent.parent / "data" / "assistant_files"


def _mismatch_reason(written: "WrittenState", observed: "TargetIdentity") -> str:
    """Return the stable rollback-conflict reason for a changed target."""

    if observed.st_dev != written.st_dev or observed.st_ino != written.st_ino:
        return "inode_changed"
    if (
        observed.st_size != written.st_size
        or observed.content_sha256 != written.content_sha256
    ):
        return "content_changed"
    return "state_changed"


def _read_error_reason(code: ErrorCode) -> str:
    if code == ErrorCode.NOT_FOUND:
        return "target_missing"
    if code in {ErrorCode.SYMLINK_VIOLATION, ErrorCode.NOT_A_REGULAR_FILE}:
        return "target_type_changed"
    return "state_changed"


@dataclass(frozen=True)
class TargetIdentity:
    st_dev: int
    st_ino: int
    st_size: int
    st_mtime_ns: int
    st_mode: int
    content_sha256: str
    path: str = ""
    file_type: str = "regular"

    def same_file_state(self, other: "TargetIdentity") -> bool:
        return (
            self.st_dev == other.st_dev
            and self.st_ino == other.st_ino
            and self.st_size == other.st_size
            and self.st_mode == other.st_mode
            and self.st_mtime_ns == other.st_mtime_ns
            and self.content_sha256 == other.content_sha256
        )


@dataclass(frozen=True)
class WrittenState:
    st_dev: int
    st_ino: int
    st_size: int
    st_mtime_ns: int
    st_mode: int
    content_sha256: str
    captured_at: float = 0.0


def _errno_error(exc: OSError, operation: str, path: str | None) -> ToolError:
    code = ErrorCode.OPERATION_FAILED
    details: dict = {"reason": getattr(exc, "strerror", None) or "os_error"}
    if exc.errno in {errno.EACCES, errno.EPERM}:
        code = ErrorCode.PERMISSION_DENIED
    elif exc.errno in {errno.ENOENT}:
        code = ErrorCode.NOT_FOUND
    elif exc.errno in {errno.EEXIST}:
        code = ErrorCode.ALREADY_EXISTS
    elif exc.errno in {errno.ELOOP}:
        code = ErrorCode.SYMLINK_VIOLATION
    elif exc.errno in {errno.ENOTDIR, errno.EISDIR}:
        code = ErrorCode.NOT_A_REGULAR_FILE
    elif exc.errno in {errno.ENOSPC, errno.EDQUOT}:
        code = ErrorCode.OPERATION_FAILED
        details = {"reason": "no_space"}
    elif exc.errno in {errno.ENOTSUP, errno.EOPNOTSUPP}:
        code = ErrorCode.UNSUPPORTED_PLATFORM
    return ToolError(code, path=path, details=details, operation=operation)


class ManagedWorkspace:
    """All file access goes through directory file descriptors."""

    def __init__(
        self,
        root: str | Path | None = None,
        root_path: str | Path | None = None,
    ) -> None:
        selected = root if root is not None else root_path
        self.root = Path(selected) if selected is not None else DEFAULT_WORKSPACE

    @property
    def root_path(self) -> Path:
        return self.root

    @property
    def resolved_path(self) -> Path:
        return self.root.resolve(strict=False)

    # ------------------------------------------------------------------
    # Workspace lifecycle
    # ------------------------------------------------------------------
    def _reject_symlinked_ancestors(self) -> None:
        """Reject a workspace reached through any symlinked parent.

        The workspace itself is checked separately.  Checking existing
        ancestors prevents ``mkdir(parents=True)`` from creating the managed
        directory through a symlink that points outside the project.
        """

        probe = self.root.parent
        while not probe.exists():
            parent = probe.parent
            if parent == probe:
                break
            probe = parent
        for candidate in (probe, *probe.parents):
            try:
                st = os.lstat(candidate)
            except FileNotFoundError:
                continue
            except OSError as exc:
                raise ToolError(
                    ErrorCode.WORKSPACE_UNAVAILABLE,
                    path=None,
                    details={"reason": "parent_unreadable"},
                ) from exc
            if stat.S_ISLNK(st.st_mode):
                raise ToolError(
                    ErrorCode.WORKSPACE_UNAVAILABLE,
                    path=None,
                    details={"reason": "symlinked_parent"},
                )

    def ensure(self) -> Path:
        # Secure operations are anchored with dir_fd and O_NOFOLLOW.  Never
        # fall back to path-based access when the platform cannot provide them.
        if not isinstance(getattr(os, "O_NOFOLLOW", None), int) or not isinstance(
            getattr(os, "O_DIRECTORY", None), int
        ):
            raise ToolError(
                ErrorCode.UNSUPPORTED_PLATFORM,
                path=None,
                details={"reason": "missing_open_flags"},
            )
        supports_dir_fd = getattr(os, "supports_dir_fd", set())
        if supports_dir_fd and os.open not in supports_dir_fd:
            raise ToolError(
                ErrorCode.UNSUPPORTED_PLATFORM,
                path=None,
                details={"reason": "dir_fd_not_supported"},
            )
        self._reject_symlinked_ancestors()
        if not self.root.exists():
            try:
                self.root.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                raise ToolError(
                    ErrorCode.WORKSPACE_UNAVAILABLE,
                    path=None,
                    details={"reason": "create_failed"},
                ) from exc
        try:
            st = self.root.lstat()
        except OSError as exc:
            raise ToolError(ErrorCode.WORKSPACE_UNAVAILABLE, path=None) from exc
        if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
            raise ToolError(
                ErrorCode.WORKSPACE_UNAVAILABLE,
                path=None,
                details={"reason": "not_a_real_directory"},
            )
        if not os.access(str(self.root), os.W_OK | os.X_OK):
            raise ToolError(
                ErrorCode.WORKSPACE_UNAVAILABLE,
                path=None,
                details={"reason": "not_writable"},
            )
        try:
            fd = os.open(str(self.root), os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_CLOEXEC", 0))
        except OSError as exc:
            raise ToolError(ErrorCode.WORKSPACE_UNAVAILABLE, path=None) from exc
        except (TypeError, NotImplementedError, AttributeError) as exc:
            raise ToolError(
                ErrorCode.UNSUPPORTED_PLATFORM,
                path=None,
                details={"reason": "dir_fd_not_supported"},
            ) from exc
        try:
            root_st = os.fstat(fd)
            if not stat.S_ISDIR(root_st.st_mode):
                raise ToolError(ErrorCode.WORKSPACE_UNAVAILABLE, path=None)
        finally:
            os.close(fd)
        return self.root

    def _open_root(self) -> int:
        self.ensure()
        flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_CLOEXEC", 0)
        flags |= getattr(os, "O_NOFOLLOW", 0)
        try:
            return os.open(str(self.root), flags)
        except OSError as exc:
            raise ToolError(ErrorCode.WORKSPACE_UNAVAILABLE, path=None) from exc
        except (TypeError, NotImplementedError, AttributeError) as exc:
            raise ToolError(
                ErrorCode.UNSUPPORTED_PLATFORM,
                path=None,
                details={"reason": "dir_fd_not_supported"},
            ) from exc

    # ------------------------------------------------------------------
    # Directory walking
    # ------------------------------------------------------------------
    def _open_parents(self, parents: list[str], create: bool = False) -> int:
        fd = self._open_root()
        try:
            for segment in parents:
                try:
                    segment_st = os.stat(segment, dir_fd=fd, follow_symlinks=False)
                except FileNotFoundError:
                    segment_st = None
                except OSError as exc:
                    raise _errno_error(exc, "open", None) from exc
                except (TypeError, NotImplementedError, AttributeError) as exc:
                    raise ToolError(
                        ErrorCode.UNSUPPORTED_PLATFORM,
                        details={"reason": "dir_fd_not_supported"},
                    ) from exc
                if segment_st is not None:
                    if stat.S_ISLNK(segment_st.st_mode):
                        raise ToolError(ErrorCode.SYMLINK_VIOLATION)
                    if not stat.S_ISDIR(segment_st.st_mode):
                        raise ToolError(ErrorCode.NOT_A_REGULAR_FILE)
                try:
                    child = os.open(
                        segment,
                        os.O_RDONLY
                        | getattr(os, "O_DIRECTORY", 0)
                        | getattr(os, "O_CLOEXEC", 0)
                        | getattr(os, "O_NOFOLLOW", 0),
                        dir_fd=fd,
                    )
                except FileNotFoundError:
                    if not create:
                        raise ToolError(ErrorCode.NOT_FOUND)
                    try:
                        os.mkdir(segment, mode=0o700, dir_fd=fd)
                    except FileExistsError:
                        pass
                    except OSError as exc:
                        raise _errno_error(exc, "create", None) from exc
                    except (TypeError, NotImplementedError, AttributeError) as exc:
                        raise ToolError(
                            ErrorCode.UNSUPPORTED_PLATFORM,
                            details={"reason": "dir_fd_not_supported"},
                        ) from exc
                    try:
                        child = os.open(
                            segment,
                            os.O_RDONLY
                            | getattr(os, "O_DIRECTORY", 0)
                            | getattr(os, "O_CLOEXEC", 0)
                            | getattr(os, "O_NOFOLLOW", 0),
                            dir_fd=fd,
                        )
                    except OSError as exc:
                        if exc.errno == errno.ELOOP:
                            raise ToolError(ErrorCode.SYMLINK_VIOLATION) from exc
                        if exc.errno == errno.ENOTDIR:
                            raise ToolError(ErrorCode.NOT_A_REGULAR_FILE) from exc
                        raise _errno_error(exc, "create", None) from exc
                    except (TypeError, NotImplementedError, AttributeError) as exc:
                        raise ToolError(
                            ErrorCode.UNSUPPORTED_PLATFORM,
                            details={"reason": "dir_fd_not_supported"},
                        ) from exc
                except OSError as exc:
                    if exc.errno == errno.ELOOP:
                        raise ToolError(ErrorCode.SYMLINK_VIOLATION) from exc
                    if exc.errno in {errno.ENOTDIR}:
                        raise ToolError(ErrorCode.NOT_A_REGULAR_FILE) from exc
                    raise _errno_error(exc, "open", None) from exc
                except (TypeError, NotImplementedError, AttributeError) as exc:
                    raise ToolError(
                        ErrorCode.UNSUPPORTED_PLATFORM,
                        details={"reason": "dir_fd_not_supported"},
                    ) from exc
                os.close(fd)
                fd = child
            return fd
        except Exception:
            os.close(fd)
            raise

    @staticmethod
    def _lstat_at(fd: int, name: str) -> os.stat_result:
        try:
            return os.stat(name, dir_fd=fd, follow_symlinks=False)
        except (TypeError, NotImplementedError, AttributeError) as exc:
            raise ToolError(
                ErrorCode.UNSUPPORTED_PLATFORM,
                details={"reason": "dir_fd_not_supported"},
            ) from exc

    @staticmethod
    def _fsync_dir(fd: int) -> None:
        try:
            os.fsync(fd)
        except OSError as exc:
            if exc.errno not in {errno.EINVAL, errno.ENOTSUP, errno.EOPNOTSUPP}:
                raise

    def _identity(self, st: os.stat_result, data: bytes, path: str = "") -> TargetIdentity:
        return TargetIdentity(
            st_dev=st.st_dev,
            st_ino=st.st_ino,
            st_size=st.st_size,
            st_mtime_ns=st.st_mtime_ns,
            st_mode=st.st_mode,
            content_sha256=sha256_bytes(data),
            path=path,
            file_type="regular",
        )

    def _written_state(self, st: os.stat_result, data: bytes) -> WrittenState:
        return WrittenState(
            st_dev=st.st_dev,
            st_ino=st.st_ino,
            st_size=st.st_size,
            st_mtime_ns=st.st_mtime_ns,
            st_mode=st.st_mode,
            content_sha256=sha256_bytes(data),
            captured_at=time.monotonic(),
        )

    def _read_regular(self, fd: int, name: str, path: str | None = None) -> tuple[bytes, TargetIdentity]:
        try:
            st = self._lstat_at(fd, name)
        except FileNotFoundError as exc:
            raise ToolError(ErrorCode.NOT_FOUND, path=path) from exc
        except OSError as exc:
            raise _errno_error(exc, "read", path) from exc
        if stat.S_ISLNK(st.st_mode):
            raise ToolError(ErrorCode.SYMLINK_VIOLATION, path=path)
        if not stat.S_ISREG(st.st_mode):
            raise ToolError(ErrorCode.NOT_A_REGULAR_FILE, path=path)
        flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
        try:
            entry_fd = os.open(name, flags, dir_fd=fd)
        except OSError as exc:
            if exc.errno == errno.ELOOP:
                raise ToolError(ErrorCode.SYMLINK_VIOLATION, path=path) from exc
            raise _errno_error(exc, "read", path) from exc
        except (TypeError, NotImplementedError, AttributeError) as exc:
            raise ToolError(
                ErrorCode.UNSUPPORTED_PLATFORM,
                path=path,
                details={"reason": "dir_fd_not_supported"},
            ) from exc
        try:
            fst = os.fstat(entry_fd)
            if not stat.S_ISREG(fst.st_mode):
                raise ToolError(ErrorCode.NOT_A_REGULAR_FILE, path=path)
            if (fst.st_dev, fst.st_ino) != (st.st_dev, st.st_ino):
                raise ToolError(
                    ErrorCode.STALE_TARGET,
                    path=path,
                    details={"reason": "inode_changed"},
                )
            chunks: list[bytes] = []
            total = 0
            while True:
                chunk = os.read(entry_fd, 64 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_FILE_BYTES:
                    raise ToolError(
                        ErrorCode.FILE_TOO_LARGE,
                        path=path,
                        details={"limit_bytes": MAX_FILE_BYTES},
                    )
                chunks.append(chunk)
            data = b"".join(chunks)
            final = os.fstat(entry_fd)
            if (
                (final.st_dev, final.st_ino) != (fst.st_dev, fst.st_ino)
                or final.st_size != len(data)
                or final.st_mtime_ns != fst.st_mtime_ns
                or stat.S_IMODE(final.st_mode) != stat.S_IMODE(fst.st_mode)
            ):
                raise ToolError(
                    ErrorCode.STALE_TARGET,
                    path=path,
                    details={"reason": "state_changed_during_read"},
                )
            decode_content(data, path)
            return data, self._identity(final, data, path or "")
        except Exception:
            raise
        finally:
            os.close(entry_fd)

    # ------------------------------------------------------------------
    # Public operations
    # ------------------------------------------------------------------
    def read(self, raw_path: str) -> tuple[str, int, TargetIdentity]:
        path = normalize_relative_path(raw_path)
        parents, name = split_path(path)
        fd = self._open_parents(parents)
        try:
            data, identity = self._read_regular(fd, name, path)
            return decode_content(data, path), len(data), identity
        finally:
            os.close(fd)

    def capture_target(self, raw_path: str) -> tuple[bytes, TargetIdentity]:
        path = normalize_relative_path(raw_path)
        parents, name = split_path(path)
        fd = self._open_parents(parents)
        try:
            return self._read_regular(fd, name, path)
        finally:
            os.close(fd)

    def _write_temp(self, fd: int, data: bytes, mode: int | None = None) -> tuple[str, WrittenState]:
        if len(data) > MAX_FILE_BYTES:
            raise ToolError(
                ErrorCode.FILE_TOO_LARGE,
                details={"limit_bytes": MAX_FILE_BYTES},
            )
        temp_name = f".tmp-{secrets.token_hex(16)}"
        flags = (
            os.O_CREAT
            | os.O_EXCL
            | os.O_WRONLY
            | getattr(os, "O_CLOEXEC", 0)
            | getattr(os, "O_NOFOLLOW", 0)
        )
        try:
            tmp_fd = os.open(temp_name, flags, 0o600, dir_fd=fd)
        except OSError as exc:
            raise _errno_error(exc, "write", None) from exc
        except (TypeError, NotImplementedError, AttributeError) as exc:
            raise ToolError(
                ErrorCode.UNSUPPORTED_PLATFORM,
                details={"reason": "dir_fd_not_supported"},
            ) from exc
        try:
            if mode is not None:
                try:
                    os.fchmod(tmp_fd, stat.S_IMODE(mode))
                except (AttributeError, TypeError, NotImplementedError) as exc:
                    raise ToolError(
                        ErrorCode.UNSUPPORTED_PLATFORM,
                        details={"reason": "fchmod_not_supported"},
                    ) from exc
            offset = 0
            while offset < len(data):
                written = os.write(tmp_fd, data[offset:])
                if written <= 0:
                    raise OSError(errno.EIO, "short write")
                offset += written
            os.fsync(tmp_fd)
            fst = os.fstat(tmp_fd)
            return temp_name, self._written_state(fst, data)
        except OSError as exc:
            try:
                os.unlink(temp_name, dir_fd=fd)
            except OSError:
                pass
            raise _errno_error(exc, "write", None) from exc
        except Exception:
            try:
                os.unlink(temp_name, dir_fd=fd)
            except OSError:
                pass
            raise
        finally:
            os.close(tmp_fd)

    def _verify_written(
        self,
        fd: int,
        name: str,
        data: bytes,
        written: WrittenState,
        path: str,
    ) -> None:
        try:
            st = self._lstat_at(fd, name)
        except FileNotFoundError as exc:
            raise ToolError(
                ErrorCode.VERIFICATION_FAILED,
                path=path,
                details={
                    "reason": "target_missing",
                    "rolled_back": False,
                    "rollback_code": "rollback_conflict",
                    "expected_written_sha256": written.content_sha256,
                },
            ) from exc
        if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode):
            raise ToolError(
                ErrorCode.VERIFICATION_FAILED,
                path=path,
                details={
                    "reason": "target_type_changed",
                    "rolled_back": False,
                    "rollback_code": "rollback_conflict",
                    "expected_written_sha256": written.content_sha256,
                },
            )
        try:
            observed_bytes, observed = self._read_regular(fd, name, path)
        except ToolError:
            raise
        if (
            observed.st_dev != written.st_dev
            or observed.st_ino != written.st_ino
            or observed.st_size != written.st_size
            or observed.st_mode != written.st_mode
            or observed.st_mtime_ns != written.st_mtime_ns
            or observed.content_sha256 != written.content_sha256
            or observed_bytes != data
        ):
            raise ToolError(
                ErrorCode.VERIFICATION_FAILED,
                path=path,
                details={
                    "reason": _mismatch_reason(written, observed),
                    "rolled_back": False,
                    "rollback_code": "rollback_conflict",
                    "expected_written_sha256": written.content_sha256,
                    "observed_sha256": observed.content_sha256,
                },
            )

    def _cleanup_created(self, fd: int, name: str, written: WrittenState, path: str) -> None:
        try:
            st = self._lstat_at(fd, name)
        except FileNotFoundError as exc:
            raise ToolError(
                ErrorCode.ROLLBACK_CONFLICT,
                path=path,
                details={
                    "reason": "target_missing",
                    "rolled_back": False,
                    "rollback_code": "rollback_conflict",
                    "expected_written_sha256": written.content_sha256,
                },
            ) from exc
        if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode):
            raise ToolError(
                ErrorCode.ROLLBACK_CONFLICT,
                path=path,
                details={
                    "reason": "target_type_changed",
                    "rolled_back": False,
                    "rollback_code": "rollback_conflict",
                    "expected_written_sha256": written.content_sha256,
                },
            )
        try:
            observed_bytes, observed = self._read_regular(fd, name, path)
        except ToolError as exc:
            raise ToolError(
                ErrorCode.ROLLBACK_CONFLICT,
                path=path,
                details={
                    "reason": _read_error_reason(exc.code),
                    "rolled_back": False,
                    "rollback_code": "rollback_conflict",
                    "observed_error": exc.code.value,
                    "expected_written_sha256": written.content_sha256,
                },
            ) from exc
        expected = TargetIdentity(
            written.st_dev,
            written.st_ino,
            written.st_size,
            written.st_mtime_ns,
            written.st_mode,
            written.content_sha256,
        )
        if not observed.same_file_state(expected):
            raise ToolError(
                ErrorCode.ROLLBACK_CONFLICT,
                path=path,
                details={
                    "reason": _mismatch_reason(written, observed),
                    "rolled_back": False,
                    "rollback_code": "rollback_conflict",
                    "expected_written_sha256": written.content_sha256,
                    "observed_sha256": observed.content_sha256,
                },
            )
        try:
            os.unlink(name, dir_fd=fd)
            self._fsync_dir(fd)
            try:
                self._lstat_at(fd, name)
            except FileNotFoundError:
                raise ToolError(
                    ErrorCode.VERIFICATION_FAILED,
                    path=path,
                    details={
                        "reason": "create_failed_cleaned",
                        "rolled_back": True,
                        "rollback_code": "cleaned_created_target",
                    },
                )
            raise ToolError(
                ErrorCode.ROLLBACK_FAILED,
                path=path,
                details={
                    "reason": "target_still_present",
                    "rolled_back": False,
                    "rollback_code": "rollback_failed",
                    "expected_written_sha256": written.content_sha256,
                },
            )
        except ToolError:
            raise
        except OSError as exc:
            raise ToolError(
                ErrorCode.ROLLBACK_FAILED,
                path=path,
                details={
                    "reason": "unlink_failed",
                    "rolled_back": False,
                    "rollback_code": "rollback_failed",
                    "expected_written_sha256": written.content_sha256,
                },
            ) from exc

    def create(self, raw_path: str, data: bytes) -> tuple[int, WrittenState]:
        path = normalize_relative_path(raw_path)
        parents, name = split_path(path)
        fd = self._open_parents(parents, create=True)
        try:
            # Reject symlinks/folders explicitly instead of reporting a
            # generic link EEXIST race.  os.link below remains the authoritative
            # no-overwrite check.
            try:
                existing = self._lstat_at(fd, name)
            except FileNotFoundError:
                existing = None
            if existing is not None:
                if stat.S_ISLNK(existing.st_mode):
                    raise ToolError(ErrorCode.SYMLINK_VIOLATION, path=path)
                if not stat.S_ISREG(existing.st_mode):
                    raise ToolError(ErrorCode.NOT_A_REGULAR_FILE, path=path)
                raise ToolError(ErrorCode.ALREADY_EXISTS, path=path)
            temp_name, written = self._write_temp(fd, data)
            try:
                try:
                    os.link(temp_name, name, src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False)
                except FileExistsError as exc:
                    # A target appeared after the pre-check.  Classify the
                    # current entry without ever following it.
                    try:
                        raced = self._lstat_at(fd, name)
                    except FileNotFoundError:
                        raise ToolError(ErrorCode.ALREADY_EXISTS, path=path) from exc
                    if stat.S_ISLNK(raced.st_mode):
                        raise ToolError(ErrorCode.SYMLINK_VIOLATION, path=path) from exc
                    if not stat.S_ISREG(raced.st_mode):
                        raise ToolError(ErrorCode.NOT_A_REGULAR_FILE, path=path) from exc
                    raise ToolError(ErrorCode.ALREADY_EXISTS, path=path) from exc
                except OSError as exc:
                    raise _errno_error(exc, "create", path) from exc
                except (TypeError, NotImplementedError, AttributeError) as exc:
                    raise ToolError(
                        ErrorCode.UNSUPPORTED_PLATFORM,
                        path=path,
                        details={"reason": "link_not_supported"},
                    ) from exc
                finally:
                    try:
                        os.unlink(temp_name, dir_fd=fd)
                    except OSError:
                        pass
                try:
                    self._fsync_dir(fd)
                except OSError:
                    # The link was created but durability could not be
                    # confirmed.  Remove it only if it is still our exact
                    # created state; otherwise preserve external content.
                    self._cleanup_created(fd, name, written, path)
                try:
                    self._verify_written(fd, name, data, written, path)
                except ToolError:
                    self._cleanup_created(fd, name, written, path)
                return len(data), written
            finally:
                pass
        finally:
            os.close(fd)

    def _restore_guarded(
        self,
        fd: int,
        name: str,
        written: WrittenState,
        old_bytes: bytes,
        path: str,
    ) -> None:
        try:
            st = self._lstat_at(fd, name)
        except FileNotFoundError as exc:
            raise ToolError(
                ErrorCode.ROLLBACK_CONFLICT,
                path=path,
                details={
                    "reason": "target_missing",
                    "rolled_back": False,
                    "rollback_code": "rollback_conflict",
                    "expected_written_sha256": written.content_sha256,
                },
            ) from exc
        if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode):
            raise ToolError(
                ErrorCode.ROLLBACK_CONFLICT,
                path=path,
                details={
                    "reason": "target_type_changed",
                    "rolled_back": False,
                    "rollback_code": "rollback_conflict",
                    "expected_written_sha256": written.content_sha256,
                },
            )
        try:
            observed_bytes, observed = self._read_regular(fd, name, path)
        except ToolError as exc:
            raise ToolError(
                ErrorCode.ROLLBACK_CONFLICT,
                path=path,
                details={
                    "reason": _read_error_reason(exc.code),
                    "rolled_back": False,
                    "rollback_code": "rollback_conflict",
                    "observed_error": exc.code.value,
                    "expected_written_sha256": written.content_sha256,
                },
            ) from exc
        expected = TargetIdentity(
            written.st_dev,
            written.st_ino,
            written.st_size,
            written.st_mtime_ns,
            written.st_mode,
            written.content_sha256,
        )
        if not observed.same_file_state(expected):
            raise ToolError(
                ErrorCode.ROLLBACK_CONFLICT,
                path=path,
                details={
                    "reason": _mismatch_reason(written, observed),
                    "rolled_back": False,
                    "rollback_code": "rollback_conflict",
                    "expected_written_sha256": written.content_sha256,
                    "observed_sha256": observed.content_sha256,
                },
            )
        try:
            temp_name, _ = self._write_temp(fd, old_bytes, written.st_mode)
            try:
                # Re-check immediately before replacing the entry.  This
                # narrows the window in which an external writer could replace
                # the target; if it changed, preserve it and report conflict.
                try:
                    confirm_bytes, confirm_state = self._read_regular(fd, name, path)
                except ToolError as exc:
                    raise ToolError(
                        ErrorCode.ROLLBACK_CONFLICT,
                        path=path,
                        details={
                            "reason": _read_error_reason(exc.code),
                            "rolled_back": False,
                            "rollback_code": "rollback_conflict",
                            "observed_error": exc.code.value,
                            "expected_written_sha256": written.content_sha256,
                        },
                    ) from exc
                if confirm_bytes != observed_bytes or not confirm_state.same_file_state(expected):
                    raise ToolError(
                        ErrorCode.ROLLBACK_CONFLICT,
                        path=path,
                        details={
                            "reason": _mismatch_reason(written, confirm_state),
                            "rolled_back": False,
                            "rollback_code": "rollback_conflict",
                            "expected_written_sha256": written.content_sha256,
                            "observed_sha256": confirm_state.content_sha256,
                        },
                    )
                os.rename(temp_name, name, src_dir_fd=fd, dst_dir_fd=fd)
            finally:
                try:
                    os.unlink(temp_name, dir_fd=fd)
                except OSError:
                    pass
            self._fsync_dir(fd)
            restored_bytes, restored = self._read_regular(fd, name, path)
            if restored_bytes != old_bytes or restored.content_sha256 != sha256_bytes(old_bytes):
                raise ToolError(
                    ErrorCode.ROLLBACK_FAILED,
                    path=path,
                    details={
                        "reason": "restore_verify_failed",
                        "rolled_back": False,
                        "rollback_code": "rollback_failed",
                        "previous_sha256": sha256_bytes(old_bytes),
                    },
                )
            raise ToolError(
                ErrorCode.VERIFICATION_FAILED,
                path=path,
                details={
                    "reason": "post_write_verification_failed",
                    "rolled_back": True,
                    "rollback_code": "restored_previous_content",
                    "previous_sha256": sha256_bytes(old_bytes),
                },
            )
        except ToolError as exc:
            if exc.code in {
                ErrorCode.VERIFICATION_FAILED,
                ErrorCode.ROLLBACK_CONFLICT,
                ErrorCode.ROLLBACK_FAILED,
            }:
                raise
            raise ToolError(
                ErrorCode.ROLLBACK_FAILED,
                path=path,
                details={
                    "reason": (exc.details or {}).get("reason", "restore_failed"),
                    "rolled_back": False,
                    "rollback_code": exc.code.value,
                    "expected_written_sha256": written.content_sha256,
                },
            ) from exc
        except OSError as exc:
            raise ToolError(
                ErrorCode.ROLLBACK_FAILED,
                path=path,
                details={
                    "reason": "restore_failed",
                    "rolled_back": False,
                    "rollback_code": "operation_failed",
                    "expected_written_sha256": written.content_sha256,
                },
            ) from exc

    def replace(
        self,
        raw_path: str,
        data: bytes,
        old_bytes: bytes,
        expected: TargetIdentity,
    ) -> tuple[int, WrittenState]:
        path = normalize_relative_path(raw_path)
        parents, name = split_path(path)
        fd = self._open_parents(parents)
        try:
            current_bytes, current = self._read_regular(fd, name, path)
            if current_bytes != old_bytes or not current.same_file_state(expected):
                raise ToolError(
                    ErrorCode.STALE_TARGET,
                    path=path,
                    details={"reason": "content_hash_mismatch"},
                )
            temp_name, written = self._write_temp(fd, data, current.st_mode)
            try:
                # Revalidate immediately before the atomic replacement so an
                # external editor that saved during preview generation cannot
                # be overwritten without a stale-target response.
                latest_bytes, latest = self._read_regular(fd, name, path)
                if latest_bytes != old_bytes or not latest.same_file_state(expected):
                    raise ToolError(
                        ErrorCode.STALE_TARGET,
                        path=path,
                        details={"reason": "content_hash_mismatch"},
                    )
                try:
                    os.rename(temp_name, name, src_dir_fd=fd, dst_dir_fd=fd)
                except OSError as exc:
                    raise _errno_error(exc, "update", path) from exc
                except (TypeError, NotImplementedError, AttributeError) as exc:
                    raise ToolError(
                        ErrorCode.UNSUPPORTED_PLATFORM,
                        path=path,
                        details={"reason": "rename_not_supported"},
                    ) from exc
                finally:
                    try:
                        os.unlink(temp_name, dir_fd=fd)
                    except OSError:
                        pass
                try:
                    self._fsync_dir(fd)
                except OSError:
                    self._restore_guarded(fd, name, written, old_bytes, path)
                try:
                    self._verify_written(fd, name, data, written, path)
                except ToolError:
                    self._restore_guarded(fd, name, written, old_bytes, path)
                return len(data), written
            finally:
                pass
        finally:
            os.close(fd)

    def delete(self, raw_path: str, expected: TargetIdentity) -> None:
        path = normalize_relative_path(raw_path)
        parents, name = split_path(path)
        fd = self._open_parents(parents)
        try:
            data, current = self._read_regular(fd, name, path)
            if not current.same_file_state(expected):
                raise ToolError(
                    ErrorCode.STALE_TARGET,
                    path=path,
                    details={"reason": "content_hash_mismatch"},
                )
            # Revalidate immediately before unlinking; a concurrent external
            # replacement must not be deleted under the captured identity.
            latest_bytes, latest = self._read_regular(fd, name, path)
            if latest_bytes != data or not latest.same_file_state(current):
                raise ToolError(
                    ErrorCode.STALE_TARGET,
                    path=path,
                    details={"reason": "content_hash_mismatch"},
                )
            try:
                os.unlink(name, dir_fd=fd)
            except FileNotFoundError as exc:
                raise ToolError(ErrorCode.STALE_TARGET, path=path, details={"reason": "target_missing"}) from exc
            except OSError as exc:
                raise _errno_error(exc, "delete", path) from exc
            except (TypeError, NotImplementedError, AttributeError) as exc:
                raise ToolError(
                    ErrorCode.UNSUPPORTED_PLATFORM,
                    path=path,
                    details={"reason": "dir_fd_not_supported"},
                ) from exc
            try:
                self._lstat_at(fd, name)
            except FileNotFoundError:
                pass
            else:
                raise ToolError(
                    ErrorCode.VERIFICATION_FAILED,
                    path=path,
                    details={
                        "reason": "target_still_present",
                        "rolled_back": False,
                        "rollback_code": "rollback_failed",
                        "expected_sha256": expected.content_sha256,
                    },
                )
            self._fsync_dir(fd)
        finally:
            os.close(fd)
