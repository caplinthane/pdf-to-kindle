# PyMuPDF import
import pymupdf


# function to define types of text
# checks based on text & font sizes
def classify_line(text, font_size):

    if text.startswith("CHAPTER "):
        return "chapter_label"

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

    extracted_lines = []

    for page_index in range(len(document)):
        page_data = document[page_index].get_text("dict")

        if not isinstance(page_data, dict):
            continue

        for block in page_data["blocks"]:
            if "lines" not in block:
                continue

            for line in block["lines"]:
                spans = line["spans"]

                if not spans:
                    continue

                line_text = "".join(span["text"] for span in spans)
                line_text = line_text.replace("\x07", "").strip()

                if not line_text:
                    continue

                largest_size = max(span["size"] for span in spans)
                category = classify_line(line_text, largest_size)

                line_data = {
                    "page": page_index + 1,
                    "text": line_text,
                    "font_size": largest_size,
                    "category": category,
                }

                extracted_lines.append(line_data)

    heading_count = sum(1 for line in extracted_lines if line["category"] != "body")

    print("Number of pages:", len(document))
    print("Number of extracted lines:", len(extracted_lines))
    print("Number of heading candidates:", heading_count)

    print("\nExtracted content from page 11:")

    for line in extracted_lines:
        if line["page"] == 11:
            print(
                f"{line['category']} | "
                f"Size: {line['font_size']:.1f} | "
                f"{line['text']}"
            )

    document.close()


if __name__ == "__main__":
    main()
