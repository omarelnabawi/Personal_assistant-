"""Feature 003: language choice, speakable text, goodbye phrases (FR-008, FR-010, FR-012)."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from jarvis.text import (  # noqa: E402
    detect_language,
    is_goodbye,
    make_speakable,
    normalize_language,
    phrase,
)


class Language(unittest.TestCase):
    def test_arabic_english_and_mixed(self):
        self.assertEqual(detect_language("الجو عامل ايه النهارده؟"), "ar")
        self.assertEqual(detect_language("What's the weather today?"), "en")
        self.assertEqual(detect_language("افتح VS Code لو سمحت"), "ar")
        self.assertEqual(detect_language("open the ملف please now"), "en")

    def test_default_when_no_letters(self):
        self.assertEqual(detect_language("123 !!", default="ar"), "ar")

    def test_whisper_language_names(self):
        self.assertEqual(normalize_language("Arabic"), "ar")
        self.assertEqual(normalize_language("en"), "en")
        self.assertIsNone(normalize_language("persian"))
        self.assertIsNone(normalize_language(None))


class Speakable(unittest.TestCase):
    def test_strips_markdown_and_links(self):
        text = "## Result\n**Bold** and `code` see [the docs](https://x.y/z) or https://a.b/c"
        out = make_speakable(text, "en")
        for bad in ("#", "*", "`", "https", "("):
            self.assertNotIn(bad, out)
        self.assertIn("the docs", out)
        self.assertIn("the link", out)

    def test_code_blocks_are_not_read_aloud(self):
        out = make_speakable("Here:\n```python\nprint('x')\n```\nDone.", "en")
        self.assertNotIn("print", out)
        self.assertIn("on screen", out)

    def test_long_replies_are_cut_at_a_sentence(self):
        text = "This is a sentence. " * 80
        out = make_speakable(text, "en", max_chars=200)
        self.assertLess(len(out), 260)
        self.assertTrue(out.endswith("The details are on screen."))

    def test_arabic_on_screen_phrase(self):
        out = make_speakable("```x```", "ar")
        self.assertIn("الشاشة", out)


class Goodbye(unittest.TestCase):
    def test_goodbye_phrases(self):
        for text in ("Goodbye.", "That's all, thanks", "thanks Jarvis", "خلاص", "خلاص يا جارفيس",
                     "شكراً", "مع السلامة", "تصبح على خير", "Go to sleep"):
            with self.subTest(text=text):
                self.assertTrue(is_goodbye(text))

    def test_normal_requests_are_not_goodbye(self):
        for text in ("Thanks, now open VS Code", "what time is it", "خلاص افتح المتصفح وابحث عن الطقس النهارده",
                     "say bye to my friend in a long message please now", ""):
            with self.subTest(text=text):
                self.assertFalse(is_goodbye(text))

    def test_custom_name(self):
        self.assertTrue(is_goodbye("thank you Friday", name="Friday"))


class Phrases(unittest.TestCase):
    def test_greeting_uses_owner_name(self):
        self.assertEqual(phrase("greet", "en", "Omar"), "Yes, Omar?")
        self.assertIn("عمر", phrase("greet", "ar", "عمر"))
        self.assertEqual(phrase("greet", "en"), "Yes?")

    def test_unknown_language_falls_back_to_english(self):
        self.assertEqual(phrase("didnt_catch", "fr"), phrase("didnt_catch", "en"))


if __name__ == "__main__":
    unittest.main()
