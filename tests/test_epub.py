from pathlib import Path

from pdf_to_kindle.epub_writer import write_epub


def _write(tmp_path, structure):
    epub_path = tmp_path / "formatted.epub"
    write_epub(structure, "Title", "Author", epub_path)
    import zipfile

    with zipfile.ZipFile(epub_path) as zf:
        return zf.read("OEBPS/section-001.xhtml").decode()


def test_epub_preserves_bold_italic(tmp_path: Path):
    structure = {
        "cantos": [],
        "chapters": [],
        "content_blocks": [
            {
                "category": "body",
                "spans": [
                    {"text": "Normal ", "flags": 0},
                    {"text": "bold", "flags": 16},
                    {"text": " and ", "flags": 0},
                    {"text": "italic", "flags": 2},
                ],
                "page": 1,
                "bbox": (0, 0, 100, 20),
            }
        ],
    }
    html = _write(tmp_path, structure)
    assert "<strong>bold</strong>" in html
    assert "<em>italic</em>" in html


def test_epub_joins_hyphenated_formatted_lines(tmp_path: Path):
    structure = {
        "cantos": [],
        "chapters": [],
        "content_blocks": [
            {
                "category": "body",
                "spans": [
                    {"text": "an extra-", "flags": 0, "bbox": (0, 0, 50, 12)},
                    {
                        "text": "ordinary word",
                        "flags": 16,
                        "bbox": (0, 12, 80, 24),
                    },
                ],
                "line_details": [
                    {"text": "an extra-", "bbox": (0, 0, 50, 12)},
                    {"text": "ordinary word", "bbox": (0, 12, 80, 24)},
                ],
                "page": 1,
                "bbox": (0, 0, 100, 24),
            }
        ],
    }
    html = _write(tmp_path, structure)
    assert "anextraordinary" not in html
    assert "an extraordinary" not in html
    assert "extra<strong>ordinary word</strong>" in html
