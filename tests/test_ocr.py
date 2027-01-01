"""Tests for the optional OCR fallback."""

import pymupdf
import pytest

from pdf_to_kindle import ocr
from pdf_to_kindle.converter import convert_pdf
from pdf_to_kindle.extraction import extract_pdf
from pdf_to_kindle.ocr import (
    OcrUnavailableError,
    ensure_available,
    is_available,
    ocr_page_data,
    page_has_text,
    page_needs_ocr,
)


def _text_page_data(text):
    return {
        "blocks": [
            {
                "type": 0,
                "lines": [
                    {
                        "spans": [
                            {
                                "text": text,
                                "size": 11,
                                "font": "Helvetica",
                                "bbox": (10, 200, 100, 220),
                                "flags": 0,
                                "color": 0,
                            }
                        ],
                        "bbox": (10, 200, 100, 220),
                    }
                ],
                "bbox": (10, 200, 100, 220),
            }
        ]
    }


class FakePage:
    def __init__(self, has_images=True, ocr_text="Scanned words"):
        self.has_images = has_images
        self.ocr_text = ocr_text
        self.ocr_called = False

    def get_images(self):
        return [(1, 2, 3, 4)] if self.has_images else []

    def get_image_info(self):
        return []

    def get_textpage_ocr(self, language=None, dpi=None, full=None):
        self.ocr_called = True
        return {"language": language, "dpi": dpi, "full": full}

    def get_text(self, kind, textpage=None):
        if textpage is not None:
            return _text_page_data(self.ocr_text)
        return _text_page_data("")


class TestAvailability:
    def test_available_when_which_finds_tesseract(self, monkeypatch):
        monkeypatch.setattr(ocr, "which", lambda name: "/usr/bin/tesseract")
        assert is_available() is True

    def test_missing_tesseract_raises_clear_error(self, monkeypatch):
        monkeypatch.setattr(ocr, "which", lambda name: None)
        assert is_available() is False
        with pytest.raises(OcrUnavailableError, match="Tesseract"):
            ensure_available()


class TestPageDetection:
    def test_text_page_does_not_need_ocr(self):
        page = FakePage(has_images=True)
        assert page_has_text(_text_page_data("Hello")) is True
        assert page_needs_ocr(_text_page_data("Hello"), page) is False

    def test_image_only_page_needs_ocr(self):
        page = FakePage(has_images=True)
        assert page_needs_ocr(_text_page_data(""), page) is True

    def test_empty_page_without_images_does_not_need_ocr(self):
        page = FakePage(has_images=False)
        assert page_needs_ocr(_text_page_data("   "), page) is False

    def test_bad_page_data(self):
        assert page_has_text(None) is False
        assert page_needs_ocr({}, FakePage(has_images=True)) is True

    def test_inline_image_page_needs_ocr(self):
        class InlinePage(FakePage):
            def get_images(self):
                return []

            def get_image_info(self):
                return [{"xref": 0, "bbox": (0, 0, 10, 10)}]

        assert page_needs_ocr(_text_page_data(""), InlinePage()) is True


class TestOcrPage:
    def test_calls_textpage_ocr_with_full_page(self):
        page = FakePage()
        data = ocr_page_data(page, language="eng", dpi=300)
        assert page.ocr_called is True
        assert page_has_text(data) is True


def _make_image_only_pdf(path):
    document = pymupdf.open()
    page = document.new_page()
    pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 20, 20), False)
    page.insert_image(pymupdf.Rect(50, 50, 300, 300), pixmap=pixmap)
    document.save(path)
    document.close()
    return path


def _make_inline_image_pdf(path):
    document = pymupdf.open()
    page = document.new_page(width=200, height=200)
    pixels = bytes([128]) * (20 * 20)
    header = b"q 100 0 0 100 50 50 cm\nBI /W 20 /H 20 /CS /G /BPC 8 /F /AHx ID\n"
    content = header + pixels.hex().encode() + b">\nEI\nQ\n"
    xref = document.get_new_xref()
    document.update_object(xref, "<<>>")
    document.update_stream(xref, content)
    document.xref_set_key(page.xref, "Contents", f"{xref} 0 R")
    document.save(path)
    document.close()
    return path


