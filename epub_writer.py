"""Build a small EPUB 3 book from the parsed PDF structure."""

from datetime import datetime, timezone
from html import escape
from pathlib import Path
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile


def default_epub_path(pdf_filename):
    """Choose a non-overwriting EPUB path inside the generated output folder."""
    output_directory = Path("output")
    output_directory.mkdir(exist_ok=True)

    base_path = output_directory / f"{Path(pdf_filename).stem}.epub"
    if not base_path.exists():
        return base_path

    version = 2
    while True:
        candidate = output_directory / f"{Path(pdf_filename).stem}_{version}.epub"
        if not candidate.exists():
            return candidate
        version += 1


def _render_block(block):
    lines = block.get("lines") or block.get("text", "").splitlines()
    text = " ".join(line.strip() for line in lines if line.strip())
    return f"<p>{escape(text)}</p>" if text else ""


def _render_blocks(blocks):
    return "\n".join(_render_block(block) for block in blocks)


def _render_canto(canto):
    heading_text = canto.get("heading", {}).get("text", "").strip()
    if not heading_text:
        heading_text = f"Canto {canto['number']}"

    body = [f"<h1>{escape(heading_text)}</h1>"]
    stanzas = canto.get("stanzas", [])

    if stanzas:
        for stanza in stanzas:
            stanza_rows = []
            for row in stanza["rows"]:
                row_text = " ".join(
                    line["text"].strip()
                    for line in row["lines"]
                    if line["text"].strip()
                )
                if row_text:
                    stanza_rows.append(escape(row_text))
            if stanza_rows:
                body.append(f'<p class="stanza">{"<br />".join(stanza_rows)}</p>')
    else:
        body.append(_render_blocks(canto.get("blocks", [])))

    return "\n".join(body)


def _render_chapter(chapter, index):
    chapter_number = chapter.get("number", str(index))
    heading = f"Chapter {chapter_number}".strip()
    title = chapter.get("title", "").strip()
    body = [f"<h1>{escape(heading)}</h1>"]
    if title:
        body.append(f"<h2>{escape(title)}</h2>")

    body.append(_render_blocks(chapter.get("intro_blocks", [])))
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
            text = block.get("text", "").strip()
            if text:
                if element == "p":
                    body.append(_render_block(block))
                else:
                    body.append(f"<{element}>{escape(text)}</{element}>")

    return "\n".join(part for part in body if part)


def _book_sections(structure):
    cantos = structure.get("cantos", [])
    chapters = structure.get("chapters", [])

    if cantos:
        sections = []
        front_matter = structure.get("unassigned_blocks", [])
        if front_matter:
            sections.append(("Front matter", _render_blocks(front_matter)))
        for canto in cantos:
            title = canto.get("heading", {}).get("text", "").strip()
            title = title or f"Canto {canto['number']}"
            sections.append((title, _render_canto(canto)))
        return sections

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
            sections.append(("Front matter", _render_blocks(front_matter)))
        for index, chapter in enumerate(chapters, start=1):
            title = f"Chapter {chapter.get('number', index)}"
            if chapter.get("title"):
                title += f": {chapter['title']}"
            sections.append((title, _render_chapter(chapter, index)))
        return sections

    content_blocks = structure.get("content_blocks", [])
    return [("Content", _render_blocks(content_blocks))] if content_blocks else []


def _xhtml_document(title, body, stylesheet=True):
    stylesheet_link = (
        '<link rel="stylesheet" type="text/css" href="styles.css" />'
        if stylesheet
        else ""
    )
    return f'''<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml"
      xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="en" lang="en">
<head>
  <title>{escape(title)}</title>
  <meta charset="utf-8" />
  {stylesheet_link}
</head>
<body>
{body}
</body>
</html>
'''


def _navigation_document(sections):
    items = []
    for index, (title, _) in enumerate(sections, start=1):
        items.append(
            f'<li><a href="content.xhtml#section-{index}">{escape(title)}</a></li>'
        )
    body = (
        '<nav epub:type="toc" id="toc">'
        "<h1>Contents</h1>\n<ol>\n"
        + "\n".join(items)
        + "\n</ol>\n</nav>"
    )
    return _xhtml_document("Contents", body, stylesheet=False)


def _content_document(sections):
    parts = []
    for index, (_, body) in enumerate(sections, start=1):
        parts.append(f'<section id="section-{index}">\n{body}\n</section>')
    return _xhtml_document("Book", "\n".join(parts))


def _package_document(title, creator, identifier):
    modified = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    creator_item = (
        f"<dc:creator>{escape(creator)}</dc:creator>" if creator else ""
    )
    return f'''<?xml version="1.0" encoding="utf-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0"
         unique-identifier="book-id" xml:lang="en">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:identifier id="book-id">urn:uuid:{identifier}</dc:identifier>
    <dc:title>{escape(title)}</dc:title>
    {creator_item}
    <dc:language>en</dc:language>
    <meta property="dcterms:modified">{modified}</meta>
  </metadata>
  <manifest>
    <item id="content" href="content.xhtml" media-type="application/xhtml+xml" />
    <item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav" />
    <item id="styles" href="styles.css" media-type="text/css" />
  </manifest>
  <spine>
    <itemref idref="content" />
  </spine>
</package>
'''


def write_epub(structure, title, creator, output_path):
    """Write an EPUB 3 archive and return its path."""
    sections = _book_sections(structure)
    if not sections:
        raise ValueError("No readable content was found for the EPUB.")

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    identifier = str(uuid4())

    with ZipFile(output_path, "w") as epub:
        epub.writestr("mimetype", "application/epub+zip", compress_type=ZIP_STORED)
        epub.writestr(
            "META-INF/container.xml",
            '''<?xml version="1.0" encoding="UTF-8"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles>
    <rootfile full-path="OEBPS/package.opf" media-type="application/oebps-package+xml" />
  </rootfiles>
</container>
''',
            compress_type=ZIP_DEFLATED,
        )
        epub.writestr(
            "OEBPS/package.opf",
            _package_document(title, creator, identifier),
            compress_type=ZIP_DEFLATED,
        )
        epub.writestr(
            "OEBPS/nav.xhtml",
            _navigation_document(sections),
            compress_type=ZIP_DEFLATED,
        )
        epub.writestr(
            "OEBPS/content.xhtml",
            _content_document(sections),
            compress_type=ZIP_DEFLATED,
        )
        epub.writestr(
            "OEBPS/styles.css",
            "body { line-height: 1.45; }\n"
            "p { margin: 0 0 0.8em; }\n"
            ".stanza { margin: 0 0 1.5em; text-indent: 0; }\n",
            compress_type=ZIP_DEFLATED,
        )

    return output_path
