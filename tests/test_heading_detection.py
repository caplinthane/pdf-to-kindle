"""Tests for typographic heading detection without a PDF outline."""

from pdf_to_kindle.heuristics import detect_typographic_headings
from pdf_to_kindle.structure import analyze_structure


class FakePage:
    def __init__(self, height=800):
        self.rect = type("Rect", (), {"height": height, "width": 600})()


class FakeDocument:
    def __init__(self, toc=(), pages=12):
        self.toc = list(toc)
        self.pages = pages

    def __len__(self):
        return self.pages

    def __getitem__(self, index):
        return FakePage()

    def get_toc(self, simple=True):
        return self.toc


def _block(page, text, size=12, y=100, category="body", lines=None):
    lines = lines if lines is not None else text.splitlines()
    return {
        "page": page,
        "text": text,
        "lines": lines,
        "line_details": [],
        "font_size": size,
        "category": category,
        "fonts": ["Times"],
        "bbox": (72, y, 400, y + size),
        "spans": [],
    }


def _body(page, text, **kwargs):
    return _block(page, text, size=12, **kwargs)


class TestDetectTypographicHeadings:
    def test_finds_larger_short_headings(self):
        blocks = [
            _body(1, "Some opening matter " * 20),
            _block(2, "The First Day", size=22),
            _body(2, "Body text follows here. " * 20),
            _block(5, "A New Start", size=22),
            _body(5, "More body text follows here. " * 20),
        ]
        result = detect_typographic_headings(blocks, FakeDocument())
        assert [item["title"] for item in result] == ["The First Day", "A New Start"]
        assert [item["page"] for item in result] == [2, 5]

    def test_ignores_body_sentences_and_lowercase_text(self):
        blocks = [
            _body(1, "Body text " * 20),
            _block(
                2,
                "This sentence is longer than a heading and ends with a full stop.",
                22,
                y=60,
            ),
            _block(3, "lower case heading", size=22, y=60),
            _block(4, "Another Heading", size=22, y=60),
            _block(5, "Yet Another Heading", size=22, y=60),
        ]
        result = detect_typographic_headings(blocks, FakeDocument())
        titles = [item["title"] for item in result]
        assert titles == ["Another Heading", "Yet Another Heading"]

    def test_ignores_far_down_blocks_and_big_body_text(self):
        blocks = [
            _body(1, "Body text " * 20),
            _block(2, "Top Heading", size=22, y=60),
            _block(3, "Bottom Pull Quote", size=22, y=700),
            _block(4, "Second Heading", size=22, y=60),
        ]
        result = detect_typographic_headings(blocks, FakeDocument())
        assert [item["title"] for item in result] == ["Top Heading", "Second Heading"]

    def test_rejects_heading_text_repeated_on_many_pages(self):
        blocks = [_body(1, "Body text " * 20)]
        for page in range(2, 6):
            blocks.append(_block(page, "Book Title", size=22, y=30, category="body"))
        blocks.append(_block(6, "Real Heading One", size=22))
        result = detect_typographic_headings(blocks, FakeDocument())
        assert result == []

    def test_ignores_single_letter_drop_caps(self):
        blocks = [
            _body(1, "Body text " * 20),
            _block(2, "T", size=40),
            _block(3, "W", size=40),
            _block(4, "A Heading", size=22),
            _block(5, "Another Heading", size=22),
        ]
        titles = [
            item["title"]
            for item in detect_typographic_headings(blocks, FakeDocument())
        ]
        assert titles == ["A Heading", "Another Heading"]

    def test_rejects_ocr_noise_and_sentence_case(self):
        blocks = [
            _body(1, "Body text " * 20),
            _block(2, "SO es Te MEE eT ee Oe OE", size=22, y=60),
            _block(3, "Se SURE ee oe er ae oe ae ee", size=22, y=60),
            _block(
                4, "The man installing the telephone ae to me that it", size=22, y=60
            ),
            _block(5, "Se", size=22, y=60),
            _block(6, "Real Heading One", size=22, y=60),
            _block(7, "A Real Title of the Book", size=22, y=60),
        ]
        titles = [
            item["title"]
            for item in detect_typographic_headings(blocks, FakeDocument())
        ]
        assert titles == ["Real Heading One", "A Real Title of the Book"]

    def test_needs_two_headings_on_different_pages(self):
        blocks = [_body(1, "Body text " * 20), _block(2, "Only Heading", size=22)]
        assert detect_typographic_headings(blocks, FakeDocument()) == []
        blocks = [
            _body(1, "Body text " * 20),
            _block(2, "Heading One", size=22, y=60),
            _block(2, "Heading Two", size=22, y=140),
        ]
        assert detect_typographic_headings(blocks, FakeDocument()) == []

    def test_uniform_font_book_has_no_headings(self):
        blocks = [_body(page, f"Chapter {page} content.") for page in range(1, 6)]
        assert detect_typographic_headings(blocks, FakeDocument()) == []


class TestAnalyzeStructureHeadingFallback:
    def test_uses_typographic_headings_when_no_outline(self):
        blocks = [
            _body(1, "Opening words. " * 20),
            _block(2, "The First Day", size=22),
            _body(2, "Story text here. " * 20),
            _block(5, "A New Start", size=22),
            _body(5, "More story text. " * 20),
        ]
        structure = analyze_structure(blocks, FakeDocument())
        assert structure["outline_sections"] == [
            {"title": "The First Day", "page": 2, "level": 1},
            {"title": "A New Start", "page": 5, "level": 1},
        ]

    def test_pdf_outline_takes_priority(self):
        toc = [[1, "Real One", 1], [1, "Real Two", 6]]
        blocks = [
            _body(1, "Opening words. " * 20),
            _block(2, "The First Day", size=22),
            _body(2, "Story text here. " * 20),
            _block(5, "A New Start", size=22),
            _body(6, "More story text. " * 20),
        ]
        structure = analyze_structure(blocks, FakeDocument(toc=toc))
        assert [s["title"] for s in structure["outline_sections"]] == [
            "Real One",
            "Real Two",
        ]

    def test_uniform_font_book_keeps_no_outline(self):
        blocks = [_body(page, f"Page {page} text. " * 10) for page in range(1, 8)]
        structure = analyze_structure(blocks, FakeDocument())
        assert structure["outline_sections"] == []
