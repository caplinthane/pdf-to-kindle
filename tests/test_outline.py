"""Tests for PDF outline based chapter sections."""

from pdf_to_kindle.epub_writer import _book_sections, _group_blocks_by_outline
from pdf_to_kindle.outline import get_outline_sections
from pdf_to_kindle.structure import split_front_matter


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


class TestSplitFrontMatter:
    def test_short_leading_blocks_become_front_matter(self):
        blocks = [
            {**_block(1, "Title"), "category": "body"},
            {
                **_block(2, "Body text " * 12),
                "category": "body",
            },
        ]
        front, main = split_front_matter(blocks)
        assert [item["text"] for item in front] == ["Title"]
        assert main == blocks[1:]

    def test_short_lines_all_stay_in_content(self):
        blocks = [
            {**_block(1, "short line one"), "category": "body"},
            {**_block(2, "short line two"), "category": "body"},
        ]
        front, main = split_front_matter(blocks)
        assert front == []
        assert main == blocks

    def test_body_first_on_page_one_has_no_front_matter(self):
        blocks = [
            {**_block(1, "Body text " * 12), "category": "body"},
            {**_block(2, "More body text " * 12), "category": "body"},
        ]
        front, main = split_front_matter(blocks)
        assert front == []
        assert main == blocks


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

    def test_generic_book_keeps_front_matter_in_own_section(self):
        long_text = (
            "This is the main body text of the book, long enough to be prose "
            "with many more words."
        )
        structure = {
            "content_blocks": [
                {**_block(1, "The Book Title"), "category": "body"},
                {**_block(1, "Copyright 2020 by the Author"), "category": "body"},
                {**_block(2, long_text), "category": "body"},
            ],
            "outline_sections": [],
            "chapters": [],
            "cantos": [],
        }
        sections = _book_sections(structure, {})
        assert [title for title, _ in sections] == ["Front matter", "Content"]
        assert "The Book Title" in sections[0][1]
        assert "Copyright 2020" in sections[0][1]
        assert "main body text" in sections[1][1]
        assert "The Book Title" not in sections[1][1]

    def test_single_outline_entry_falls_back(self):
        structure = {
            "content_blocks": [_block(1, "only")],
            "outline_sections": [{"title": "Only", "page": 1, "level": 1}],
            "chapters": [],
            "cantos": [],
        }
        sections = _book_sections(structure, {})
        assert [title for title, _ in sections] == ["Content"]

    def test_deeper_outline_entries_nest_as_h2(self):
        structure = {
            "content_blocks": [
                _block(1, "intro"),
                _block(2, "one text"),
                _block(3, "a text"),
                _block(4, "b text"),
                _block(5, "two text"),
            ],
            "outline_sections": [
                {"title": "Chapter One", "page": 2, "level": 1},
                {"title": "Section A", "page": 3, "level": 2},
                {"title": "Section B", "page": 4, "level": 2},
                {"title": "Chapter Two", "page": 5, "level": 1},
            ],
            "chapters": [],
            "cantos": [],
        }
        sections = _book_sections(structure, {})
        assert [title for title, _ in sections] == [
            "Front matter",
            "Chapter One",
            "Chapter Two",
        ]
        chapter_one = sections[1][1]
        assert chapter_one.index("<h1>Chapter One</h1>") < chapter_one.index(
            "<h2>Section A</h2>"
        )
        assert chapter_one.index("<h2>Section A</h2>") < chapter_one.index(
            "<p>a text</p>"
        )
        assert chapter_one.index("<p>a text</p>") < chapter_one.index(
            "<h2>Section B</h2>"
        )
        assert chapter_one.index("<h2>Section B</h2>") < chapter_one.index(
            "<p>b text</p>"
        )
        assert "one text" in chapter_one
        assert "two text" in sections[2][1]
        assert "<h2>" not in sections[2][1]

    def test_only_level_two_entries_become_sections(self):
        structure = {
            "content_blocks": [_block(1, "first"), _block(3, "second")],
            "outline_sections": [
                {"title": "First", "page": 1, "level": 2},
                {"title": "Second", "page": 3, "level": 2},
            ],
            "chapters": [],
            "cantos": [],
        }
        sections = _book_sections(structure, {})
        assert [title for title, _ in sections] == ["First", "Second"]
        assert all("<h1>" in body for _, body in sections)
        assert all("<h2>" not in body for _, body in sections)

    def test_first_deeper_entry_starts_a_section(self):
        structure = {
            "content_blocks": [
                _block(1, "preface text"),
                _block(2, "one text"),
                _block(3, "sub text"),
            ],
            "outline_sections": [
                {"title": "Preface", "page": 1, "level": 2},
                {"title": "Chapter One", "page": 2, "level": 1},
                {"title": "Sub", "page": 3, "level": 2},
            ],
            "chapters": [],
            "cantos": [],
        }
        sections = _book_sections(structure, {})
        assert [title for title, _ in sections] == ["Preface", "Chapter One"]
        assert "<h1>Preface</h1>" in sections[0][1]
        assert "<h2>" not in sections[0][1]
        assert "<h2>Sub</h2>" in sections[1][1]

    def test_parent_with_only_child_blocks_is_kept(self):
        structure = {
            "content_blocks": [
                _block(2, "a text"),
                _block(4, "b text"),
            ],
            "outline_sections": [
                {"title": "Chapter One", "page": 2, "level": 1},
                {"title": "Section A", "page": 2, "level": 2},
                {"title": "Chapter Two", "page": 4, "level": 1},
            ],
            "chapters": [],
            "cantos": [],
        }
        sections = _book_sections(structure, {})
        assert [title for title, _ in sections] == ["Chapter One", "Chapter Two"]
        chapter_one = sections[0][1]
        assert "<h1>Chapter One</h1>" in chapter_one
        assert "<h2>Section A</h2>" in chapter_one
        assert "<p>a text</p>" in chapter_one
