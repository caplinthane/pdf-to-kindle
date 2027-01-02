# Licensed under GNU AGPL-3.0-only. See LICENSE.
"""Extract text, layout, and images from PDF pages."""

import re
import time
from pathlib import Path

import pymupdf

from .heuristics import classify_block, weighted_body_font_size
from .images import prepare_image
from .ocr import ocr_page_data, page_needs_ocr
from .ocr_cleanup import clean_ocr_text
from .text_cleanup import clean_text


class PdfOpenError(ValueError):
    """Raised when a PDF file cannot be opened for conversion."""


def open_pdf(filename):
    """Open a PDF file and raise a clear error when it cannot be read."""
    path = Path(filename)
    if not path.is_file():
        raise FileNotFoundError(f"PDF file not found: {path}")
    try:
        document = pymupdf.open(path)
    except Exception as error:
        raise PdfOpenError(
            f"Could not open {path.name}: the file is damaged or is not a PDF "
            f"({error})."
        ) from error
    if document.needs_pass:
        document.close()
        raise PdfOpenError(
            f"Could not open {path.name}: the PDF is password protected."
        )
    return document


def get_document_language(document):
    """Return the PDF catalog language tag, or 'en' if missing or invalid."""
    try:
        kind, value = document.xref_get_key(document.pdf_catalog(), "Lang")
    except Exception:
        return "en"
    if kind != "string" or not value:
        return "en"
    language = value.strip()
    if re.fullmatch(r"[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*", language):
        return language
    return "en"


# Text-only extraction flags. By default "dict" extraction also decodes every
# image on the page, which is slow for scans and large photos. Images are
# decoded later, and only when they are kept for the EPUB.
_TEXT_FLAGS = pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES


def _inline_image_blocks(page):
    """Return inline image blocks of one page keyed by their rounded bbox."""
    blocks = {}
    try:
        page_data = page.get_text("dict", flags=pymupdf.TEXTFLAGS_DICT)
    except Exception:
        return blocks
    for block in page_data.get("blocks", []):
        image_data = block.get("image")
        if block.get("type") != 1 or not isinstance(image_data, bytes):
            continue
        key = tuple(round(value, 1) for value in block.get("bbox", (0, 0, 0, 0)))
        blocks[key] = block
    return blocks


def _furniture_key(text):
    """Normalise a line for comparison across pages, ignoring page numbers."""
    key = re.sub(r"\d+", " ", text.casefold())
    return re.sub(r"\W+", " ", key).strip()


def mark_repeated_page_furniture(blocks, page_heights):
    """Mark lines repeated at the top or bottom of many pages as furniture."""
    page_count = len(page_heights)
    if page_count < 4:
        return
    min_pages = max(3, round(page_count * 0.3))
    top_pages = {}
    bottom_pages = {}
    candidates = []
    for block in blocks:
        if block.get("category") != "body":
            continue
        page_height = page_heights.get(block["page"])
        if not page_height:
            continue
        key = _furniture_key(block.get("text", ""))
        if len(key) < 3:
            continue
        y0 = block["bbox"][1]
        y1 = block["bbox"][3]
        if y1 <= page_height * 0.12:
            band = top_pages
        elif y0 >= page_height * 0.88:
            band = bottom_pages
        else:
            continue
        band.setdefault(key, set()).add(block["page"])
        candidates.append((block, key, band))
    for block, key, band in candidates:
        if len(band[key]) >= min_pages:
            block["category"] = (
                "running_header" if band is top_pages else "publication_footer"
            )


