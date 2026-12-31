"""Block classification and layout heuristics for extracted PDF text."""

import re
from statistics import median


def classify_block(text, font_size, fonts):
    # check explicit labels/font families before font-sizes
    # these are more reliable than just font size on its own
    if text.startswith("CHAPTER "):
        return "chapter_label"

    if text.startswith("Figure "):
        return "figure_caption"

    if fonts and all("Mono" in font for font in fonts):
        return "code_block"

    # provides a fallback for headings without explicit labels
    if font_size >= 35:
        return "chapter_title"

    if font_size >= 20:
        return "section_heading"

    if font_size >= 16:
        return "subheading"

    # anything smaller (paragraph text e.g)
    return "body"


def is_valid_roman_numeral(text):
    # check whether text follows standard roman numeral rules
    pattern = re.compile(
        r"^(?=[MDCLXVI]+$)M{0,4}(CM|CD|D?C{0,3})"
        r"(XC|XL|L?X{0,3})"
        r"(IX|IV|V?I{0,3})$",
        re.IGNORECASE,
    )

    return bool(pattern.fullmatch(text))


def roman_numeral_to_int(numeral):
    # convert a valid roman numeral into an integer

    if not is_valid_roman_numeral(numeral):
        return None

    values = {
        "I": 1,
        "V": 5,
        "X": 10,
        "L": 50,
        "C": 100,
        "D": 500,
        "M": 1000,
    }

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


def normalise_canto_numeral(text):
    # corrects any known OCR substitutions in canto headings

    numeral = text.strip().upper()

    # keeps corrections limited to observed heading errors
    # applying broad OCR corrections to body text can alter content that is legitimate
    corrections = {
        "EXIII": "CXIII",
        "EX": "CX",
        "ELL": "CII",
        "ELLI": "CIII",
    }

    return corrections.get(numeral, numeral)


def detect_canto_headings(extracted_blocks, document):
    # detects canto headings using typography, position, and text

    candidates = []
    page_heights = {}

    for block in extracted_blocks:
        page_number = block["page"]
        if page_number not in page_heights:
            page_heights[page_number] = document[page_number - 1].rect.height
        page_height = page_heights[page_number]

        # inspects individual spans
        # blocks can contain both a large decorative character
        # and a smaller roman numeral
        numeral_span = None

        for span in block["spans"]:
            original_text = span["text"].strip()
            numeral = normalise_canto_numeral(original_text)

            if is_valid_roman_numeral(numeral):
                numeral_span = span
                break

        if numeral_span is None:
            continue

        original_text = numeral_span["text"].strip()
        numeral = normalise_canto_numeral(original_text)

        # uses the numeral's own geometry rather than the whole text block's
        # this avoids misclassifying headings with oversized drop caps
        span_y0 = numeral_span["bbox"][1]
        normalized_y = span_y0 / page_height
        font_size = numeral_span["size"]

        # requires both suitable typography and a position near the page top
        if not (20 <= font_size <= 40 and normalized_y <= 0.17):
            continue

        candidates.append(
            {
                "page": block["page"],
                "number": numeral,
                "value": roman_numeral_to_int(numeral),
                "type": (
                    "ocr_corrected"
                    if numeral != original_text.upper()
                    else "standalone"
                ),
                "block": block,
            }
        )

    candidates.sort(key=lambda candidate: candidate["page"])

    return candidates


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


def _merge_drop_cap(fragment_block, following_block, fragment_detail):
    fragment = fragment_detail["text"].strip()
    following_lines = following_block.get("lines", [])
    following_details = following_block.get("line_details", [])
    if (
        len(fragment) != 1
        or not fragment.isalpha()
        or not fragment.isupper()
        or not following_lines
        or not following_details
    ):
        return False

    following_detail = following_details[0]
    fragment_bbox = fragment_detail["bbox"]
    following_bbox = following_detail["bbox"]
    gap = following_bbox[0] - fragment_bbox[2]
    overlap = min(fragment_bbox[3], following_bbox[3]) - max(
        fragment_bbox[1], following_bbox[1]
    )
    following_text = following_lines[0].lstrip()
    if (
        following_block["page"] != fragment_block["page"]
        or gap < 0
        or gap > 5
        or overlap <= 0
        or not following_text
        or not following_text[0].isalpha()
        or not following_text[0].isupper()
    ):
        return False

    following_block["lines"] = [fragment + following_text] + following_lines[1:]
    following_block["text"] = "\n".join(following_block["lines"])
    following_block["line_details"] = [
        {
            "text": fragment + following_detail["text"].lstrip(),
            "bbox": (
                min(fragment_bbox[0], following_bbox[0]),
                min(fragment_bbox[1], following_bbox[1]),
                max(fragment_bbox[2], following_bbox[2]),
                max(fragment_bbox[3], following_bbox[3]),
            ),
        },
        *following_details[1:],
    ]
    return True


