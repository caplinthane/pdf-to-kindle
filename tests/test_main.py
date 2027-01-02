"""Tests for the command line entry point."""

import pymupdf

from pdf_to_kindle import main as cli


def _make_pdf(path):
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), "Body text for the sample book.", fontsize=11)
    document.save(path)
    document.close()
    return path


def test_cli_creates_book_folder_with_epub_and_azw3(tmp_path, capsys):
    pdf = _make_pdf(tmp_path / "book.pdf")
    output = tmp_path / "out"
    assert cli.main([str(pdf), str(output)]) == 0
    stdout = capsys.readouterr().out
    assert "EPUB saved to" in stdout
    assert "AZW3 saved to" in stdout
    book_folder = output / "book"
    assert (book_folder / "book.epub").is_file()
    assert (book_folder / "book.azw3").is_file()


def test_cli_reports_missing_file(tmp_path, capsys):
    assert cli.main([str(tmp_path / "missing.pdf"), str(tmp_path / "out")]) == 1
    assert "Could not convert" in capsys.readouterr().out
