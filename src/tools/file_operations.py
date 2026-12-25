"""Agent-facing tools for secure file operations.

The model only sees a JSON result envelope.  Confirmation tokens and preview
contents are never placed in a tool result; they are returned only through the
token-scoped HTTP/CLI confirmation flow.
"""

from __future__ import annotations

import json
from typing import Any

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool
from pydantic import BaseModel, ConfigDict, Field

from file_ops import get_service

_STRICT = ConfigDict(extra="forbid")


class ReadFileInput(BaseModel):
    model_config = _STRICT
    path: str = Field(
        description=(
            "Workspace-relative path using forward slashes, e.g. 'notes/todo.md'. "
            "Allowed extensions: .txt, .md, .json, .csv; maximum 200,000 bytes. No absolute "
            "paths, '..', backslashes, or symlinks."
        )
    )


class CreateFileInput(BaseModel):
    model_config = _STRICT
    path: str = Field(description="New workspace-relative path, e.g. 'notes/todo.md'.")
    content: str = Field(description="Full UTF-8 text content to write.")


class UpdateFileInput(BaseModel):
    model_config = _STRICT
    path: str = Field(description="Existing workspace-relative file path.")
    content: str = Field(description="New full content that will replace the existing content.")


class DeleteFileInput(BaseModel):
    model_config = _STRICT
    path: str = Field(description="Existing workspace-relative file path to delete.")


def _json(result: dict[str, Any]) -> str:
    return json.dumps(result, ensure_ascii=False, separators=(",", ":"))


def _turn_id(config: RunnableConfig | None) -> str | None:
    """Return the current turn id injected by ``core`` through the graph config.

    ``ToolNode`` runs tools on a worker thread, so the id must travel with the
    invocation rather than through a thread-local.  Direct/test invocations
    without a config simply return ``None``.
    """

    if not config:
        return None
    configurable = config.get("configurable") or {}
    value = configurable.get("file_turn_id")
    return value if isinstance(value, str) else None


@tool(args_schema=ReadFileInput)
def read_data_file(path: str) -> str:
    """Read a UTF-8 text file from the managed assistant workspace.

    Only .txt, .md, .json, and .csv files inside ``src/data/assistant_files/``
    are available.  The result is a structured JSON envelope.
    """

    return _json(get_service().read(path))


@tool(args_schema=CreateFileInput)
def create_data_file(path: str, content: str, config: RunnableConfig) -> str:
    """Request creation of a brand-new UTF-8 text file in the managed assistant workspace.

    Nothing is created by this call: it creates a pending confirmation whose
    preview shows the complete proposed content.  The file — and any parent
    folders — exists only after explicit user confirmation.  Creating a file
    that already exists fails without changing it.
    """

    return _json(get_service().create_request(path, content, turn_id=_turn_id(config)))


@tool(args_schema=UpdateFileInput)
def update_data_file(path: str, content: str, config: RunnableConfig) -> str:
    """Request an update to an existing workspace file.

    The update is not performed by this tool.  The backend creates a pending,
    user-confirmed action with a bounded preview.  Only the confirmation flow
    can execute it.
    """

    return _json(get_service().update_request(path, content, turn_id=_turn_id(config)))


@tool(args_schema=DeleteFileInput)
def delete_data_file(path: str, config: RunnableConfig) -> str:
    """Request deletion of an existing workspace file.

    The deletion is not performed by this tool.  Only a separate explicit
    confirmation can execute it.
    """

    return _json(get_service().delete_request(path, turn_id=_turn_id(config)))


# Backward-compatible names used by earlier code/tests.
ReadDataFileInput = ReadFileInput
CreateDataFileInput = CreateFileInput
UpdateDataFileInput = UpdateFileInput
DeleteDataFileInput = DeleteFileInput

FILE_OPERATION_TOOLS = [
    read_data_file,
    create_data_file,
    update_data_file,
    delete_data_file,
]

__all__ = [
    "CreateDataFileInput",
    "CreateFileInput",
    "DeleteDataFileInput",
    "DeleteFileInput",
    "FILE_OPERATION_TOOLS",
    "ReadDataFileInput",
    "ReadFileInput",
    "UpdateDataFileInput",
    "UpdateFileInput",
    "create_data_file",
    "delete_data_file",
    "read_data_file",
    "update_data_file",
]
