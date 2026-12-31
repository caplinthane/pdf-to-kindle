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


def _is_line_end_dehyphenation(previous, following, soft_hyphen):
    """Decide if two lines must be joined without a space or hyphen."""
    if soft_hyphen:
        return True
    if not previous.endswith("-") or previous.endswith("--"):
        return False
    if len(previous) < 2 or not previous[-2].isalpha():
        return False
    return bool(following) and following[0].islower()


def join_lines(lines):
    """Join visual lines into one paragraph and undo line-end hyphenation."""
    result = ""
    for raw_line in lines:
        raw_line = (raw_line or "").strip()
        if not raw_line:
            continue
        soft_hyphen = raw_line.endswith(_SOFT_HYPHEN)
        line = clean_text(raw_line).strip()
        if not line:
            continue
        if not result:
            result = line
            continue
        if _is_line_end_dehyphenation(result, line, soft_hyphen):
            result = result[:-1] + line if result.endswith("-") else result + line
        else:
            result = f"{result} {line}"
    return result
