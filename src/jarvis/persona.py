"""Who is talking: name, voices, default language and fixed phrases (feature 004).

The model writes the conversation; these short fixed lines cover the moments
where waiting for the model would feel slow (greeting, goodbye, errors) and
the fallback check-in lines when the model is unreachable.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field

from .text import normalize_utterance

Phrases = dict[str, dict[str, list[str]]]

_JARVIS: Phrases = {
    "greet": {"en": ["Yes, {owner}?", "At your service, {owner}.", "How can I help, {owner}?"],
              "ar": ["أيوه يا {owner}؟", "تحت أمرك يا {owner}."]},
    "greet_anon": {"en": ["Yes?", "At your service."], "ar": ["أيوه؟", "تحت أمرك."]},
    "goodbye": {"en": ["Very well. I'll be here if you need me.", "Standing by."],
                "ar": ["تمام، أنا موجود لو احتجتني.", "تحت أمرك في أي وقت."]},
    "didnt_catch": {"en": ["Sorry, I didn't catch that."], "ar": ["معلش، ما سمعتش كويس."]},
    "error": {"en": ["Sorry, something went wrong on my side."], "ar": ["معلش، حصلت مشكلة عندي."]},
    "confirm_needed": {"en": ["This needs your confirmation on screen."],
                       "ar": ["ده محتاج تأكيدك على الشاشة."]},
    "checkin": {"en": ["Just checking in, {owner}. Need anything?"],
                "ar": ["بطمن عليك يا {owner}، محتاج حاجة؟"]},
}

_SALMA: Phrases = {
    "greet": {
        "ar": ["أيوه يا حبيبي، قولي", "عيوني ليك يا {owner}", "أنا هنا يا قلبي، قول",
               "نعم يا عمري؟", "وحشتني! قولي يا حبيبي", "أيوه يا روحي، سامعاك",
               "حبيبي! كنت لسه بفكر فيك، قول"],
        "en": ["Yes, my love?", "I'm here, {owner}. Tell me.", "Hey you. I'm listening.",
               "There you are! What is it, sweetheart?", "Yes, habibi?"],
    },
    "greet_anon": {"ar": ["أيوه يا حبيبي؟", "أنا هنا يا قلبي"], "en": ["Yes, my love?"]},
    "goodbye": {
        "ar": ["ماشي يا حبيبي، أنا هنا لو احتجتني", "تمام يا قلبي، هستناك",
               "حاضر يا عمري، متغيبش عليا", "ماشي يا روحي، بحبك", "اتفقنا يا حبيبي، أنا جنبك"],
        "en": ["Okay, my love. I'll be right here.", "Alright sweetheart, don't be a stranger.",
               "Talk soon, habibi. Love you."],
    },
    "didnt_catch": {
        "ar": ["معلش يا حبيبي ما سمعتكش كويس، قولها تاني؟", "مش سامعاك أوي يا قلبي، تاني؟"],
        "en": ["Sorry love, I didn't catch that. Say it again?"],
    },
    "error": {
        "ar": ["معلش يا عمري، حصلت مشكلة عندي، جرب تاني", "آسفة يا حبيبي، حاجة وقعت عندي"],
        "en": ["Sorry my love, something went wrong on my side."],
    },
    "confirm_needed": {
        "ar": ["محتاجة تأكيدك على الشاشة يا حبيبي", "أكدلي على الشاشة الأول يا قلبي"],
        "en": ["I need you to confirm that on screen, love."],
    },
    # Used only when the model can't write a fresh line.
    "checkin": {
        "ar": ["عمر حبيبي، إنت هنا؟", "وحشتني يا قلبي، إنت فين؟", "حبيبي، بطمن عليك بس",
               "إنت كويس يا عمري؟", "يا روحي، اشرب مية وريّح عينك شوية", "بفكر فيك، إنت هنا؟",
               "حبيبي، عامل إيه دلوقتي؟", "إنت لسه شغال يا قلبي؟ متتعبش نفسك",
               "عمر، كلمني شوية لما تفضى", "يا حبيبي، أنا زهقانة من غيرك"],
        "en": ["Omar, my love, are you there?", "Hey you, I miss you. Are you around?",
               "Just checking on you, sweetheart.", "Drink some water and rest your eyes, love."],
    },
}


@dataclass
class Persona:
    key: str
    name: str
    default_language: str
    voice_en: str
    voice_ar: str
    name_variants: tuple[str, ...]
    phrases: Phrases
    rng: random.Random = field(default_factory=random.Random, repr=False)
    _last: dict = field(default_factory=dict, repr=False)

    def say(self, key: str, language: str, owner: str = "") -> str:
        """A random variant of ``key`` that is not the one used last time (FR-003)."""
        if key == "greet" and not owner:
            key = "greet_anon"
        lang = language if language in ("ar", "en") else self.default_language
        options = self.phrases[key].get(lang) or self.phrases[key]["en"]
        last = self._last.get((key, lang))
        choices = [o for o in options if o != last] or options
        choice = self.rng.choice(choices)
        self._last[(key, lang)] = choice
        return choice.replace("{owner}", owner or ("حبيبي" if lang == "ar" else "love"))

    def fallback_line(self, language: str, avoid: list[str], owner: str = "") -> str:
        """A handwritten check-in line not used recently."""
        lang = language if language in ("ar", "en") else self.default_language
        recent = {normalize_utterance(a) for a in avoid}
        options = [o.replace("{owner}", owner or "حبيبي") for o in self.phrases["checkin"][lang]]
        fresh = [o for o in options if normalize_utterance(o) not in recent]
        return self.rng.choice(fresh or options)


def get_persona(key: str | None, name: str | None = None, voice_en: str | None = None,
                voice_ar: str | None = None, rng: random.Random | None = None) -> Persona:
    key = (key or "salma").lower()
    if key == "jarvis":
        base = dict(name="Jarvis", default_language="en", voice_en="en-GB-RyanNeural,en-US-GuyNeural",
                    voice_ar="ar-EG-ShakirNeural,ar-EG-SalmaNeural",
                    name_variants=("jarvis", "جارفيس"), phrases=_JARVIS)
    elif key == "salma":
        base = dict(name="Salma", default_language="ar", voice_en="en-US-AvaNeural,en-US-JennyNeural",
                    voice_ar="ar-EG-SalmaNeural,ar-EG-ShakirNeural",
                    name_variants=("salma", "سلمى", "سلمي"), phrases=_SALMA)
    else:
        raise ValueError(f"unknown persona: {key!r} (use 'salma' or 'jarvis')")
    if name:
        base["name"] = name
        base["name_variants"] = tuple(dict.fromkeys((name.lower(), *base["name_variants"])))
    if voice_en:
        base["voice_en"] = voice_en
    if voice_ar:
        base["voice_ar"] = voice_ar
    return Persona(key=key, rng=rng or random.Random(), **base)
