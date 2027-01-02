# Licensed under GNU AGPL-3.0-only. See LICENSE.
"""Build a small EPUB 3 book from the parsed PDF structure."""

from datetime import datetime, timezone
from hashlib import sha256
from html import escape
from pathlib import Path
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

from .paths import unique_output_path
from .poetry import detect_poetry_stanzas
from .structure import split_front_matter
from .text_cleanup import (
    _is_line_end_dehyphenation,
    clean_text,
    is_index_table,
    join_lines,
)

# Large single XHTML files are slow to open on e-readers. Split any section
# that grows past this size at element boundaries.
MAX_SECTION_BYTES = 500 * 1024


def _escape_xml(value):
    text = clean_text(str(value))
    valid_text = "".join(
        character
        for character in text
        if ord(character) in {0x09, 0x0A, 0x0D}
        or 0x20 <= ord(character) <= 0xD7FF
        or 0xE000 <= ord(character) <= 0xFFFD
        or 0x10000 <= ord(character) <= 0x10FFFF
    )
    return escape(valid_text)


def default_epub_path(pdf_filename):
    """Choose a non-overwriting EPUB path inside the generated output folder."""
    output_directory = Path("output")
    output_directory.mkdir(exist_ok=True)
    return unique_output_path(output_directory, Path(pdf_filename).stem, ".epub")


def _render_image(block, image_paths):
    source = image_paths.get(id(block))
    if not source:
        return ""
    alt = _escape_xml(block.get("alt", "Illustration"))
    dimensions = ""
    if block.get("width") and block.get("height"):
        dimensions = f' width="{block["width"]}" height="{block["height"]}"'
    return (
        '<figure class="illustration">'
        f'<img src="{_escape_xml(source)}" alt="{alt}"{dimensions} />'
        "</figure>"
    )


def _render_inline(text, flags):
    """Wrap cleaned text in <em>/<strong> according to PyMuPDF span flags."""
    escaped = _escape_xml(text)
    if not escaped:
        return ""
    # PyMuPDF flags: bit 1 (2) = italic, bit 4 (16) = bold.
    if flags & 2:
        escaped = f"<em>{escaped}</em>"
    if flags & 16:
        escaped = f"<strong>{escaped}</strong>"
    return escaped


def _span_lines(block, spans):
    """Group spans into visual lines using the block's line boxes."""
    details = block.get("line_details") or []
    if not details:
        return [spans]
    lines = []
    assigned = set()
    for detail in details:
        y0, y1 = detail["bbox"][1], detail["bbox"][3]
        line = []
        for span in spans:
            bbox = span.get("bbox")
            if not bbox:
                continue
            centre = (bbox[1] + bbox[3]) / 2
            if y0 - 2 <= centre <= y1 + 2:
                line.append(span)
                assigned.add(id(span))
        if line:
            line.sort(key=lambda span: span["bbox"][0])
            lines.append(line)
    rest = [span for span in spans if id(span) not in assigned]
    if rest:
        lines.append(rest)
    return lines


def _render_formatted_block(block):
    """Render bold/italic spans as HTML, or return None when none exist."""
    spans = [span for span in block.get("spans") or [] if span.get("text", "").strip()]
    if not spans or not any(span.get("flags", 0) & 18 for span in spans):
        return None

    runs = []
    for line_spans in _span_lines(block, spans):
        line_runs = [
            [clean_text(span["text"]), span.get("flags", 0)]
            for span in line_spans
            if clean_text(span["text"])
        ]
        if not line_runs:
            continue
        if not runs:
            runs = line_runs
            continue
        previous_text = "".join(text for text, _ in runs).rstrip()
        next_text = "".join(text for text, _ in line_runs).lstrip()
        if _is_line_end_dehyphenation(previous_text, next_text):
            for run in reversed(runs):
                stripped = run[0].rstrip()
                if stripped:
                    run[0] = stripped[:-1]
                    break
            line_runs[0][0] = line_runs[0][0].lstrip()
            runs.extend(line_runs)
        else:
            runs.append([" ", 0])
            runs.extend(line_runs)

    html = "".join(_render_inline(text, flags) for text, flags in runs)
    return html.strip()


