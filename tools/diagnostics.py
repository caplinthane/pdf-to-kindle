# Licensed under GNU AGPL-3.0-only. See LICENSE.
"""Exploratory PDF diagnostics for inspecting extraction and stanza layout."""

import sys
from io import BytesIO
from statistics import median

from PIL import Image

from pdf_to_kindle.cantos import detect_canto_headings
from pdf_to_kindle.extraction import extract_pdf
from pdf_to_kindle.heuristics import (
    classify_block,
    reconstruct_visual_lines,
    segment_stanzas,
)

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


def analyse_horizontal_layout(page_blocks, page_width):
    # examines how text fragments are distributed horizontally
    # across a physical page

    rows = build_page_layout(page_blocks)["rows"]

    occupied_zones = set()
    multi_zone_rows = 0
    widest_row = 0
    total_fragments = 0

    for row in rows:
        row_zones = set()

        for fragment in row["fragments"]:
            x0, y0, x1, y1 = fragment["bbox"]

            # divide the page into three horizontal regions
            centre_x = (x0 + x1) / 2

            if centre_x < page_width / 3:
                zone = "left"
            elif centre_x < page_width * 2 / 3:
                zone = "middle"
            else:
                zone = "right"

            row_zones.add(zone)
            occupied_zones.add(zone)

        if len(row_zones) > 1:
            multi_zone_rows += 1

        widest_row = max(widest_row, len(row["fragments"]))
        total_fragments += len(row["fragments"])

    return {
        "page": page_blocks[0]["page"],
        "row_count": len(rows),
        "fragment_count": total_fragments,
        "occupied_zones": occupied_zones,
        "multi_zone_rows": multi_zone_rows,
        "widest_row": widest_row,
    }


