"""Tests for PDF extraction and lazy image decoding."""

import pymupdf
import pytest

from pdf_to_kindle.extraction import (
    PdfOpenError,
    extract_pdf,
    get_document_language,
    mark_repeated_page_furniture,
    open_pdf,
)


def _pixmap():
    return pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 20, 20), False)


def _make_pdf(path, pages):
    document = pymupdf.open()
    pixmap = _pixmap()
    for spec in pages:
        page = document.new_page()
        if spec.get("text"):
            page.insert_text((72, 100), spec["text"])
        if spec.get("image") == "full":
            page.insert_image(page.rect, pixmap=pixmap, keep_proportion=False)
        elif spec.get("image") == "small":
            page.insert_image(pymupdf.Rect(50, 300, 150, 400), pixmap=pixmap)
    document.save(path)
    document.close()
    return path


class TestOpenPdf:
    def test_missing_file_is_reported(self, tmp_path):
        with pytest.raises(FileNotFoundError, match="PDF file not found"):
            open_pdf(tmp_path / "missing.pdf")

    def test_damaged_file_has_clear_error(self, tmp_path):
        damaged = tmp_path / "damaged.pdf"
        damaged.write_bytes(b"not a pdf at all")
        with pytest.raises(PdfOpenError, match="damaged or is not a PDF"):
            extract_pdf(damaged)

    def test_password_protected_file_has_clear_error(self, tmp_path):
        protected = tmp_path / "protected.pdf"
        document = pymupdf.open()
        document.new_page()
        document.save(
            protected,
            encryption=pymupdf.PDF_ENCRYPT_AES_256,
            user_pw="secret",
            owner_pw="owner",
        )
        document.close()
        with pytest.raises(PdfOpenError, match="password protected"):
            extract_pdf(protected)

    def test_valid_pdf_opens(self, tmp_path):
        pdf = _make_pdf(tmp_path / "valid.pdf", [{"text": "Some text"}])
        document = open_pdf(pdf)
        assert len(document) == 1
        document.close()


def _furniture_block(text, page, y0, category="body"):
    return {
        "text": text,
        "page": page,
        "bbox": (72, y0, 300, y0 + 12),
        "category": category,
    }


class TestRepeatedPageFurniture:
    def test_repeated_header_and_footer_are_marked(self):
        blocks = []
        for page in range(1, 7):
            blocks.append(_furniture_block(f"THE SAMPLE BOOK {page}", page, 70))
            blocks.append(_furniture_block("Some body text here.", page, 300))
            blocks.append(_furniture_block("Copyright 2026", page, 760))
        heights = {page: 800 for page in range(1, 7)}
        mark_repeated_page_furniture(blocks, heights)
        assert [b["category"] for b in blocks[0::3]] == ["running_header"] * 6
        assert [b["category"] for b in blocks[1::3]] == ["body"] * 6
        assert [b["category"] for b in blocks[2::3]] == ["publication_footer"] * 6

    def test_line_seen_on_too_few_pages_is_kept(self):
        blocks = [
            _furniture_block("A unique header", 1, 70),
            _furniture_block("A unique header", 2, 70),
            _furniture_block("A unique header", 3, 300),
            _furniture_block("A unique header", 4, 300),
        ]
        heights = {page: 800 for page in range(1, 5)}
        mark_repeated_page_furniture(blocks, heights)
        assert [b["category"] for b in blocks] == ["body"] * 4

    def test_heading_categories_are_not_touched(self):
        blocks = [
            _furniture_block("CHAPTER 1", page, 70, "chapter_label")
            for page in range(1, 7)
        ]
        heights = {page: 800 for page in range(1, 7)}
        mark_repeated_page_furniture(blocks, heights)
        assert [b["category"] for b in blocks] == ["chapter_label"] * 6

    def test_short_documents_are_not_changed(self):
        blocks = [_furniture_block("Header", page, 10) for page in range(1, 4)]
        heights = {page: 800 for page in range(1, 4)}
        mark_repeated_page_furniture(blocks, heights)
        assert [b["category"] for b in blocks] == ["body"] * 3

    def test_repeated_header_is_extracted_as_furniture(self, tmp_path):
        document = pymupdf.open()
        for page_number in range(1, 7):
            page = document.new_page(width=400, height=800)
            page.insert_text((72, 80), f"THE SAMPLE BOOK {page_number}", fontsize=10)
            page.insert_text(
                (72, 300), f"Body text on page {page_number}.", fontsize=11
            )
        pdf = tmp_path / "repeated.pdf"
        document.save(pdf)
        document.close()
        document, blocks, _ = extract_pdf(pdf)
        document.close()
        headers = [b for b in blocks if b["category"] == "running_header"]
        assert len(headers) == 6
        bodies = [b for b in blocks if b["category"] == "body"]
        assert len(bodies) == 6


