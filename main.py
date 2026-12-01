# PyMuPDF import
import pymupdf


# function to define types of text
# checks based on text & font sizes
def classify_line(text, font_size):

    if text.startswith("CHAPTER "):
        return "chapter_label"

    if text.startswith("Figure "):
        return "figure_caption"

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

            if not block_lines:
                continue

            block_text = "\n".join(block_lines)

            largest_size = max(block_font_sizes)

            category = classify_line(" ".join(block_lines), largest_size)

            block_data = {
                "page": page_index + 1,
                "text": block_text,
                "lines": block_lines,
                "font_size": largest_size,
                "category": category,
            }

            extracted_blocks.append(block_data)

    # Print extraction summary
    heading_count = sum(1 for block in extracted_blocks if block["category"] != "body")

    print("Number of pages:", len(document))
    print("Number of extracted blocks:", len(extracted_blocks))
    print("Number of heading candidates:", heading_count)

    print("\nExtracted blocks from page 11:")

    for block in extracted_blocks:
        if block["page"] == 11:
            print(f"\nCategory: {block['category']}")
            print(f"Font size: {block['font_size']}")
            print(block["text"])

    document.close()


if __name__ == "__main__":
    main()
