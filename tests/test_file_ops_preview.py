"""Preview/diff tests (FR-017, FR-032)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from file_ops.preview import (  # noqa: E402
    MAX_PREVIEW_BYTES,
    MAX_PREVIEW_LINES,
    build_preview,
    safe_display_text,
)


class PreviewTests(unittest.TestCase):
    def test_small_unified_diff(self):
        preview = build_preview(b"one\ntwo\n", b"one\nthree\n")
        self.assertEqual(preview.kind, "unified_diff")
        self.assertIn("--- current", preview.text)
        self.assertIn("+++ proposed", preview.text)
        self.assertIn("-two", preview.text)
        self.assertIn("+three", preview.text)
        self.assertFalse(preview.truncated)
        self.assertTrue(preview.replace_entire_file)

    def test_large_inputs_use_bounded_excerpt(self):
        old = ("old line\n" * 3_000).encode()
        new = ("new line\n" * 3_000).encode()
        preview = build_preview(old, new)
        self.assertEqual(preview.kind, "bounded_excerpt")
        self.assertTrue(preview.truncated)
        self.assertIn("current", preview.text)
        self.assertIn("proposed", preview.text)
        self.assertLessEqual(len(preview.text.encode("utf-8")), MAX_PREVIEW_BYTES)
        self.assertLessEqual(len(preview.text.splitlines()), MAX_PREVIEW_LINES)

    def test_output_is_capped(self):
        old = b"".join(f"old {i}\n".encode() for i in range(10_000))
        new = b"".join(f"new {i}\n".encode() for i in range(10_000))
        preview = build_preview(old, new)
        self.assertTrue(preview.truncated)
        self.assertLessEqual(len(preview.text.encode("utf-8")), MAX_PREVIEW_BYTES)
        self.assertLessEqual(len(preview.text.splitlines()), MAX_PREVIEW_LINES)

    def test_digest_changes_with_content(self):
        a = build_preview(b"a", b"b")
        b = build_preview(b"a", b"c")
        self.assertNotEqual(a.digest, b.digest)
        self.assertEqual(a.digest, build_preview(b"a", b"b").digest)

    def test_safe_display_escapes_controls(self):
        self.assertEqual(safe_display_text("a\x1b[31mred\x07"), "a\\x1b[31mred\\x07")

    def test_digest_is_metadata_bound(self):
        preview = build_preview(b"old\n", b"new\n")
        self.assertEqual(preview.old_size_bytes, 4)
        self.assertEqual(preview.new_size_bytes, 4)
        self.assertEqual(len(preview.old_sha256), 64)
        self.assertEqual(len(preview.new_sha256), 64)
        self.assertEqual(len(preview.digest), 64)

    def test_max_size_pathological_preview_is_bounded_and_fast(self):
        import time

        old = ("old line\n" * 25_000)[:200_000].encode()
        new = ("new line\n" * 25_000)[:200_000].encode()
        started = time.perf_counter()
        preview = build_preview(old, new)
        elapsed = time.perf_counter() - started

        self.assertLess(elapsed, 2.0)
        self.assertTrue(preview.truncated)
        self.assertLessEqual(len(preview.text.encode("utf-8")), MAX_PREVIEW_BYTES)
        self.assertLessEqual(len(preview.text.splitlines()), MAX_PREVIEW_LINES)
        self.assertEqual(preview.old_size_bytes, 200_000)
        self.assertEqual(preview.new_size_bytes, 200_000)


if __name__ == "__main__":
    unittest.main()
