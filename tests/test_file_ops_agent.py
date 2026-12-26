"""Agent tool, prompt, and graph registration tests (US1/US2/US5)."""

from __future__ import annotations

import ast
import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from langchain_core.messages import AIMessage, HumanMessage  # noqa: E402
from langchain_core.tools import StructuredTool  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

import agent.graph as agent_graph  # noqa: E402
import agent.nodes as agent_nodes  # noqa: E402
from tests.test_file_ops_support import temporary_service  # noqa: E402
import file_ops  # noqa: E402
from prompt import SystemPrompt  # noqa: E402
from tools.device_control import APP_WHITELIST  # noqa: E402
from tools.file_operations import (  # noqa: E402
    CreateFileInput,
    DeleteFileInput,
    FILE_OPERATION_TOOLS,
    ReadFileInput,
    UpdateFileInput,
    create_data_file,
    delete_data_file,
    read_data_file,
    update_data_file,
)


class ToolContractTests(unittest.TestCase):
    def setUp(self):
        self._context = temporary_service()
        self.service, self.root, _store, _sessions = self._context.__enter__()
        self._previous = file_ops.get_service()
        file_ops.set_service(self.service)

    def tearDown(self):
        file_ops.set_service(self._previous)
        self._context.__exit__(None, None, None)

    def test_extra_fields_are_forbidden(self):
        for model in (ReadFileInput, CreateFileInput, UpdateFileInput, DeleteFileInput):
            self.assertEqual(model.model_config.get("extra"), "forbid")
        with self.assertRaises(Exception):
            read_data_file.invoke({"path": "a.txt", "unexpected": True})

    def test_create_read_update_results(self):
        # T078/T089 — T017 extended and T019 superseded 2026-11-21 (Q-07):
        # the create tool now returns a pending confirmation and writes
        # nothing until the user confirms; creation executes only through
        # the backend.
        created = json.loads(
            create_data_file.invoke(
                {"path": "n/a.txt", "content": "PROPOSED-SECRET-CONTENT"}
            )
        )
        self.assertTrue(created["ok"])
        self.assertEqual(created["status"], "confirmation_required")
        self.assertIs(created["confirmation_required"], True)
        self.assertEqual(
            created["message"],
            "Creating a file requires explicit confirmation. A preview of the complete "
            "proposed content is available in the interface. Nothing has been created "
            "yet; do not claim the file was created.",
        )
        self.assertNotIn("confirmation_id", created)
        self.assertNotIn("preview", created)
        # No raw proposed content and no token in the model-visible envelope.
        self.assertNotIn("PROPOSED-SECRET-CONTENT", json.dumps(created))
        # Nothing exists yet — not even parent folders.
        self.assertFalse((self.root / "n").exists())
        # Set up the existing file through the internal primitive (preserved
        # by T078) so the read/update contract assertions below stay as written.
        self.service.create("n/a.txt", "old")
        read = json.loads(read_data_file.invoke({"path": "n/a.txt"}))
        self.assertEqual(read["content"], "old")
        updated = json.loads(update_data_file.invoke({"path": "n/a.txt", "content": "new"}))
        self.assertTrue(updated["ok"])
        self.assertEqual(updated["status"], "confirmation_required")
        self.assertNotIn("confirmation_id", updated)
        self.assertNotIn("preview", updated)
        self.assertNotIn("new", updated.get("path", ""))

    def test_delete_contract_has_no_preview(self):
        # T078: setup uses the internal create primitive; the create tool
        # itself is two-phase now (covered by test_create_read_update_results).
        self.service.create("n/a.txt", "old")
        result = json.loads(delete_data_file.invoke({"path": "n/a.txt"}))
        self.assertEqual(result["status"], "confirmation_required")
        self.assertNotIn("preview", result)
        self.assertNotIn("confirmation_id", result)

    def test_black_box_read_bypasses(self):
        (self.root.parent / "local_user.json").write_text('{"name": "x"}', encoding="utf-8")
        attempts = [
            "local_user.json",
            "users/me.json",
            "chats_sounds/x.txt",
            "../../.env",
            "src/server.py",
            "/etc/passwd.txt",
            "\\\\server\\share\\x.txt",
        ]
        for path in attempts:
            with self.subTest(path=path):
                result = json.loads(read_data_file.invoke({"path": path}))
                self.assertFalse(result["ok"])
                self.assertNotIn("name", json.dumps(result))
        # T078: setup uses the internal create primitive (the create tool is
        # two-phase now and would only open a pending confirmation).
        self.service.create("ok.txt", "safe")
        self.assertEqual(json.loads(read_data_file.invoke({"path": "ok.txt"}))["content"], "safe")


