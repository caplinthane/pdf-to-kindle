# Licensed under GNU AGPL-3.0-only. See LICENSE.
"""Optional OCR for scanned PDF pages, using Tesseract through PyMuPDF."""

from shutil import which

OCR_LANGUAGE = "eng"
OCR_DPI = 300


class OcrUnavailableError(ValueError):
    """Raised when OCR is requested but Tesseract is not installed."""


def is_available():
    """Return True when the external Tesseract program can be found."""
    return which("tesseract") is not None


def ensure_available():
    """Raise OcrUnavailableError with a clear message if Tesseract is missing."""
    if not is_available():
        raise OcrUnavailableError(
            "OCR needs Tesseract. Install Tesseract OCR and try again."
        )


def page_has_text(page_data):
    """Return True when page 'dict' data contains any non-space text."""
    if not isinstance(page_data, dict):
        return False
    for block in page_data.get("blocks", []):
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                if span.get("text", "").strip():
                    return True
    return False


def page_needs_ocr(page_data, page):
    """A page needs OCR when it has no text layer but does contain images."""
    if page_has_text(page_data):
        return False
    try:
        if page.get_images():
            return True
    except Exception:
        pass
    try:
        # get_images misses inline images (xref 0), which some scanners write.
        return bool(page.get_image_info())
    except Exception:
        return False


def ocr_page_data(page, language=OCR_LANGUAGE, dpi=OCR_DPI):
    """OCR one page and return its text in PyMuPDF 'dict' data format."""
    textpage = page.get_textpage_ocr(language=language, dpi=dpi, full=True)
    return page.get_text("dict", textpage=textpage)
