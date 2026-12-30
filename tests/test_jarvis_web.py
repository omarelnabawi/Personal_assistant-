"""The Jarvis page: confirmation guarantees, privacy and bundled files (017)."""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "src" / "web"
sys.path.insert(0, str(ROOT / "src"))

from fastapi.testclient import TestClient  # noqa: E402

import server  # noqa: E402


def _read(name: str) -> str:
    return (WEB / name).read_text(encoding="utf-8")


def _between(text: str, start: str, end: str) -> str:
    return text.split(start, 1)[1].split(end, 1)[0]


class ConfirmationCardTests(unittest.TestCase):
    def setUp(self):
        self.js = _read("js/assistant.js")
        self.html = _read("index.html")
        self.own = {p.name: p.read_text(encoding="utf-8") for p in (WEB / "js").glob("*.js")}

    def test_preview_is_complete_text_and_never_markup(self):
        self.assertIn('<pre class="hitl-preview" id="hitlPreview" dir="ltr"', self.html)
        self.assertIn("hitlPreview.textContent = action.preview?.text", self.js)
        self.assertNotIn("innerHTML", self.js)

    def test_only_a_real_press_approves(self):
        handler = _between(self.js, "btnHitlApprove.addEventListener", "postConfirmation(action, 'confirm')")
        self.assertIn("if (!event.isTrusted || !activeConfirmation) return;", handler)
        self.assertEqual(self.js.count("postConfirmation(action, 'confirm')"), 1)
        for name, source in self.own.items():
            if name != "assistant.js":
                self.assertNotIn("confirmations/", source, name)

    def test_a_pinch_presses_only_marked_buttons(self):
        self.assertIn("if (button.hasAttribute('data-hand')) button.click();", self.own["camera.js"])
        for button in re.findall(r"<button[^>]*data-hand[^>]*>", self.html):
            self.assertIn("data-cmd=", button)

    def test_speech_is_only_a_chat_turn(self):
        voice = _between(self.js, "function listen()", "function setListening")
        self.assertIn("sendMessage(heard)", voice)
        self.assertNotIn("Confirmation(", voice)

    def test_tokens_stay_in_memory(self):
        for name, source in self.own.items():
            for writer in ("sessionStorage.setItem", "document.cookie", "indexedDB"):
                self.assertNotIn(writer, source, name)
        self.assertIn("sessionStorage.removeItem(CONFIRMATION_STORAGE_KEY)", self.js)
        self.assertIn("أعد طلب العملية", self.html)

    def test_permissions_travel_with_chat_and_reset_with_a_new_one(self):
        self.assertIn("settings: sessionSettings", _between(self.js, "async function askAgent", "async function sendMessage"))
        reset = _between(self.js, "$('newChatBtn').addEventListener", "greet();")
        for line in ("toggleAutoWrite.checked = true", "toggleAutoDelete.checked = true", "applyPermissions()"):
            self.assertIn(line, reset)

    def test_disabled_operation_and_expiry_are_explained(self):
        after = self.js.split("'operation_disabled'", 1)[1][:400]
        self.assertIn("appendMessage('assistant'", after)
        self.assertIn("انتهت صلاحية التأكيد", self.js)

    def test_simulated_sign_in_is_gone(self):
        for name in ("index.html", "js/assistant.js"):
            source = _read(name).lower()
            self.assertNotIn("googlesignin", source, name)
            self.assertNotIn("omar", source, name)


class PageServingTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(server.app)

    def test_page_may_only_talk_to_this_server(self):
        for path in ("/", "/js/main.js", "/js/tracker-worker.js"):
            policy = self.client.get(path).headers["content-security-policy"]
            self.assertIn("default-src 'self'", policy, path)
            self.assertNotIn("http", policy, path)

    def test_page_loads_nothing_from_the_internet(self):
        for path in [WEB / "index.html", WEB / "jarvis.css", *(WEB / "js").glob("*.js")]:
            self.assertNotRegex(path.read_text(encoding="utf-8"), r"https?://", path.name)

    def test_file_types_do_not_depend_on_the_registry(self):
        expected = {
            "/js/main.js": "text/javascript",
            "/vendor/mediapipe/vision_bundle.mjs": "text/javascript",
            "/vendor/mediapipe/vision_wasm_internal.wasm": "application/wasm",
        }
        for path, kind in expected.items():
            self.assertTrue(self.client.get(path).headers["content-type"].startswith(kind), path)

    def test_bundled_files_are_the_reviewed_ones(self):
        vendor = WEB / "vendor"
        listed = dict(
            reversed(line.split("  ", 1))
            for line in (vendor / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
        )
        present = {
            p.relative_to(vendor).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in vendor.rglob("*")
            if p.is_file() and p.name not in {"README.md", "SHA256SUMS"}
        }
        self.assertEqual(present, listed)

    def test_every_element_the_scripts_use_exists(self):
        html = _read("index.html")
        for script in (WEB / "js").glob("*.js"):
            for name in re.findall(r"\$\('([^']+)'\)", script.read_text(encoding="utf-8")):
                self.assertIn(f'id="{name}"', html, script.name)


class PageLogicTests(unittest.TestCase):
    def test_commands_and_alerts(self):
        node = shutil.which("node")
        if node is None:
            if os.environ.get("CI"):
                self.fail("Node is required in CI")
            self.skipTest("Node is not installed")
        result = subprocess.run(
            [node, str(ROOT / "tests" / "web" / "logic.test.mjs")],
            capture_output=True, text=True, encoding="utf-8", timeout=60, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
