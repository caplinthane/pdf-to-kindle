import pymupdf
import re
import time


# function to define types of text
# checks based on text & font sizes
def classify_line(text, font_size, fonts):

    if text.startswith("CHAPTER "):
        return "chapter_label"

    if text.startswith("Figure "):
        return "figure_caption"

    if fonts and all("Mono" in font for font in fonts):
        return "code_block"

    if font_size >= 35:
        # temporary change
        return "chapter_title"

    if font_size >= 20:
        return "section_heading"

    if font_size >= 16:
        return "subheading"

    # anything smaller (paragraph text e.g)
    return "body"


def is_valid_roman_numeral(text):
    """Check whether text is a valid Roman numeral."""
    pattern = re.compile(
        r"^(?=[MDCLXVI]+$)M{0,4}(CM|CD|D?C{0,3})"
        r"(XC|XL|L?X{0,3})"
        r"(IX|IV|V?I{0,3})$",
        re.IGNORECASE,
    )

    return bool(pattern.fullmatch(text))


def roman_to_int(numeral):
    """Convert a valid Roman numeral into an integer."""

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
    """Correct a small set of known OCR errors in Canto numerals."""

    numeral = text.strip().upper()

    corrections = {
        "EXIII": "CXIII",
        "EX": "CX",
    }

    return corrections.get(numeral, numeral)


