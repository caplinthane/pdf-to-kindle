"""Tests for PDF image conversion to EPUB-safe formats."""

import pymupdf
import pytest

from pdf_to_kindle.extraction import _extract_epub_image_block
from pdf_to_kindle.images import prepare_image


def _pixmap(colorspace, width=4, height=4, alpha=False):
    return pymupdf.Pixmap(colorspace, pymupdf.IRect(0, 0, width, height), alpha)


class TestPrepareImage:
    def test_jpeg_without_mask_passes_through(self):
        data = b"\xff\xd8\xff\xd9"
        result, image_format, warnings = prepare_image(data, None, "jpg")
        assert result == data
        assert image_format == "jpeg"
        assert warnings == []

    def test_matching_mask_is_applied(self):
        image = _pixmap(pymupdf.csRGB)
        mask = _pixmap(pymupdf.csGRAY)
        data, image_format, warnings = prepare_image(
            image.tobytes(), mask.tobytes(), "png"
        )
        assert data[:8] == b"\x89PNG\r\n\x1a\n"
        assert image_format == "png"
        assert warnings == []

    def test_mask_size_mismatch_is_ignored_and_warned(self):
        image = _pixmap(pymupdf.csRGB, 4, 4)
        mask = _pixmap(pymupdf.csGRAY, 2, 2)
        data, image_format, warnings = prepare_image(
            image.tobytes(), mask.tobytes(), "png"
        )
        assert data[:8] == b"\x89PNG\r\n\x1a\n"
        assert image_format == "png"
        assert len(warnings) == 1
        assert "mask" in warnings[0]

    def test_unreadable_mask_is_ignored_and_warned(self):
        image = _pixmap(pymupdf.csRGB)
        data, image_format, warnings = prepare_image(
            image.tobytes(), b"not a pixmap", "png"
        )
        assert data[:8] == b"\x89PNG\r\n\x1a\n"
        assert len(warnings) == 1

    def test_cmyk_is_converted_to_png(self):
        image = _pixmap(pymupdf.csCMYK)
        # JPEG is the only lossless-enough format PyMuPDF can encode for CMYK.
        cmyk_bytes = image.tobytes("jpg")
        data, image_format, warnings = prepare_image(cmyk_bytes, None, "cmyk")
        assert data[:8] == b"\x89PNG\r\n\x1a\n"
        assert image_format == "png"
        assert warnings == []

    def test_gray_is_converted_to_png(self):
        image = _pixmap(pymupdf.csGRAY)
        data, image_format, warnings = prepare_image(image.tobytes(), None, "gray")
        assert data[:8] == b"\x89PNG\r\n\x1a\n"
        assert image_format == "png"

    def test_bad_image_data_raises(self):
        with pytest.raises(ValueError):
            prepare_image(b"not an image", None, "png")

    def test_png_without_mask_passes_through(self):
        png_bytes = _pixmap(pymupdf.csRGB).tobytes("png")
        data, image_format, warnings = prepare_image(png_bytes, None, "png")
        assert data == png_bytes
        assert image_format == "png"
        assert warnings == []

    def test_png_with_mask_is_reexported(self):
        image = _pixmap(pymupdf.csRGB)
        mask = _pixmap(pymupdf.csGRAY)
        data, image_format, warnings = prepare_image(
            image.tobytes("png"), mask.tobytes(), "png"
        )
        assert data[:8] == b"\x89PNG\r\n\x1a\n"
        assert image_format == "png"
        assert warnings == []


class _PageRect:
    width = 100
    height = 100


def _image_block(image, mask=None, image_format="png"):
    return {
        "image": image,
        "mask": mask,
        "ext": image_format,
        "bbox": (10, 10, 50, 50),
        "width": 4,
        "height": 4,
    }


class TestExtractImageWarnings:
    def test_clean_image_records_no_warnings(self):
        image = _pixmap(pymupdf.csRGB).tobytes("png")
        warnings = []
        block = _extract_epub_image_block(
            _image_block(image), 2, _PageRect(), True, warnings
        )
        assert block is not None
        assert warnings == []

    def test_unreadable_mask_is_recorded_as_warning(self):
        image = _pixmap(pymupdf.csRGB).tobytes("png")
        warnings = []
        block = _extract_epub_image_block(
            _image_block(image, mask=b"not a pixmap"), 3, _PageRect(), True, warnings
        )
        assert block is not None
        assert len(warnings) == 1
        assert warnings[0]["page"] == 3
        assert warnings[0]["skipped"] is False
        assert "mask" in warnings[0]["message"]

    def test_unsupported_image_is_recorded_as_skipped(self):
        warnings = []
        block = _extract_epub_image_block(
            _image_block(b"not an image"), 4, _PageRect(), True, warnings
        )
        assert block is None
        assert len(warnings) == 1
        assert warnings[0]["page"] == 4
        assert warnings[0]["skipped"] is True
        assert "unsupported" in warnings[0]["message"]
