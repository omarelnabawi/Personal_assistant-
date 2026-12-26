"""Directory-anchored filesystem primitives used by the managed workspace.

Every function takes the descriptor of an already opened directory and one
entry name, and never follows a link.  On POSIX they are the matching ``os``
calls.  On Windows, where ``os`` has no ``dir_fd``, :mod:`file_ops.windows_fs`
provides the same behaviour through the native API.
"""

from __future__ import annotations

import os
import sys

IS_WINDOWS = sys.platform == "win32"

if IS_WINDOWS:
    from .windows_fs import (
        link,
        lstat,
        mkdir,
        open_dir,
        open_file,
        open_root,
        rename,
        unlink,
        unsupported_reason,
    )
else:
    _CLOEXEC = getattr(os, "O_CLOEXEC", 0)
    _NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
    _DIRECTORY = getattr(os, "O_DIRECTORY", 0)

    def unsupported_reason() -> str | None:
        """Return why this platform cannot anchor operations, or ``None``."""

        if not isinstance(getattr(os, "O_NOFOLLOW", None), int) or not isinstance(
            getattr(os, "O_DIRECTORY", None), int
        ):
            return "missing_open_flags"
        supports_dir_fd = getattr(os, "supports_dir_fd", set())
        if supports_dir_fd and os.open not in supports_dir_fd:
            return "dir_fd_not_supported"
        return None

    def open_root(path: str) -> int:
        return os.open(path, os.O_RDONLY | _DIRECTORY | _CLOEXEC | _NOFOLLOW)

    def open_dir(name: str, *, dir_fd: int) -> int:
        return os.open(name, os.O_RDONLY | _DIRECTORY | _CLOEXEC | _NOFOLLOW, dir_fd=dir_fd)

    def open_file(name: str, flags: int, mode: int = 0o600, *, dir_fd: int) -> int:
        return os.open(name, flags | _CLOEXEC | _NOFOLLOW, mode, dir_fd=dir_fd)

    def lstat(name: str, *, dir_fd: int) -> os.stat_result:
        return os.stat(name, dir_fd=dir_fd, follow_symlinks=False)

    def mkdir(name: str, *, dir_fd: int) -> None:
        os.mkdir(name, mode=0o700, dir_fd=dir_fd)

    def link(source: str, target: str, *, dir_fd: int) -> None:
        """Create *target* for *source*; fail if *target* already exists."""

        os.link(source, target, src_dir_fd=dir_fd, dst_dir_fd=dir_fd, follow_symlinks=False)

    def rename(source: str, target: str, *, dir_fd: int) -> None:
        """Atomically replace *target* with *source*."""

        os.rename(source, target, src_dir_fd=dir_fd, dst_dir_fd=dir_fd)

    def unlink(name: str, *, dir_fd: int, ignore_readonly: bool = False) -> None:
        """Remove *name*.  ``ignore_readonly`` only matters on Windows."""

        os.unlink(name, dir_fd=dir_fd)


__all__ = [
    "IS_WINDOWS",
    "link",
    "lstat",
    "mkdir",
    "open_dir",
    "open_file",
    "open_root",
    "rename",
    "unlink",
    "unsupported_reason",
]
