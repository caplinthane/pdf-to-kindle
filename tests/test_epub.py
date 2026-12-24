from pathlib import Path
from pdf_to_kindle.epub_writer import write_epub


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
    epub_path = tmp_path / "formatted.epub"
    write_epub(structure, "Title", "Author", epub_path)

    import zipfile

    with zipfile.ZipFile(epub_path) as zf:
        html = zf.read("OEBPS/content.xhtml").decode()
        assert "<strong>bold</strong>" in html
        assert "<em>italic</em>" in html
