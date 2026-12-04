import pymupdf
import re
import time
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

    for block in extracted_blocks:
        page_height = document[block["page"] - 1].rect.height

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


def group_visual_rows(page_blocks, vertical_tolerance=3.0):
    # groups extracted text fragments into visually aligned rows

    page_lines = []

    for block in page_blocks:

        for line in block["line_details"]:

            x0, y0, x1, y1 = line["bbox"]

            page_lines.append(
                {
                    "text": line["text"],
                    "bbox": line["bbox"],
                    "x0": x0,
                    "y0": y0,
                    "y1": y1,
                    "y_center": (y0 + y1) / 2,
                }
            )

    # Sort fragments by vertical position.
    page_lines.sort(key=lambda line: line["y_center"])

    visual_rows = []

    for line in page_lines:

        if not visual_rows:
            visual_rows.append([line])
            continue

        current_row = visual_rows[-1]

        row_center = sum(item["y_center"] for item in current_row) / len(current_row)

        # pdf extraction can split one visual row into separate fragments
        # this groups nearby fragments so their original horizontal arrangement
        # can be reconstructed
        if abs(line["y_center"] - row_center) <= vertical_tolerance:
            current_row.append(line)
        else:
            visual_rows.append([line])

    # Sort fragments within each row from left to right.
    for row in visual_rows:
        row.sort(key=lambda line: line["x0"])

    return visual_rows


def build_page_layout(page_blocks):
    # builds a structured representation of a page's visual layout

    visual_rows = group_visual_rows(page_blocks)

    page_layout = {
        "page": page_blocks[0]["page"] if page_blocks else None,
        "rows": [],
    }

    for row in visual_rows:

        x0 = min(fragment["bbox"][0] for fragment in row)
        y0 = min(fragment["bbox"][1] for fragment in row)
        x1 = max(fragment["bbox"][2] for fragment in row)
        y1 = max(fragment["bbox"][3] for fragment in row)

        row_center = sum(fragment["y_center"] for fragment in row) / len(row)

        page_layout["rows"].append(
            {
                "x0": x0,
                "y_center": row_center,
                "bbox": (x0, y0, x1, y1),
                "fragments": row,
            }
        )

    return page_layout


