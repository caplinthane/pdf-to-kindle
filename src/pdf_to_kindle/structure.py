# Licensed under GNU AGPL-3.0-only. See LICENSE.
"""Build chapters, sections, and poetry stanzas from extracted blocks."""

from .cantos import detect_canto_headings
from .chapter_headings import (
    detect_fiction_chapter_headings,
    detect_typographic_headings,
)
from .heuristics import (
    _prepare_fiction_chapter_blocks,
    reconstruct_visual_lines,
    segment_stanzas,
)
from .outline import get_outline_sections
from .poetry import detect_poetry_stanzas

# A line this long shows that the main body text has started.
FRONT_MATTER_LINE_CHARS = 70


def _has_long_line(block):
    lines = block.get("lines") or block.get("text", "").splitlines()
    return any(len(" ".join(line.split())) >= FRONT_MATTER_LINE_CHARS for line in lines)


def split_front_matter(blocks):
    """Split leading title and copyright blocks from the main text.

    The main text starts at the first body block with a long line. Books
    without such a line (for example poems) keep all blocks as main text.
    """
    for index, block in enumerate(blocks):
        if block.get("category") == "body" and _has_long_line(block):
            if index == 0:
                return [], blocks
            return blocks[:index], blocks[index:]
    return [], blocks


def analyze_structure(extracted_blocks, document):
    excluded_categories = {
        "page_number",
        "running_header",
        "publication_footer",
    }
    canto_candidates = detect_canto_headings(extracted_blocks, document)
    fiction_headings = []
    if not canto_candidates and not any(
        block["category"] == "chapter_label" for block in extracted_blocks
    ):
        fiction_headings = detect_fiction_chapter_headings(extracted_blocks, document)

    fiction_heading_ids = {id(item["block"]) for item in fiction_headings}
    content_blocks = [
        block
        for block in extracted_blocks
        if block["category"] not in excluded_categories
        or id(block) in fiction_heading_ids
    ]
    if fiction_headings:
        content_blocks = _prepare_fiction_chapter_blocks(
            content_blocks, fiction_headings
        )

    chapters = []
    current_chapter = None
    collecting_title = False

    for block in content_blocks:
        if block["category"] == "chapter_label":
            if current_chapter:
                current_chapter["title"] = " ".join(
                    " ".join(current_chapter["title_parts"]).split()
                )
                del current_chapter["title_parts"]
                chapters.append(current_chapter)

            current_chapter = {
                "number": block["text"].replace("CHAPTER", "").strip(),
                "title_parts": [],
                "blocks": [],
            }
            collecting_title = True
            continue

        if current_chapter is not None:
            if collecting_title and block["category"] == "chapter_title":
                current_chapter["title_parts"].append(block["text"])
                continue
            collecting_title = False
            current_chapter["blocks"].append(block)

    if current_chapter is not None:
        current_chapter["title"] = " ".join(
            " ".join(current_chapter["title_parts"]).split()
        )
        del current_chapter["title_parts"]
        chapters.append(current_chapter)

    for chapter in chapters:
        chapter["intro_blocks"] = []
        chapter["sections"] = []
        current_section = None
        current_subsection = None

        for block in chapter["blocks"]:
            if block["category"] == "section_heading":
                current_section = {
                    "heading": block,
                    "blocks": [],
                    "subsections": [],
                }
                chapter["sections"].append(current_section)
                current_subsection = None
            elif block["category"] == "subheading":
                if current_section is not None:
                    current_subsection = {"heading": block, "blocks": []}
                    current_section["subsections"].append(current_subsection)
                else:
                    chapter["intro_blocks"].append(block)
            elif current_subsection is not None:
                current_subsection["blocks"].append(block)
            elif current_section is not None:
                current_section["blocks"].append(block)
            else:
                chapter["intro_blocks"].append(block)

    # A simple chapter with short lines and no section headings can be a poem.
    for chapter in chapters:
        chapter["stanzas"] = []
        if not chapter["sections"]:
            chapter["stanzas"] = detect_poetry_stanzas(chapter["intro_blocks"])

    heading_blocks = {
        id(candidate["block"]): candidate for candidate in canto_candidates
    }
    cantos = []
    unassigned_blocks = []
    current_canto = None

    for block in content_blocks:
        candidate = heading_blocks.get(id(block))
        if candidate is not None:
            current_canto = {
                "number": candidate["number"],
                "value": candidate["value"],
                "type": candidate["type"],
                "heading": block,
                "blocks": [],
            }
            cantos.append(current_canto)
        elif current_canto is None:
            unassigned_blocks.append(block)
        else:
            current_canto["blocks"].append(block)

    reconstructed_canto_lines = {}
    stanzas_by_canto = {}
    for canto in cantos:
        lines = reconstruct_visual_lines(canto["blocks"])
        stanzas = segment_stanzas(lines)
        reconstructed_canto_lines[canto["number"]] = lines
        stanzas_by_canto[canto["number"]] = stanzas
        canto["stanzas"] = stanzas

    outline_sections = get_outline_sections(document)
    if not canto_candidates and not chapters and len(outline_sections) < 2:
        heading_candidates = detect_typographic_headings(extracted_blocks, document)
        if heading_candidates:
            outline_sections = [
                {"title": item["title"], "page": item["page"], "level": 1}
                for item in heading_candidates
            ]

    return {
        "content_blocks": content_blocks,
        "outline_sections": outline_sections,
        "chapters": chapters,
        "canto_candidates": canto_candidates,
        "cantos": cantos,
        "unassigned_blocks": unassigned_blocks,
        "reconstructed_canto_lines": reconstructed_canto_lines,
        "stanzas_by_canto": stanzas_by_canto,
    }
