# Licensed under GNU AGPL-3.0-only. See LICENSE.
"""Detect poems by layout: short lines without paragraph indents."""

from .heuristics import reconstruct_visual_lines, segment_stanzas
from .text_cleanup import is_index_line

# A poem has many short lines. Prose lines are longer and fill the text column.
MIN_POEM_LINES = 6
SHORT_LINE_CHARS = 45
SHORT_LINE_RATIO = 0.8
# A first line that starts this far right of the other lines is an indent.
INDENT_POINTS = 8


def _block_lines(block):
    return [line.strip() for line in (block.get("lines") or []) if line.strip()]


def _is_indented_paragraph(block):
    details = block.get("line_details") or []
    if len(details) < 2:
        return False
    first_x0 = details[0]["bbox"][0]
    other_x0 = min(item["bbox"][0] for item in details[1:])
    return first_x0 - other_x0 >= INDENT_POINTS


def detect_poetry_stanzas(blocks):
    """Return stanzas when the blocks look like a poem, else an empty list.

    Short lines (at most 45 characters) must make up most of the block text,
    there must be at least 6 lines, and multi-line blocks must not have
    paragraph indents. Only body blocks are used.
    """
    text_blocks = [
        block
        for block in blocks
        if block.get("category") == "body"
        and _block_lines(block)
        and not all(is_index_line(line) for line in _block_lines(block))
    ]
    lines = [line for block in text_blocks for line in _block_lines(block)]
    if len(lines) < MIN_POEM_LINES:
        return []
    short_lines = sum(len(line) <= SHORT_LINE_CHARS for line in lines)
    if short_lines / len(lines) < SHORT_LINE_RATIO:
        return []
    multi_line_blocks = [block for block in text_blocks if len(_block_lines(block)) > 1]
    if multi_line_blocks:
        indented = sum(_is_indented_paragraph(block) for block in multi_line_blocks)
        if indented / len(multi_line_blocks) > 0.5:
            return []
    if not all(block.get("line_details") is not None for block in text_blocks):
        return []
    reconstructed = reconstruct_visual_lines(text_blocks)
    return segment_stanzas(reconstructed)
