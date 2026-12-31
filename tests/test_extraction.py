"""Tests for PDF extraction and lazy image decoding."""

import pymupdf

from pdf_to_kindle.extraction import extract_pdf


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
