"""Language detection, speakable text and Jarvis's fixed phrases (Arabic + English)."""

from __future__ import annotations

import re
import unicodedata

_ARABIC = re.compile(r"[؀-ۿݐ-ݿࢠ-ࣿﭐ-﷿ﹰ-﻿]")
_LATIN = re.compile(r"[A-Za-z]")
_TASHKEEL = re.compile(r"[ؗ-ًؚ-ْـ]")


def detect_language(text: str, default: str = "en") -> str:
    """Return "ar" when Arabic letters are at least 40% of the letters, else "en"."""
    arabic = len(_ARABIC.findall(text or ""))
    latin = len(_LATIN.findall(text or ""))
    if arabic + latin == 0:
        return default
    return "ar" if arabic / (arabic + latin) >= 0.4 else "en"


def normalize_language(code: str | None) -> str | None:
    """Map Whisper's language field ("arabic", "en", ...) to "ar"/"en"/None."""
    if not code:
        return None
    code = code.strip().lower()
    if code in ("ar", "arabic"):
        return "ar"
    if code in ("en", "english"):
        return "en"
    return None


# --------------------------------------------------------------------------- speakable

_CODE_BLOCK = re.compile(r"```.*?```", re.S)
_MD_LINK = re.compile(r"\[([^\]]+)\]\((?:[^)]+)\)")
_URL = re.compile(r"https?://\S+|www\.\S+")
_MD_MARKS = re.compile(r"(\*\*|__|\*|`|^#{1,6}\s*|^>\s*|^\s*[-+]\s+|^\s*\d+\.\s+)", re.M)
_TABLE_RULE = re.compile(r"^\s*\|?\s*:?-{2,}.*$", re.M)


def make_speakable(text: str, language: str | None = None, max_chars: int = 600) -> str:
    """Strip markdown, code and URLs so a TTS voice can read the reply (FR-010)."""
    lang = language or detect_language(text)
    on_screen = "التفاصيل على الشاشة." if lang == "ar" else "The details are on screen."
    link = "الرابط" if lang == "ar" else "the link"

    out = _CODE_BLOCK.sub(f" {on_screen} ", text or "")
    out = _MD_LINK.sub(r"\1", out)
    out = _URL.sub(link, out)
    out = _TABLE_RULE.sub("", out)
    out = _MD_MARKS.sub("", out)
    out = out.replace("|", ", ")
    out = re.sub(r"\s+", " ", out).strip()

    if len(out) > max_chars:
        cut = out[:max_chars]
        end = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "), cut.rfind("، "), cut.rfind("؟ "))
        cut = cut[: end + 1] if end > max_chars // 3 else cut.rsplit(" ", 1)[0]
        out = f"{cut.strip()} {on_screen}"
    return out


# --------------------------------------------------------------------------- goodbye

def normalize_utterance(text: str) -> str:
    text = unicodedata.normalize("NFKC", text or "").lower()
    text = _TASHKEEL.sub("", text)
    text = re.sub("[إأآا]", "ا", text)
    text = text.replace("ة", "ه").replace("ى", "ي")
    text = re.sub(r"[^\w\s']", " ", text)
    return re.sub(r"\s+", " ", text).strip()


_GOODBYE_PHRASES = {
    # English
    "goodbye", "bye", "bye bye", "that's all", "that is all", "that will be all", "go to sleep",
    "stop listening", "good night", "nothing else", "never mind", "thanks jarvis",
    "thank you jarvis",
    # Arabic (normalized: ة→ه, ى→ي, أ/إ/آ→ا)
    "خلاص", "باي", "مع السلامه", "سلام", "نام", "روح نام", "تصبح علي خير", "شكرا يا جارفيس",
    "شكرا جارفيس", "مفيش حاجه", "خلاص يا جارفيس", "اسكت", "تصبحي علي خير", "يلا باي",
    "سلام يا حبيبتي", "باي يا حبيبتي", "نامي", "روحي نامي", "good night love",
}
_EXACT_ONLY = {"thanks", "thank you", "شكرا", "شكرا ليك", "شكرا ليكي", "متشكر", "حبيبتي شكرا", "thanks love"}


def is_goodbye(text: str, name: str = "Jarvis", aliases: tuple[str, ...] = ()) -> bool:
    """True when the whole (short) utterance is a way of ending the conversation."""
    norm = normalize_utterance(text)
    if not norm:
        return False
    names = {normalize_utterance(n) for n in (name, *aliases, "jarvis", "جارفيس") if n}
    alternation = "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))
    stripped = re.sub(rf"\b(ya |يا )?({alternation})\b", "", norm).strip()
    stripped = re.sub(r"\s+", " ", stripped)
    if stripped and stripped != norm and stripped in _GOODBYE_PHRASES:
        return True
    if norm in _GOODBYE_PHRASES or norm in _EXACT_ONLY or stripped in _EXACT_ONLY:
        return True
    words = norm.split()
    if len(words) > 5:
        return False
    padded = f" {norm} "
    return any(f" {phrase} " in padded for phrase in _GOODBYE_PHRASES)


# --------------------------------------------------------------------------- phrases

_PHRASES = {
    "greet": {
        "en": "Yes, {owner}?",
        "ar": "أيوه يا {owner}؟",
    },
    "greet_anon": {"en": "Yes?", "ar": "أيوه؟"},
    "goodbye": {
        "en": "Very well. I'll be here if you need me.",
        "ar": "تمام، أنا موجود لو احتجتني.",
    },
    "didnt_catch": {"en": "Sorry, I didn't catch that.", "ar": "معلش، ما سمعتش كويس."},
    "error": {
        "en": "Sorry, something went wrong on my side.",
        "ar": "معلش، حصلت مشكلة عندي.",
    },
    "confirm_needed": {
        "en": "This needs your confirmation on screen.",
        "ar": "ده محتاج تأكيدك على الشاشة.",
    },
}


def phrase(key: str, language: str, owner: str = "") -> str:
    if key == "greet" and not owner:
        key = "greet_anon"
    lang = language if language in ("ar", "en") else "en"
    return _PHRASES[key][lang].format(owner=owner)
