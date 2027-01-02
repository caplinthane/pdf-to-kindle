"""Tests for PDF text normalisation and line joining."""

import pytest

from pdf_to_kindle.text_cleanup import (
    clean_text,
    is_index_line,
    is_index_table,
    join_lines,
)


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

    def test_dot_leaders_before_page_numbers(self):
        assert clean_text("Chapter 1 ........ 12") == "Chapter 1 ... 12"
        assert clean_text("A . . . . . 5") == "A ... 5"
        assert clean_text("Index term... 14, 15") == "Index term ... 14, 15"

    def test_ellipsis_in_text_is_kept(self):
        assert clean_text("He waited... and looked.") == "He waited... and looked."


class TestIndexLines:
    @pytest.mark.parametrize(
        "line",
        [
            "Index entry, 12",
            "entry, 12, 14-16",
            "term ... 45",
            "Another Term, 7, 9",
        ],
    )
    def test_index_line(self, line):
        assert is_index_line(line) is True

    @pytest.mark.parametrize(
        "line",
        [
            "The year was 1990",
            "This is a normal sentence.",
            "Short",
            "",
        ],
    )
    def test_not_index_line(self, line):
        assert is_index_line(line) is False

    def test_index_table_needs_three_entries(self):
        assert is_index_table(["term, 12", "other, 15", "third, 20"]) is True
        assert is_index_table(["term, 12", "other, 15"]) is False
        assert (
            is_index_table(["term, 12", "other, 15", "third, 20", "plain text line"])
            is True
        )
        assert (
            is_index_table(
                ["term, 12", "other, 15", "plain text line", "more plain text"]
            )
            is False
        )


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


def test_dot_leader_check_is_fast_on_long_dot_runs():
    import time

    from pdf_to_kindle.text_cleanup import clean_text

    text = "a" + " ." * 4000 + "x"
    start = time.perf_counter()
    result = clean_text(text)
    assert time.perf_counter() - start < 1.0
    assert result == text


def test_dot_leaders_are_replaced():
    from pdf_to_kindle.text_cleanup import clean_text

    assert clean_text("Chapter One ....... 12") == "Chapter One ... 12"
    assert clean_text("Index  . . . . 4") == "Index ... 4"
