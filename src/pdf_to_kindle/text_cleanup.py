# Licensed under GNU AGPL-3.0-only. See LICENSE.
"""Text normalisation for text extracted from PDF pages."""

import re

LIGATURES = {
    "\ufb00": "ff",
    "\ufb01": "fi",
    "\ufb02": "fl",
    "\ufb03": "ffi",
    "\ufb04": "ffl",
    "\ufb05": "st",
    "\ufb06": "st",
}

# Control characters that PDF text can contain but XHTML cannot.
_CONTROL_CHARACTERS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_MULTIPLE_SPACES = re.compile(r"[ \t]{2,}")
_SOFT_HYPHEN = "\u00ad"
_REPLACEMENT_CHARACTER = "\ufffd"


def clean_text(text):
    """Return text without ligature glyphs, soft hyphens, and bad characters."""
    if not text:
        return ""
    for glyph, replacement in LIGATURES.items():
        text = text.replace(glyph, replacement)
    text = text.replace(_SOFT_HYPHEN, "")
    text = text.replace(_REPLACEMENT_CHARACTER, " ")
    text = _CONTROL_CHARACTERS.sub("", text)
    text = text.replace("\u00a0", " ")
    return _MULTIPLE_SPACES.sub(" ", text)


# Words after a hyphen that show a suspended compound, like
# "two- and three-child". The hyphen and space must stay.
_COMPOUND_BREAK_WORDS = {"and", "or", "to"}
_INLINE_HYPHEN_BREAK = re.compile(r"(?<=[A-Za-z])- +([a-z][A-Za-z]*)")


def _is_line_end_dehyphenation(previous, following):
    """Decide if two lines must be joined without a space or hyphen."""
    if not previous.endswith("-") or previous.endswith("--"):
        return False
    if len(previous) < 2 or not previous[-2].isalpha():
        return False
    if not following or not following[0].islower():
        return False
    word = re.match(r"[a-z]+", following)
    if word and word.group(0) in _COMPOUND_BREAK_WORDS:
        return False
    return True


def _join_inline_hyphenation(text):
    """Join broken words like "extra- ordinary" inside one line."""

    def replace(match):
        word = match.group(1)
        if word in _COMPOUND_BREAK_WORDS:
            return match.group(0)
        return word

    return _INLINE_HYPHEN_BREAK.sub(replace, text)


def join_lines(lines):
    """Join visual lines into one paragraph and undo line-end hyphenation."""
    result = ""
    soft_join = False
    for raw_line in lines:
        raw_line = (raw_line or "").strip()
        if not raw_line:
            continue
        ends_soft = raw_line.endswith(_SOFT_HYPHEN)
        line = clean_text(raw_line).strip()
        if not line:
            continue
        if not result:
            result = line
        elif soft_join:
            result += line
        elif _is_line_end_dehyphenation(result, line):
            result = result[:-1] + line
        else:
            result = f"{result} {line}"
        soft_join = ends_soft
    return _join_inline_hyphenation(result)
