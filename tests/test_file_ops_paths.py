"""Path and content validation tests (FR-002/006/009/010/011)."""

from __future__ import annotations

import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from file_ops.errors import (  # noqa: E402
    DETAILS_ALLOWED,
    HTTP_STATUS,
    MESSAGES,
    ErrorCode,
    ToolError,
)
from file_ops.paths import MAX_FILE_BYTES, normalize_relative_path, validate_content  # noqa: E402


class PathValidationTests(unittest.TestCase):
    def assert_code(self, raw, code):
        with self.assertRaises(ToolError) as caught:
            normalize_relative_path(raw)
        self.assertEqual(caught.exception.code, code)

    def test_valid_paths(self):
        for value in ["notes/todo.md", "a.txt", "deep/nested/file.json", ".hidden.csv"]:
            self.assertEqual(normalize_relative_path(value), value)

    def test_traversal_is_outside_workspace(self):
        for value in ["../secrets.txt", "notes/../../secrets.txt", "..", "a/.."]:
            self.assert_code(value, ErrorCode.OUTSIDE_WORKSPACE)

    def test_malformed_paths(self):
        for value in [
            "",
            "/etc/passwd.txt",
            "C:/secret.txt",
            "C:\\secret.txt",
            "\\\\server\\share\\x.txt",
            "notes\\todo.md",
            "notes//todo.md",
            "notes/./todo.md",
            "notes/todo.md ",
            "notes/todo.md.",
            "CON.txt",
            "lpt1.md",
            "notes/" + ("x" * 256) + ".txt",
            "notes/\x00x.txt",
            "notes/\x1bx.txt",
            "notes/\u202ex.txt",
            "notes/todo.exe",
            "notes/todo",
        ]:
            with self.subTest(value=value):
                with self.assertRaises(ToolError) as caught:
                    normalize_relative_path(value)
                self.assertIn(
                    caught.exception.code,
                    {ErrorCode.INVALID_PATH, ErrorCode.UNSUPPORTED_TYPE},
                )

    def test_non_nfc_is_invalid(self):
        self.assert_code("notes/cafe\u0301.md", ErrorCode.INVALID_PATH)

    def test_content_boundaries(self):
        self.assertEqual(len(validate_content("x" * (MAX_FILE_BYTES - 1))), MAX_FILE_BYTES - 1)
        self.assertEqual(len(validate_content("x" * MAX_FILE_BYTES)), MAX_FILE_BYTES)
        with self.assertRaises(ToolError) as caught:
            validate_content("x" * (MAX_FILE_BYTES + 1))
        self.assertEqual(caught.exception.code, ErrorCode.FILE_TOO_LARGE)

    def test_invalid_content(self):
        for value in ["a\x00b", "\ud800"]:
            with self.assertRaises(ToolError) as caught:
                validate_content(value)
            self.assertEqual(caught.exception.code, ErrorCode.INVALID_CONTENT)

    def test_error_codes_are_closed_and_unique(self):
        values = [code.value for code in ErrorCode]
        self.assertEqual(len(values), len(set(values)))
        self.assertEqual(len(values), 23)

    def test_enum_matches_contract_table_exactly(self):
        # T082 (extends T003/T004/T054): the closed enum and the code table
        # in contracts/errors.md must stay in exact parity.
        contract = (
            ROOT / "specs" / "001-secure-file-operations" / "contracts" / "errors.md"
        ).read_text(encoding="utf-8")
        table_codes = set(re.findall(r"^\| `([a-z_]+)` \|", contract, re.MULTILINE))
        self.assertEqual(table_codes, {code.value for code in ErrorCode})

    def test_operation_disabled_contract_row(self):
        # T082: HTTP 403, the exact hint from the contract row, and the
        # content-free details rule (details carries only the operation).
        self.assertEqual(HTTP_STATUS[ErrorCode.OPERATION_DISABLED], 403)
        _message, hint = MESSAGES[ErrorCode.OPERATION_DISABLED]
        self.assertEqual(
            hint,
            "File creation/deletion is disabled in the current conversation's "
            "settings. Enable it and try again.",
        )
        self.assertEqual(
            DETAILS_ALLOWED[ErrorCode.OPERATION_DISABLED], frozenset({"operation"})
        )
        error = ToolError(ErrorCode.OPERATION_DISABLED, details={"operation": "create"})
        envelope = error.envelope("create")
        self.assertEqual(envelope["error"]["details"], {"operation": "create"})
        self.assertEqual(
            set(envelope["error"]["details"]),
            set(DETAILS_ALLOWED[ErrorCode.OPERATION_DISABLED]),
        )
        # Details never carry content, previews, or tokens (contract §4).
        self.assertNotIn("content", json.dumps(envelope["error"]["details"]))


if __name__ == "__main__":
    unittest.main()
