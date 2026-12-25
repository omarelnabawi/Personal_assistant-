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


def make_symlink(path: Path, target: Path) -> None:
    path.symlink_to(target)


def make_fifo(path: Path) -> None:
    if not hasattr(os, "mkfifo"):
        raise unittest_skip("FIFO unsupported")
    os.mkfifo(path)


def unittest_skip(reason: str):
    import unittest

    return unittest.SkipTest(reason)
