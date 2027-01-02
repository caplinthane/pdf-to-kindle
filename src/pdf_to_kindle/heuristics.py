# Licensed under GNU AGPL-3.0-only. See LICENSE.
"""Block classification and layout heuristics for extracted PDF text."""

from statistics import median

from .cantos import (
    detect_canto_headings,
    is_valid_roman_numeral,
    normalise_canto_numeral,
    roman_numeral_to_int,
)
from .chapter_headings import (
    detect_fiction_chapter_headings,
    detect_typographic_headings,
)

__all__ = [
    "classify_block",
    "detect_canto_headings",
    "weighted_body_font_size",
    "detect_fiction_chapter_headings",
    "detect_typographic_headings",
    "is_valid_roman_numeral",
    "normalise_canto_numeral",
    "reconstruct_visual_lines",
    "roman_numeral_to_int",
    "segment_stanzas",
]


def classify_block(text, font_size, fonts, body_font_size=11.0):
    # check explicit labels/font families before font-sizes
    # these are more reliable than just font size on its own
    if text.startswith("CHAPTER "):
        return "chapter_label"

    if text.startswith("Figure "):
        return "figure_caption"

    if fonts and all("Mono" in font for font in fonts):
        return "code_block"

    # provides a fallback for headings without explicit labels.
    # compare with the body text size, not with fixed point sizes,
    # because books use different body sizes.
    base = body_font_size if body_font_size and body_font_size > 0 else 11.0
    if font_size >= base * 2.5:
        return "chapter_title"

    if font_size >= base * 1.75:
        return "section_heading"

    if font_size >= base * 1.25:
        return "subheading"

    # anything smaller (paragraph text e.g)
    return "body"


def weighted_body_font_size(blocks):
    """Return the font size with the most text, in characters.

    Blocks can be unclassified. Image blocks have no text and are skipped.
    """
    weights = {}
    for block in blocks:
        text = block.get("text") or ""
        size = block.get("font_size") or 0
        if not text or size <= 0:
            continue
        key = round(size, 1)
        weights[key] = weights.get(key, 0) + len(text)
    if not weights:
        return 0.0
    total = sum(weights.values())
    running = 0
    for size in sorted(weights):
        running += weights[size]
        if running >= total / 2:
            return size
    return max(weights)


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
