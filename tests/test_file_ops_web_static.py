"""Static web-client assertions (US3)."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "src" / "web"


class WebStaticTests(unittest.TestCase):
    def setUp(self):
        self.js = (WEB / "app.js").read_text(encoding="utf-8")
        self.html = (WEB / "index.html").read_text(encoding="utf-8")
        self.css = (WEB / "style.css").read_text(encoding="utf-8")

    def test_keyword_hitl_bypass_is_removed(self):
        self.assertNotIn("triggerHitlPrompt", self.js)
        self.assertNotIn("permissions.autoWrite", self.js)
        self.assertNotIn("permissions.autoDelete", self.js)

    def test_preview_is_rendered_as_text_not_html(self):
        self.assertIn("hitlPreview.textContent", self.js)
        self.assertNotIn("hitlPreview.innerHTML", self.js)
        self.assertIn('<pre class="hitl-preview" id="hitlPreview" dir="ltr">', self.html)

    def test_confirmation_tokens_are_not_persisted(self):
        self.assertNotIn("confirmationMetadata", self.js)
        self.assertNotIn("loadStoredConfirmations", self.js)
        self.assertNotIn("saveStoredConfirmations", self.js)
        self.assertNotIn("recoverStoredConfirmations", self.js)
        self.assertNotIn("sessionStorage.setItem", self.js)
        self.assertNotIn("sessionStorage.getItem", self.js)
        self.assertNotIn("localStorage", self.js)
        self.assertNotIn("document.cookie", self.js)
        self.assertIn("clearLegacyStoredConfirmations", self.js)
        self.assertIn("sessionStorage.removeItem", self.js)

    # ------------------------------------------------------------------
    # Phase 9 T083 — replaces the superseded T037 disabled-toggle
    # assertion and the superseded T042 visibly-disabled markup: the
    # toggles are now functional permission switches, the Auto Apps
    # control is gone entirely (TD-23), and settings travel with every
    # /chat request (FR-034/FR-035).
    # ------------------------------------------------------------------
    def test_create_delete_toggles_are_functional_permission_switches(self):
        self.assertNotIn('id="toggleAutoWrite" disabled', self.html)
        self.assertNotIn('id="toggleAutoDelete" disabled', self.html)
        self.assertNotIn("التأكيد مطلوب دائمًا", self.html)
        self.assertNotIn("Auto-Write", self.html)
        self.assertNotIn("Auto-Delete", self.html)
        self.assertIn('id="toggleAutoWrite"', self.html)
        self.assertIn('id="toggleAutoDelete"', self.html)
        self.assertIn("السماح بإنشاء ملفات جديدة", self.html)
        self.assertIn("السماح بحذف الملفات", self.html)

    def test_toggle_state_is_sent_as_settings_with_chat(self):
        request = self.js.split("async function askAgent", 1)[1].split(
            "async function sendMessage", 1
        )[0]
        self.assertIn("'/chat'", request)
        self.assertIn("settings: sessionSettings", request)
        # Both toggle handlers wire their control into the sent state.
        self.assertIn("sessionSettings.allow_create = toggleAutoWrite.checked", self.js)
        self.assertIn("sessionSettings.allow_delete = toggleAutoDelete.checked", self.js)

    def test_auto_apps_control_and_state_are_completely_absent(self):
        # T083 (TD-23): markup, listener, and permissions.autoApps are gone.
        self.assertNotIn("toggleAutoApps", self.html)
        self.assertNotIn("toggleAutoApps", self.js)
        self.assertNotIn("autoApps", self.js)
        self.assertNotIn("Auto-Launch", self.html)

    def test_confirmation_card_has_create_branch_with_complete_textcontent_preview(self):
        # T083: the create branch titles the card and previews the complete
        # proposed content through textContent only — never innerHTML.
        self.assertIn("تأكيد إنشاء ملف", self.js)
        self.assertIn("action.operation === 'create'", self.js)
        renderer = self.js.split("function renderActiveConfirmation", 1)[1].split(
            "function updateExpiry", 1
        )[0]
        self.assertIn("hitlPreview.textContent", renderer)
        self.assertNotIn("innerHTML", renderer)
        # The card gains a distinct create styling (T085).
        self.assertIn("hitl-create", self.js)
        self.assertIn(".hitl-banner.hitl-create", self.css)

    def test_new_chat_resets_both_toggles_to_defaults(self):
        handler = self.js.split("newChatBtn.addEventListener", 1)[1].split(
            "// Google Sign-In", 1
        )[0]
        self.assertIn("toggleAutoWrite.checked = true", handler)
        self.assertIn("toggleAutoDelete.checked = true", handler)
        self.assertIn("sessionSettings.allow_create = true", handler)
        self.assertIn("sessionSettings.allow_delete = true", handler)

    def test_operation_disabled_is_surfaced_as_assistant_message(self):
        # T083: a disabled refusal becomes an assistant message and never
        # promises that a confirmation card will appear.
        self.assertIn("operation_disabled", self.js)
        after = self.js.split("operation_disabled", 1)[1][:600]
        self.assertIn("appendMessage('assistant'", after)
        self.assertNotIn("renderConfirmationQueue", after)

    def test_confirmation_endpoints_are_used_directly(self):
        self.assertIn("/confirmations/${token}/${decision}", self.js)
        self.assertNotIn("/confirmations/${encodeURIComponent(metadata.token)}", self.js)
        self.assertIn("preview_digest", self.js)
        self.assertIn("sessionStorage.removeItem", self.js)

    def test_expiry_and_no_automatic_reissue(self):
        self.assertIn("updateExpiry", self.js)
        self.assertIn("انتهت صلاحية التأكيد", self.js)
        self.assertIn("const token = encodeURIComponent", self.js)

    def test_arabic_rtl_confirmation_card(self):
        self.assertIn('dir="ltr"', self.html)
        self.assertIn("تأكيد التنفيذ", self.html)
        self.assertIn("إلغاء", self.html)
        self.assertIn("hitl-preview", self.css)

    def test_refresh_drops_confirmation_and_requires_re_request(self):
        self.assertIn("أعد طلب العملية", self.html)
        self.assertIn('class="hitl-refresh-note"', self.html)
        self.assertIn(".hitl-refresh-note", self.css)
        self.assertIn("memory-only", self.js)
        self.assertIn("A refresh drops the card", self.js)

    def test_no_confirmation_token_storage_writer(self):
        self.assertNotIn("sessionStorage.setItem", self.js)
        self.assertNotIn("localStorage.setItem", self.js)
        self.assertNotIn("document.cookie", self.js)

    def test_voice_turn_does_not_confirm(self):
        voice = self.js.split("async function handleVoiceCallInput", 1)[1].split("// Chat & Messaging Logic", 1)[0]
        self.assertNotIn("postConfirmation", voice)
        self.assertIn("renderConfirmationQueue", voice)
        self.assertIn("spoken", self.js.lower())


if __name__ == "__main__":
    unittest.main()
