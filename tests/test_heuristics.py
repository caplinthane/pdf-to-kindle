"""Tests for pure heuristic and utility functions."""

import pytest

from pdf_to_kindle.heuristics import (
    classify_block,
    detect_fiction_chapter_headings,
    is_valid_roman_numeral,
    normalise_canto_numeral,
    roman_numeral_to_int,
    weighted_body_font_size,
)


class TestClassifyBlock:
    def test_chapter_label(self):
        assert classify_block("CHAPTER 1", 12, [], 11) == "chapter_label"

    def test_figure_caption(self):
        assert classify_block("Figure 1.1", 10, [], 11) == "figure_caption"

    def test_code_block(self):
        assert classify_block("def foo():", 10, ["Courier Mono"], 11) == "code_block"

    def test_large_font_chapter_title(self):
        assert classify_block("The Title", 36, ["Times"], 11) == "chapter_title"

    def test_section_heading(self):
        assert classify_block("Section", 22, ["Times"], 11) == "section_heading"

    def test_subheading(self):
        assert classify_block("Subsection", 17, ["Times"], 11) == "subheading"

    def test_body(self):
        assert classify_block("Normal text.", 11, ["Times"], 11) == "body"

    def test_sizes_are_relative_to_body_text(self):
        # With 16 pt body text, 22 pt is only a little larger: a subheading.
        assert classify_block("Section", 22, ["Times"], 16) == "subheading"
        assert classify_block("Section", 30, ["Times"], 16) == "section_heading"
        assert classify_block("The Title", 42, ["Times"], 16) == "chapter_title"
        # With 8 pt body text, 22 pt is already a chapter title.
        assert classify_block("The Title", 22, ["Times"], 8) == "chapter_title"
        assert classify_block("Normal text.", 12, ["Times"], 16) == "body"


class TestWeightedBodyFontSize:
    def test_picks_size_with_most_text(self):
        blocks = [
            {"text": "Title", "font_size": 30},
            {"text": "Body text " * 50, "font_size": 11},
            {"text": "", "font_size": 0},
        ]
        assert weighted_body_font_size(blocks) == 11

    def test_empty_blocks(self):
        assert weighted_body_font_size([]) == 0.0


class TestRomanNumerals:
    @pytest.mark.parametrize(
        "text, expected",
        [
            ("I", True),
            ("IV", True),
            ("IX", True),
            ("XL", True),
            ("L", True),
            ("XC", True),
            ("C", True),
            ("CD", True),
            ("D", True),
            ("CM", True),
            ("M", True),
            ("MCMXC", True),
            ("II", True),
            ("III", True),
            ("VIII", True),
            ("XIII", True),
            ("", False),
            ("IIII", False),
            ("VX", False),
            ("ABC", False),
            ("i", True),  # case insensitive via pattern
        ],
    )
    def test_is_valid(self, text, expected):
        assert is_valid_roman_numeral(text) is expected

    @pytest.mark.parametrize(
        "numeral, expected",
        [
            ("I", 1),
            ("IV", 4),
            ("IX", 9),
            ("XL", 40),
            ("L", 50),
            ("XC", 90),
            ("C", 100),
            ("CD", 400),
            ("D", 500),
            ("CM", 900),
            ("M", 1000),
            ("MCMXC", 1990),
            ("II", 2),
            ("III", 3),
            ("VIII", 8),
            ("XIII", 13),
            ("invalid", None),
            ("", None),
        ],
    )
    def test_to_int(self, numeral, expected):
        assert roman_numeral_to_int(numeral) == expected


class TestNormaliseCanto:
    def test_known_corrections(self):
        assert normalise_canto_numeral("EXIII") == "CXIII"
        assert normalise_canto_numeral("EX") == "CX"
        assert normalise_canto_numeral("ELL") == "CII"
        assert normalise_canto_numeral("ELLI") == "CIII"

    def test_passthrough(self):
        assert normalise_canto_numeral("CIV") == "CIV"
        assert normalise_canto_numeral("  xii  ") == "XII"


class _MarkerPage:
    def __init__(self):
        self.rect = type("Rect", (), {"height": 800, "width": 600})()


class _MarkerDocument:
    def __getitem__(self, index):
        return _MarkerPage()


def _marker_block(page, marker):
    bbox = (72, 60, 120, 84)
    return {
        "page": page,
        "category": "body",
        "text": marker,
        "lines": [marker],
        "line_details": [{"text": marker, "bbox": bbox}],
        "font_size": 24,
        "fonts": ["Times"],
        "bbox": bbox,
        "spans": [{"text": marker, "size": 24, "bbox": bbox, "font": "Times"}],
    }


class TestFictionChapterHeadings:
    def test_long_numbered_sequence_picks_increasing_run(self):
        blocks = [_marker_block(page, str(page)) for page in range(1, 31)]
        blocks.append(_marker_block(35, "5"))
        headings = detect_fiction_chapter_headings(blocks, _MarkerDocument())
        assert [item["value"] for item in headings] == list(range(1, 31))

    def test_short_sequence_is_rejected(self):
        blocks = [_marker_block(1, "1"), _marker_block(2, "2")]
        assert detect_fiction_chapter_headings(blocks, _MarkerDocument()) == []
