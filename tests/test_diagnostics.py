"""Tests for the layout diagnostics helpers."""

from pdf_to_kindle.diagnostics import (
    analyse_horizontal_layout,
    build_page_layout,
    group_visual_rows,
)


def _block(text, bbox, page=1):
    return {
        "page": page,
        "text": text,
        "line_details": [{"text": text, "bbox": bbox}],
    }


def test_group_visual_rows_groups_and_sorts_fragments():
    blocks = [
        _block("right", (120, 10, 200, 22)),
        _block("left", (20, 12, 100, 24)),
        _block("below", (20, 60, 100, 72)),
    ]
    rows = group_visual_rows(blocks)
    assert len(rows) == 2
    assert [line["text"] for line in rows[0]] == ["left", "right"]
    assert [line["text"] for line in rows[1]] == ["below"]


def test_build_page_layout_and_horizontal_zones():
    blocks = [
        _block("left", (10, 10, 80, 20)),
        _block("right", (260, 11, 330, 21)),
        _block("middle", (150, 60, 230, 70)),
    ]
    layout = build_page_layout(blocks)
    assert layout["page"] == 1
    assert len(layout["rows"]) == 2
    assert layout["rows"][0]["bbox"][0] == 10

    analysis = analyse_horizontal_layout(blocks, page_width=360)
    assert analysis["row_count"] == 2
    assert analysis["fragment_count"] == 3
    assert analysis["widest_row"] == 2
    assert analysis["multi_zone_rows"] == 1
    assert analysis["occupied_zones"] == {"left", "middle", "right"}
