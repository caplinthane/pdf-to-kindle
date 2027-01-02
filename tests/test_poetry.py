"""Tests for poetry detection without a canto heading."""

from zipfile import ZipFile

from pdf_to_kindle.epub_writer import write_epub
from pdf_to_kindle.poetry import detect_poetry_stanzas
from pdf_to_kindle.structure import analyze_structure


class FakePage:
    def __init__(self, height=800):
        self.rect = type("Rect", (), {"height": height, "width": 600})()


class FakeDocument:
    def __init__(self, toc=(), pages=6):
        self.toc = list(toc)
        self.pages = pages

    def __len__(self):
        return self.pages

    def __getitem__(self, index):
        return FakePage()

    def get_toc(self, simple=True):
        return self.toc


_PROSE_LINE = (
    "This is a long line of prose text that fills the text column on the page."
)


def _line(page, y, text, x0=72, size=11, category="body"):
    bbox = (x0, y, x0 + len(text) * 6, y + size)
    return {
        "page": page,
        "text": text,
        "lines": [text],
        "line_details": [{"text": text, "bbox": bbox}],
        "font_size": size,
        "category": category,
        "fonts": ["Times"],
        "bbox": bbox,
        "spans": [],
    }


def _poem_blocks(page=1):
    lines = [
        "The wind blows cold",
        "across the empty field,",
        "and leaves are turning gold",
        "before the night is done.",
    ]
    blocks = [_line(page, 100 + index * 12, text) for index, text in enumerate(lines)]
    # A larger gap starts a second stanza.
    blocks.extend(
        _line(page, 220 + index * 12, f"second part line {index}") for index in range(4)
    )
    return blocks


def _chapter_block(page=1):
    bbox = (72, 40, 200, 60)
    return {
        "page": page,
        "text": "CHAPTER 1",
        "lines": ["CHAPTER 1"],
        "line_details": [{"text": "CHAPTER 1", "bbox": bbox}],
        "font_size": 16,
        "category": "chapter_label",
        "fonts": ["Times"],
        "bbox": bbox,
        "spans": [],
    }


class TestDetectPoetryStanzas:
    def test_short_lines_make_two_stanzas(self):
        stanzas = detect_poetry_stanzas(_poem_blocks())
        assert len(stanzas) == 2
        assert "The wind blows cold" in stanzas[0]["text"]
        assert "second part line 0" in stanzas[1]["text"]

    def test_long_prose_lines_are_not_poetry(self):
        blocks = [
            _line(
                1,
                100 + index * 12,
                _PROSE_LINE,
            )
            for index in range(8)
        ]
        assert detect_poetry_stanzas(blocks) == []

    def test_too_few_lines_are_not_poetry(self):
        blocks = _poem_blocks()[:5]
        assert detect_poetry_stanzas(blocks) == []

    def test_index_entries_are_not_poetry(self):
        blocks = [
            _line(1, 100 + index * 12, f"Index term {index}, {10 + index}")
            for index in range(8)
        ]
        assert detect_poetry_stanzas(blocks) == []

    def test_indented_paragraphs_are_not_poetry(self):
        blocks = []
        for paragraph in range(4):
            y = 100 + paragraph * 60
            texts = ["short line of text"] * 3
            blocks.append(
                {
                    "page": 1,
                    "text": "\n".join(texts),
                    "lines": texts,
                    "line_details": [
                        {
                            "text": text,
                            "bbox": (
                                84 if index == 0 else 72,
                                y + index * 12,
                                200,
                                y + 12 + index * 12,
                            ),
                        }
                        for index, text in enumerate(texts)
                    ],
                    "font_size": 11,
                    "category": "body",
                    "fonts": ["Times"],
                    "bbox": (72, y, 200, y + 36),
                    "spans": [],
                }
            )
        assert detect_poetry_stanzas(blocks) == []


class TestPoetryRendering:
    def test_chapter_without_canto_heading_uses_stanza_markup(self, tmp_path):
        blocks = [_chapter_block(), *_poem_blocks()]
        structure = analyze_structure(blocks, FakeDocument())
        assert len(structure["chapters"]) == 1
        assert len(structure["chapters"][0]["stanzas"]) == 2

        output = tmp_path / "book.epub"
        write_epub(structure, "Book", "Author", output)
        with ZipFile(output) as archive:
            section = archive.read("OEBPS/section-001.xhtml").decode()
        assert '<p class="stanza">' in section
        assert "The wind blows cold<br />across the empty field," in section

    def test_outline_section_poem_uses_stanza_markup(self, tmp_path):
        structure = {
            "content_blocks": _poem_blocks(page=1) + _poem_blocks(page=2),
            "outline_sections": [
                {"title": "Poem One", "page": 1, "level": 1},
                {"title": "Poem Two", "page": 2, "level": 1},
            ],
            "chapters": [],
            "cantos": [],
        }
        output = tmp_path / "book.epub"
        write_epub(structure, "Book", "Author", output)
        with ZipFile(output) as archive:
            first = archive.read("OEBPS/section-001.xhtml").decode()
            second = archive.read("OEBPS/section-002.xhtml").decode()
        assert '<p class="stanza">' in first
        assert '<p class="stanza">' in second

    def test_prose_chapter_does_not_use_stanza_markup(self, tmp_path):
        prose = [
            _line(
                1,
                100 + index * 12,
                _PROSE_LINE,
            )
            for index in range(8)
        ]
        blocks = [_chapter_block(), *prose]
        structure = analyze_structure(blocks, FakeDocument())
        assert structure["chapters"][0]["stanzas"] == []
        output = tmp_path / "book.epub"
        write_epub(structure, "Book", "Author", output)
        with ZipFile(output) as archive:
            section = archive.read("OEBPS/section-001.xhtml").decode()
        assert 'class="stanza"' not in section