def _render_block(block, image_paths):
    if block.get("category") == "image":
        return _render_image(block, image_paths)
    lines = block.get("lines") or block.get("text", "").splitlines()
    if is_index_table(lines):
        return "\n".join(
            f'<p class="index-entry">{_escape_xml(clean_text(line.strip()))}</p>'
            for line in lines
            if line.strip()
        )
    formatted = _render_formatted_block(block)
    if formatted is not None:
        return f"<p>{formatted}</p>" if formatted else ""
    text = join_lines(lines)
    return f"<p>{_escape_xml(text)}</p>" if text else ""


def _render_blocks(blocks, image_paths):
    return "\n".join(_render_block(block, image_paths) for block in blocks)


def _render_stanza_body(stanzas, blocks, image_paths):
    """Render stanzas, with images and other non-body blocks in page order."""
    body = []
    ordered_items = []
    for stanza_index, stanza in enumerate(stanzas):
        for row in stanza["rows"]:
            ordered_items.append(
                (
                    row["page"],
                    row["bbox"][1],
                    row["bbox"][0],
                    "row",
                    stanza_index,
                    row,
                )
            )
    for block in blocks:
        category = block.get("category")
        if category == "body":
            continue
        kind = "image" if category == "image" else "block"
        ordered_items.append(
            (
                block.get("page", 0),
                block.get("bbox", (0, 0, 0, 0))[1],
                block.get("bbox", (0, 0, 0, 0))[0],
                kind,
                None,
                block,
            )
        )
    ordered_items.sort(key=lambda item: item[:3])

    current_stanza_index = None
    current_stanza_rows = []

    def append_stanza():
        if current_stanza_rows:
            body.append(
                '<p class="stanza">' + "<br />".join(current_stanza_rows) + "</p>"
            )

    for _, _, _, item_type, stanza_index, item in ordered_items:
        if item_type in {"image", "block"}:
            append_stanza()
            current_stanza_rows = []
            current_stanza_index = None
            if item_type == "image":
                rendered = _render_image(item, image_paths)
            else:
                rendered = _render_block(item, image_paths)
            if rendered:
                body.append(rendered)
            continue

        if current_stanza_rows and stanza_index != current_stanza_index:
            append_stanza()
            current_stanza_rows = []

        current_stanza_index = stanza_index
        row_text = join_lines([line["text"] for line in item["lines"]])
        if row_text:
            if current_stanza_rows and _is_line_end_dehyphenation(
                current_stanza_rows[-1], row_text
            ):
                current_stanza_rows[-1] = current_stanza_rows[-1][:-1] + _escape_xml(
                    row_text
                )
            else:
                current_stanza_rows.append(_escape_xml(row_text))

    append_stanza()
    return body


def _render_section_blocks(blocks, image_paths):
    """Render a block list with stanza markup when it looks like a poem."""
    stanzas = detect_poetry_stanzas(blocks)
    if stanzas:
        return "\n".join(_render_stanza_body(stanzas, blocks, image_paths))
    return _render_blocks(blocks, image_paths)


def _render_canto(canto, image_paths):
    heading_text = canto.get("heading", {}).get("text", "").strip()
    if not heading_text:
        heading_text = f"Canto {canto['number']}"

    body = [f"<h1>{_escape_xml(heading_text)}</h1>"]
    stanzas = canto.get("stanzas", [])

    if stanzas:
        body.extend(_render_stanza_body(stanzas, canto.get("blocks", []), image_paths))
    else:
        body.append(_render_blocks(canto.get("blocks", []), image_paths))

    return "\n".join(body)


def _render_chapter(chapter, index, image_paths):
    chapter_number = chapter.get("number", str(index))
    heading = f"Chapter {chapter_number}".strip()
    title = chapter.get("title", "").strip()
    body = [f"<h1>{_escape_xml(heading)}</h1>"]
    if title:
        body.append(f"<h2>{_escape_xml(title)}</h2>")

    if chapter.get("stanzas"):
        body.extend(
            _render_stanza_body(
                chapter["stanzas"], chapter.get("intro_blocks", []), image_paths
            )
        )
    else:
        body.append(_render_blocks(chapter.get("intro_blocks", []), image_paths))
    for section in chapter.get("sections", []):
        entries = []
        heading_block = section.get("heading")
        if heading_block:
            entries.append((heading_block, "h2"))
        entries.extend((block, "p") for block in section.get("blocks", []))
        for subsection in section.get("subsections", []):
            subsection_heading = subsection.get("heading")
            if subsection_heading:
                entries.append((subsection_heading, "h3"))
            entries.extend((block, "p") for block in subsection.get("blocks", []))

        entries.sort(
            key=lambda item: (
                item[0].get("page", 0),
                item[0].get("bbox", (0, 0, 0, 0))[1],
                0 if item[1] in {"h2", "h3"} else 1,
            )
        )
        for block, element in entries:
            if element == "p":
                rendered_block = _render_block(block, image_paths)
                if rendered_block:
                    body.append(rendered_block)
                continue

            text = block.get("text", "").strip()
            if text:
                body.append(f"<{element}>{_escape_xml(text)}</{element}>")

    return "\n".join(part for part in body if part)


