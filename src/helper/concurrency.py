"""Best-effort detection of unsupported multi-worker deployments.

The confirmation store and operation lock are intentionally process-local.
Running more than one server worker would break their single-use and
session-bound guarantees, so startup fails closed when a known multi-worker
configuration is detected.

Detection is deliberately best-effort: an arbitrary process manager or
wrapper can hide its worker configuration.  The known signals below are the
ones this project documents and can check reliably.
"""

from __future__ import annotations

import os
import shlex
import sys
from collections.abc import Mapping, Sequence

_SINGLE_WORKER_REQUIREMENT = (
    "Single-worker mode is required: secure file operations require exactly "
    "one server process/worker because confirmation tokens and locks are "
    "in-memory. Multi-worker detection is best-effort and not exhaustive; "
    "configure one worker explicitly."
)


def _positive_worker_count(value: object) -> int | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        count = int(text)
    except (TypeError, ValueError):
        return None
    return count if count > 1 else None


def _scan_args(args: Sequence[str]) -> tuple[str, int] | None:
    for index, arg in enumerate(args):
        if arg in {"--workers", "-w"}:
            if index + 1 < len(args):
                count = _positive_worker_count(args[index + 1])
                if count is not None:
                    return arg, count
        elif arg.startswith("--workers="):
            count = _positive_worker_count(arg.split("=", 1)[1])
            if count is not None:
                return "--workers=", count
        elif arg.startswith("-w") and len(arg) > 2 and arg[2:].isdigit():
            count = _positive_worker_count(arg[2:])
            if count is not None:
                return "-w", count
        elif arg.startswith("--workers") and arg != "--workers" and not arg.startswith("--workers="):
            # Do not guess at malformed/combined flags.
            continue
    return None


def detect_unsupported_worker_config(
    env: Mapping[str, str] | None = None,
    argv: Sequence[str] | None = None,
) -> str | None:
    """Return a diagnostic when a known multi-worker signal is present.

    ``None`` means no known unsupported configuration was detected.  The
    caller must still run exactly one worker; this function does not claim
    exhaustive coverage.
    """

    environment = os.environ if env is None else env
    arguments = list(sys.argv if argv is None else argv)

    for name in ("WEB_CONCURRENCY", "UVICORN_WORKERS"):
        count = _positive_worker_count(environment.get(name))
        if count is not None:
            return (
                f"{name}={count} requests more than one worker. "
                + _SINGLE_WORKER_REQUIREMENT
            )

    gunicorn_args = environment.get("GUNICORN_CMD_ARGS")
    if gunicorn_args:
        try:
            gunicorn_tokens = shlex.split(gunicorn_args)
        except ValueError:
            gunicorn_tokens = gunicorn_args.split()
        found = _scan_args(gunicorn_tokens)
        if found is not None:
            flag, count = found
            return (
                f"GUNICORN_CMD_ARGS contains {flag} {count}. "
                + _SINGLE_WORKER_REQUIREMENT
            )

    found = _scan_args(arguments)
    if found is not None:
        flag, count = found
        return (
            f"Command line contains {flag} {count}. "
            + _SINGLE_WORKER_REQUIREMENT
        )

    return None


def enforce_single_worker(
    env: Mapping[str, str] | None = None,
    argv: Sequence[str] | None = None,
) -> None:
    """Raise ``RuntimeError`` when a known multi-worker signal is detected."""

    diagnostic = detect_unsupported_worker_config(env=env, argv=argv)
    if diagnostic is not None:
        raise RuntimeError(diagnostic)