def detect_canto_headings(extracted_blocks, document):
    """Detect Canto headings using typography, position and text."""

    candidates = []

    for block in extracted_blocks:

        text = block["text"].strip()
        lines = [line.strip() for line in text.splitlines() if line.strip()]

        x0, y0, x1, y1 = block["bbox"]

        page_height = document[block["page"] - 1].rect.height
        normalized_y = y0 / page_height

        # Pattern 1: Roman numeral combined with an oversized drop cap.
        if (
            len(lines) == 2
            and is_valid_roman_numeral(lines[0])
            and len(lines[1]) == 1
            and (lines[1].isalpha() or lines[1] == "1")
            and 55 <= block["font_size"] <= 72
            and normalized_y <= 0.17
        ):
            candidates.append(
                {
                    "page": block["page"],
                    "number": lines[0].upper(),
                    "value": roman_to_int(lines[0]),
                    "type": "drop_cap",
                    "block": block,
                }
            )

            continue

        # Pattern 2: Standalone Roman numeral headings.
        if len(lines) != 1:
            continue

        original_text = lines[0]
        numeral = normalise_canto_numeral(original_text)

        if (
            is_valid_roman_numeral(numeral)
            and 20 <= block["font_size"] <= 40
            and normalized_y <= 0.17
        ):
            candidates.append(
                {
                    "page": block["page"],
                    "number": numeral,
                    "value": roman_to_int(numeral),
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


# main pdf processing and formatting checks
def main():
    filename = input("Enter PDF filename: ")

    document = pymupdf.open(filename)

    extraction_start = time.perf_counter()

    extracted_blocks = []

    for page_index in range(len(document)):
        print(
            f"\rExtracting page {page_index + 1}/{len(document)}...", end="", flush=True
        )

        page_data = document[page_index].get_text("dict")

        if not isinstance(page_data, dict):
            continue

        for block in page_data["blocks"]:
            if "lines" not in block:
                continue

            block_lines = []
            block_font_sizes = []
            block_fonts = set()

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

            if not block_lines:
                continue

            block_text = "\n".join(block_lines)

            largest_size = max(block_font_sizes)

            category = classify_line(" ".join(block_lines), largest_size, block_fonts)

            # get block position on the page
            x0, y0, x1, y1 = block["bbox"]

            page_height = document[page_index].rect.height

            # get page numbers/headers
            if category == "body":

                # checks that text contains only digits
                # and is located near the bottom of the page
                if block_text.strip().isdigit() and y0 > page_height - 80:
                    category = "page_number"

                # checks that text is located near the top of the page
                elif y1 < 70:
                    category = "running_header"

            block_data = {
                "page": page_index + 1,
                "text": block_text,
                "lines": block_lines,
                "font_size": largest_size,
                "category": category,
                "fonts": sorted(block_fonts),
                # contains coordinates for extracted blocks of text
                "bbox": block["bbox"],
            }

            extracted_blocks.append(block_data)

    excluded_categories = {
        "page_number",
        "running_header",
        "publication_footer",
    }

    print("\nDEBUG: Reached content block preparation")

    content_blocks = []

    for block in extracted_blocks:
        if block["category"] not in excluded_categories:
            content_blocks.append(block)

    # Detect Canto headings
    canto_candidates = detect_canto_headings(extracted_blocks, document)

    print("\nDEBUG: Finished Canto detection")

    print("\n========== NEW DETECTOR TEST ==========")
    print("Total detected:", len(canto_candidates))

    for candidate in canto_candidates:
        print(
            f"Page {candidate['page']} | "
            f"Canto {candidate['number']} "
            f"({candidate['value']}) | "
            f"Type: {candidate['type']}"
        )

    print("========== END NEW DETECTOR TEST ==========")

    print("\n========== DETECTED CANTO HEADINGS ==========")

    for candidate in canto_candidates:
        print(
            f"Page {candidate['page']} | "
            f"Canto {candidate['number']} "
            f"({candidate['value']}) | "
            f"Type: {candidate['type']}"
        )

    print("Total Canto headings detected:", len(canto_candidates))

    print("========== END OF CANTO DETECTION ==========")

    # organises blocks into chapters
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

            chapter_number = block["text"].replace("CHAPTER", "").strip()

            current_chapter = {
                "number": chapter_number,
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

    # debugging
    for chapter in chapters:

        if chapter["number"] == "11":

            print("\nDEBUG: Chapter 11 block categories")

            category_counts = {}

            for block in chapter["blocks"]:
                category = block["category"]
                category_counts[category] = category_counts.get(category, 0) + 1

            print(category_counts)

            print("\nFirst 40 blocks:")

            for block in chapter["blocks"][:40]:
                print(block["category"], "|", repr(block["text"][:100]))

    # organises chapters into sections/subsections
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
                    # preserve subheadings
                    chapter["intro_blocks"].append(block)

            else:
                if current_subsection is not None:
                    current_subsection["blocks"].append(block)

                elif current_section is not None:
                    current_section["blocks"].append(block)

                else:
                    chapter["intro_blocks"].append(block)

    print("\nChapter organisation:")
    print("Chapters found:", len(chapters))

    for chapter in chapters:
        print(
            f"Chapter {chapter['number']}: "
            f"{chapter['title']} | "
            f"Content blocks: {len(chapter['blocks'])}"
        )

    print("\nSection organisation:")

    for chapter in chapters:

        print(f"\nChapter {chapter['number']}: {chapter['title']}")

        print("Sections:", len(chapter["sections"]))

        for section in chapter["sections"]:

            print(
                f"  {section['heading']['text']} "
                f"| Content blocks: {len(section['blocks'])} "
                f"| Subsections: {len(section['subsections'])}"
            )

            for subsection in section["subsections"]:

                print(
                    f"      {subsection['heading']['text']} "
                    f"| Content blocks: {len(subsection['blocks'])}"
                )

    print("\nContent preparation:")
    print("Original blocks:", len(extracted_blocks))
    print("Content blocks:", len(content_blocks))
    print("Removed page furniture:", len(extracted_blocks) - len(content_blocks))

    print("\nCleaned content from physical page 310:")

    for block in content_blocks:
        if block["page"] == 310:
            print(f"\nCategory: {block['category']}")
            print(block["text"])

    # Print extraction summary
    heading_categories = {
        "chapter_label",
        "chapter_title",
        "section_heading",
        "subheading",
    }

    heading_count = sum(
        1 for block in extracted_blocks if block["category"] in heading_categories
    )

    print("Number of pages:", len(document))
    print("Number of extracted blocks:", len(extracted_blocks))
    print("Number of heading candidates:", heading_count)

    print("\nCode blocks from final page:")

    for block in extracted_blocks:
        if block["page"] == len(document):
            print("\nCategory:", block["category"])
            print("Fonts:", block["fonts"])
            print("Text:", repr(block["text"]))

    # inspecting fonts
    inspect_page_index = len(document) - 1

    page_data = document[inspect_page_index].get_text("dict")

    print(f"\nFont inspection for page {inspect_page_index + 1}:")

    if isinstance(page_data, dict):
        for block_number, block in enumerate(page_data["blocks"]):

            if "lines" not in block:
                continue

            block_lines = []
            block_fonts = set()

            for line in block["lines"]:
                line_text = ""

                for span in line["spans"]:
                    line_text += span["text"]
                    block_fonts.add(span["font"])

                block_lines.append(line_text)

            block_text = "\n".join(block_lines).strip()

            if block_text:
                print(f"\nBlock {block_number}")
                print("Fonts:", ", ".join(sorted(block_fonts)))
                print("Text:", repr(block_text))

    sample_pages = [11, 310, 344]

    for page_number in sample_pages:

        print(f"\n--- Physical page {page_number} ---")

        for block in extracted_blocks:
            if block["page"] == page_number:
                print(f"{block['category']} | " f"{block['text']!r}")

    print("\nPotential Canto headings:")

    for block in extracted_blocks:
        if block["category"] in ["section_heading", "chapter_title"]:
            print(
                f"Page {block['page']} | "
                f"Category: {block['category']} | "
                f"Font size: {block['font_size']:.1f} | "
                f"Text: {block['text']!r}"
            )

        # Find blocks that contain only a Roman numeral
    roman_pattern = re.compile(
        r"^(?=[MDCLXVI]+$)M{0,4}(CM|CD|D?C{0,3})"
        r"(XC|XL|L?X{0,3})"
        r"(IX|IV|V?I{0,3})$",
        re.IGNORECASE,
    )

    canto_heading_pattern = re.compile(r"^[MDCLXVI]+$", re.IGNORECASE)

    print("\nPotential standalone Canto headings:")

    standalone_candidates = []

    for block in extracted_blocks:
        text = block["text"].strip()

        x0, y0, x1, y1 = block["bbox"]
        page_height = document[block["page"] - 1].rect.height

        normalized_y = y0 / page_height

        if (
            canto_heading_pattern.fullmatch(text)
            and 20 <= block["font_size"] <= 40
            and normalized_y <= 0.17
        ):
            standalone_candidates.append(block)

        print(
            f"Page {block['page']} | "
            f"Font: {block['font_size']:.1f} | "
            f"Text: {text!r}"
        )

    print("Total standalone heading candidates:", len(standalone_candidates))

    old_canto_candidates = []

    for block in extracted_blocks:
        text = block["text"].strip()

        if (
            block["category"] in ("section_heading", "chapter_title")
            and block["font_size"] >= 20
            and roman_pattern.fullmatch(text)
        ):
            old_canto_candidates.append(block)

    print("\n========== STANDALONE HEADING CONTEXT ==========")

    for block in standalone_candidates:
        page_number = block["page"]

        print(f"\nPage {page_number} | " f"Candidate: {block['text'].strip()!r}")

        following_blocks = [
            item
            for item in extracted_blocks
            if item["page"] == page_number and item["bbox"][1] > block["bbox"][3]
        ]

        following_blocks.sort(key=lambda item: item["bbox"][1])

        for following in following_blocks[:3]:
            print(
                f"  {following['category']} | "
                f"Font: {following['font_size']:.1f} | "
                f"{following['text'].strip()[:120]!r}"
            )

    print("========== END OF STANDALONE HEADING CONTEXT ==========")

    print("\n========== LATE CANTO HEADING INSPECTION ==========")

    inspection_pages = [778, 781, 785, 787, 792, 795]

    for block in extracted_blocks:
        if block["page"] in inspection_pages:
            x0, y0, x1, y1 = block["bbox"]

            page_height = document[block["page"] - 1].rect.height

            print(
                f"Page {block['page']} | "
                f"Position: {y0 / page_height:.1%} | "
                f"Font: {block['font_size']:.1f} | "
                f"Category: {block['category']} | "
                f"Text: {block['text'].strip()!r}"
            )

    print("========== END OF LATE CANTO HEADING INSPECTION ==========")

    print("\n========== DROP-CAP CANTO CANDIDATES ==========")

    drop_cap_candidates = []

    for block in extracted_blocks:
        lines = [line.strip() for line in block["text"].splitlines() if line.strip()]

        if (
            len(lines) == 2
            and roman_pattern.fullmatch(lines[0])
            and len(lines[1]) == 1
            and block["font_size"] >= 35
        ):
            drop_cap_candidates.append(block)

            print(
                f"Page {block['page']} | "
                f"Font: {block['font_size']:.1f} | "
                f"Numeral: {lines[0]} | "
                f"Drop cap: {lines[1]!r}"
            )

    print("Total drop-cap candidates:", len(drop_cap_candidates))

    print("========== END OF DROP-CAP CANDIDATES ==========")

    print("\n========== DROP-CAP POSITION INSPECTION ==========")

    for block in drop_cap_candidates:
        x0, y0, x1, y1 = block["bbox"]

        page_height = document[block["page"] - 1].rect.height

        print(
            f"Page {block['page']} | "
            f"Position: {y0 / page_height:.1%}–{y1 / page_height:.1%} | "
            f"Text: {block['text'].strip()!r}"
        )

    print("Total drop-cap candidates inspected:", len(drop_cap_candidates))

    print("========== END OF DROP-CAP POSITION INSPECTION ==========")

    print("\n========== CANDIDATE POSITION INSPECTION ==========")

    for block in old_canto_candidates:
        x0, y0, x1, y1 = block["bbox"]

        page_height = document[block["page"] - 1].rect.height

        print(
            f"Page {block['page']} | "
            f"Position: {y0 / page_height:.1%}–{y1 / page_height:.1%} | "
            f"Font: {block['font_size']:.1f} | "
            f"Text: {block['text'].strip()!r}"
        )

    print(f"Total candidates inspected: {len(canto_candidates)}")
    print("========== END OF POSITION INSPECTION ==========")

    extraction_time = time.perf_counter() - extraction_start

    print(f"\nExtraction completed in {extraction_time:.2f} seconds.")

    document.close()


if __name__ == "__main__":
    main()