class TestDocumentLanguage:
    def test_missing_language_defaults_to_english(self, tmp_path):
        pdf = _make_pdf(tmp_path / "plain.pdf", [{"text": "Hello"}])
        document = open_pdf(pdf)
        try:
            assert get_document_language(document) == "en"
        finally:
            document.close()

    def test_valid_catalog_language_is_used(self, tmp_path):
        pdf = tmp_path / "french.pdf"
        document = pymupdf.open()
        document.new_page()
        document.xref_set_key(document.pdf_catalog(), "Lang", "(fr-CA)")
        document.save(pdf)
        document.close()
        document = open_pdf(pdf)
        try:
            assert get_document_language(document) == "fr-CA"
        finally:
            document.close()

    def test_invalid_language_defaults_to_english(self, tmp_path):
        pdf = tmp_path / "bad.pdf"
        document = pymupdf.open()
        document.new_page()
        document.xref_set_key(document.pdf_catalog(), "Lang", "(not a language)")
        document.save(pdf)
        document.close()
        document = open_pdf(pdf)
        try:
            assert get_document_language(document) == "en"
        finally:
            document.close()


class TestExtractImages:
    def test_small_image_on_text_page_is_kept(self, tmp_path):
        pdf = _make_pdf(
            tmp_path / "small.pdf", [{"text": "Hello body text", "image": "small"}]
        )
        document, blocks, _ = extract_pdf(pdf)
        document.close()
        text_blocks = [b for b in blocks if b["category"] == "body"]
        image_blocks = [b for b in blocks if b["category"] == "image"]
        assert any("Hello body text" in b["text"] for b in text_blocks)
        assert len(image_blocks) == 1
        assert image_blocks[0]["image_data"]
        assert image_blocks[0]["image_ext"] in {"png", "jpeg"}

    def test_full_page_scan_background_is_skipped_after_page_one(self, tmp_path):
        pdf = _make_pdf(
            tmp_path / "scan.pdf",
            [
                {"text": "Cover text", "image": "full"},
                {"text": "Inner page text", "image": "full"},
            ],
        )
        document, blocks, _ = extract_pdf(pdf)
        document.close()
        image_blocks = [b for b in blocks if b["category"] == "image"]
        assert [b["page"] for b in image_blocks] == [1]
        assert image_blocks[0]["is_cover"] is True
        assert any(b["text"] == "Inner page text" for b in blocks)

    def test_image_only_page_keeps_full_page_image(self, tmp_path):
        pdf = _make_pdf(tmp_path / "image.pdf", [{"image": "full"}])
        document, blocks, _ = extract_pdf(pdf)
        document.close()
        image_blocks = [b for b in blocks if b["category"] == "image"]
        assert len(image_blocks) == 1
        assert image_blocks[0]["is_cover"] is True
        assert image_blocks[0]["image_data"]

    def test_damaged_file_is_reported(self, tmp_path):
        damaged = tmp_path / "broken.pdf"
        damaged.write_bytes(b"broken")
        with pytest.raises(PdfOpenError, match="broken.pdf"):
            extract_pdf(damaged)
