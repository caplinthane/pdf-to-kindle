import pymupdf
import re
import sys
import time
from pathlib import Path
from statistics import median

from .azw3_writer import Azw3ExportError, write_azw3
from .azw3_validation import validate_azw3
from .epub_writer import default_epub_path, write_epub
from .text_cleanup import clean_text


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
        paths = []
        for index, candidate in enumerate(group):
            options = [[candidate]]
            for previous_index in range(index):
                previous = group[previous_index]
                if previous["value"] >= candidate["value"]:
                    continue
                options.append(paths[previous_index] + [candidate])
            paths.append(
                max(
                    options,
                    key=lambda path: (
                        len(path),
                        path[0]["value"] == 1,
                        sum(
                            path[item]["value"] == path[item - 1]["value"] + 1
                            for item in range(1, len(path))
                        ),
                        -path[0]["page"],
                    ),
                )
            )
        if paths:
            sequence = max(
                paths,
                key=lambda path: (
                    len(path),
                    path[0]["value"] == 1,
                    sum(
                        path[item]["value"] == path[item - 1]["value"] + 1
                        for item in range(1, len(path))
                    ),
                    -path[0]["page"],
                ),
            )
            if len(sequence) > len(best_sequence):
                best_sequence = sequence

    return best_sequence if len(best_sequence) >= 3 else []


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
                font_size_difference = abs(
                    row["font_size"] - previous_row["font_size"]
                )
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
        stanza["lines"] = [
            line for row in stanza["rows"] for line in row["lines"]
        ]
        stanza["text"] = "\n".join(
            " ".join(line["text"] for line in row["lines"])
            for row in stanza["rows"]
        )

    return stanzas


def _extract_epub_image_block(
    image_block, page_number, page_rect, has_page_text
):
    image_data = image_block.get("image")
    if not isinstance(image_data, bytes):
        return None

    x0, y0, x1, y1 = image_block["bbox"]
    page_area = page_rect.width * page_rect.height
    image_area = max(0, x1 - x0) * max(0, y1 - y0)
    is_full_page_image = bool(page_area and image_area / page_area >= 0.85)

    # Full-page images on text pages are scan backgrounds. Keep page-one
    # artwork as the cover even when the PDF also contains cover text.
    if (
        page_area
        and is_full_page_image
        and has_page_text
        and page_number != 1
    ):
        return None

    image_format = image_block.get("ext", "").lower()
    if image_format in {"jpg", "jpeg"}:
        image_format = "jpeg"
    if image_block.get("mask") or image_format not in {"jpeg", "png"}:
        try:
            pixmap = pymupdf.Pixmap(image_data)
            if image_block.get("mask"):
                mask = pymupdf.Pixmap(image_block["mask"])
                pixmap = pymupdf.Pixmap(pixmap, mask)
            image_data = pixmap.tobytes("png")
            image_format = "png"
        except Exception as error:
            print(
                f"Skipping unsupported image on page {page_number}: {error}"
            )
            return None

    return {
        "page": page_number,
        "text": "",
        "lines": [],
        "line_details": [],
        "font_size": 0,
        "category": "image",
        "fonts": [],
        "bbox": image_block["bbox"],
        "spans": [],
        "image_data": image_data,
        "image_ext": image_format,
        "alt": f"Illustration on page {page_number}",
        "width": image_block.get("width"),
        "height": image_block.get("height"),
        "is_cover": page_number == 1 and is_full_page_image,
    }


