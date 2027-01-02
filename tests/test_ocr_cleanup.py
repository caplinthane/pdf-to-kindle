"""Tests for the OCR cleanup word list."""

import pymupdf

from pdf_to_kindle.extraction import extract_pdf
from pdf_to_kindle.ocr_cleanup import clean_ocr_text


def _ocr_page_data(text):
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


class TestCleanOcrText:
    def test_fixes_common_scan_errors(self):
        assert clean_ocr_text("vvith care") == "with care"
        assert clean_ocr_text("VVITH CARE") == "WITH CARE"
        assert clean_ocr_text("Vvith care") == "With care"
        assert clean_ocr_text("tbe world") == "the world"

    def test_keeps_other_words(self):
        assert clean_ocr_text("with tide and wave") == "with tide and wave"
        assert clean_ocr_text("") == ""


class TestExtractionOcrCleanup:
    def test_ocr_page_text_is_cleaned(self, tmp_path, monkeypatch):
        document = pymupdf.open()
        page = document.new_page()
        pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 20, 20), False)
        page.insert_image(pymupdf.Rect(50, 50, 300, 300), pixmap=pixmap)
        pdf = tmp_path / "scan.pdf"
        document.save(pdf)
        document.close()

        monkeypatch.setattr(
            "pdf_to_kindle.extraction.ocr_page_data",
            lambda page, **kwargs: _ocr_page_data("vvith care"),
        )
        document, blocks, _ = extract_pdf(pdf, ocr=True)
        document.close()
        texts = [block["text"] for block in blocks if block["category"] == "body"]
        assert texts == ["with care"]