# extracts text and layout metadata from the pdf for structure analysis
def main():
    filename = input("Enter PDF filename: ")

    document = pymupdf.open(filename)

    extraction_start = time.perf_counter()

    extracted_blocks = []

    for page_index in range(len(document)):
        print(
            f"\rExtracting PDF: page {page_index + 1}/{len(document)}",
            end="",
            flush=True,
        )
        # uses dictionary extraction to retain font, size, and position
        # information that plain text extraction would otherwise discard
        page_data = document[page_index].get_text("dict")

        if not isinstance(page_data, dict):
            continue

        for block in page_data["blocks"]:
            # ignores image-only blocks here
            # OCR for scanned pdfs is a separate step since they contain no extracted text
            if "lines" not in block:
                continue

            block_lines = []
            block_font_sizes = []
            block_fonts = set()
            block_spans = []

            for line in block["lines"]:
                spans = line["spans"]

                if not spans:
                    continue

                line_text = "".join(span["text"] for span in spans)
                line_text = line_text.replace("\x07", "").strip()

                if not line_text:
                    continue

                block_lines.append(line_text)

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

            page_height = document[page_index].rect.height

            # removes page furniture before structural analysis
            # OCR can confuse digits with similar looking letters
            # so this allows common substitutions when identifying page numbers
            if category == "body":

                page_number_text = re.sub(r"\s+", "", block_text)

                is_page_number_candidate = bool(
                    re.fullmatch(
                        r"[0-9Il|!uOoSsZz.]{1,5}",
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
                "line_details": [
                    {
                        "text": "".join(span["text"] for span in line["spans"])
                        .replace("\x07", "")
                        .strip(),
                        "bbox": line["bbox"],
                    }
                    for line in block["lines"]
                    if line["spans"]
                    and "".join(span["text"] for span in line["spans"])
                    .replace("\x07", "")
                    .strip()
                ],
                "font_size": largest_size,
                "category": category,
                "fonts": sorted(block_fonts),
                "bbox": block["bbox"],
                "spans": block_spans,
            }

            extracted_blocks.append(block_data)

    # keeps page furniture in extracted_blocks for reference
    # excludes it from the content used to build chapters/cantos
    excluded_categories = {
        "page_number",
        "running_header",
        "publication_footer",
    }

    content_blocks = []

    for block in extracted_blocks:
        if block["category"] not in excluded_categories:
            content_blocks.append(block)

    # Detect Canto headings
    canto_candidates = detect_canto_headings(extracted_blocks, document)

    print("\n========== CANTO DETECTION ==========")

    for candidate in canto_candidates:
        print(
            f"Page {candidate['page']} | "
            f"Canto {candidate['number']} "
            f"({candidate['value']}) | "
            f"Type: {candidate['type']}"
        )

    print("Total Canto headings detected:", len(canto_candidates))

    print("========== END CANTO DETECTION ==========")

    # builds chapters by treating each chapter label as a boundary
    # title blocks immediately following the label are collected separately
    # so they don't become part of the chapter's body content
    chapters = []
    current_chapter = None
    collecting_title = False

    for block in content_blocks:

        if block["category"] == "chapter_label":

            # finalise the previous chapter before starting the next one
            if current_chapter:
                current_chapter["title"] = " ".join(
                    " ".join(current_chapter["title_parts"]).split()
                )
                del current_chapter["title_parts"]
                chapters.append(current_chapter)

            chapter_number = block["text"].replace("CHAPTER", "").strip()

            current_chapter = {
                "number": chapter_number,
                "title_parts": [],
                "blocks": [],
            }

            collecting_title = True
            continue

        # the final chapter has no following label to trigger the finalisation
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

    # divide each chapter into sections and subsections while preserving
    # introductory content that appears before the first section heading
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

                    current_subsection = {
                        "heading": block,
                        "blocks": [],
                    }

                    current_section["subsections"].append(current_subsection)

                else:
                    # a subheading without a parent section is retained
                    # as introductory content rather than being discarded
                    chapter["intro_blocks"].append(block)

            else:
                if current_subsection is not None:
                    current_subsection["blocks"].append(block)

                elif current_section is not None:
                    current_section["blocks"].append(block)

                else:
                    chapter["intro_blocks"].append(block)

    # organise content using detected canto headings as boundaries
    # this uses the same general approach as chapter organisation
    # but identifies headings through typography and roman numeral detection
    cantos = []

    unassigned_blocks = []

    # uses the actual heading blocks as identifiers
    # this lets us recognise them when iterating through content_blocks
    canto_heading_blocks = {
        id(candidate["block"]): candidate for candidate in canto_candidates
    }

    current_canto = None

    for block in content_blocks:

        candidate = canto_heading_blocks.get(id(block))

        # start a new canto whenever a detected heading is encountered
        if candidate is not None:

            current_canto = {
                "number": candidate["number"],
                "value": candidate["value"],
                "type": candidate["type"],
                "heading": block,
                "blocks": [],
            }

            cantos.append(current_canto)
            continue

        # preserve front matter or introductory content that appears before
        # the first detected canto instead of assigning it arbitrarily
        if current_canto is None:
            unassigned_blocks.append(block)

        else:
            current_canto["blocks"].append(block)

    print("\n========== CANTO ORGANISATION ==========")
    print("Cantos found:", len(cantos))
    print("Blocks before first Canto:", len(unassigned_blocks))

    print("\n========== CANTO CONTENT COUNTS ==========")

    for canto in cantos:
        blocks = canto["blocks"]

        if blocks:
            first_page = blocks[0]["page"]
            last_page = blocks[-1]["page"]
        else:
            first_page = None
            last_page = None

        print(
            f"Canto {canto['number']} | "
            f"Blocks: {len(blocks)} | "
            f"Content pages: {first_page}–{last_page}"
        )

    # analyses unusually large vertical gaps between visual rows
    # in poetry, these gaps can indicate stanza boundaries
    # but spacing alone is not reliable enough to classify automatically
    print("\n========== STANZA GAP ANALYSIS ==========")

    category_comparison_counts = {}
    font_overlap_counts = {}
    size_difference_counts = {
        "under 0.5 pt": 0,
        "0.5–1.5 pt": 0,
        "1.5–3.0 pt": 0,
        "over 3.0 pt": 0,
    }

    stanza_gap_candidates = []

    for canto in cantos:
        # analyses each physical page independently because vertical
        # spacing measurements are only meaningful within the same page
        # layout
        page_numbers = sorted({block["page"] for block in canto["blocks"]})

        for page_number in page_numbers:
            page_blocks = [
                block for block in canto["blocks"] if block["page"] == page_number
            ]

            # map reconstructed lines back to their source blocks so
            # each row can be compared using its original font and category data
            metadata_lookup = {}

            for block in page_blocks:
                for line in block["line_details"]:
                    key = (line["text"], tuple(line["bbox"]))
                    metadata_lookup[key] = block

            rows = build_page_layout(page_blocks)["rows"]

            if len(rows) < 3:
                continue

            gaps = [
                rows[i]["y_center"] - rows[i - 1]["y_center"]
                for i in range(1, len(rows))
            ]

            # uses the page's median line spacing as a baseline
            # this adapts to different font sizes and page layouts better
            # than relying on one fixed vertical-gap measurement
            normal_spacing = median(gaps)

            if normal_spacing <= 0:
                continue

            for i, gap in enumerate(gaps, start=1):
                ratio = gap / normal_spacing

                # ignore ordinary spacing and investigate only gaps
                # that are substantially larger than the page's typical spacing
                if ratio < 1.8:
                    continue

                # recover the original blocks belonging to a visual row
                # this allows spacing candidates to be compared by typography
                def get_row_blocks(row):
                    result = []

                    for fragment in row["fragments"]:
                        key = (fragment["text"], tuple(fragment["bbox"]))
                        block = metadata_lookup.get(key)

                        if block is not None and all(
                            block is not existing for existing in result
                        ):
                            result.append(block)

                    return result

                before_row = rows[i - 1]
                after_row = rows[i]

                before_blocks = get_row_blocks(before_row)
                after_blocks = get_row_blocks(after_row)

                if not before_blocks or not after_blocks:
                    continue

                before_categories = {block["category"] for block in before_blocks}
                after_categories = {block["category"] for block in after_blocks}

                before_fonts = {
                    font for block in before_blocks for font in block["fonts"]
                }
                after_fonts = {
                    font for block in after_blocks for font in block["fonts"]
                }

                before_size = median(block["font_size"] for block in before_blocks)
                after_size = median(block["font_size"] for block in after_blocks)

                size_difference = abs(before_size - after_size)

                if size_difference < 0.5:
                    size_band = "under 0.5 pt"
                elif size_difference < 1.5:
                    size_band = "0.5–1.5 pt"
                elif size_difference < 3.0:
                    size_band = "1.5–3.0 pt"
                else:
                    size_band = "over 3.0 pt"

                category_key = (
                    "same" if before_categories == after_categories else "different"
                )

                font_key = "overlap" if before_fonts & after_fonts else "no overlap"

                category_comparison_counts[category_key] = (
                    category_comparison_counts.get(category_key, 0) + 1
                )

                font_overlap_counts[font_key] = font_overlap_counts.get(font_key, 0) + 1

                size_difference_counts[size_band] += 1

                stanza_gap_candidates.append(
                    {
                        "canto": canto["number"],
                        "page": page_number,
                        "ratio": ratio,
                        "before_size": before_size,
                        "after_size": after_size,
                        "before_categories": before_categories,
                        "after_categories": after_categories,
                        "before_fonts": before_fonts,
                        "after_fonts": after_fonts,
                    }
                )

    print(f"Candidates analysed: {len(stanza_gap_candidates)}")

    print("\nCategory comparisons:")
    for key, count in category_comparison_counts.items():
        print(f"{key}: {count}")

    print("\nFont comparisons:")
    for key, count in font_overlap_counts.items():
        print(f"{key}: {count}")

    print("\nFont-size difference comparisons:")
    for key, count in size_difference_counts.items():
        print(f"{key}: {count}")

    print("\n========== STANZA GAP ANOMALIES ==========")

    # flags spacing candidates with additonal evidence of a layout change
    # these are investigation results, not confirmed stanza boundaries
    stanza_gap_anomalies = []

    for candidate in stanza_gap_candidates:
        size_difference = abs(candidate["before_size"] - candidate["after_size"])

        categories_differ = (
            candidate["before_categories"] != candidate["after_categories"]
        )

        fonts_overlap = bool(candidate["before_fonts"] & candidate["after_fonts"])

        if (
            categories_differ
            or size_difference >= 3.0
            or not fonts_overlap
            or candidate["ratio"] >= 4.0
        ):
            stanza_gap_anomalies.append(
                {
                    "candidate": candidate,
                    "size_difference": size_difference,
                    "categories_differ": categories_differ,
                    "fonts_overlap": fonts_overlap,
                }
            )

    print(f"Anomalies found: {len(stanza_gap_anomalies)}")

    print("\nAnomaly reasons:")

    print(
        "Different categories:",
        sum(item["categories_differ"] for item in stanza_gap_anomalies),
    )

    print(
        "Font-size difference >= 3 pt:",
        sum(item["size_difference"] >= 3.0 for item in stanza_gap_anomalies),
    )

    print(
        "No shared fonts:",
        sum(not item["fonts_overlap"] for item in stanza_gap_anomalies),
    )

    print(
        "Gap ratio >= 4x:",
        sum(item["candidate"]["ratio"] >= 4.0 for item in stanza_gap_anomalies),
    )

    extraction_time = time.perf_counter() - extraction_start

    print(f"\nPDF Extraction completed in {extraction_time:.2f} seconds.")

    document.close()


if __name__ == "__main__":
    main()