# extracts text and layout metadata from the pdf for structure analysis
def extract_pdf(filename, progress_callback=None):
    document = pymupdf.open(filename)

    extraction_start = time.perf_counter()

    extracted_blocks = []

    page_count = len(document)
    for page_index in range(page_count):
        page = document[page_index]
        page_rect = page.rect
        page_height = page_rect.height
        if progress_callback is None:
            print(
                f"\rExtracting PDF: page {page_index + 1}/{page_count}",
                end="",
                flush=True,
            )
        else:
            progress_callback(page_index + 1, page_count)
        # uses dictionary extraction to retain font, size, and position
        # information that plain text extraction would otherwise discard
        page_data = page.get_text("dict")

        if not isinstance(page_data, dict):
            continue

        has_page_text = any(
            "lines" in page_block
            and any(
                "".join(
                    span.get("text", "") for span in line.get("spans", [])
                ).strip()
                for line in page_block["lines"]
            )
            for page_block in page_data["blocks"]
        )

        for block in page_data["blocks"]:
            if block.get("type") == 1:
                image_data = _extract_epub_image_block(
                    block,
                    page_index + 1,
                    page_rect,
                    has_page_text,
                )
                if image_data is not None:
                    extracted_blocks.append(image_data)
                continue

            # OCR for scanned PDFs is a separate step since scans contain no
            # extractable text. Standalone page images are preserved above.
            if "lines" not in block:
                continue

            block_lines = []
            line_details = []
            block_font_sizes = []
            block_fonts = set()
            block_spans = []

            for line in block["lines"]:
                spans = line["spans"]

                if not spans:
                    continue

                line_text = "".join(span["text"] for span in spans)
                line_text = clean_text(line_text).strip()

                if not line_text:
                    continue

                block_lines.append(line_text)
                line_details.append(
                    {"text": line_text, "bbox": line["bbox"]}
                )

                for span in spans:
                    block_font_sizes.append(span["size"])
                    block_fonts.add(span["font"])

                    # preserve span-level metadata
                    # a single block can contain text with different font and sizes
                    block_spans.append(
                        {
                            "text": span["text"],
                            "font": span["font"],
                            "size": span["size"],
                            "bbox": span["bbox"],
                            "flags": span["flags"],
                            "color": span["color"],
                        }
                    )

            if not block_lines:
                continue

            block_text = "\n".join(block_lines)

            largest_size = max(block_font_sizes)

            category = classify_block(" ".join(block_lines), largest_size, block_fonts)

            # get block position on the page
            x0, y0, x1, y1 = block["bbox"]

            # removes page furniture before structural analysis
            # OCR can confuse digits with similar looking letters
            # so this allows common substitutions when identifying page numbers
            if category == "body":

                page_number_text = re.sub(r"\s+", "", block_text)

                is_page_number_candidate = bool(
                    re.fullmatch(
                        # OCR can render zero as a degree symbol in page numbers.
                        r"[0-9Il|!uOoSsZz.°º]{1,5}",
                        page_number_text,
                        re.IGNORECASE,
                    )
                )

                if (
                    is_page_number_candidate
                    and y0 > page_height - 80
                    and largest_size <= 16
                ):
                    category = "page_number"

                # running headers near the top of the page are not book content
                elif y1 < 70:
                    category = "running_header"

            block_data = {
                "page": page_index + 1,
                "text": block_text,
                "lines": block_lines,
                # keeps individual line positions so fragmented text can
                # later be reconstructed in the original order
                "line_details": line_details,
                "font_size": largest_size,
                "category": category,
                "fonts": sorted(block_fonts),
                "bbox": block["bbox"],
                "spans": block_spans,
            }

            extracted_blocks.append(block_data)

    extraction_time = time.perf_counter() - extraction_start
    return document, extracted_blocks, extraction_time


