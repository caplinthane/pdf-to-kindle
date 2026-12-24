"""Smoke tests for EPUB generation."""

from pathlib import Path
import zipfile

from pdf_to_kindle.epub_writer import write_epub


def test_epub_contains_improved_css(tmp_path: Path):
    structure = {
        "cantos": [],
        "chapters": [],
        "content_blocks": [
            {
                "category": "body",
                "text": "Hello world.",
                "lines": ["Hello world."],
                "page": 1,
                "bbox": (0, 0, 100, 20),
            }
        ],
    }
    epub_path = tmp_path / "test.epub"
    write_epub(structure, "Test Title", "Author", epub_path)

    assert epub_path.is_file()
    with zipfile.ZipFile(epub_path) as zf:
        css = zf.read("OEBPS/styles.css").decode()
        assert "font-family: serif" in css
        assert ".stanza" in css
        assert "text-align: justify" in css
