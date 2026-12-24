"""Build a small EPUB 3 book from the parsed PDF structure."""

from datetime import datetime, timezone
from hashlib import sha256
from html import escape
from pathlib import Path
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile


def _escape_xml(value):
    text = str(value)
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

    base_path = output_directory / f"{Path(pdf_filename).stem}.epub"
    if not base_path.exists():
        return base_path

    version = 2
    while True:
        candidate = output_directory / f"{Path(pdf_filename).stem}_{version}.epub"
        if not candidate.exists():
            return candidate
        version += 1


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


def _render_block(block, image_paths):
    if block.get("category") == "image":
        return _render_image(block, image_paths)
    lines = block.get("lines") or block.get("text", "").splitlines()
    text = " ".join(line.strip() for line in lines if line.strip())
    return f"<p>{_escape_xml(text)}</p>" if text else ""


def _render_blocks(blocks, image_paths):
    return "\n".join(_render_block(block, image_paths) for block in blocks)


def _render_canto(canto, image_paths):
    heading_text = canto.get("heading", {}).get("text", "").strip()
    if not heading_text:
        heading_text = f"Canto {canto['number']}"

    body = [f"<h1>{_escape_xml(heading_text)}</h1>"]
    stanzas = canto.get("stanzas", [])

    if stanzas:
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
        for block in canto.get("blocks", []):
            if block.get("category") == "image":
                ordered_items.append(
                    (
                        block["page"],
                        block["bbox"][1],
                        block["bbox"][0],
                        "image",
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
            if item_type == "image":
                append_stanza()
                current_stanza_rows = []
                current_stanza_index = None
                body.append(_render_image(item, image_paths))
                continue

            if current_stanza_rows and stanza_index != current_stanza_index:
                append_stanza()
                current_stanza_rows = []

            current_stanza_index = stanza_index
            row_text = " ".join(
                line["text"].strip() for line in item["lines"] if line["text"].strip()
            )
            if row_text:
                current_stanza_rows.append(_escape_xml(row_text))

        append_stanza()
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


def _book_sections(structure, image_paths):
    cantos = structure.get("cantos", [])
    chapters = structure.get("chapters", [])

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
    return (
        [("Content", _render_blocks(content_blocks, image_paths))]
        if content_blocks
        else []
    )


def _xhtml_document(title, body, stylesheet=True):
    stylesheet_link = (
        '<link rel="stylesheet" type="text/css" href="styles.css" />'
        if stylesheet
        else ""
    )
    return f"""<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml"
      xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="en" lang="en">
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


def _navigation_document(sections):
    items = []
    for index, (title, _) in enumerate(sections, start=1):
        items.append(
            f'<li><a href="content.xhtml#section-{index}">{_escape_xml(title)}</a></li>'
        )
    body = (
        '<nav epub:type="toc" id="toc">'
        "<h1>Contents</h1>\n<ol>\n" + "\n".join(items) + "\n</ol>\n</nav>"
    )
    return _xhtml_document("Contents", body, stylesheet=False)


def _content_document(sections):
    parts = []
    for index, (_, body) in enumerate(sections, start=1):
        parts.append(f'<section id="section-{index}">\n{body}\n</section>')
    return _xhtml_document("Book", "\n".join(parts))


def _package_document(title, creator, identifier, images):
    modified = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    creator_item = (
        f"<dc:creator>{_escape_xml(creator)}</dc:creator>" if creator else ""
    )
    image_items = []
    for asset_path, image in images.items():
        asset_id = Path(asset_path).stem
        cover_property = ' properties="cover-image"' if image["is_cover"] else ""
        image_items.append(
            f'<item id="{asset_id}" href="{_escape_xml(asset_path)}" '
            f'media-type="{image["media_type"]}"{cover_property} />'
        )
    image_manifest = "\n    ".join(image_items)
    return f"""<?xml version="1.0" encoding="utf-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0"
         unique-identifier="book-id" xml:lang="en">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:identifier id="book-id">urn:uuid:{identifier}</dc:identifier>
    <dc:title>{_escape_xml(title)}</dc:title>
    {creator_item}
    <dc:language>en</dc:language>
    <meta property="dcterms:modified">{modified}</meta>
  </metadata>
  <manifest>
    <item id="content" href="content.xhtml" media-type="application/xhtml+xml" />
    <item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav" />
    <item id="styles" href="styles.css" media-type="text/css" />
    {image_manifest}
  </manifest>
  <spine>
    <itemref idref="content" />
  </spine>
</package>
"""


def write_epub(structure, title, creator, output_path):
    """Write an EPUB 3 archive and return its path."""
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

    sections = _book_sections(structure, image_paths)
    if not sections:
        raise ValueError("No readable content was found for the EPUB.")

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    identifier = str(uuid4())

    with ZipFile(output_path, "w") as epub:
        epub.writestr("mimetype", "application/epub+zip", compress_type=ZIP_STORED)
        epub.writestr(
            "META-INF/container.xml",
            """<?xml version="1.0" encoding="UTF-8"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles>
    <rootfile full-path="OEBPS/package.opf" media-type="application/oebps-package+xml" />
  </rootfiles>
</container>
""",
            compress_type=ZIP_DEFLATED,
        )
        epub.writestr(
            "OEBPS/package.opf",
            _package_document(title, creator, identifier, images),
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
            """body {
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
.illustration {
  margin: 1.2em auto;
  text-align: center;
  page-break-inside: avoid;
}
.illustration img {
  height: auto;
  max-width: 100%;
}
""",
            compress_type=ZIP_DEFLATED,
        )
        for asset_path, image in images.items():
            epub.writestr(
                f"OEBPS/{asset_path}",
                image["data"],
                compress_type=ZIP_DEFLATED,
            )

    return output_path
