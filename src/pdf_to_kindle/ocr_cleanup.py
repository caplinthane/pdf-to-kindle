# Licensed under GNU AGPL-3.0-only. See LICENSE.
"""Cleanup list for common OCR scan errors.

OCR often reads "w" as "vv" and "h" as "li". The list stays small and has
only whole words, so it cannot change words that are not on the list.
"""

import re

OCR_WORD_CORRECTIONS = {
    "vvith": "with",
    "vvithin": "within",
    "vvithout": "without",
    "vvhen": "when",
    "vvhere": "where",
    "vvhence": "whence",
    "vvhy": "why",
    "vvhich": "which",
    "vvhile": "while",
    "vvhite": "white",
    "vvhat": "what",
    "vvho": "who",
    "vvhom": "whom",
    "vvhose": "whose",
    "vvill": "will",
    "vvell": "well",
    "vvall": "wall",
    "vvalk": "walk",
    "vvas": "was",
    "vvay": "way",
    "vve": "we",
    "vvere": "were",
    "vvent": "went",
    "vvorst": "worst",
    "vvord": "word",
    "vvords": "words",
    "vvork": "work",
    "vvorld": "world",
    "vvoman": "woman",
    "vvomen": "women",
    "tbe": "the",
    "tlie": "the",
    "tliat": "that",
    "tliis": "this",
    "tlieir": "their",
    "tliere": "there",
    "tliem": "them",
}

_WORD = re.compile(r"[A-Za-z]+")


def clean_ocr_text(text):
    """Replace known OCR word errors and keep the word case."""
    if not text:
        return ""

    def replace(match):
        word = match.group(0)
        replacement = OCR_WORD_CORRECTIONS.get(word.lower())
        if replacement is None:
            return word
        if word.isupper():
            return replacement.upper()
        if word[0].isupper():
            return replacement.capitalize()
        return replacement

    return _WORD.sub(replace, text)