def _prepare_fiction_chapter_blocks(content_blocks, headings):
    if not headings:
        return content_blocks

    headings_by_block = {id(item["block"]): item for item in headings}
    result = []
    skip_ids = set()

    for index, block in enumerate(content_blocks):
        if id(block) in skip_ids:
            continue
        heading = headings_by_block.get(id(block))
        if heading is None:
            result.append(block)
            continue

        chapter_label = dict(block)
        chapter_label.update(
            {
                "text": f"CHAPTER {heading['label']}",
                "lines": [f"CHAPTER {heading['label']}"],
                "category": "chapter_label",
            }
        )
        result.append(chapter_label)

        lines = block.get("lines", [])[1:]
        details = block.get("line_details", [])[1:]
        if not lines:
            continue

        remainder = dict(block)
        remainder.update(
            {
                "text": "\n".join(lines),
                "lines": lines,
                "line_details": details,
                "category": "body",
            }
        )

        following_index = index + 1
        if (
            len(lines) == 1
            and len(details) == 1
            and following_index < len(content_blocks)
            and id(content_blocks[following_index]) not in headings_by_block
        ):
            following_original = content_blocks[following_index]
            following = dict(following_original)
            following["lines"] = list(following_original.get("lines", []))
            following["line_details"] = [
                dict(item) for item in following_original.get("line_details", [])
            ]
            if _merge_drop_cap(remainder, following, details[0]):
                skip_ids.add(id(following_original))
                result.append(following)
                continue

        result.append(remainder)

    return result


def reconstruct_visual_lines(blocks):
    """
    Reconstruct visual lines from extracted PDF blocks.

    This is an initial diagnostic implementation.
    It preserves the original blocks and creates separate line records.
    """

    line_records = []

    for block_index, block in enumerate(blocks):
        for line in block["line_details"]:
            x0, y0, x1, y1 = line["bbox"]

            line_records.append(
                {
                    "block_index": block_index,
                    "text": line["text"],
                    "x0": x0,
                    "y0": y0,
                    "x1": x1,
                    "y1": y1,
                    "font_size": block["font_size"],
                    "fonts": block["fonts"],
                    "category": block["category"],
                    "page": block["page"],
                }
            )

    # Keep the original records separate from the reconstructed output.
    line_records.sort(key=lambda line: (line["page"], line["y0"], line["x0"]))

    # Diagnostic: find horizontally adjacent lines with similar vertical positions.
    candidate_pairs = []

    for i, left in enumerate(line_records):
        for right in line_records[i + 1 :]:
            if right["page"] != left["page"]:
                break

            # Only reconstruct fragments from separate original blocks.
            if left["block_index"] == right["block_index"]:
                continue

            # Only compare fragments whose vertical positions overlap.
            overlap = min(left["y1"], right["y1"]) - max(left["y0"], right["y0"])

            if overlap <= 0:
                continue

            # Determine horizontal order and the gap between fragments.
            if left["x1"] <= right["x0"]:
                first, second = left, right
            elif right["x1"] <= left["x0"]:
                first, second = right, left
            else:
                continue

            gap = second["x0"] - first["x1"]

            if gap < 0 or gap > 15:
                continue

            centre_difference = abs(
                (left["y0"] + left["y1"]) / 2 - (right["y0"] + right["y1"]) / 2
            )

            average_size = (left["font_size"] + right["font_size"]) / 2

            relative_gap = gap / average_size if average_size else 0

            size_difference = abs(left["font_size"] - right["font_size"])

            # Apply provisional matching criteria for diagnostics.
            if centre_difference > 4:
                continue

            if size_difference > 2:
                continue

            if relative_gap > 0.3 or gap > 4:
                continue

            # Avoid joining fragments that contain almost no readable text.
            combined_text = first["text"] + second["text"]
            alphanumeric_count = sum(character.isalnum() for character in combined_text)

            if alphanumeric_count < 3:
                continue

            candidate_pairs.append(
                {
                    "page": left["page"],
                    "first": first,
                    "second": second,
                    "gap": gap,
                    "overlap": overlap,
                    "centre_difference": centre_difference,
                    "relative_gap": relative_gap,
                    "size_difference": size_difference,
                }
            )

    # Create reconstructed lines, merging only confirmed fragment pairs.
    reconstructed_lines = []
    consumed_lines = set()

    # Map both fragments to their confirmed candidate pair.
    pair_lookup = {}

    for pair in candidate_pairs:
        pair_lookup[id(pair["first"])] = pair
        pair_lookup[id(pair["second"])] = pair

    for line in line_records:
        line_id = id(line)

        # Skip fragments that have already been included in a merged line.
        if line_id in consumed_lines:
            continue

        pair = pair_lookup.get(line_id)

        if pair is not None:
            first = pair["first"]
            second = pair["second"]

            # Mark both original fragments as consumed.
            consumed_lines.add(id(first))
            consumed_lines.add(id(second))

            # Combine the original text without modifying either fragment.
            combined_text = first["text"] + second["text"]

            reconstructed_lines.append(
                {
                    "page": first["page"],
                    "text": combined_text,
                    "bbox": (
                        min(first["x0"], second["x0"]),
                        min(first["y0"], second["y0"]),
                        max(first["x1"], second["x1"]),
                        max(first["y1"], second["y1"]),
                    ),
                    "x0": min(first["x0"], second["x0"]),
                    "y0": min(first["y0"], second["y0"]),
                    "x1": max(first["x1"], second["x1"]),
                    "y1": max(first["y1"], second["y1"]),
                    "fragments": [first, second],
                }
            )

        else:
            # Preserve unmatched lines exactly as they were extracted.
            reconstructed_lines.append(
                {
                    "page": line["page"],
                    "text": line["text"],
                    "bbox": (
                        line["x0"],
                        line["y0"],
                        line["x1"],
                        line["y1"],
                    ),
                    "x0": line["x0"],
                    "y0": line["y0"],
                    "x1": line["x1"],
                    "y1": line["y1"],
                    "fragments": [line],
                }
            )

    # Restore visual reading order.
    reconstructed_lines.sort(key=lambda line: (line["page"], line["y0"], line["x0"]))

    return reconstructed_lines