def _group_blocks_by_outline(blocks, outline_sections):
    """Assign each content block to the latest outline entry at or before it."""
    entries = sorted(outline_sections, key=lambda entry: entry["page"])
    if not entries:
        return []
    grouped = []
    current_entry_id = None
    current_entry = None
    current_blocks = []
    for block in blocks:
        page = block.get("page", 0)
        match = None
        for entry in entries:
            if entry["page"] <= page:
                match = entry
            else:
                break
        entry_id = id(match) if match is not None else None
        if not grouped or entry_id != current_entry_id:
            current_entry_id = entry_id
            current_entry = match
            current_blocks = []
            grouped.append((current_entry, current_blocks))
        current_blocks.append(block)
    return grouped


def _render_outline_sections(structure, image_paths):
    """Render outline sections; deeper outline entries become h2 headings."""
    outline_sections = structure.get("outline_sections", [])
    content_blocks = structure.get("content_blocks", [])
    if not outline_sections:
        return []
    base_level = min(entry.get("level", 1) for entry in outline_sections)
    grouped = _group_blocks_by_outline(content_blocks, outline_sections)
    blocks_by_entry = {
        id(entry): blocks for entry, blocks in grouped if entry is not None
    }
    sections = []
    for entry, blocks in grouped:
        if entry is None:
            body = _render_section_blocks(blocks, image_paths)
            if body:
                sections.append(["Front matter", [body], True])

    current = None
    seen_top = False
    for entry in sorted(outline_sections, key=lambda item: item["page"]):
        body = _render_section_blocks(blocks_by_entry.get(id(entry), []), image_paths)
        level = entry.get("level", 1)
        title = entry["title"]
        if not seen_top or level <= base_level:
            current = [title, [f"<h1>{_escape_xml(title)}</h1>"], False]
            if body:
                current[1].append(body)
                current[2] = True
            sections.append(current)
            seen_top = True
        else:
            if current is None:
                current = [title, [f"<h1>{_escape_xml(title)}</h1>"], False]
                sections.append(current)
                seen_top = True
            current[1].append(f"<h2>{_escape_xml(title)}</h2>")
            if body:
                current[1].append(body)
                current[2] = True
    return [
        (title, "\n".join(parts)) for title, parts, has_body in sections if has_body
    ]


def _book_sections(structure, image_paths):
    cantos = structure.get("cantos", [])
    chapters = structure.get("chapters", [])
    outline_sections = structure.get("outline_sections", [])

    if cantos:
        sections = []
        front_matter = structure.get("unassigned_blocks", [])
        if front_matter:
            sections.append(("Front matter", _render_blocks(front_matter, image_paths)))
        for canto in cantos:
            title = canto.get("heading", {}).get("text", "").strip()
            title = title or f"Canto {canto['number']}"
            sections.append((title, _render_canto(canto, image_paths)))
        return sections

    if len(outline_sections) >= 2:
        outline_book_sections = _render_outline_sections(structure, image_paths)
        if len(outline_book_sections) >= 2:
            return outline_book_sections

    if chapters:
        content_blocks = structure.get("content_blocks", [])
        first_chapter_index = next(
            (
                index
                for index, block in enumerate(content_blocks)
                if block["category"] == "chapter_label"
            ),
            len(content_blocks),
        )
        sections = []
        front_matter = content_blocks[:first_chapter_index]
        if front_matter:
            sections.append(("Front matter", _render_blocks(front_matter, image_paths)))
        for index, chapter in enumerate(chapters, start=1):
            title = f"Chapter {chapter.get('number', index)}"
            if chapter.get("title"):
                title += f": {chapter['title']}"
            sections.append((title, _render_chapter(chapter, index, image_paths)))
        return sections

    content_blocks = structure.get("content_blocks", [])
    if not content_blocks:
        return []
    front_matter, main_blocks = split_front_matter(content_blocks)
    sections = []
    if front_matter:
        front_body = _render_section_blocks(front_matter, image_paths)
        if front_body:
            sections.append(("Front matter", front_body))
    content_body = _render_section_blocks(main_blocks, image_paths)
    if content_body:
        sections.append(("Content", content_body))
    return sections