class TestExtractWithOcr:
    def test_ocr_fills_scanned_page(self, tmp_path, monkeypatch):
        pdf = _make_image_only_pdf(tmp_path / "scan.pdf")

        def fake_ocr(page, **kwargs):
            return _text_page_data("Recovered text")

        monkeypatch.setattr("pdf_to_kindle.extraction.ocr_page_data", fake_ocr)
        stats = {"ocr_pages": 0}
        document, blocks, _ = extract_pdf(pdf, ocr=True, stats=stats)
        document.close()
        assert stats["ocr_pages"] == 1
        texts = [block["text"] for block in blocks if block["category"] == "body"]
        assert texts == ["Recovered text"]

    def test_ocr_off_keeps_only_image(self, tmp_path):
        pdf = _make_image_only_pdf(tmp_path / "scan.pdf")
        stats = {"ocr_pages": 0}
        document, blocks, _ = extract_pdf(pdf, ocr=False, stats=stats)
        document.close()
        assert stats["ocr_pages"] == 0
        assert blocks and all(block["category"] == "image" for block in blocks)

    def test_inline_image_page_gets_ocr_and_image(self, tmp_path, monkeypatch):
        pdf = _make_inline_image_pdf(tmp_path / "inline.pdf")
        monkeypatch.setattr(
            "pdf_to_kindle.extraction.ocr_page_data",
            lambda page, **kwargs: _text_page_data("Recovered text"),
        )
        stats = {"ocr_pages": 0}
        document, blocks, _ = extract_pdf(pdf, ocr=True, stats=stats)
        document.close()
        assert stats["ocr_pages"] == 1
        assert any(block["category"] == "body" for block in blocks)
        assert any(block["category"] == "image" for block in blocks)

    def test_inline_image_without_ocr_is_kept(self, tmp_path):
        pdf = _make_inline_image_pdf(tmp_path / "inline.pdf")
        stats = {"ocr_pages": 0}
        document, blocks, _ = extract_pdf(pdf, ocr=False, stats=stats)
        document.close()
        assert stats["ocr_pages"] == 0
        assert blocks and all(block["category"] == "image" for block in blocks)

    def test_ocr_error_does_not_stop_extraction(self, tmp_path, monkeypatch):
        pdf = _make_image_only_pdf(tmp_path / "scan.pdf")

        def failing_ocr(page, **kwargs):
            raise RuntimeError("OCR engine failed")

        monkeypatch.setattr("pdf_to_kindle.extraction.ocr_page_data", failing_ocr)
        document, blocks, _ = extract_pdf(pdf, ocr=True)
        document.close()
        assert blocks and all(block["category"] == "image" for block in blocks)


class TestConvertWithOcr:
    def test_convert_raises_without_tesseract(self, tmp_path, monkeypatch):
        pdf = _make_image_only_pdf(tmp_path / "scan.pdf")
        monkeypatch.setattr(ocr, "which", lambda name: None)
        with pytest.raises(OcrUnavailableError, match="Tesseract"):
            convert_pdf(pdf, tmp_path / "out", ocr=True)

    def test_convert_reports_ocr_pages(self, tmp_path, monkeypatch):
        pdf = _make_image_only_pdf(tmp_path / "scan.pdf")
        monkeypatch.setattr(ocr, "which", lambda name: "/usr/bin/tesseract")
        monkeypatch.setattr(
            "pdf_to_kindle.extraction.ocr_page_data",
            lambda page, **kwargs: _text_page_data("Recovered text"),
        )
        info = convert_pdf(pdf, tmp_path / "out", ocr=True, create_azw3=False)
        assert info["ocr_pages"] == 1
        assert info["paths"]["EPUB"].is_file()