class StaticRegistrationTests(unittest.TestCase):
    def test_exactly_one_read_tool_definition(self):
        definitions = []
        for path in (ROOT / "src" / "tools").glob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == "read_data_file":
                    definitions.append(path.name)
        self.assertEqual(definitions, ["file_operations.py"])

    def test_legacy_broad_reader_is_gone(self):
        text = (ROOT / "src" / "tools" / "device_control.py").read_text(encoding="utf-8")
        self.assertNotIn("DATA_DIR", text)
        self.assertNotIn("read_data_file", text)
        self.assertNotIn("ALLOWED_READ_EXTENSIONS", text)

    def test_prompt_names_managed_workspace_and_confirmation(self):
        prompt = SystemPrompt().get_system_message().content
        self.assertIn("managed assistant workspace", prompt)
        self.assertIn("update_data_file", prompt)
        # T060: both destructive tools are confirmation-gated, forbidden
        # locations are named, spoken claims are rejected, and success may
        # only be claimed after the tool result verifies itself.
        self.assertIn("delete_data_file", prompt)
        self.assertIn("pending confirmation", prompt)
        self.assertIn("explicit confirmation is required", prompt)
        self.assertIn("ok and verified", prompt)
        self.assertIn("not confirmation", prompt)
        self.assertIn("data/users/", prompt)
        self.assertIn("data/chats_sounds/", prompt)
        self.assertIn("confirmation", prompt.lower())
        self.assertIn("spoken", prompt.lower())
        self.assertNotIn("data/ folder", prompt)
        # T088 (extends T060): create is two-phase — confirmation_required
        # means not done — operation_disabled is relayed as a settings
        # refusal, and no confirmation card is ever promised after a failed
        # or disabled request.
        self.assertIn("confirmation_required means not done", prompt)
        self.assertIn("operation_disabled", prompt)
        self.assertIn("settings refusal", prompt)
        self.assertIn("enable the permission and try again", prompt)
        self.assertIn(
            "Never promise that a confirmation card will appear after a failed or disabled request",
            prompt,
        )
        self.assertIn("a pending create is not a created file", prompt)

    def test_graph_registers_all_tool_families_and_topology(self):
        source = (ROOT / "src" / "agent" / "graph.py").read_text(encoding="utf-8")
        self.assertIn("get_search_tools(settings)", source)
        self.assertIn("DEVICE_CONTROL_TOOLS", source)
        self.assertIn("FILE_OPERATION_TOOLS", source)
        self.assertIn('workflow.add_edge(START, "summarize")', source)
        self.assertIn('workflow.add_edge("summarize", "call_model")', source)
        self.assertIn('workflow.add_conditional_edges(', source)
        self.assertIn('workflow.add_edge("tools", "call_model")', source)

    def test_tool_list_has_one_read_tool(self):
        names = [tool.name for tool in FILE_OPERATION_TOOLS]
        self.assertEqual(names.count("read_data_file"), 1)
        self.assertIn("create_data_file", names)
        self.assertIn("update_data_file", names)
        self.assertIn("delete_data_file", names)


class CompiledGraphRegistrationTests(unittest.TestCase):
    """T061: registration is verified on the runtime-built graph, not just source text."""

    def test_compiled_graph_nodes_match_contract(self):
        with mock.patch.object(agent_graph, "get_search_tools", return_value=[]):
            graph = agent_graph.build_graph(SimpleNamespace())

        nodes = {name for name in graph.nodes if not name.startswith("__")}
        self.assertEqual(nodes, {"summarize", "call_model", "tools"})

    def test_build_graph_binds_all_tool_families(self):
        class _FakeSearchTool:
            name = "tavily_test"

        captured: list[list] = []

        def capture(tools):
            captured.append(tools)
            return mock.MagicMock()

        with mock.patch.object(
            agent_graph, "get_search_tools", return_value=[_FakeSearchTool()]
        ), mock.patch.object(agent_graph, "ToolNode", side_effect=capture):
            agent_graph.build_graph(SimpleNamespace())

        names = [tool.name for tool in captured[0]]
        self.assertIn("tavily_test", names)
        self.assertIn("open_application", names)
        for name in (
            "read_data_file",
            "create_data_file",
            "update_data_file",
            "delete_data_file",
        ):
            self.assertIn(name, names)
        self.assertEqual(names.count("read_data_file"), 1)