def _split_body(body, max_bytes=MAX_SECTION_BYTES):
    """Split a body on element lines so no part is larger than max_bytes."""
    parts = []
    current = []
    current_size = 0
    for line in body.split("\n"):
        line_size = len(line.encode("utf-8")) + 1
        if current and current_size + line_size > max_bytes:
            parts.append("\n".join(current))
            current = []
            current_size = 0
        current.append(line)
        current_size += line_size
    if current:
        parts.append("\n".join(current))
    return parts or [""]


def _split_sections(sections, max_bytes=MAX_SECTION_BYTES):
    """Split sections over max_bytes and label each part in the contents list."""
    result = []
    for title, body in sections:
        parts = _split_body(body, max_bytes)
        if len(parts) == 1:
            result.append((title, body))
            continue
        for index, part in enumerate(parts, start=1):
            result.append((f"{title} (part {index} of {len(parts)})", part))
    return result


def _xhtml_document(title, body, stylesheet=True, language="en"):
    stylesheet_link = (
        '<link rel="stylesheet" type="text/css" href="styles.css" />'
        if stylesheet
        else ""
    )
    language = _escape_xml(language or "en")
    return f"""<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml"
      xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="{language}" lang="{language}">
<head>
  <title>{_escape_xml(title)}</title>
  <meta charset="utf-8" />
  {stylesheet_link}
</head>
<body>
{body}
</body>
</html>
"""


def _section_href(index):
    return f"section-{index:03d}.xhtml"


def _navigation_document(sections, language="en"):
    items = []
    for index, (title, _) in enumerate(sections, start=1):
        items.append(
            f'<li><a href="{_section_href(index)}">{_escape_xml(title)}</a></li>'
        )
    body = (
        '<nav epub:type="toc" id="toc">'
        "<h1>Contents</h1>\n<ol>\n" + "\n".join(items) + "\n</ol>\n</nav>"
    )
    return _xhtml_document("Contents", body, stylesheet=False, language=language)


def _section_document(title, body, language="en"):
    return _xhtml_document(title, body, language=language)


EPUB_STYLESHEET = """body {
  font-family: serif;
  line-height: 1.5;
  margin: 0;
  padding: 0.5em 0.8em;
}
h1 { font-size: 1.6em; margin: 1.2em 0 0.6em; text-align: center; }
h2 { font-size: 1.3em; margin: 1em 0 0.5em; }
h3 { font-size: 1.15em; margin: 0.8em 0 0.4em; }
p { margin: 0 0 0.7em; text-align: justify; }
.stanza {
  margin: 0 0 1.4em;
  text-indent: 0;
  text-align: left;
  line-height: 1.4;
}
.index-entry { margin: 0; text-align: left; }
.illustration {
  margin: 1.2em auto;
  text-align: center;
  page-break-inside: avoid;
}
.illustration img {
  height: auto;
  max-width: 100%;
}
"""


def _package_document(
    title, creator, identifier, images, sections, language="en", modified=None
):
    language = _escape_xml(language or "en")
    if modified is None:
        modified = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    creator_item = f"<dc:creator>{_escape_xml(creator)}</dc:creator>" if creator else ""
    image_items = []
    for asset_path, image in images.items():
        asset_id = Path(asset_path).stem
        cover_property = ' properties="cover-image"' if image["is_cover"] else ""
        image_items.append(
            f'<item id="{asset_id}" href="{_escape_xml(asset_path)}" '
            f'media-type="{image["media_type"]}"{cover_property} />'
        )
    image_manifest = "\n    ".join(image_items)
    section_items = []
    spine_items = []
    for index, _ in enumerate(sections, start=1):
        item_id = f"section-{index:03d}"
        section_items.append(
            f'<item id="{item_id}" href="{_section_href(index)}" '
            'media-type="application/xhtml+xml" />'
        )
        spine_items.append(f'<itemref idref="{item_id}" />')
    section_manifest = "\n    ".join(section_items)
    spine_manifest = "\n    ".join(spine_items)
    return f"""<?xml version="1.0" encoding="utf-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0"
         unique-identifier="book-id" xml:lang="{language}">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:identifier id="book-id">urn:uuid:{identifier}</dc:identifier>
    <dc:title>{_escape_xml(title)}</dc:title>
    {creator_item}
    <dc:language>{language}</dc:language>
    <meta property="dcterms:modified">{modified}</meta>
  </metadata>
  <manifest>
    <item id="nav" href="nav.xhtml" media-type="application/xhtml+xml"
          properties="nav" />
    <item id="styles" href="styles.css" media-type="text/css" />
    {section_manifest}
    {image_manifest}
  </manifest>
  <spine>
    {spine_manifest}
  </spine>
</package>
"""


