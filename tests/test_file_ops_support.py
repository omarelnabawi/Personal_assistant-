"""Shared helpers for secure file-operation tests."""

from __future__ import annotations

import contextlib
import os
import sys
import tempfile
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from file_ops import fs  # noqa: E402
from file_ops.confirmations import ConfirmationStore  # noqa: E402
from file_ops.service import FileOperationsService  # noqa: E402
from file_ops.session import ConversationSessions  # noqa: E402
from file_ops.workspace import ManagedWorkspace  # noqa: E402


class FakeClock:
    def __init__(self, now: float = 1_000_000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


@contextlib.contextmanager
def temporary_workspace():
    with tempfile.TemporaryDirectory(prefix="file-ops-") as directory:
        root = Path(directory) / "assistant_files"
        workspace = ManagedWorkspace(root)
        workspace.ensure()
        yield root


@contextlib.contextmanager
def temporary_service(clock=None):
    with temporary_workspace() as root:
        store = ConfirmationStore(clock=clock) if clock is not None else ConfirmationStore()
        sessions = ConversationSessions()
        service = FileOperationsService(
            workspace=ManagedWorkspace(root), store=store, sessions=sessions
        )
        yield service, root, store, sessions


def make_symlink(path: Path, target: Path, *, directory: bool = False) -> None:
    """Create a symlink, or skip where Windows does not permit it.

    Windows needs Developer Mode or administrator rights.  CI has them, so
    there a refusal is a failure rather than a skip.
    """

    try:
        path.symlink_to(target, target_is_directory=directory)
    except OSError as exc:
        if getattr(exc, "winerror", None) != 1314 or os.environ.get("CI"):
            raise
        raise unittest_skip("Windows does not allow this user to create symlinks") from exc


def make_dir_link(path: Path, target: Path) -> None:
    """Link to a directory: a junction on Windows (no rights needed)."""

    if fs.IS_WINDOWS:
        import _winapi

        _winapi.CreateJunction(str(target), str(path))
    else:
        path.symlink_to(target)


def make_fifo(path: Path) -> None:
    if not hasattr(os, "mkfifo"):
        raise unittest_skip("FIFO unsupported")
    os.mkfifo(path)


def unittest_skip(reason: str):
    import unittest

    return unittest.SkipTest(reason)
