"""Configurable thresholds and pure classification helpers.

These values control how PDF text blocks are interpreted.
They are isolated so they can be tuned or overridden without
changing the extraction or structure-analysis code.
"""

from __future__ import annotations

import re
from typing import Final

# Font-size thresholds (points) used by classify_block.
CHAPTER_TITLE_MIN_SIZE: Final[float] = 35.0
SECTION_HEADING_MIN_SIZE: Final[float] = 20.0
SUBHEADING_MIN_SIZE: Final[float] = 16.0

# Canto / Roman-numeral heading detection.
CANTO_FONT_SIZE_MIN: Final[float] = 20.0
CANTO_FONT_SIZE_MAX: Final[float] = 40.0
CANTO_NORMALIZED_Y_MAX: Final[float] = 0.17

# Page furniture.
PAGE_NUMBER_MAX_Y_FROM_BOTTOM: Final[float] = 80.0
PAGE_NUMBER_MAX_SIZE: Final[float] = 16.0
RUNNING_HEADER_MAX_Y: Final[float] = 70.0

# Known OCR corrections observed in canto headings.
CANTO_OCR_CORRECTIONS: Final[dict[str, str]] = {
    "EXIII": "CXIII",
    "EX": "CX",
    "ELL": "CII",
    "ELLI": "CIII",
}

_ROMAN_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"^(?=[MDCLXVI]+$)M{0,4}(CM|CD|D?C{0,3})" r"(XC|XL|L?X{0,3})" r"(IX|IV|V?I{0,3})$",
    re.IGNORECASE,
)


def is_valid_roman_numeral(text: str) -> bool:
    """Return True if text is a well-formed Roman numeral."""
    return bool(_ROMAN_PATTERN.fullmatch(text))


def roman_numeral_to_int(numeral: str) -> int | None:
    """Convert a valid Roman numeral to an integer, or None if invalid."""
    if not is_valid_roman_numeral(numeral):
        return None

    values = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}
    numeral = numeral.upper()
    total = 0

    for index, character in enumerate(numeral):
        value = values[character]
        if index + 1 < len(numeral):
            next_value = values[numeral[index + 1]]
            if value < next_value:
                total -= value
            else:
                total += value
        else:
            total += value

    return total


def normalise_canto_numeral(text: str) -> str:
    """Apply known OCR corrections to a canto numeral heading."""
    numeral = text.strip().upper()
    return CANTO_OCR_CORRECTIONS.get(numeral, numeral)


def classify_block(text: str, font_size: float, fonts: list[str] | set[str]) -> str:
    """Classify a text block using explicit labels and font-size thresholds."""
    if text.startswith("CHAPTER "):
        return "chapter_label"

    if text.startswith("Figure "):
        return "figure_caption"

    if fonts and all("Mono" in font for font in fonts):
        return "code_block"

    if font_size >= CHAPTER_TITLE_MIN_SIZE:
        return "chapter_title"

    if font_size >= SECTION_HEADING_MIN_SIZE:
        return "section_heading"

    if font_size >= SUBHEADING_MIN_SIZE:
        return "subheading"

    return "body"