def _epub_content(structure, title, creator, identifier, language):
    """Build the XHTML parts, images and metadata for one EPUB."""
    image_paths = {}
    images = {}
    for block in structure.get("content_blocks", []):
        if block.get("category") != "image":
            continue
        image_data = block.get("image_data")
        image_format = block.get("image_ext")
        media_type = {"jpeg": "image/jpeg", "png": "image/png"}.get(image_format)
        if not image_data or not media_type:
            continue

        digest = sha256(image_data).hexdigest()[:16]
        extension = "jpg" if image_format == "jpeg" else "png"
        asset_path = f"images/image-{digest}.{extension}"
        image_paths[id(block)] = asset_path
        images.setdefault(
            asset_path,
            {
                "data": image_data,
                "media_type": media_type,
                "is_cover": False,
            },
        )
        if block.get("is_cover") and not any(
            image["is_cover"] for image in images.values()
        ):
            images[asset_path]["is_cover"] = True

    sections = _split_sections(
        _book_sections(structure, image_paths), MAX_SECTION_BYTES
    )
    if not sections:
        raise ValueError("No readable content was found for the EPUB.")

    modified = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    package = _package_document(
        title,
        creator,
        identifier,
        images,
        sections,
        language=language,
        modified=modified,
    )
    nav = _navigation_document(sections, language=language)
    section_documents = [
        (
            f"OEBPS/{_section_href(index)}",
            _section_document(section_title, body, language=language),
        )
        for index, (section_title, body) in enumerate(sections, start=1)
    ]
    return {
        "title": title,
        "creator": creator,
        "identifier": f"urn:uuid:{identifier}",
        "language": language or "en",
        "publication_date": modified,
        "package": package,
        "nav": nav,
        "sections": section_documents,
        "stylesheet": EPUB_STYLESHEET,
        "images": images,
    }


def write_epub(structure, title, creator, output_path, language="en", collect=False):
    """Write an EPUB 3 archive and return its path.

    With ``collect=True``, return ``(path, content)``. The content holds the
    built XHTML, stylesheet and images, so the AZW3 writer can reuse them
    without reading and parsing the EPUB archive again.
    """
    identifier = str(uuid4())
    content = _epub_content(structure, title, creator, identifier, language)

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with ZipFile(output_path, "w") as epub:
        epub.writestr("mimetype", "application/epub+zip", compress_type=ZIP_STORED)
        epub.writestr(
            "META-INF/container.xml",
            """<?xml version="1.0" encoding="UTF-8"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles>
    <rootfile full-path="OEBPS/package.opf"
            media-type="application/oebps-package+xml" />
  </rootfiles>
</container>
""",
            compress_type=ZIP_DEFLATED,
        )
        epub.writestr(
            "OEBPS/package.opf",
            content["package"],
            compress_type=ZIP_DEFLATED,
        )
        epub.writestr(
            "OEBPS/nav.xhtml",
            content["nav"],
            compress_type=ZIP_DEFLATED,
        )
        for href, xhtml in content["sections"]:
            epub.writestr(href, xhtml, compress_type=ZIP_DEFLATED)
        epub.writestr(
            "OEBPS/styles.css",
            content["stylesheet"],
            compress_type=ZIP_DEFLATED,
        )
        for asset_path, image in content["images"].items():
            epub.writestr(
                f"OEBPS/{asset_path}",
                image["data"],
                compress_type=ZIP_DEFLATED,
            )

    if collect:
        return output_path, content
    return output_path
