"""Tests for pure heuristic and utility functions."""

import pytest

from pdf_to_kindle.heuristics import (
    classify_block,
    is_valid_roman_numeral,
    roman_numeral_to_int,
    normalise_canto_numeral,
)


class TestClassifyBlock:
    def test_chapter_label(self):
        assert classify_block("CHAPTER 1", 12, []) == "chapter_label"

    def test_figure_caption(self):
        assert classify_block("Figure 1.1", 10, []) == "figure_caption"

    def test_code_block(self):
        assert classify_block("def foo():", 10, ["Courier Mono"]) == "code_block"

    def test_large_font_chapter_title(self):
        assert classify_block("The Title", 36, ["Times"]) == "chapter_title"

    def test_section_heading(self):
        assert classify_block("Section", 22, ["Times"]) == "section_heading"

    def test_subheading(self):
        assert classify_block("Subsection", 17, ["Times"]) == "subheading"

    def test_body(self):
        assert classify_block("Normal text.", 11, ["Times"]) == "body"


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