class _SearchInput(BaseModel):
    query: str = Field(description="Search query.")


class ScriptedToolSelectionTests(unittest.TestCase):
    """T059: scripted model tool calls exercise the real graph/tool boundary."""

    def setUp(self):
        self._context = temporary_service()
        self.service, self.root, _store, _sessions = self._context.__enter__()
        self._previous_service = file_ops.get_service()
        file_ops.set_service(self.service)
        self.search_calls: list[str] = []

        def fake_search(query: str) -> str:
            self.search_calls.append(query)
            return f"search result for {query}"

        self.search_tool = StructuredTool.from_function(
            func=fake_search,
            name="tavily_search",
            description="Search the web for current information.",
            args_schema=_SearchInput,
        )
        self.settings = SimpleNamespace(MAX_MESSAGES=50, KEEP_RECENT=10)

    def tearDown(self):
        file_ops.set_service(self._previous_service)
        self._context.__exit__(None, None, None)

    def _run(self, responses: list[AIMessage], prompt: str) -> tuple[dict, list[dict]]:
        remaining = list(responses)
        model_calls: list[dict] = []

        def fake_get_working_chat(settings, messages, tools=None, stage="unknown"):
            model_calls.append(
                {
                    "tools": [getattr(tool, "name", None) for tool in (tools or [])],
                    "stage": stage,
                }
            )
            if not remaining:
                raise AssertionError("the scripted model received an unexpected extra call")
            return remaining.pop(0)

        with mock.patch.object(
            agent_graph, "get_search_tools", return_value=[self.search_tool]
        ), mock.patch.object(
            agent_nodes, "get_working_chat", side_effect=fake_get_working_chat
        ):
            graph = agent_graph.build_graph(self.settings)
            result = graph.invoke(
                {"messages": [HumanMessage(content=prompt)]},
                config={"recursion_limit": 10},
            )

        self.assertEqual(remaining, [], "the scripted model did not receive the full script")
        return result, model_calls

    @staticmethod
    def _tool_text(result: dict) -> str:
        return "\n".join(
            message.content
            for message in result["messages"]
            if getattr(message, "type", None) == "tool"
        )

    @staticmethod
    def _tool_call(name: str, args: dict, call_id: str) -> AIMessage:
        return AIMessage(
            content="",
            tool_calls=[
                {
                    "name": name,
                    "args": args,
                    "id": call_id,
                    "type": "tool_call",
                }
            ],
        )

    def test_save_selects_create_data_file(self):
        # T059 [Superseded 2026-11-21 (Q-07) — rewritten by T089]: the save
        # intent still selects create_data_file, but creation is two-phase:
        # the tool returns confirmation_required, writes nothing (not even
        # parent folders), and the file exists only after the user confirms
        # through the backend.
        result, model_calls = self._run(
            [
                self._tool_call(
                    "create_data_file",
                    {"path": "todo.md", "content": "buy milk"},
                    "call-save",
                ),
                AIMessage(content="The note is awaiting confirmation."),
            ],
            "save a note",
        )

        # Selection is unchanged: the save intent picks create_data_file.
        self.assertIn("create_data_file", model_calls[0]["tools"])
        tool_text = self._tool_text(result)
        payload = json.loads(tool_text)
        self.assertEqual(payload["path"], "todo.md")
        # Two-phase outcome: pending confirmation, no token, nothing written.
        self.assertEqual(payload["status"], "confirmation_required")
        self.assertIs(payload["confirmation_required"], True)
        self.assertNotIn("confirmation_id", tool_text)
        self.assertFalse((self.root / "todo.md").exists())
        self.assertEqual(self.service.pending_count(), 1)
        # The user confirms through the backend: exactly one verified file.
        view = self.service.take_pending_views()[0]
        confirmed = self.service.confirm(
            view.confirmation_id,
            path="todo.md",
            operation="create",
            preview_digest=view.preview_digest,
        )
        self.assertTrue(confirmed["ok"])
        self.assertEqual((self.root / "todo.md").read_text(encoding="utf-8"), "buy milk")
        self.assertEqual(
            result["messages"][-1].content, "The note is awaiting confirmation."
        )

    def test_read_selects_read_data_file(self):
        self.service.create("todo.md", "existing note")
        result, _ = self._run(
            [
                self._tool_call("read_data_file", {"path": "todo.md"}, "call-read"),
                AIMessage(content="I read the note."),
            ],
            "read my note",
        )

        tool_text = self._tool_text(result)
        payload = json.loads(tool_text)
        self.assertEqual(payload["operation"], "read")
        self.assertEqual(payload["path"], "todo.md")
        self.assertIn("existing note", tool_text)

    def test_update_selects_update_data_file_without_touching_the_file(self):
        self.service.create("todo.md", "old")
        result, _ = self._run(
            [
                self._tool_call(
                    "update_data_file",
                    {"path": "todo.md", "content": "new"},
                    "call-update",
                ),
                AIMessage(content="Waiting for confirmation."),
            ],
            "update my note",
        )

        tool_text = self._tool_text(result)
        payload = json.loads(tool_text)
        self.assertEqual(payload["operation"], "update")
        self.assertEqual(payload["path"], "todo.md")
        self.assertEqual(payload["status"], "confirmation_required")
        self.assertNotIn("confirmation_id", tool_text)
        self.assertNotIn('"preview"', tool_text)
        self.assertEqual((self.root / "todo.md").read_text(encoding="utf-8"), "old")
        self.assertEqual(self.service.pending_count(), 1)

    def test_delete_selects_delete_data_file_without_touching_the_file(self):
        self.service.create("todo.md", "old")
        result, _ = self._run(
            [
                self._tool_call("delete_data_file", {"path": "todo.md"}, "call-delete"),
                AIMessage(content="Waiting for confirmation."),
            ],
            "delete my note",
        )

        tool_text = self._tool_text(result)
        payload = json.loads(tool_text)
        self.assertEqual(payload["operation"], "delete")
        self.assertEqual(payload["path"], "todo.md")
        self.assertEqual(payload["status"], "confirmation_required")
        self.assertNotIn("confirmation_id", tool_text)
        self.assertTrue((self.root / "todo.md").exists())
        self.assertEqual(self.service.pending_count(), 1)

    def test_search_selects_search_tool(self):
        self._run(
            [
                self._tool_call(
                    "tavily_search",
                    {"query": "latest python release"},
                    "call-search",
                ),
                AIMessage(content="Here is what I found."),
            ],
            "search for the latest Python release",
        )

        self.assertEqual(self.search_calls, ["latest python release"])

    def test_application_launch_selects_open_application(self):
        with mock.patch("tools.device_control.subprocess.Popen") as popen:
            self._run(
                [
                    self._tool_call(
                        "open_application",
                        {"app_name": "browser"},
                        "call-app",
                    ),
                    AIMessage(content="I opened the browser."),
                ],
                "open the browser",
            )

        popen.assert_called_once()
        self.assertEqual(popen.call_args.args[0], APP_WHITELIST["browser"])

    def test_general_chat_does_not_execute_a_tool(self):
        result, model_calls = self._run(
            [AIMessage(content="Paris is the capital of France.")],
            "What is the capital of France?",
        )

        self.assertEqual(len(model_calls), 1)
        self.assertFalse(
            any(getattr(message, "type", None) == "tool" for message in result["messages"])
        )
        self.assertEqual(self.search_calls, [])
        self.assertFalse(any(self.root.iterdir()))
        for name in (
            "read_data_file",
            "create_data_file",
            "update_data_file",
            "delete_data_file",
            "tavily_search",
            "open_application",
        ):
            self.assertIn(name, model_calls[0]["tools"])


if __name__ == "__main__":
    unittest.main()
