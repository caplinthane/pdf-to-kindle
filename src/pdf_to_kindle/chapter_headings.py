# Licensed under GNU AGPL-3.0-only. See LICENSE.
"""Chapter label and typographic heading detection."""

import re

from .cantos import is_valid_roman_numeral, roman_numeral_to_int

_CHAPTER_WORD_NUMBERS = {
    "ONE": 1,
    "TWO": 2,
    "THREE": 3,
    "FOUR": 4,
    "FIVE": 5,
    "SIX": 6,
    "SEVEN": 7,
    "EIGHT": 8,
    "NINE": 9,
    "TEN": 10,
    "ELEVEN": 11,
    "TWELVE": 12,
    "THIRTEEN": 13,
    "FOURTEEN": 14,
    "FIFTEEN": 15,
    "SIXTEEN": 16,
    "SEVENTEEN": 17,
    "EIGHTEEN": 18,
    "NINETEEN": 19,
    "TWENTY": 20,
    "TWENTY-ONE": 21,
    "TWENTY-TWO": 22,
    "TWENTY-THREE": 23,
    "TWENTY-FOUR": 24,
    "TWENTY-FIVE": 25,
    "TWENTY-SIX": 26,
    "TWENTY-SEVEN": 27,
    "TWENTY-EIGHT": 28,
    "TWENTY-NINE": 29,
    "THIRTY": 30,
}


def _chapter_marker_value(text):
    marker = " ".join(text.upper().strip().split()).rstrip(".:")
    if marker in _CHAPTER_WORD_NUMBERS:
        return "word", marker, _CHAPTER_WORD_NUMBERS[marker]

    if re.fullmatch(r"[IVXLCDM]+", marker) and is_valid_roman_numeral(marker):
        return "roman", marker, roman_numeral_to_int(marker)

    if re.fullmatch(r"\d{1,3}", marker):
        value = int(marker)
        if value > 0:
            return "arabic", marker, value

    return None


def detect_fiction_chapter_headings(extracted_blocks, document):
    candidates = []
    page_heights = {}

    for block in extracted_blocks:
        if block["category"] in {"image", "page_number"}:
            continue

        lines = block.get("lines") or block.get("text", "").splitlines()
        if not lines:
            continue

        parsed = _chapter_marker_value(lines[0].strip())
        if parsed is None:
            continue

        kind, label, value = parsed
        if any(
            (line_marker := _chapter_marker_value(line.strip())) is not None
            and line_marker[0] == kind
            and (kind != "roman" or len(line_marker[1]) > 1)
            for line in lines[1:]
        ):
            continue

        page_number = block["page"]
        if page_number not in page_heights:
            page_heights[page_number] = document[page_number - 1].rect.height

        line_details = block.get("line_details", [])
        marker_detail = line_details[0] if line_details else None
        marker_bbox = marker_detail["bbox"] if marker_detail else block["bbox"]
        if marker_bbox[1] / page_heights[page_number] > 0.22:
            continue

        marker_size = max(
            (
                span["size"]
                for span in block.get("spans", [])
                if abs(span["bbox"][1] - marker_bbox[1]) <= 2
            ),
            default=block["font_size"],
        )
        if marker_size < 12:
            continue

        candidates.append(
            {
                "block": block,
                "kind": kind,
                "label": label,
                "value": value,
                "page": page_number,
            }
        )

    page_counts = {}
    for candidate in candidates:
        key = candidate["kind"], candidate["page"]
        page_counts[key] = page_counts.get(key, 0) + 1
    candidates = [
        candidate
        for candidate in candidates
        if page_counts[(candidate["kind"], candidate["page"])] == 1
    ]

    best_sequence = []
    for kind in ("word", "roman", "arabic"):
        group = sorted(
            (candidate for candidate in candidates if candidate["kind"] == kind),
            key=lambda candidate: candidate["page"],
        )
        sequence = _best_marker_sequence(group)
        if len(sequence) > len(best_sequence):
            best_sequence = sequence

    return best_sequence if len(best_sequence) >= 3 else []


def _marker_sequence_key(entry):
    return (
        entry["length"],
        entry["starts_one"],
        entry["consecutive"],
        -entry["first_page"],
    )


