"""End-to-end conversion tests on small generated PDF files."""

from zipfile import ZipFile

import pymupdf

from pdf_to_kindle.azw3_validation import validate_azw3
from pdf_to_kindle.converter import (
    _safe_book_name,
    convert_pdf,
    create_book_output_directory,
)


def _make_image_pdf(path):
    document = pymupdf.open()
    page = document.new_page()
    pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 20, 20), False)
    page.insert_image(pymupdf.Rect(50, 300, 150, 400), pixmap=pixmap)
    document.save(path)
    document.close()
    return path


def _make_pdf(path):
    document = pymupdf.open()
    for number, title in ((1, "The First Chapter"), (2, "The Second Chapter")):
        page = document.new_page()
        page.insert_text((72, 72), f"Body text for chapter {number}.", fontsize=11)
        page.insert_text((72, 110), title, fontsize=36)
        page.insert_text((72, 160), "More text that should be kept.", fontsize=11)
        page.insert_text((72, 200), "extra-", fontsize=11)
        page.insert_text((72, 212), "ordinary text", fontsize=11)
    document.set_toc([[1, "Chapter One", 1], [1, "Chapter Two", 2]])
    document.save(path)
    document.close()
    return path


class TestSafeBookName:
    def test_strips_oceanofpdf_prefix(self):
        assert _safe_book_name("_OceanofPDF.com_My_Book") == "My Book"

    def test_replaces_invalid_characters(self):
        assert _safe_book_name('a/b:c*?"') == "a_b_c___"

    def test_reserved_name(self):
        assert _safe_book_name("CON") == "_CON"

    def test_empty_name_uses_default(self):
        assert _safe_book_name("___") == "book"


class TestOutputDirectory:
    def test_creates_unique_folders(self, tmp_path):
        pdf = tmp_path / "book.pdf"
        pdf.write_bytes(b"")
        first = create_book_output_directory(pdf, tmp_path / "out")
        second = create_book_output_directory(pdf, tmp_path / "out")
        assert first != second
        assert first.is_dir() and second.is_dir()


class TestConvertPdf:
    def test_epub_and_azw3(self, tmp_path):
        pdf = _make_pdf(tmp_path / "sample.pdf")
        out_dir = tmp_path / "out"
        info = convert_pdf(pdf, out_dir, create_epub=True, create_azw3=True)

        epub_path = info["paths"]["EPUB"]
        azw3_path = info["paths"]["AZW3"]
        assert epub_path.is_file()
        assert azw3_path.is_file()
        assert info["page_count"] == 2
        assert info["image_warnings"] == []

        report = validate_azw3(azw3_path)
        assert report.valid, report.errors

        with ZipFile(epub_path) as archive:
            files = archive.namelist()
            section_files = sorted(n for n in files if "section-" in n)
            assert len(section_files) == 2
            section = archive.read(section_files[0]).decode()
            assert "Chapter One" in section
            assert "extraordinary text" in section

    def test_epub_language_comes_from_pdf_catalog(self, tmp_path):
        pdf = _make_pdf(tmp_path / "sample.pdf")
        document = pymupdf.open(pdf)
        document.xref_set_key(document.pdf_catalog(), "Lang", "(de-DE)")
        document.saveIncr()
        document.close()
        info = convert_pdf(pdf, tmp_path / "out", create_epub=True, create_azw3=False)
        with ZipFile(info["paths"]["EPUB"]) as archive:
            package = archive.read("OEBPS/package.opf").decode()
            section = archive.read("OEBPS/section-001.xhtml").decode()
        assert "<dc:language>de-DE</dc:language>" in package
        assert 'xml:lang="de-DE"' in package
        assert 'lang="de-DE"' in section

    def test_epub_only(self, tmp_path):
        pdf = _make_pdf(tmp_path / "sample.pdf")
        info = convert_pdf(pdf, tmp_path / "out", create_epub=True, create_azw3=False)
        assert "EPUB" in info["paths"]
        assert "AZW3" not in info["paths"]

    def test_image_warnings_are_in_result(self, tmp_path, monkeypatch):
        pdf = _make_image_pdf(tmp_path / "image.pdf")
        message = "image mask size does not match the image; mask ignored"

        def fake_prepare_image(image_data, mask_data=None, image_format=""):
            del mask_data, image_format
            return image_data, "png", [message]

        monkeypatch.setattr(
            "pdf_to_kindle.extraction.prepare_image", fake_prepare_image
        )
        info = convert_pdf(pdf, tmp_path / "out", create_epub=True, create_azw3=False)
        assert info["image_warnings"] == [
            {"page": 1, "message": message, "skipped": False}
        ]

    def test_damaged_pdf_has_clear_error(self, tmp_path):
        damaged = tmp_path / "damaged.pdf"
        damaged.write_bytes(b"not a pdf")
        try:
            convert_pdf(damaged, tmp_path / "out")
        except ValueError as error:
            message = str(error)
            assert "damaged.pdf" in message
            assert "damaged or is not a PDF" in message
        else:
            raise AssertionError("PdfOpenError was not raised")

    def test_missing_pdf_raises(self, tmp_path):
        try:
            convert_pdf(tmp_path / "missing.pdf", tmp_path / "out")
        except FileNotFoundError:
            pass
        else:
            raise AssertionError("FileNotFoundError was not raised")