def _collect_image_blocks(
    document, page, page_number, page_rect, has_page_text, image_warnings=None
):
    """Return EPUB image blocks for one page without decoding skipped images."""
    page_area = page_rect.width * page_rect.height
    try:
        placements = [bbox for kind, bbox in page.get_bboxlog() if kind == "fill-image"]
    except Exception:
        placements = []
    if not placements:
        return []

    def is_full_page(bbox):
        width = max(0, bbox[2] - bbox[0])
        height = max(0, bbox[3] - bbox[1])
        return bool(page_area and width * height / page_area >= 0.85)

    def should_skip(bbox):
        return is_full_page(bbox) and has_page_text and page_number != 1

    if all(should_skip(bbox) for bbox in placements):
        return []

    try:
        page_images = page.get_images(full=True)
    except Exception:
        page_images = []
    if len(placements) == 1 and len(page_images) == 1:
        items = [(page_images[0][0], placements[0], {})]
    else:
        try:
            infos = page.get_image_info(xrefs=True, hashes=False)
        except Exception:
            infos = []
        items = [
            (info.get("xref"), info.get("bbox", (0, 0, 0, 0)), info) for info in infos
        ]

    blocks = []
    inline_blocks = None
    for xref, bbox, info in items:
        if should_skip(bbox) or not isinstance(xref, int):
            continue
        if xref > 0:
            try:
                extracted = document.extract_image(xref)
            except Exception:
                continue
            if not isinstance(extracted, dict) or not isinstance(
                extracted.get("image"), bytes
            ):
                continue
            mask_data = None
            smask = extracted.get("smask")
            if smask:
                try:
                    mask = document.extract_image(smask)
                except Exception:
                    mask = None
                if isinstance(mask, dict) and isinstance(mask.get("image"), bytes):
                    mask_data = mask["image"]
            image_block = {
                "type": 1,
                "image": extracted["image"],
                "ext": extracted.get("ext", ""),
                "mask": mask_data,
                "bbox": tuple(bbox),
                "width": extracted.get("width", info.get("width")),
                "height": extracted.get("height", info.get("height")),
            }
        else:
            # Inline images have no xref; read their bytes from the page text.
            if inline_blocks is None:
                inline_blocks = _inline_image_blocks(page)
            key = tuple(round(value, 1) for value in bbox)
            source = inline_blocks.get(key)
            if source is None:
                continue
            mask_data = source.get("mask")
            image_block = {
                "type": 1,
                "image": source["image"],
                "ext": source.get("ext", ""),
                "mask": mask_data if isinstance(mask_data, bytes) else None,
                "bbox": tuple(bbox),
                "width": source.get("width"),
                "height": source.get("height"),
            }
        block = _extract_epub_image_block(
            image_block, page_number, page_rect, has_page_text, image_warnings
        )
        if block is not None:
            blocks.append(block)
    return blocks


def _extract_epub_image_block(
    image_block, page_number, page_rect, has_page_text, image_warnings=None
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
        if image_warnings is not None:
            image_warnings.append(
                {
                    "page": page_number,
                    "message": f"Skipping unsupported image: {error}",
                    "skipped": True,
                }
            )
        return None
    for warning in warnings:
        print(f"Image warning on page {page_number}: {warning}")
        if image_warnings is not None:
            image_warnings.append(
                {"page": page_number, "message": warning, "skipped": False}
            )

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
    document = open_pdf(filename)

    extraction_start = time.perf_counter()

    extracted_blocks = []
    image_warnings = stats.setdefault("image_warnings", []) if stats is not None else []

    page_count = len(document)
    page_heights = {}
    for page_index in range(page_count):
        page = document[page_index]
        page_rect = page.rect
        page_heights[page_index + 1] = page_rect.height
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
        page_data = page.get_text("dict", flags=_TEXT_FLAGS)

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
                _clean_ocr_page_data(page_data)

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

            block_data = {
                "page": page_index + 1,
                "text": block_text,
                "lines": block_lines,
                # keeps individual line positions so fragmented text can
                # later be reconstructed in the original order
                "line_details": line_details,
                "font_size": largest_size,
                # set after all pages are read, when the body size is known
                "category": None,
                "fonts": sorted(block_fonts),
                "bbox": block["bbox"],
                "spans": block_spans,
            }

            extracted_blocks.append(block_data)

        extracted_blocks.extend(
            _collect_image_blocks(
                document,
                page,
                page_index + 1,
                page_rect,
                has_page_text,
                image_warnings,
            )
        )

    _classify_text_blocks(extracted_blocks, page_heights)
    mark_repeated_page_furniture(extracted_blocks, page_heights)
    extraction_time = time.perf_counter() - extraction_start
    return document, extracted_blocks, extraction_time


def _clean_ocr_page_data(page_data):
    """Fix common OCR word errors in the text of one OCR page."""
    if not isinstance(page_data, dict):
        return
    for block in page_data.get("blocks", []):
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                if isinstance(span.get("text"), str):
                    span["text"] = clean_ocr_text(span["text"])


def _classify_text_blocks(blocks, page_heights):
    """Classify text blocks by font size relative to the body text size."""
    body_font_size = weighted_body_font_size(
        [block for block in blocks if block.get("category") is None]
    )
    for block in blocks:
        if block.get("category") is not None:
            continue
        block_text = block["text"]
        largest_size = block["font_size"]
        category = classify_block(
            " ".join(block["lines"]), largest_size, block["fonts"], body_font_size
        )

        # get block position on the page
        x0, y0, x1, y1 = block["bbox"]
        page_height = page_heights.get(block["page"], 0)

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

            if is_page_number_candidate and y0 > page_height - 80:
                category = "page_number"

            # running headers near the top of the page are not book content
            elif y1 < 70:
                category = "running_header"

        block["category"] = category
