"""Tests for output path and naming utilities."""

from pathlib import Path

from pdf_to_kindle.converter import _safe_book_name, create_book_output_directory


class TestSafeBookName:
    def test_basic(self):
        assert _safe_book_name("My Book") == "My Book"

    def test_oceanofpdf_prefix(self):
        assert _safe_book_name("OceanofPDF.com_My_Book") == "My Book"
        assert _safe_book_name("_OceanofPDF.com My Book") == "My Book"

    def test_underscores_and_whitespace(self):
        assert _safe_book_name("My__Book") == "My Book"
        assert _safe_book_name("  My   Book  ") == "My Book"

    def test_invalid_characters(self):
        assert _safe_book_name("My:Book/Name") == "My_Book_Name"
        assert _safe_book_name("Book*") == "Book_"

    def test_reserved_names(self):
        assert _safe_book_name("CON") == "_CON"
        assert _safe_book_name("com1") == "_com1"

    def test_empty_fallback(self):
        assert _safe_book_name("") == "book"
        assert _safe_book_name("...") == "book"

    def test_length_limit(self):
        long_name = "A" * 200
        result = _safe_book_name(long_name)
        assert len(result) <= 120
        assert result.endswith("A") or result == "book"


class TestCreateOutputDirectory:
    def test_creates_unique_folder(self, tmp_path: Path):
        pdf = tmp_path / "test.pdf"
        pdf.touch()
        out = create_book_output_directory(pdf, tmp_path / "out")
        assert out.is_dir()
        assert out.name == "test"

    def test_avoids_collision(self, tmp_path: Path):
        pdf = tmp_path / "book.pdf"
        pdf.touch()
        root = tmp_path / "out"
        first = create_book_output_directory(pdf, root)
        second = create_book_output_directory(pdf, root)
        assert first != second
        assert second.name.startswith("book_")
