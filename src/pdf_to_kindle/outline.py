# Licensed under GNU AGPL-3.0-only. See LICENSE.
"""Read chapter sections from the PDF outline (table of contents)."""

MAX_OUTLINE_LEVEL = 2


def get_outline_sections(document, max_level=MAX_OUTLINE_LEVEL):
    """Return clean outline entries for pages that exist in the PDF."""
    try:
        entries = document.get_toc(simple=True)
    except Exception:
        return []
    if not entries:
        return []

    page_count = len(document)
    sections = []
    for entry in entries:
        if len(entry) < 3:
            continue
        level, title, page = entry[0], entry[1], entry[2]
        title = " ".join(str(title or "").split())
        if not title or not isinstance(level, int) or not isinstance(page, int):
            continue
        if level < 1 or level > max_level:
            continue
        if page < 1 or page > page_count:
            continue
        sections.append({"title": title, "page": page, "level": level})
    return sections
