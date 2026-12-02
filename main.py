# PyMuPDF import
import pymupdf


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
        return "chapter_title"

    if font_size >= 20:
        return "section_heading"

    if font_size >= 16:
        return "subheading"

    # anything smaller (paragraph text e.g)
    return "body"


# main pdf processing and formatting checks
def main():
    filename = input("Enter PDF filename: ")

    document = pymupdf.open(filename)

    extracted_blocks = []

    for page_index in range(len(document)):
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

                # catches other text near the bottom
                elif y0 > page_height - 80:
                    category = "publication_footer"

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

    content_blocks = []

    for block in extracted_blocks:
        if block["category"] not in excluded_categories:
            content_blocks.append(block)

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

    document.close()


if __name__ == "__main__":
    main()