def _best_marker_sequence(group):
    """Return the longest increasing run of chapter markers in one kind.

    Only the best path per marker value is kept, so the search stays close to
    linear when a book has many numbered blocks.
    """
    best_by_value = {}
    for candidate in group:
        value = candidate["value"]
        predecessor = None
        predecessor_key = None
        for entry in best_by_value.values():
            if entry["value"] >= value:
                continue
            consecutive = entry["consecutive"] + (
                1 if entry["value"] == value - 1 else 0
            )
            key = (
                entry["length"],
                entry["starts_one"],
                consecutive,
                -entry["first_page"],
            )
            if predecessor_key is None or key > predecessor_key:
                predecessor = entry
                predecessor_key = key
        if predecessor is None:
            entry = {
                "value": value,
                "length": 1,
                "starts_one": value == 1,
                "consecutive": 0,
                "first_page": candidate["page"],
                "path": [candidate],
            }
        else:
            entry = {
                "value": value,
                "length": predecessor["length"] + 1,
                "starts_one": predecessor["starts_one"],
                "consecutive": predecessor["consecutive"]
                + (1 if predecessor["value"] == value - 1 else 0),
                "first_page": predecessor["first_page"],
                "path": predecessor["path"] + [candidate],
            }
        existing = best_by_value.get(value)
        if existing is None or _marker_sequence_key(entry) > _marker_sequence_key(
            existing
        ):
            best_by_value[value] = entry
    if not best_by_value:
        return []
    return max(best_by_value.values(), key=_marker_sequence_key)["path"]


def _weighted_body_font_size(blocks):
    """Return the body text size weighted by the amount of text at each size."""
    weights = {}
    for block in blocks:
        if block["category"] != "body" or not block.get("text"):
            continue
        key = round(block["font_size"], 1)
        weights[key] = weights.get(key, 0) + len(block["text"])
    if not weights:
        return 0.0
    total = sum(weights.values())
    running = 0
    for size in sorted(weights):
        running += weights[size]
        if running >= total / 2:
            return size
    return max(weights)


_EXCLUDED_HEADING_CATEGORIES = {
    "image",
    "page_number",
    "running_header",
    "publication_footer",
    "figure_caption",
    "code_block",
}


_LOWERCASE_TITLE_WORDS = {
    "a",
    "an",
    "and",
    "as",
    "at",
    "by",
    "for",
    "from",
    "in",
    "of",
    "on",
    "or",
    "the",
    "to",
    "via",
    "vs",
    "with",
}


def _looks_like_title_text(text):
    """Reject OCR noise and running text; keep title-like wording."""
    words = text.split()
    letters = [character for character in text if character.isalpha()]
    if not letters or not words:
        return False
    vowels = sum(character.lower() in "aeiouy" for character in letters)
    if vowels / len(letters) < 0.2:
        return False
    if len(words) == 1:
        return len(text) >= 3
    if sum(len(word) <= 2 for word in words) > len(words) / 2:
        return False
    for index, word in enumerate(words):
        core = word.strip("\"'\u201c\u201d\u2018\u2019()[].,;:!?-")
        if not core:
            return False
        if core.isupper():
            continue
        if index > 0 and core.lower() in _LOWERCASE_TITLE_WORDS:
            continue
        if core[0].isupper() or core[0].isdigit():
            continue
        return False
    return True


def _looks_like_heading_text(block):
    lines = block.get("lines") or block.get("text", "").splitlines()
    if not 1 <= len(lines) <= 3:
        return False
    text = " ".join(block.get("text", "").split())
    if not text or len(text) > 80:
        return False
    words = text.split()
    if len(words) > 10:
        return False
    if not text[0].isupper() and not text[0].isdigit():
        return False
    if text.endswith((".", ",", "!", ";", ":", "-")):
        return False
    return _looks_like_title_text(text)


def detect_typographic_headings(extracted_blocks, document):
    """Find short blocks set larger than the body text as heading candidates.

    This is a fallback for books with no PDF outline and no chapter labels.
    Running headers that repeat across pages, page numbers, sentences, and
    single drop-cap letters are rejected. Two or more distinct headings on
    different pages are needed before the result is used.
    """
    body_size = _weighted_body_font_size(extracted_blocks)
    if body_size <= 0:
        return []
    page_heights = {}
    candidates = []
    for block in extracted_blocks:
        if block["category"] in _EXCLUDED_HEADING_CATEGORIES:
            continue
        font_size = block["font_size"]
        if font_size < body_size * 1.25 or font_size < body_size + 2:
            continue
        if not _looks_like_heading_text(block):
            continue
        page_number = block["page"]
        if page_number not in page_heights:
            page_heights[page_number] = document[page_number - 1].rect.height
        if block["bbox"][1] > page_heights[page_number] * 0.5:
            continue
        title = " ".join(block["text"].split())
        candidates.append({"block": block, "title": title, "page": page_number})

    pages_by_title = {}
    for candidate in candidates:
        pages_by_title.setdefault(candidate["title"], set()).add(candidate["page"])
    candidates = [
        candidate
        for candidate in candidates
        if len(pages_by_title[candidate["title"]]) <= 2
    ]
    candidates.sort(
        key=lambda candidate: (
            candidate["page"],
            candidate["block"]["bbox"][1],
            candidate["block"]["bbox"][0],
        )
    )
    if len(candidates) < 2 or len({c["page"] for c in candidates}) < 2:
        return []
    return candidates