def run_diagnostics(filename):
    document, extracted_blocks, extraction_time = extract_pdf(filename)
    # excludes it from the content used to build chapters/cantos
    excluded_categories = {
        "page_number",
        "running_header",
        "publication_footer",
    }

    print("\n========== HIDDEN OCR FONT INSPECTION ==========")

    hidden_ocr_blocks = [
        block for block in extracted_blocks if "HiddenHorzOCR" in block["fonts"]
    ]

    print("Total blocks using HiddenHorzOCR:", len(hidden_ocr_blocks))

    category_counts = {}

    for block in hidden_ocr_blocks:
        category = block["category"]
        category_counts[category] = category_counts.get(category, 0) + 1

    print("Categories:", category_counts)

    affected_pages = sorted({block["page"] for block in hidden_ocr_blocks})

    print("Number of affected pages:", len(affected_pages))
    print("First 30 affected pages:", affected_pages[:30])

    print("\nFirst 20 matching blocks:")

    for block in hidden_ocr_blocks[:20]:
        text = block["text"]

        total_chars = len(text.replace(" ", "").replace("\n", ""))

        readable_chars = sum(char.isalnum() for char in text)

        readable_ratio = readable_chars / total_chars if total_chars > 0 else 0

        print(
            f"Page {block['page']} | "
            f"Category: {block['category']} | "
            f"Readable: {readable_ratio:.1%} | "
            f"Text: {repr(text[:150])}"
        )

    print("\n========== LOW READABILITY BLOCKS ==========")

    readability_results = []

    for block in extracted_blocks:
        text = block["text"]

        total_chars = len(text.replace(" ", "").replace("\n", ""))

        if total_chars < 10:
            continue

        readable_chars = sum(char.isalnum() for char in text)

        readable_ratio = readable_chars / total_chars

        readability_results.append(
            {
                "page": block["page"],
                "category": block["category"],
                "fonts": block["fonts"],
                "ratio": readable_ratio,
                "text": text,
                "bbox": block["bbox"],
            }
        )

    readability_results.sort(key=lambda item: item["ratio"])

    print("Blocks analysed:", len(readability_results))

    print("Below 40%:", sum(item["ratio"] < 0.4 for item in readability_results))

    print("40–70%:", sum(0.4 <= item["ratio"] < 0.7 for item in readability_results))

    print("70% and above:", sum(item["ratio"] >= 0.7 for item in readability_results))

    print("\n20 least readable blocks:")

    for item in readability_results[:20]:
        print(
            f"Page {item['page']} | "
            f"Category: {item['category']} | "
            f"Readable: {item['ratio']:.1%} | "
            f"Fonts: {item['fonts']} | "
            f"Text: {repr(item['text'][:120])}"
            f"Position: {tuple(round(v, 1) for v in item['bbox'])} | "
        )

    # extracts image crops for blocks with very low OCR readability
    # this lets us compare the extracted text with the original scanned page
    print("\n========== LOW READABILITY IMAGE CROPS ==========")

    from pathlib import Path

    crop_directory = Path("diagnostic_crops")
    crop_directory.mkdir(exist_ok=True)

    low_readability_blocks = [
        item for item in readability_results if item["ratio"] < 0.4
    ]

    for block_index, item in enumerate(low_readability_blocks, start=1):
        page_number = item["page"]
        page = document[page_number - 1]

        # find the largest embedded image, which is the full-page scan
        images = page.get_images(full=True)

        if not images:
            print(f"Page {page_number}: no embedded image found")
            continue

        largest_image = max(
            images,
            key=lambda image_info: image_info[2] * image_info[3],
        )

        xref = largest_image[0]

        image_data = document.extract_image(xref)
        page_image = Image.open(BytesIO(image_data["image"]))

        # convert PDF coordinates into image pixel coordinates
        page_rect = page.rect

        scale_x = page_image.width / page_rect.width
        scale_y = page_image.height / page_rect.height

        x0, y0, x1, y1 = item["bbox"]

        padding = 15

        crop_box = (
            max(0, int((x0 - padding) * scale_x)),
            max(0, int((y0 - padding) * scale_y)),
            min(page_image.width, int((x1 + padding) * scale_x)),
            min(page_image.height, int((y1 + padding) * scale_y)),
        )

        crop = page_image.crop(crop_box)

        output_path = (
            crop_directory / f"page_{page_number}_block_{block_index}_crop.png"
        )
        crop.save(output_path)

        print(
            f"Page {page_number} | "
            f"Readability: {item['ratio']:.1%} | "
            f"Saved: {output_path}"
        )

    print("\n========== OVERLAPPING BLOCK INSPECTION ==========")

    low_readability_regions = {
        (item["page"], tuple(item["bbox"])) for item in low_readability_blocks
    }

    inspected_pages = {item["page"] for item in low_readability_blocks}

    for page_number in sorted(inspected_pages):
        page_blocks = [
            block for block in extracted_blocks if block["page"] == page_number
        ]

        for first_index, first in enumerate(page_blocks):
            ax0, ay0, ax1, ay1 = first["bbox"]

            for second in page_blocks[first_index + 1 :]:
                bx0, by0, bx1, by1 = second["bbox"]

                overlap_x = max(0, min(ax1, bx1) - max(ax0, bx0))

                overlap_y = max(0, min(ay1, by1) - max(ay0, by0))

                if overlap_x <= 0 or overlap_y <= 0:
                    continue

                first_flagged = (
                    page_number,
                    tuple(first["bbox"]),
                ) in low_readability_regions

                second_flagged = (
                    page_number,
                    tuple(second["bbox"]),
                ) in low_readability_regions

                if not first_flagged and not second_flagged:
                    continue

                print(
                    f"\nPage {page_number} | "
                    f"Overlap: {overlap_x:.1f} x "
                    f"{overlap_y:.1f} pt"
                )

                print(f"  A: {first['category']} | " f"{first['text'][:100]!r}")

                print(f"  B: {second['category']} | " f"{second['text'][:100]!r}")

    print("\n========== VISUAL REGION NEIGHBOUR INSPECTION ==========")

    for item in low_readability_blocks:
        target_bbox = item["bbox"]

        tx0, ty0, tx1, ty1 = target_bbox

        neighbours = []

        for block in extracted_blocks:
            if block["page"] != item["page"]:
                continue

            x0, y0, x1, y1 = block["bbox"]

            # Calculate overlap between the bounding boxes
            overlap_x = max(0, min(tx1, x1) - max(tx0, x0))
            overlap_y = max(0, min(ty1, y1) - max(ty0, y0))

            # Ignore blocks that overlap the visual region
            if overlap_x > 0 and overlap_y > 0:
                continue

            # Determine the relative position of the neighbouring block
            if x1 <= tx0:
                horizontal_position = "left"
                horizontal_gap = tx0 - x1
            elif x0 >= tx1:
                horizontal_position = "right"
                horizontal_gap = x0 - tx1
            else:
                horizontal_position = "overlapping"
                horizontal_gap = 0

            if y1 <= ty0:
                vertical_position = "above"
                vertical_gap = ty0 - y1
            elif y0 >= ty1:
                vertical_position = "below"
                vertical_gap = y0 - ty1
            else:
                vertical_position = "overlapping"
                vertical_gap = 0

            distance = (horizontal_gap**2 + vertical_gap**2) ** 0.5

            direction = f"{vertical_position}-{horizontal_position}"

            neighbour_area = max(0, x1 - x0) * max(0, y1 - y0)
            target_area = max(0, tx1 - tx0) * max(0, ty1 - ty0)

            overlap_area = overlap_x * overlap_y

            overlap_ratio = overlap_area / neighbour_area if neighbour_area > 0 else 0

            neighbours.append(
                {
                    "distance": distance,
                    "category": block["category"],
                    "text": block["text"],
                    "bbox": block["bbox"],
                    "direction": direction,
                    "overlap_ratio": overlap_ratio,
                    "vertical_center": (y0 + y1) / 2,
                }
            )

        neighbours.sort(key=lambda block: block["distance"])

        print(f"Target vertical centre: {(ty0 + ty1) / 2:.1f} pt")

        print(f"\nPage {item['page']} | " f"Visual region: {item['text'][:80]!r}")

        for neighbour in neighbours[:5]:
            print(
                f"  Distance: {neighbour['distance']:.1f} pt | "
                f"Position: {neighbour['direction']} |"
                f"Category: {neighbour['category']} | "
                f"Text: {neighbour['text'][:120]!r}"
                f"Overlap: {neighbour['overlap_ratio']:.1%} | "
                f"Y-centre: {neighbour['vertical_center']:.1f} pt | "
            )

    content_blocks = []

    for block in extracted_blocks:
        if block["category"] not in excluded_categories:
            content_blocks.append(block)

        # Inspect page-wide horizontal text distribution
    page_groups = {}

    for block in content_blocks:
        page_groups.setdefault(block["page"], []).append(block)

    page_layout_summaries = []

    for page_number, page_blocks in page_groups.items():
        page_width = document[page_number - 1].rect.width

        summary = analyse_horizontal_layout(page_blocks, page_width)

        page_layout_summaries.append(summary)

    # Show pages with the most horizontally complex layouts first
    page_layout_summaries.sort(
        key=lambda summary: (
            summary["multi_zone_rows"],
            len(summary["occupied_zones"]),
            summary["widest_row"],
        ),
        reverse=True,
    )

    print("\n========== HORIZONTAL PAGE LAYOUT DIAGNOSTIC ==========")

    for summary in page_layout_summaries[:20]:
        print(
            f"Page {summary['page']} | "
            f"Zones: {','.join(sorted(summary['occupied_zones']))} | "
            f"Multi-zone rows: {summary['multi_zone_rows']} | "
            f"Widest row: {summary['widest_row']} | "
            f"Rows: {summary['row_count']} | "
            f"Fragments: {summary['fragment_count']}"
        )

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

    print("\n========== OCR FONT DISTRIBUTION ==========")

    ocr_font_blocks = []

    for block in extracted_blocks:
        ocr_spans = [span for span in block["spans"] if "OCR" in span["font"].upper()]

        if ocr_spans:
            ocr_font_blocks.append(
                {
                    "page": block["page"],
                    "category": block["category"],
                    "text": block["text"],
                    "spans": block["spans"],
                    "ocr_spans": ocr_spans,
                }
            )

    print(f"Blocks containing OCR fonts: {len(ocr_font_blocks)}")

    ocr_pages = sorted({block["page"] for block in ocr_font_blocks})

    print(f"Physical pages containing OCR fonts: {len(ocr_pages)}")

    print("\nOCR fonts:")

    font_counts = {}

    for block in ocr_font_blocks:
        for span in block["ocr_spans"]:
            font = span["font"]

            font_counts[font] = font_counts.get(font, 0) + 1

    for font, count in sorted(font_counts.items()):
        print(f"  {font}: {count} spans")

    print("\nFirst 30 OCR-containing blocks:")

    for block in ocr_font_blocks[:30]:
        print(f"\nPage {block['page']} | " f"Category: {block['category']}")

        print(f"Text: {block['text'][:150]!r}")

        for span in block["ocr_spans"]:
            print(
                f"  OCR span: {span['text'][:80]!r} | " f"Size: {span['size']:.1f} pt"
            )

    print("\n========== OCR DISTRIBUTION BY PAGE RANGE ==========")

    page_ranges = {}

    for block in ocr_font_blocks:
        page_number = block["page"]

        range_start = ((page_number - 1) // 50) * 50 + 1
        range_end = range_start + 49

        range_label = f"{range_start}-{range_end}"

        page_ranges[range_label] = page_ranges.get(range_label, 0) + 1

    for page_range, count in sorted(
        page_ranges.items(), key=lambda item: int(item[0].split("-")[0])
    ):
        print(f"Pages {page_range}: {count} OCR-containing blocks")

    print("\n========== OCR SPAN PROPORTION ==========")

    ocr_character_counts = {
        "under_10": 0,
        "10_to_25": 0,
        "25_to_50": 0,
        "50_to_75": 0,
        "75_plus": 0,
    }

    for block in ocr_font_blocks:
        total_chars = sum(len(span["text"].strip()) for span in block["spans"])

        ocr_chars = sum(len(span["text"].strip()) for span in block["ocr_spans"])

        if total_chars == 0:
            continue

        proportion = ocr_chars / total_chars

        if proportion < 0.10:
            category = "under_10"
        elif proportion < 0.25:
            category = "10_to_25"
        elif proportion < 0.50:
            category = "25_to_50"
        elif proportion < 0.75:
            category = "50_to_75"
        else:
            category = "75_plus"

        ocr_character_counts[category] += 1

    print(f"Blocks analysed: {sum(ocr_character_counts.values())}")

    for category, count in ocr_character_counts.items():
        print(f"  {category}: {count}")

    print("\n========== HEAVILY OCR-DEPENDENT BLOCKS ==========")

    heavily_ocr_dependent = []

    for block in ocr_font_blocks:
        total_chars = sum(len(span["text"].strip()) for span in block["spans"])

        ocr_chars = sum(len(span["text"].strip()) for span in block["ocr_spans"])

        if total_chars == 0:
            continue

        proportion = ocr_chars / total_chars

        if proportion >= 0.75:
            heavily_ocr_dependent.append(
                {
                    "page": block["page"],
                    "category": block["category"],
                    "text": block["text"],
                    "proportion": proportion,
                    "ocr_spans": block["ocr_spans"],
                    "spans": block["spans"],
                }
            )

    print(f"Blocks with at least 75% OCR characters: " f"{len(heavily_ocr_dependent)}")

    for block in heavily_ocr_dependent:
        print(
            f"\nPage {block['page']} | "
            f"Category: {block['category']} | "
            f"OCR: {block['proportion']:.1%}"
        )

        print(f"Full text: {block['text'][:200]!r}")

        for span in block["spans"]:
            print(
                f"  {span['font']} | "
                f"{span['size']:.1f} pt | "
                f"{span['text'][:100]!r}"
            )

    print("\n========== SAME-LINE FRAGMENT CANDIDATES ==========")

    page_numbers = sorted({block["page"] for block in extracted_blocks})

    total_candidates = 0
    pages_with_candidates = 0

    for page_number in page_numbers:

        page_blocks = [
            block for block in extracted_blocks if block["page"] == page_number
        ]

        line_records = []

        for block_index, block in enumerate(page_blocks):
            for line in block["line_details"]:
                x0, y0, x1, y1 = line["bbox"]

                line_records.append(
                    {
                        "block_index": block_index,
                        "block": block_index + 1,
                        "source_block": block,
                        "text": line["text"],
                        "bbox": line["bbox"],
                        "x0": x0,
                        "y0": y0,
                        "x1": x1,
                        "y1": y1,
                        "y_center": (y0 + y1) / 2,
                        "font_size": block["font_size"],
                        "fonts": block["fonts"],
                        "category": block["category"],
                        "page": block["page"],
                    }
                )

        page_candidates = []

        for index, first in enumerate(line_records):
            for second in line_records[index + 1 :]:

                if first["block"] == second["block"]:
                    continue

                overlap = min(first["y1"], second["y1"]) - max(
                    first["y0"], second["y0"]
                )

                if overlap <= 0:
                    continue

                if first["x1"] <= second["x0"]:
                    gap = second["x0"] - first["x1"]
                    left, right = first, second

                elif second["x1"] <= first["x0"]:
                    gap = first["x0"] - second["x1"]
                    left, right = second, first

                else:
                    continue

                if gap > 15:
                    continue

                centre_difference = abs(
                    (left["y0"] + left["y1"]) / 2 - (right["y0"] + right["y1"]) / 2
                )

                if centre_difference > 4:
                    continue

                page_candidates.append(
                    {
                        "gap": gap,
                        "overlap": overlap,
                        "left": left,
                        "right": right,
                    }
                )

        if page_candidates:
            pages_with_candidates += 1
            total_candidates += len(page_candidates)

            print(f"\nPage {page_number}: " f"{len(page_candidates)} candidates")

            for item in page_candidates:
                print(
                    f"  Gap: {item['gap']:.1f} pt | "
                    f"Overlap: {item['overlap']:.1f} pt"
                )

                print(f"    {item['left']['text'][:70]!r}")

                print(f"    {item['right']['text'][:70]!r}")

                print(
                    f"    Left: {item['left']['font_size']:.1f} pt | "
                    f"Right: {item['right']['font_size']:.1f} pt"
                )
                print(
                    f"    Centre difference: "
                    f"{abs(item['left']['y_center'] - item['right']['y_center']):.2f} pt"
                )
                print(
                    f"    Bottom difference: "
                    f"{abs(item['left']['y1'] - item['right']['y1']):.2f} pt"
                )
                average_font_size = (
                    item["left"]["font_size"] + item["right"]["font_size"]
                ) / 2

                print(
                    f"    Gap / average font size: "
                    f"{item['gap'] / average_font_size:.2f}"
                )

                print(
                    f"    Font-size difference: "
                    f"{abs(item['left']['font_size'] - item['right']['font_size']):.2f} pt"
                )
                print(f"    Left fonts: {item['left']['fonts']}")

                print(f"    Right fonts: {item['right']['fonts']}")
                print(
                    f"    Left bbox: "
                    f"({item['left']['x0']:.1f}, "
                    f"{item['left']['y0']:.1f}, "
                    f"{item['left']['x1']:.1f}, "
                    f"{item['left']['y1']:.1f})"
                )

                print(
                    f"    Right bbox: "
                    f"({item['right']['x0']:.1f}, "
                    f"{item['right']['y0']:.1f}, "
                    f"{item['right']['x1']:.1f}, "
                    f"{item['right']['y1']:.1f})"
                )
                print(
                    f"    Left height: "
                    f"{item['left']['y1'] - item['left']['y0']:.2f} pt"
                )

                print(
                    f"    Right height: "
                    f"{item['right']['y1'] - item['right']['y0']:.2f} pt"
                )
                print(f"    Left block index: {item['left']['block']}")

                print(f"    Right block index: {item['right']['block']}")

    print("\n========== FRAGMENT DETECTION SUMMARY ==========")
    print(f"Pages inspected: {len(page_numbers)}")
    print(f"Pages with candidates: {pages_with_candidates}")
    print(f"Total candidates: {total_candidates}")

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

        print("\n========== MIXED FONT SIZE BLOCK INSPECTION ==========")

    mixed_size_blocks = []

    for block in extracted_blocks:
        ordinary_spans = []
        large_spans = []

        for span in block["spans"]:
            text = span["text"].strip()

            # Ignore empty spans
            if not text:
                continue

            size = span["size"]

            if 7 <= size <= 14:
                ordinary_spans.append(span)

            elif size >= 20:
                large_spans.append(span)

        # Find blocks containing both ordinary and unusually large text
        if ordinary_spans and large_spans:
            mixed_size_blocks.append(
                {
                    "page": block["page"],
                    "category": block["category"],
                    "text": block["text"],
                    "ordinary_spans": ordinary_spans,
                    "large_spans": large_spans,
                }
            )

    print(f"Total extracted blocks: {len(extracted_blocks)}")
    print(f"Blocks containing both size ranges: {len(mixed_size_blocks)}")

    # Count mixed-size blocks by their current category
    category_counts = {}

    for block in mixed_size_blocks:
        category = block["category"]

        category_counts[category] = category_counts.get(category, 0) + 1

    print("\nMixed-size blocks by category:")

    for category, count in sorted(category_counts.items()):
        print(f"  {category}: {count}")

    print("\n========== MIXED BLOCK SPAN SIZE DISTRIBUTION ==========")

    large_span_sizes = []

    for block in mixed_size_blocks:
        for span in block["large_spans"]:
            if span["text"].strip():
                large_span_sizes.append(span["size"])

    print(f"Large spans counted: {len(large_span_sizes)}")

    if large_span_sizes:
        print(f"Minimum: {min(large_span_sizes):.1f} pt")
        print(f"Median: {median(large_span_sizes):.1f} pt")
        print(f"Maximum: {max(large_span_sizes):.1f} pt")

        print("\nSize ranges:")

        ranges = [
            (20, 25),
            (25, 35),
            (35, 50),
            (50, 70),
            (70, float("inf")),
        ]

        for lower, upper in ranges:
            count = sum(lower <= size < upper for size in large_span_sizes)

            label = f"{lower}+ pt" if upper == float("inf") else f"{lower}-{upper} pt"

            print(f"  {label}: {count}")

    print("\n========== MIXED BLOCK TEXT PROPORTIONS ==========")

    proportion_ranges = {
        "Under 10% large-span text": 0,
        "10-25% large-span text": 0,
        "25-50% large-span text": 0,
        "50-75% large-span text": 0,
        "75%+ large-span text": 0,
    }

    for block in mixed_size_blocks:
        ordinary_chars = sum(
            len(span["text"].strip()) for span in block["ordinary_spans"]
        )

        large_chars = sum(len(span["text"].strip()) for span in block["large_spans"])

        total_chars = ordinary_chars + large_chars

        if total_chars == 0:
            continue

        large_ratio = large_chars / total_chars

        if large_ratio < 0.10:
            proportion_ranges["Under 10% large-span text"] += 1
        elif large_ratio < 0.25:
            proportion_ranges["10-25% large-span text"] += 1
        elif large_ratio < 0.50:
            proportion_ranges["25-50% large-span text"] += 1
        elif large_ratio < 0.75:
            proportion_ranges["50-75% large-span text"] += 1
        else:
            proportion_ranges["75%+ large-span text"] += 1

    for label, count in proportion_ranges.items():
        print(f"  {label}: {count}")

    # Print a sample for closer inspection
    print("\n========== MIXED SIZE BLOCK SAMPLES ==========")

    for block in mixed_size_blocks[:25]:
        print(f"\nPage {block['page']} | " f"Category: {block['category']}")

        print(f"Text: {block['text'][:150]!r}")

        print("  Ordinary spans:")

        for span in block["ordinary_spans"]:
            print(f"    {span['size']:.1f} pt | " f"{span['text'][:60]!r}")

        print("  Large spans:")

        for span in block["large_spans"]:
            print(f"    {span['size']:.1f} pt | " f"{span['text'][:60]!r}")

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

    print("\n========== MEDIAN FONT SIZE CLASSIFICATION TEST ==========")

    classification_changes = {}

    changed_blocks = []

    for block in extracted_blocks:
        span_sizes = [span["size"] for span in block["spans"] if span["text"].strip()]

        if not span_sizes:
            continue

        median_size = median(span_sizes)

        proposed_category = classify_block(block["text"], median_size, block["fonts"])

        current_category = block["category"]

        if proposed_category != current_category:
            change = f"{current_category} -> {proposed_category}"

            classification_changes[change] = classification_changes.get(change, 0) + 1

            changed_blocks.append(
                {
                    "page": block["page"],
                    "text": block["text"],
                    "current": current_category,
                    "proposed": proposed_category,
                    "largest_size": block["font_size"],
                    "median_size": median_size,
                }
            )

    print(f"Blocks with changed classifications: {len(changed_blocks)}")

    for change, count in sorted(classification_changes.items()):
        print(f"  {change}: {count}")

    print("\n========= SECTION HEADING CORRECTIONS ==========")

    chapter_title_corrections = [
        block
        for block in changed_blocks
        if block["current"] == "section_heading" and block["proposed"] == "subheading"
    ]

    print(f"Total corrections: {len(chapter_title_corrections)}")

    for block in chapter_title_corrections[:25]:
        print(f"\nPage {block['page']} | " f"{block['current']} -> {block['proposed']}")

        print(
            f"Largest: {block['largest_size']:.1f} pt | "
            f"Median: {block['median_size']:.1f} pt"
        )

        print(f"Text: {block['text'][:150]!r}")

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

    print("\n========== VISUAL LINE RECONSTRUCTION TEST ==========")
    # Store reconstructed lines for each Canto so later stages
    # can reuse them without repeating the reconstruction process.
    reconstructed_canto_lines = {}
    for canto in cantos:
        reconstructed_lines = reconstruct_visual_lines(canto["blocks"])
        reconstructed_canto_lines[canto["number"]] = reconstructed_lines
        # Print a small sample from the first three Cantos.
        if canto["number"] in [item["number"] for item in cantos[:3]]:
            print(
                f"\nCanto {canto['number']} | "
                f"Original blocks: {len(canto['blocks'])} | "
                f"Visual lines: {len(reconstructed_lines)}"
            )
            for line in reconstructed_lines[:10]:
                print(
                    f"  Page {line['page']} | "
                    f"({line['x0']:.1f}, {line['y0']:.1f}) | "
                    f"{line['text'][:100]!r}"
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
    original_gap_candidates = []
    reconstructed_gap_candidates = []

    def collect_gap_candidates(rows, canto_number, page_number):
        if len(rows) < 3:
            return []

        gaps = [
            rows[i]["y_center"] - rows[i - 1]["y_center"]
            for i in range(1, len(rows))
        ]
        normal_spacing = median(gaps)

        if normal_spacing <= 0:
            return []

        candidates = []

        for index, gap in enumerate(gaps, start=1):
            ratio = gap / normal_spacing

            if ratio < 1.8:
                continue

            before_text = "".join(
                fragment["text"] for fragment in rows[index - 1]["fragments"]
            )
            after_text = "".join(
                fragment["text"] for fragment in rows[index]["fragments"]
            )
            context_rows = rows[index : index + 4]
            context_centers = [
                (row["bbox"][0] + row["bbox"][2]) / 2 for row in context_rows
            ]
            context_left_edges = [row["bbox"][0] for row in context_rows]
            context_center_spread = (
                max(context_centers) - min(context_centers)
                if len(context_centers) == 4
                else None
            )
            context_left_spread = (
                max(context_left_edges) - min(context_left_edges)
                if len(context_left_edges) == 4
                else None
            )
            resumption_left_delta = (
                abs(rows[index + 4]["bbox"][0] - rows[index - 1]["bbox"][0])
                if index + 4 < len(rows)
                else None
            )

            candidates.append(
                {
                    "canto": canto_number,
                    "page": page_number,
                    "ratio": ratio,
                    "before_text": before_text,
                    "after_text": after_text,
                    "context_center_spread": context_center_spread,
                    "context_left_spread": context_left_spread,
                    "resumption_left_delta": resumption_left_delta,
                }
            )

        return candidates

    for canto in cantos:
        # analyses each physical page independently because vertical
        # spacing measurements are only meaningful within the same page
        # layout
        reconstructed_lines = reconstructed_canto_lines[canto["number"]]
        page_numbers = sorted({line["page"] for line in reconstructed_lines})

        for page_number in page_numbers:
            original_page_blocks = [
                block for block in canto["blocks"] if block["page"] == page_number
            ]
            page_lines = [
                line for line in reconstructed_lines if line["page"] == page_number
            ]

            # Adapt reconstructed lines to the existing page-layout helper.
            # Each reconstructed line remains one fragment when rows are grouped.
            layout_blocks = [
                {
                    "page": line["page"],
                    "line_details": [{"text": line["text"], "bbox": line["bbox"]}],
                }
                for line in page_lines
            ]

            # Keep a lookup to recover each reconstructed line and then its
            # original source blocks for typography comparisons below.
            metadata_lookup = {
                (line["text"], tuple(line["bbox"])): line for line in page_lines
            }

            rows = build_page_layout(layout_blocks)["rows"]
            original_rows = build_page_layout(original_page_blocks)["rows"]

            original_gap_candidates.extend(
                collect_gap_candidates(
                    original_rows, canto["number"], page_number
                )
            )
            reconstructed_gap_candidates.extend(
                collect_gap_candidates(rows, canto["number"], page_number)
            )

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

                # Recover the original blocks behind each reconstructed line
                # so spacing candidates retain their source typography data.
                def get_row_blocks(row):
                    result = []

                    for fragment in row["fragments"]:
                        key = (fragment["text"], tuple(fragment["bbox"]))
                        reconstructed_line = metadata_lookup.get(key)

                        if reconstructed_line is None:
                            continue

                        for source_fragment in reconstructed_line["fragments"]:
                            block = canto["blocks"][source_fragment["block_index"]]

                            if all(block is not existing for existing in result):
                                result.append(block)

                    return result

                before_row = rows[i - 1]
                after_row = rows[i]

                indentation_difference = abs(after_row["x0"] - before_row["x0"])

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
                        "before_x": before_row["x0"],
                        "after_x": after_row["x0"],
                        "indentation_difference": indentation_difference,
                        "before_size": before_size,
                        "after_size": after_size,
                        "before_categories": before_categories,
                        "after_categories": after_categories,
                        "before_fonts": before_fonts,
                        "after_fonts": after_fonts,
                        "before_text": " ".join(
                            fragment["text"] for fragment in before_row["fragments"]
                        ),
                        "after_text": " ".join(
                            fragment["text"] for fragment in after_row["fragments"]
                        ),
                        "before_fragment_count": len(before_row["fragments"]),
                        "after_fragment_count": len(after_row["fragments"]),
                        "before_width": (before_row["bbox"][2] - before_row["bbox"][0]),
                        "after_width": (after_row["bbox"][2] - after_row["bbox"][0]),
                    }
                )

    def gap_candidate_signature(candidate):
        return (
            candidate["canto"],
            candidate["page"],
            candidate["before_text"],
            candidate["after_text"],
        )

    original_signatures = {
        gap_candidate_signature(candidate) for candidate in original_gap_candidates
    }
    reconstructed_signatures = {
        gap_candidate_signature(candidate)
        for candidate in reconstructed_gap_candidates
    }
    original_ratio_lookup = {
        gap_candidate_signature(candidate): candidate["ratio"]
        for candidate in original_gap_candidates
    }
    reconstructed_ratio_lookup = {
        gap_candidate_signature(candidate): candidate["ratio"]
        for candidate in reconstructed_gap_candidates
    }
    ratio_differences = [
        abs(original_ratio_lookup[signature] - reconstructed_ratio_lookup[signature])
        for signature in original_signatures & reconstructed_signatures
    ]

    print("\n========== ORIGINAL VS RECONSTRUCTED GAP CANDIDATES ==========")
    print(f"Original-line candidates: {len(original_gap_candidates)}")
    print(f"Reconstructed-line candidates: {len(reconstructed_gap_candidates)}")
    print(f"Matching candidates: {len(original_signatures & reconstructed_signatures)}")
    print(f"Original-only candidates: {len(original_signatures - reconstructed_signatures)}")
    print(
        "Reconstructed-only candidates: "
        f"{len(reconstructed_signatures - original_signatures)}"
    )
    print(
        "Candidates with changed gap ratios (> 0.001): "
        f"{sum(difference > 0.001 for difference in ratio_differences)}"
    )
    print(
        "Maximum gap-ratio difference: "
        f"{max(ratio_differences, default=0):.4f}"
    )

    center_spread_candidates = [
        candidate
        for candidate in reconstructed_gap_candidates
        if candidate["context_center_spread"] is not None
    ]
    center_spreads = [
        candidate["context_center_spread"] for candidate in center_spread_candidates
    ]

    print("\n========== FOUR-ROW CENTER SPREAD SAMPLE ==========")
    print(f"Candidates with four following rows: {len(center_spreads)}")
    if center_spreads:
        print(f"Median center spread: {median(center_spreads):.1f} pt")
        print(f"Minimum center spread: {min(center_spreads):.1f} pt")
        print(f"Maximum center spread: {max(center_spreads):.1f} pt")

        for candidate in sorted(
            center_spread_candidates,
            key=lambda item: item["context_center_spread"],
        )[:15]:
            resume_delta = candidate["resumption_left_delta"]
            resume_delta_text = (
                f"{resume_delta:.1f} pt" if resume_delta is not None else "n/a"
            )
            print(
                f"  Canto {candidate['canto']} | Page {candidate['page']} | "
                f"Center spread: {candidate['context_center_spread']:.1f} pt | "
                f"Left-edge spread: {candidate['context_left_spread']:.1f} pt | "
                f"Resume left-edge change: {resume_delta_text} | "
                f"Gap: {candidate['ratio']:.2f}x | "
                f"After: {candidate['after_text'][:80]!r}"
            )

    comparable_candidates = [
        candidate
        for candidate in stanza_gap_candidates
        if candidate["before_categories"] == candidate["after_categories"]
        and candidate["before_fonts"] & candidate["after_fonts"]
        and abs(candidate["before_size"] - candidate["after_size"]) < 0.5
    ]
    comparable_candidates.sort(key=lambda candidate: candidate["ratio"], reverse=True)

    print("\n========== MATCHING-TYPOGRAPHY GAP SAMPLE ==========")
    print(f"Candidates matching category, font, and size: {len(comparable_candidates)}")

    for candidate in comparable_candidates[:15]:
        print(
            f"\nCanto {candidate['canto']} | Page {candidate['page']} | "
            f"Gap: {candidate['ratio']:.2f}x | "
            f"Before: {candidate['before_text'][:100]!r} | "
            f"After: {candidate['after_text'][:100]!r}"
        )

    print("\nIndentation differences:")

    indentation_differences = [
        candidate["indentation_difference"] for candidate in stanza_gap_candidates
    ]

    if indentation_differences:
        print(f"Median: {median(indentation_differences):.2f} pt")
        print(f"Minimum: {min(indentation_differences):.2f} pt")
        print(f"Maximum: {max(indentation_differences):.2f} pt")

        print("\nIndentation difference bands:")

        indentation_bands = {
            "Under 5 pt": 0,
            "5–15 pt": 0,
            "15–30 pt": 0,
            "30 pt or more": 0,
        }

        for difference in indentation_differences:
            if difference < 5:
                indentation_bands["Under 5 pt"] += 1
            elif difference < 15:
                indentation_bands["5–15 pt"] += 1
            elif difference < 30:
                indentation_bands["15–30 pt"] += 1
            else:
                indentation_bands["30 pt or more"] += 1

        for band, count in indentation_bands.items():
            print(f"{band}: {count}")

    print("\n========== INDENTATION CANDIDATE SAMPLE ==========")

    sample_candidates = sorted(
        stanza_gap_candidates,
        key=lambda candidate: candidate["indentation_difference"],
        reverse=True,
    )[:15]

    for candidate in sample_candidates:
        print(
            f"\nCanto {candidate['canto']} | "
            f"Page {candidate['page']} | "
            f"Gap: {candidate['ratio']:.2f}x | "
            f"Indentation change: "
            f"{candidate['indentation_difference']:.2f} pt"
        )

        print(f"    Before X: {candidate['before_x']:.1f}")
        print(f"    After X:  {candidate['after_x']:.1f}")

        print(f"    Before width: {candidate['before_width']:.1f} pt")
        print(f"    After width:  {candidate['after_width']:.1f} pt")

        print(
            f"    Before ({candidate['before_fragment_count']} fragments): "
            f"{candidate['before_text']}"
        )
        print(
            f"    After ({candidate['after_fragment_count']} fragments): "
            f"{candidate['after_text']}"
        )

    print("\nIndentation by gap-size band:")

    gap_bands = {
        "1.8–2.0x": [],
        "2.0–2.5x": [],
        "2.5–3.0x": [],
        "3.0x or more": [],
    }

    for candidate in stanza_gap_candidates:
        ratio = candidate["ratio"]
        difference = candidate["indentation_difference"]

        if ratio < 2.0:
            gap_bands["1.8–2.0x"].append(difference)
        elif ratio < 2.5:
            gap_bands["2.0–2.5x"].append(difference)
        elif ratio < 3.0:
            gap_bands["2.5–3.0x"].append(difference)
        else:
            gap_bands["3.0x or more"].append(difference)

    for band, differences in gap_bands.items():
        if differences:
            print(
                f"{band} | "
                f"Count: {len(differences)} | "
                f"Median indentation change: "
                f"{median(differences):.2f} pt"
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

    print("\n========== STANZA SEGMENT REVIEW ==========")
    segmented_cantos = {
        canto_number: segment_stanzas(lines)
        for canto_number, lines in reconstructed_canto_lines.items()
    }
    all_boundaries = []
    for canto_number, stanzas in segmented_cantos.items():
        for stanza_index, stanza in enumerate(stanzas[1:], start=1):
            boundary = stanza["break_before"]
            previous_row = stanzas[stanza_index - 1]["rows"][-1]
            next_row = stanza["rows"][0]
            all_boundaries.append(
                {
                    "canto": canto_number,
                    "page": next_row["page"],
                    "ratio": boundary["ratio"],
                    "before": " ".join(
                        line["text"] for line in previous_row["lines"]
                    ),
                    "after": " ".join(line["text"] for line in next_row["lines"]),
                }
            )

    total_stanzas = sum(len(stanzas) for stanzas in segmented_cantos.values())
    print(f"Cantos segmented: {len(segmented_cantos)}")
    print(f"Stanza groups: {total_stanzas}")
    print(f"Detected boundaries: {len(all_boundaries)}")

    review_groups = [
        (
            "Closest to the 1.8x cutoff",
            sorted(all_boundaries, key=lambda item: item["ratio"])[:10],
        ),
        (
            "Largest page-relative gaps",
            sorted(
                all_boundaries,
                key=lambda item: item["ratio"],
                reverse=True,
            )[:10],
        ),
    ]
    for heading, samples in review_groups:
        print(f"\n{heading}:")
        for item in samples:
            print(
                f"Canto {item['canto']} | Page {item['page']} | "
                f"{item['ratio']:.2f}x | "
                f"Before: {item['before'][:90]!r} | "
                f"After: {item['after'][:90]!r}"
            )

    print(f"\nPDF Extraction completed in {extraction_time:.2f} seconds.")

    document.close()



def run_diagnostics_cli():
    pdf_path = sys.argv[1] if len(sys.argv) > 1 else input("Enter PDF filename: ")
    run_diagnostics(pdf_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(run_diagnostics_cli())
