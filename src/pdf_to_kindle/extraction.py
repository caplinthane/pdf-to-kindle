"""Extract text, layout, and images from PDF pages."""

import re
import time

import pymupdf

from .heuristics import classify_block
from .images import prepare_image
from .ocr import ocr_page_data, page_needs_ocr
from .text_cleanup import clean_text


def _extract_epub_image_block(image_block, page_number, page_rect, has_page_text):
    image_data = image_block.get("image")
    if not isinstance(image_data, bytes):
        return None

    x0, y0, x1, y1 = image_block["bbox"]
    page_area = page_rect.width * page_rect.height
    image_area = max(0, x1 - x0) * max(0, y1 - y0)
    is_full_page_image = bool(page_area and image_area / page_area >= 0.85)

    # Full-page images on text pages are scan backgrounds. Keep page-one
    # artwork as the cover even when the PDF also contains cover text.
    if page_area and is_full_page_image and has_page_text and page_number != 1:
        return None

    try:
        image_data, image_format, warnings = prepare_image(
            image_data,
            mask_data=image_block.get("mask"),
            image_format=image_block.get("ext", ""),
        )
    except ValueError as error:
        print(f"Skipping unsupported image on page {page_number}: {error}")
        return None
    for warning in warnings:
        print(f"Image warning on page {page_number}: {warning}")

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
def extract_pdf(filename, progress_callback=None, ocr=False, stats=None):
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

        if ocr and page_needs_ocr(page_data, page):
            try:
                page_data = ocr_page_data(page)
            except Exception as error:
                print(f"OCR failed on page {page_index + 1}: {error}")
            else:
                if stats is not None:
                    stats["ocr_pages"] = stats.get("ocr_pages", 0) + 1

        has_page_text = any(
            "lines" in page_block
            and any(
                "".join(span.get("text", "") for span in line.get("spans", [])).strip()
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
                line_details.append({"text": line_text, "bbox": line["bbox"]})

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