def analyze_structure(extracted_blocks, document):
    excluded_categories = {
        "page_number",
        "running_header",
        "publication_footer",
    }
    canto_candidates = detect_canto_headings(extracted_blocks, document)
    fiction_headings = []
    if not canto_candidates and not any(
        block["category"] == "chapter_label" for block in extracted_blocks
    ):
        fiction_headings = detect_fiction_chapter_headings(
            extracted_blocks, document
        )

    fiction_heading_ids = {id(item["block"]) for item in fiction_headings}
    content_blocks = [
        block
        for block in extracted_blocks
        if block["category"] not in excluded_categories
        or id(block) in fiction_heading_ids
    ]
    if fiction_headings:
        content_blocks = _prepare_fiction_chapter_blocks(
            content_blocks, fiction_headings
        )

    chapters = []
    current_chapter = None
    collecting_title = False

    for block in content_blocks:
        if block["category"] == "chapter_label":
            if current_chapter:
                current_chapter["title"] = " ".join(
                    " ".join(current_chapter["title_parts"]).split()
                )
                del current_chapter["title_parts"]
                chapters.append(current_chapter)

            current_chapter = {
                "number": block["text"].replace("CHAPTER", "").strip(),
                "title_parts": [],
                "blocks": [],
            }
            collecting_title = True
            continue

        if current_chapter is not None:
            if collecting_title and block["category"] == "chapter_title":
                current_chapter["title_parts"].append(block["text"])
                continue
            collecting_title = False
            current_chapter["blocks"].append(block)

    if current_chapter is not None:
        current_chapter["title"] = " ".join(
            " ".join(current_chapter["title_parts"]).split()
        )
        del current_chapter["title_parts"]
        chapters.append(current_chapter)

    for chapter in chapters:
        chapter["intro_blocks"] = []
        chapter["sections"] = []
        current_section = None
        current_subsection = None

        for block in chapter["blocks"]:
            if block["category"] == "section_heading":
                current_section = {
                    "heading": block,
                    "blocks": [],
                    "subsections": [],
                }
                chapter["sections"].append(current_section)
                current_subsection = None
            elif block["category"] == "subheading":
                if current_section is not None:
                    current_subsection = {"heading": block, "blocks": []}
                    current_section["subsections"].append(current_subsection)
                else:
                    chapter["intro_blocks"].append(block)
            elif current_subsection is not None:
                current_subsection["blocks"].append(block)
            elif current_section is not None:
                current_section["blocks"].append(block)
            else:
                chapter["intro_blocks"].append(block)

    heading_blocks = {
        id(candidate["block"]): candidate for candidate in canto_candidates
    }
    cantos = []
    unassigned_blocks = []
    current_canto = None

    for block in content_blocks:
        candidate = heading_blocks.get(id(block))
        if candidate is not None:
            current_canto = {
                "number": candidate["number"],
                "value": candidate["value"],
                "type": candidate["type"],
                "heading": block,
                "blocks": [],
            }
            cantos.append(current_canto)
        elif current_canto is None:
            unassigned_blocks.append(block)
        else:
            current_canto["blocks"].append(block)

    reconstructed_canto_lines = {}
    stanzas_by_canto = {}
    for canto in cantos:
        lines = reconstruct_visual_lines(canto["blocks"])
        stanzas = segment_stanzas(lines)
        reconstructed_canto_lines[canto["number"]] = lines
        stanzas_by_canto[canto["number"]] = stanzas
        canto["stanzas"] = stanzas

    return {
        "content_blocks": content_blocks,
        "chapters": chapters,
        "canto_candidates": canto_candidates,
        "cantos": cantos,
        "unassigned_blocks": unassigned_blocks,
        "reconstructed_canto_lines": reconstructed_canto_lines,
        "stanzas_by_canto": stanzas_by_canto,
    }


def main():
    filename = input("Enter PDF filename: ")
    document, extracted_blocks, extraction_time = extract_pdf(filename)
    structure = analyze_structure(extracted_blocks, document)
    metadata = document.metadata or {}
    title = metadata.get("title") or Path(filename).stem
    creator = metadata.get("author") or ""
    epub_path = default_epub_path(filename)
    write_epub(structure, title, creator, epub_path)

    print(f"\nExtracted {len(extracted_blocks)} blocks from {len(document)} pages.")
    print(
        f"Organised {len(structure['chapters'])} chapters and "
        f"{len(structure['cantos'])} Cantos."
    )
    print(
        f"Detected {sum(len(stanzas) for stanzas in structure['stanzas_by_canto'].values())} stanzas."
    )
    print(
        f"Included {sum(block['category'] == 'image' for block in structure['content_blocks'])} images."
    )
    print(f"PDF extraction completed in {extraction_time:.2f} seconds.")
    print(f"EPUB saved to {epub_path}.")
    document.close()

    try:
        azw3_path = write_azw3(epub_path)
    except Azw3ExportError as error:
        print(f"AZW3 export failed: {error}")
        return 1

    validation = validate_azw3(azw3_path)
    if not validation.valid:
        print(f"AZW3 validation failed for {azw3_path}:")
        for error in validation.errors:
            print(f"  {error}")
        return 1

    print(
        f"AZW3 structure checked: {validation.record_count} records, "
        f"{validation.text_record_count} text records."
    )
    print(f"AZW3 saved to {azw3_path}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
