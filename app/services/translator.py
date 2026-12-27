import re
from typing import Literal

LanguageCode = Literal["en", "ta", "tanglish"]

TANGLISH_HINTS = (
    "ungalukku",
    "epdi",
    "enna",
    "scheme",
    "nellu",
    "vivasayi",
    "pannanum",
    "theriyuma",
    "sollunga",
    "kidaikkuma",
    "subsidy",
)


def detect_language_style(text: str) -> LanguageCode:
    if re.search(r"[\u0b80-\u0bff]", text):
        return "ta"
    tokens = set(re.findall(r"[a-z]+", text.lower()))
    if tokens.intersection(TANGLISH_HINTS):
        return "tanglish"
    return "en"
