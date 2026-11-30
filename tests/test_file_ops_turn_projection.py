"""Regression tests for cross-thread pending-action projection (IT-01).

These tests exercise the real execution path: a scripted model emits a tool
call, the compiled LangGraph graph runs the real ``ToolNode`` (on its worker
thread), the tool calls the real ``FileOperationsService``, and the ``/chat``
response must expose the pending action to the originating request.
"""

from __future__ import annotations

import io
import sys
import threading
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from fastapi.testclient import TestClient  # noqa: E402
from langchain_core.messages import AIMessage, SystemMessage  # noqa: E402

import agent.graph as agent_graph  # noqa: E402
import agent.nodes as agent_nodes  # noqa: E402
import app as cli_app  # noqa: E402
import core  # noqa: E402
import file_ops  # noqa: E402
import server  # noqa: E402
from tests.test_file_ops_support import temporary_service  # noqa: E402


def _tool_call(name: str, args: dict, call_id: str) -> AIMessage:
    return AIMessage(
        content="",
        tool_calls=[{"name": name, "args": args, "id": call_id, "type": "tool_call"}],
    )


class TurnProjectionTests(unittest.TestCase):
    """IT-01: pending views must survive the ToolNode thread hop."""

    def setUp(self):
        self._context = temporary_service()
        self.service, self.root, self.store, self.sessions = self._context.__enter__()
        self._previous_service = file_ops.get_service()
        file_ops.set_service(self.service)

        # Preserve and replace the process-wide orchestration globals that
        # ``core.ask_detailed`` uses, then restore them in tearDown.
        self._previous = {
            "service": self._previous_service,
            "graph": core.graph,
            "state": core.state,
            "initialized": core._initialized,
            "pending": getattr(core._turn_local, "pending", None),
        }
        with mock.patch.object(agent_graph, "get_search_tools", return_value=[]):
            core.graph = agent_graph.build_graph(
                SimpleNamespace(MAX_MESSAGES=50, KEEP_RECENT=10)
            )
        core.state = {"messages": [SystemMessage(content="system")]}
        core._initialized = True
        core._turn_local.pending = []
        self._ensure_patch = mock.patch.object(core, "_ensure_initialized", lambda: None)
        self._ensure_patch.start()
        self.client = TestClient(server.app)
        self.responses: list[AIMessage] = []

    def tearDown(self):
        self._ensure_patch.stop()
        core.graph = self._previous["graph"]
        core.state = self._previous["state"]
        core._initialized = self._previous["initialized"]
        core._turn_local.pending = self._previous["pending"]
        file_ops.set_service(self._previous["service"])
        self._context.__exit__(None, None, None)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _model(self, _settings, _messages, tools=None, stage="unknown"):
        if not self.responses:
            raise AssertionError("the scripted model received an unexpected extra call")
        return self.responses.pop(0)

    def _post(self, message: str, responses: list[AIMessage]):
        self.responses = list(responses)
        with mock.patch.object(agent_nodes, "get_working_chat", side_effect=self._model):
            return self.client.post("/chat", json={"message": message})

    def _ask(self, message: str, responses: list[AIMessage]) -> str:
        self.responses = list(responses)
        with mock.patch.object(agent_nodes, "get_working_chat", side_effect=self._model):
            return core.ask(message)

    # ------------------------------------------------------------------
    # HTTP path
    # ------------------------------------------------------------------
    def test_update_pending_action_is_visible_in_the_chat_response(self):
        self.service.create("a.txt", "old")

        response = self._post(
            "replace a.txt",
            [
                _tool_call(
                    "update_data_file",
                    {"path": "a.txt", "content": "new"},
                    "call-update-http",
                ),
                AIMessage(content="Please confirm the replacement."),
            ],
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["reply"], "Please confirm the replacement.")
        self.assertEqual(len(body["pending_actions"]), 1)

        action = body["pending_actions"][0]
        self.assertEqual(action["operation"], "update")
        self.assertEqual(action["path"], "a.txt")
        self.assertTrue(action["confirmation_id"])
        self.assertIn("preview", action)
        self.assertEqual((self.root / "a.txt").read_text(encoding="utf-8"), "old")

        # The token must not leak into model-visible text.
        self.assertNotIn(action["confirmation_id"], body["reply"])
        for message in core.state["messages"]:
            self.assertNotIn(action["confirmation_id"], str(getattr(message, "content", "")))

        # The token from the HTTP projection is immediately usable.
        pending = self.client.get(f"/confirmations/{action['confirmation_id']}")
        self.assertEqual(pending.status_code, 200)
        self.assertEqual(pending.json()["state"], "pending")
        self.assertEqual(pending.json()["path"], "a.txt")

    def test_delete_pending_action_is_visible_in_the_chat_response(self):
        self.service.create("b.txt", "delete me")

        response = self._post(
            "delete b.txt",
            [
                _tool_call("delete_data_file", {"path": "b.txt"}, "call-delete-http"),
                AIMessage(content="Please confirm the deletion."),
            ],
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(len(body["pending_actions"]), 1)
        action = body["pending_actions"][0]
        self.assertEqual(action["operation"], "delete")
        self.assertEqual(action["path"], "b.txt")
        self.assertNotIn("preview", action)
        self.assertTrue((self.root / "b.txt").exists())

        confirmed = self.client.post(
            f"/confirmations/{action['confirmation_id']}/confirm", json={}
        )
        self.assertEqual(confirmed.status_code, 200)
        self.assertTrue(confirmed.json()["ok"])
        self.assertFalse((self.root / "b.txt").exists())

    def test_confirmation_assertions_and_single_use_still_hold(self):
        self.service.create("a.txt", "old")

        response = self._post(
            "replace a.txt",
            [
                _tool_call(
                    "update_data_file",
                    {"path": "a.txt", "content": "new"},
                    "call-update-lifecycle",
                ),
                AIMessage(content="Confirm?"),
            ],
        )
        action = response.json()["pending_actions"][0]
        token = action["confirmation_id"]

        wrong_path = self.client.post(
            f"/confirmations/{token}/confirm", json={"path": "other.txt"}
        )
        self.assertEqual(wrong_path.status_code, 409)
        self.assertEqual(
            wrong_path.json()["error"]["details"]["reason"], "path_mismatch"
        )

        wrong_digest = self.client.post(
            f"/confirmations/{token}/confirm", json={"preview_digest": "0" * 64}
        )
        self.assertEqual(wrong_digest.status_code, 409)
        self.assertEqual(
            wrong_digest.json()["error"]["details"]["reason"], "preview_mismatch"
        )

        # Neither mismatch may consume the action.
        self.assertEqual(
            self.client.get(f"/confirmations/{token}").status_code, 200
        )

        confirmed = self.client.post(
            f"/confirmations/{token}/confirm",
            json={
                "path": "a.txt",
                "operation": "update",
                "preview_digest": action["preview_digest"],
            },
        )
        self.assertEqual(confirmed.status_code, 200)
        self.assertTrue(confirmed.json()["ok"])
        self.assertEqual((self.root / "a.txt").read_text(encoding="utf-8"), "new")

        repeated = self.client.post(
            f"/confirmations/{token}/confirm",
            json={"path": "a.txt", "operation": "update"},
        )
        self.assertEqual(repeated.status_code, 409)
        self.assertEqual(repeated.json()["error"]["code"], "confirmation_already_used")
        self.assertEqual((self.root / "a.txt").read_text(encoding="utf-8"), "new")

    def test_no_pending_action_is_returned_after_the_turn_is_consumed(self):
        self.service.create("a.txt", "old")
        response = self._post(
            "replace a.txt",
            [
                _tool_call(
                    "update_data_file",
                    {"path": "a.txt", "content": "new"},
                    "call-update-consumed",
                ),
                AIMessage(content="Confirm?"),
            ],
        )
        self.assertEqual(len(response.json()["pending_actions"]), 1)
        self.assertEqual(core.take_pending_actions(), [])

    # ------------------------------------------------------------------
    # Isolation and concurrency
    # ------------------------------------------------------------------
    def test_overlapping_turns_cannot_consume_each_others_views(self):
        self.service.create("first.txt", "one")
        self.service.create("second.txt", "two")
        turn_one = self.service.begin_turn()
        turn_two = self.service.begin_turn()

        barrier = threading.Barrier(2)
        errors: list[BaseException] = []

        def record(path: str, content: str, turn_id: str) -> None:
            try:
                barrier.wait(timeout=5)
                self.service.update_request(path, content, turn_id=turn_id)
            except BaseException as exc:  # pragma: no cover - surfaced below
                errors.append(exc)

        threads = [
            threading.Thread(target=record, args=("first.txt", "one-new", turn_one)),
            threading.Thread(target=record, args=("second.txt", "two-new", turn_two)),
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)

        self.assertEqual(errors, [])
        first_views = self.service.take_pending_views(turn_one)
        second_views = self.service.take_pending_views(turn_two)
        self.assertEqual([view.path for view in first_views], ["first.txt"])
        self.assertEqual([view.path for view in second_views], ["second.txt"])
        self.assertNotEqual(
            first_views[0].confirmation_id, second_views[0].confirmation_id
        )

        # Each projection is single-use.
        self.assertEqual(self.service.take_pending_views(turn_one), [])
        self.assertEqual(self.service.take_pending_views(turn_two), [])

        # Neither action was executed by the projection itself.
        self.assertEqual((self.root / "first.txt").read_text(encoding="utf-8"), "one")
        self.assertEqual((self.root / "second.txt").read_text(encoding="utf-8"), "two")

    def test_session_rotation_hides_the_previous_session_projection(self):
        self.service.create("a.txt", "old")
        self.service.create("b.txt", "old")
        old_turn = self.service.begin_turn()
        self.service.update_request("a.txt", "new", turn_id=old_turn)

        self.sessions.rotate()
        new_turn = self.service.begin_turn()
        self.service.delete_request("b.txt", turn_id=new_turn)

        # A token/projection bound to the previous session is not exposed.
        self.assertEqual(self.service.take_pending_views(old_turn), [])
        new_views = self.service.take_pending_views(new_turn)
        self.assertEqual([view.path for view in new_views], ["b.txt"])

    # ------------------------------------------------------------------
    # CLI path
    # ------------------------------------------------------------------
    def test_cli_projection_receives_and_cancels_the_pending_action(self):
        self.service.create("cli.txt", "old")
        reply = self._ask(
            "replace cli.txt",
            [
                _tool_call(
                    "update_data_file",
                    {"path": "cli.txt", "content": "new"},
                    "call-update-cli",
                ),
                AIMessage(content="Waiting for confirmation."),
            ],
        )
        self.assertEqual(reply, "Waiting for confirmation.")

        pending = core.take_pending_actions()
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]["operation"], "update")
        self.assertEqual(pending[0]["path"], "cli.txt")

        output = io.StringIO()
        with mock.patch("builtins.input", return_value="cancel"), redirect_stdout(output):
            cli_app._handle_pending_actions(pending)

        self.assertIn("Cancelled. No change was made.", output.getvalue())
        self.assertEqual((self.root / "cli.txt").read_text(encoding="utf-8"), "old")


if __name__ == "__main__":
    unittest.main()
