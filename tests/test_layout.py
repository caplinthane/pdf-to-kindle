"""Tests for visual line reconstruction and stanza segmentation."""

from pdf_to_kindle.heuristics import reconstruct_visual_lines, segment_stanzas


def _block(page, y, text, x0=72, x1=300, size=11, category="body"):
    return {
        "page": page,
        "category": category,
        "font_size": size,
        "fonts": ["Times"],
        "lines": [text],
        "line_details": [{"text": text, "bbox": (x0, y, x1, y + size)}],
    }


class TestReconstructVisualLines:
    def test_merges_horizontal_fragments_in_one_row(self):
        blocks = [
            _block(1, 100, "Hello", x0=72, x1=120),
            _block(1, 100, "world", x0=122, x1=180),
        ]
        lines = reconstruct_visual_lines(blocks)
        assert len(lines) == 1
        assert lines[0]["text"] == "Helloworld"

    def test_keeps_far_apart_fragments_separate(self):
        blocks = [
            _block(1, 100, "Left", x0=72, x1=120),
            _block(1, 100, "Right", x0=400, x1=450),
        ]
        lines = reconstruct_visual_lines(blocks)
        assert len(lines) == 2
        assert {line["text"] for line in lines} == {"Left", "Right"}

    def test_keeps_different_pages_separate(self):
        blocks = [
            _block(1, 100, "One"),
            _block(2, 100, "Two"),
        ]
        lines = reconstruct_visual_lines(blocks)
        assert len(lines) == 2

    def test_sorts_by_page_and_position(self):
        blocks = [
            _block(2, 50, "later page"),
            _block(1, 200, "lower"),
            _block(1, 100, "upper"),
        ]
        lines = reconstruct_visual_lines(blocks)
        assert [line["text"] for line in lines] == ["upper", "lower", "later page"]


class TestSegmentStanzas:
    def test_splits_at_large_vertical_gap(self):
        blocks = []
        for index, y in enumerate((100, 110, 120, 130, 170, 180)):
            text = f"line {index}"
            blocks.append(_block(1, y, text))
        lines = reconstruct_visual_lines(blocks)
        stanzas = segment_stanzas(lines)
        assert len(stanzas) == 2
        assert stanzas[0]["text"].splitlines() == [
            "line 0",
            "line 1",
            "line 2",
            "line 3",
        ]
        assert stanzas[1]["text"].splitlines() == ["line 4", "line 5"]
        assert stanzas[1]["break_before"]["ratio"] >= 1.8

    def test_even_spacing_is_one_stanza(self):
        blocks = [
            _block(1, y, f"line {index}")
            for index, y in enumerate((100, 120, 140, 160))
        ]
        stanzas = segment_stanzas(reconstruct_visual_lines(blocks))
        assert len(stanzas) == 1
        assert len(stanzas[0]["rows"]) == 4

    def test_new_page_does_not_create_break_before(self):
        blocks = [
            _block(1, 100, "page one"),
            _block(2, 100, "page two"),
        ]
        stanzas = segment_stanzas(reconstruct_visual_lines(blocks))
        assert len(stanzas) == 1
        assert stanzas[0]["start_page"] == 1
        assert stanzas[0]["end_page"] == 2
