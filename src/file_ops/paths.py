"""Pure path and content validation for the managed workspace."""

from __future__ import annotations

import hashlib
import sys
import unicodedata
from pathlib import PurePosixPath

from .errors import ErrorCode, ToolError

ALLOWED_EXTENSIONS = frozenset({".txt", ".md", ".json", ".csv"})
MAX_FILE_BYTES = 200_000
MAX_PATH_BYTES = 1024
MAX_SEGMENT_BYTES = 255

_RESERVED_NAMES = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}

# Windows cannot store these in a name, and "a.txt:b.txt" would silently
# address a hidden alternate data stream of "a.txt".
_WINDOWS_FORBIDDEN_CHARS = frozenset('<>:"|?*')


def _invalid(path: str | None, message: str | None = None) -> ToolError:
    return ToolError(ErrorCode.INVALID_PATH, path=path, message=message)


def _has_control_or_format(value: str) -> bool:
    for char in value:
        category = unicodedata.category(char)
        if category in {"Cc", "Cf"}:
            return True
    return False


def normalize_relative_path(raw: object) -> str:
    """Validate and normalize a workspace-relative POSIX path.

    Raises :class:`ToolError` with a stable code.  This function never touches
    the filesystem.
    """

    if not isinstance(raw, str):
        raise _invalid(None, "The path must be a string.")

    path = raw
    if not path:
        raise _invalid(raw, "The path cannot be empty.")

    if "\x00" in path or _has_control_or_format(path):
        raise _invalid(raw, "The path contains a control or format character.")
    if "\\" in path:
        raise _invalid(raw, "Use forward slashes, not backslashes.")
    if path.startswith("/") or path.startswith("//"):
        raise _invalid(raw, "Absolute paths are not allowed.")
    if len(path) >= 3 and path[1] == ":" and path[0].isalpha():
        raise _invalid(raw, "Drive-letter paths are not allowed.")
    if path.startswith("\\\\") or path.startswith("//"):
        raise _invalid(raw, "UNC paths are not allowed.")

    if sys.platform == "win32" and not _WINDOWS_FORBIDDEN_CHARS.isdisjoint(path):
        raise _invalid(raw, "The path contains a character Windows does not allow.")

    try:
        encoded = path.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise _invalid(raw, "The path is not valid UTF-8.") from exc
    if len(encoded) > MAX_PATH_BYTES:
        raise _invalid(raw, "The path is too long.")

    if path != unicodedata.normalize("NFC", path):
        raise _invalid(raw, "The path must use NFC Unicode normalization.")

    segments = path.split("/")
    for segment in segments:
        if segment in {"", ".", ".."}:
            if segment == "..":
                raise ToolError(
                    ErrorCode.OUTSIDE_WORKSPACE,
                    path=raw,
                    message="The path cannot leave the assistant workspace.",
                )
            raise _invalid(raw, "The path has an empty or '.' segment.")
        if len(segment.encode("utf-8")) > MAX_SEGMENT_BYTES:
            raise _invalid(raw, "A path segment is too long.")
        if segment.endswith(" ") or segment.endswith("."):
            raise _invalid(raw, "Path segments cannot end with a space or dot.")
        base = segment.split(".", 1)[0].upper()
        if base in _RESERVED_NAMES:
            raise _invalid(raw, "That path uses a reserved device name.")

    suffix = PurePosixPath(path).suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise ToolError(
            ErrorCode.UNSUPPORTED_TYPE,
            path=raw,
            details={"allowed": sorted(ALLOWED_EXTENSIONS)},
        )

    return path


def split_path(path: str) -> tuple[list[str], str]:
    parts = path.split("/")
    return parts[:-1], parts[-1]


# Compatibility alias for callers that think in terms of validation rather
# than normalization.
validate_path = normalize_relative_path


def validate_content(content: object) -> bytes:
    """Return strict UTF-8 bytes for *content* or raise a structured error."""

    if not isinstance(content, str):
        raise ToolError(ErrorCode.INVALID_CONTENT, message="The file content must be a string.")
    if "\x00" in content:
        raise ToolError(ErrorCode.INVALID_CONTENT, message="The file content contains a NUL byte.")
    try:
        data = content.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ToolError(
            ErrorCode.INVALID_CONTENT,
            message="The file content contains invalid Unicode surrogates.",
        ) from exc
    if len(data) > MAX_FILE_BYTES:
        raise ToolError(
            ErrorCode.FILE_TOO_LARGE,
            details={"limit_bytes": MAX_FILE_BYTES, "size_bytes": len(data)},
        )
    return data


def decode_content(data: bytes, path: str | None = None) -> str:
    if b"\x00" in data:
        raise ToolError(ErrorCode.INVALID_CONTENT, path=path, message="The file contains binary NUL bytes.")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ToolError(
            ErrorCode.INVALID_CONTENT,
            path=path,
            message="The file is not valid UTF-8 text.",
        ) from exc


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