def segment_stanzas(reconstructed_lines, gap_ratio=1.8, vertical_tolerance=3.0):
    """Split at large page-relative gaps where adjacent lines match in style.

    A gap must be at least 1.8x the page median and have matching categories,
    overlapping fonts, and font sizes within 0.5 pt. The gap ratio is retained
    with each boundary for review against the original page layout.
    """
    rows_by_page = {}

    for line in reconstructed_lines:
        rows = rows_by_page.setdefault(line["page"], [])
        y_center = (line["y0"] + line["y1"]) / 2

        if rows and abs(y_center - rows[-1]["y_center"]) <= vertical_tolerance:
            row = rows[-1]
            row["lines"].append(line)
            row["y_center"] = sum(
                (item["y0"] + item["y1"]) / 2 for item in row["lines"]
            ) / len(row["lines"])
            row["bbox"] = (
                min(row["bbox"][0], line["x0"]),
                min(row["bbox"][1], line["y0"]),
                max(row["bbox"][2], line["x1"]),
                max(row["bbox"][3], line["y1"]),
            )
        else:
            rows.append(
                {
                    "page": line["page"],
                    "y_center": y_center,
                    "bbox": (line["x0"], line["y0"], line["x1"], line["y1"]),
                    "lines": [line],
                }
            )

    for rows in rows_by_page.values():
        for row in rows:
            source_fragments = {
                fragment["block_index"]: fragment
                for line in row["lines"]
                for fragment in line["fragments"]
            }
            row["categories"] = {
                fragment["category"] for fragment in source_fragments.values()
            }
            row["fonts"] = {
                font
                for fragment in source_fragments.values()
                for font in fragment["fonts"]
            }
            row["font_size"] = median(
                fragment["font_size"] for fragment in source_fragments.values()
            )

    stanzas = []
    current_stanza = None

    for page_number in sorted(rows_by_page):
        rows = rows_by_page[page_number]
        gaps = [
            rows[index]["y_center"] - rows[index - 1]["y_center"]
            for index in range(1, len(rows))
        ]
        normal_spacing = median(gaps) if gaps else 0

        for index, row in enumerate(rows):
            break_before = None
            if index and normal_spacing > 0:
                gap = row["y_center"] - rows[index - 1]["y_center"]
                ratio = gap / normal_spacing
                previous_row = rows[index - 1]
                categories_match = row["categories"] == previous_row["categories"]
                fonts_overlap = bool(row["fonts"] & previous_row["fonts"])
                font_size_difference = abs(row["font_size"] - previous_row["font_size"])
                previous_row_has_text = any(
                    character.isalnum()
                    for line in previous_row["lines"]
                    for character in line["text"]
                )
                row_has_text = any(
                    character.isalnum()
                    for line in row["lines"]
                    for character in line["text"]
                )

                if (
                    ratio >= gap_ratio
                    and categories_match
                    and fonts_overlap
                    and font_size_difference < 0.5
                    and previous_row_has_text
                    and row_has_text
                ):
                    break_before = {
                        "gap": gap,
                        "normal_spacing": normal_spacing,
                        "ratio": ratio,
                        "categories_match": categories_match,
                        "fonts_overlap": fonts_overlap,
                        "font_size_difference": font_size_difference,
                    }

            if current_stanza is None or break_before is not None:
                current_stanza = {
                    "start_page": page_number,
                    "end_page": page_number,
                    "rows": [],
                    "break_before": break_before,
                }
                stanzas.append(current_stanza)

            current_stanza["rows"].append(row)
            current_stanza["end_page"] = page_number

    for stanza in stanzas:
        stanza["lines"] = [line for row in stanza["rows"] for line in row["lines"]]
        stanza["text"] = "\n".join(
            " ".join(line["text"] for line in row["lines"]) for row in stanza["rows"]
        )

    return stanzas
