"""Tests for PDF outline based chapter sections."""

from pdf_to_kindle.epub_writer import _book_sections, _group_blocks_by_outline
from pdf_to_kindle.outline import get_outline_sections


class FakeDocument:
    def __init__(self, toc, page_count=10):
        self.toc = toc
        self.page_count = page_count

    def __len__(self):
        return self.page_count

    def get_toc(self, simple=True):
        return self.toc


class TestGetOutlineSections:
    def test_keeps_valid_entries_and_cleans_titles(self):
        document = FakeDocument(
            [
                [1, "  Chapter   One ", 1],
                [2, "Section 1.1", 3],
                [3, "Too deep", 4],
                [1, "Out of range", 99],
                [1, "", 2],
                [1, "Zero page", 0],
            ]
        )
        assert get_outline_sections(document) == [
            {"title": "Chapter One", "page": 1, "level": 1},
            {"title": "Section 1.1", "page": 3, "level": 2},
        ]

    def test_no_outline(self):
        assert get_outline_sections(FakeDocument([])) == []

    def test_broken_get_toc(self):
        class BrokenDocument:
            def __len__(self):
                return 1

            def get_toc(self, simple=True):
                raise RuntimeError("broken")

        assert get_outline_sections(BrokenDocument()) == []


def _block(page, text):
    return {"page": page, "text": text, "lines": [text], "category": "body"}


class TestOutlineSections:
    def test_groups_blocks_by_page(self):
        blocks = [_block(1, "intro"), _block(2, "one"), _block(4, "two")]
        outline = [
            {"title": "One", "page": 2, "level": 1},
            {"title": "Two", "page": 4, "level": 1},
        ]
        grouped = _group_blocks_by_outline(blocks, outline)
        assert [
            (entry["title"] if entry else None, [b["text"] for b in items])
            for entry, items in grouped
        ] == [
            (None, ["intro"]),
            ("One", ["one"]),
            ("Two", ["two"]),
        ]

    def test_outline_takes_priority_over_chapter_heuristics(self):
        structure = {
            "content_blocks": [_block(1, "intro"), _block(2, "one"), _block(4, "two")],
            "outline_sections": [
                {"title": "One", "page": 2, "level": 1},
                {"title": "Two", "page": 4, "level": 1},
            ],
            "chapters": [
                {"number": "1", "title": "", "intro_blocks": [], "sections": []}
            ],
            "cantos": [],
        }
        sections = _book_sections(structure, {})
        assert [title for title, _ in sections] == ["Front matter", "One", "Two"]
        assert "<h1>One</h1>" in sections[1][1]
        assert "<h1>Two</h1>" in sections[2][1]

    def test_single_outline_entry_falls_back(self):
        structure = {
            "content_blocks": [_block(1, "only")],
            "outline_sections": [{"title": "Only", "page": 1, "level": 1}],
            "chapters": [],
            "cantos": [],
        }
        sections = _book_sections(structure, {})
        assert [title for title, _ in sections] == ["Content"]
