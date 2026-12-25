"""Backend-generated, bounded previews for destructive updates."""

from __future__ import annotations

import difflib
import hashlib
import json
import unicodedata
from dataclasses import dataclass

from .paths import sha256_bytes

MAX_PREVIEW_BYTES = 16 * 1024
MAX_PREVIEW_LINES = 400
MAX_DIFF_INPUT_BYTES = 64 * 1024
MAX_DIFF_INPUT_LINES = 2_000
TRUNCATION_MARKER = "\n... [preview truncated; the entire file is still replaced] ...\n"


@dataclass(frozen=True)
class PreviewArtifact:
    kind: str
    text: str
    truncated: bool
    old_size_bytes: int | None
    new_size_bytes: int
    old_sha256: str | None
    new_sha256: str
    digest: str
    context_lines: int | None = 3
    replace_entire_file: bool = True

    def as_dict(self) -> dict:
        # Old-side metadata and diff context exist only for update previews;
        # create previews omit them entirely (data-model 7.1).
        data: dict = {
            "kind": self.kind,
            "text": self.text,
            "truncated": self.truncated,
        }
        if self.context_lines is not None:
            data["context_lines"] = self.context_lines
        if self.old_size_bytes is not None:
            data["old_size_bytes"] = self.old_size_bytes
        data["new_size_bytes"] = self.new_size_bytes
        if self.old_sha256 is not None:
            data["old_sha256"] = self.old_sha256
        data["new_sha256"] = self.new_sha256
        data["replace_entire_file"] = self.replace_entire_file
        data["digest"] = self.digest
        return data


def _bounded_excerpt(text: str, label: str) -> str:
    lines = text.splitlines()
    if len(lines) <= 30:
        return text
    first = lines[:20]
    last = lines[-10:]
    return "\n".join(
        [f"--- {label} (first 20 lines) ---", *first, "...", f"--- {label} (last 10 lines) ---", *last]
    )


def _cap_text(text: str) -> tuple[str, bool]:
    """Cap to 16 KiB / 400 lines, keeping the final marker as one line."""

    if (
        len(text.encode("utf-8")) <= MAX_PREVIEW_BYTES
        and len(text.splitlines()) <= MAX_PREVIEW_LINES
    ):
        return text, False
    marker = TRUNCATION_MARKER
    marker_bytes = len(marker.encode("utf-8"))
    budget = max(0, MAX_PREVIEW_BYTES - marker_bytes)
    lines = text.splitlines(keepends=True)
    kept: list[str] = []
    used = 0
    for line in lines:
        if len(kept) >= MAX_PREVIEW_LINES - 1:
            break
        line_bytes = len(line.encode("utf-8"))
        if used + line_bytes > budget:
            break
        kept.append(line)
        used += line_bytes
    body = "".join(kept)
    if body != text:
        body = body.rstrip("\n") + marker
        return body, True
    return text, False


def build_preview(old_bytes: bytes, new_bytes: bytes) -> PreviewArtifact:
    old_text = old_bytes.decode("utf-8")
    new_text = new_bytes.decode("utf-8")
    old_size = len(old_bytes)
    new_size = len(new_bytes)
    old_hash = sha256_bytes(old_bytes)
    new_hash = sha256_bytes(new_bytes)

    combined_bytes = old_size + new_size
    combined_lines = len(old_text.splitlines()) + len(new_text.splitlines())
    if combined_bytes <= MAX_DIFF_INPUT_BYTES and combined_lines <= MAX_DIFF_INPUT_LINES:
        diff = difflib.unified_diff(
            old_text.splitlines(keepends=True),
            new_text.splitlines(keepends=True),
            fromfile="current",
            tofile="proposed",
            n=3,
            lineterm="\n",
        )
        text = "".join(diff)
        kind = "unified_diff"
        truncated = False
    else:
        text = (
            "--- current (bounded excerpt) ---\n"
            + _bounded_excerpt(old_text, "current")
            + "\n+++ proposed (bounded excerpt) +++\n"
            + _bounded_excerpt(new_text, "proposed")
        )
        kind = "bounded_excerpt"
        truncated = True

    text, cap_truncated = _cap_text(text)
    truncated = truncated or cap_truncated
    metadata = {
        "kind": kind,
        "text": text,
        "truncated": truncated,
        "old_sha256": old_hash,
        "new_sha256": new_hash,
        "old_size_bytes": old_size,
        "new_size_bytes": new_size,
        "replace_entire_file": True,
    }
    canonical = json.dumps(metadata, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return PreviewArtifact(
        kind=kind,
        text=text,
        truncated=truncated,
        old_size_bytes=old_size,
        new_size_bytes=new_size,
        old_sha256=old_hash,
        new_sha256=new_hash,
        digest=digest,
    )


def build_create_preview(new_bytes: bytes) -> PreviewArtifact:
    """Complete-content preview for a create request (kind: "create").

    Never truncated: the only bound is the 200,000-byte content limit
    already enforced by validate_content (data-model 7.1, Q-07).
    """

    new_text = new_bytes.decode("utf-8")
    new_size = len(new_bytes)
    new_hash = sha256_bytes(new_bytes)
    metadata = {
        "kind": "create",
        "text": new_text,
        "truncated": False,
        "new_sha256": new_hash,
        "new_size_bytes": new_size,
        "replace_entire_file": False,
    }
    canonical = json.dumps(metadata, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return PreviewArtifact(
        kind="create",
        text=new_text,
        truncated=False,
        old_size_bytes=None,
        new_size_bytes=new_size,
        old_sha256=None,
        new_sha256=new_hash,
        digest=digest,
        context_lines=None,
        replace_entire_file=False,
    )


def preview_digest(kind: str, text: str, truncated: bool, old_sha256: str, new_sha256: str,
                   old_size_bytes: int, new_size_bytes: int, replace_entire_file: bool = True) -> str:
    metadata = {
        "kind": kind,
        "text": text,
        "truncated": truncated,
        "old_sha256": old_sha256,
        "new_sha256": new_sha256,
        "old_size_bytes": old_size_bytes,
        "new_size_bytes": new_size_bytes,
        "replace_entire_file": replace_entire_file,
    }
    canonical = json.dumps(metadata, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def safe_display_text(text: str) -> str:
    """Escape C0/ESC control characters for terminal display."""

    out: list[str] = []
    for char in text:
        if char in "\n\t":
            out.append(char)
            continue
        category = unicodedata.category(char)
        if category in {"Cc", "Cf"} or char == "\x1b":
            code = ord(char)
            if code <= 0xFF:
                out.append(f"\\x{code:02x}")
            else:
                out.append(f"\\u{code:04x}")
        else:
            out.append(char)
    return "".join(out)
