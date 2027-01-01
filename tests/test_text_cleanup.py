"""Tests for PDF text normalisation and line joining."""

import pytest

from pdf_to_kindle.text_cleanup import clean_text, join_lines


class TestCleanText:
    @pytest.mark.parametrize(
        "source, expected",
        [
            ("of\ufb01ce", "office"),
            ("\ufb02ower", "flower"),
            ("e\ufb03cient", "efficient"),
            ("wa\u00adter", "water"),
            ("page\u00a04", "page 4"),
            ("bad\x00\x0btext", "badtext"),
            ("dot \ufffd leader", "dot leader"),
            ("two  spaces", "two spaces"),
            ("a \t tab", "a tab"),
        ],
    )
    def test_clean_text(self, source, expected):
        assert clean_text(source) == expected

    def test_empty(self):
        assert clean_text("") == ""
        assert clean_text(None) == ""


class TestJoinLines:
    def test_joins_plain_lines(self):
        assert join_lines(["Hello", "world."]) == "Hello world."

    def test_joins_hyphenated_word(self):
        assert join_lines(["extra-", "ordinary"]) == "extraordinary"

    def test_keeps_hyphen_before_capital_or_dash(self):
        assert join_lines(["Anglo-", "Saxon"]) == "Anglo- Saxon"
        assert join_lines(["wait--", "no"]) == "wait-- no"

    def test_keeps_hyphen_after_non_letter(self):
        assert join_lines(["1990-", "1995"]) == "1990- 1995"

    def test_joins_soft_hyphenated_word(self):
        assert join_lines(["under\u00ad", "stand"]) == "understand"

    def test_joins_hyphenated_word_inside_one_line(self):
        assert join_lines(["extra- ordinary"]) == "extraordinary"
        assert join_lines(["extra-   ordinary"]) == "extraordinary"

    def test_keeps_suspended_compound_break(self):
        assert join_lines(["two- and three-child"]) == "two- and three-child"
        assert join_lines(["two-", "and three-child"]) == "two- and three-child"
        assert join_lines(["input- or output-only"]) == "input- or output-only"

    def test_keeps_inline_hyphen_before_capital_or_number(self):
        assert join_lines(["Anglo- Saxon"]) == "Anglo- Saxon"
        assert join_lines(["1990- 1995"]) == "1990- 1995"

    def test_cleans_lines(self):
        assert join_lines(["de\ufb01ne", "it"]) == "define it"

    def test_ignores_blank_lines(self):
        assert join_lines(["", "  ", "one", "", "two"]) == "one two"

    def test_empty(self):
        assert join_lines([]) == ""
        assert join_lines([""]) == ""
