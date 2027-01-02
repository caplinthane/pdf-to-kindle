# Licensed under GNU AGPL-3.0-only. See LICENSE.
"""AZW3 exporter for EPUBs produced by this project."""

import posixpath
import struct
from hashlib import sha1
from pathlib import Path
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile

from .azw3_cover import _image_resource_layout
from .azw3_errors import Azw3ExportError
from .azw3_records import (
    _base32_resource,
    _build_guide_index,
    _build_kf8_indexes,
    _build_ncx_index,
    _build_text_record_trailers,
    _exth_block,
    _palmdoc_compress,
    _split_kf8_chunks,
    _u32,
    _write_pdb_record,
)
from .paths import unique_output_path


def default_azw3_path(epub_path):
    epub_path = Path(epub_path)
    return unique_output_path(epub_path.parent, epub_path.stem, ".azw3")


def _safe_member_name(base, href):
    href = href.split("#", 1)[0].split("?", 1)[0]
    joined = posixpath.normpath(posixpath.join(posixpath.dirname(base), href))
    if joined.startswith("../") or joined == ".." or joined.startswith("/"):
        raise Azw3ExportError(f"EPUB resource path escapes the archive: {href}")
    return joined


def _local_name(tag):
    return tag.rsplit("}", 1)[-1]


def _parse_epub_content(content):
    """Build the AZW3 input from EPUB content already made in this process."""
    nav_path = "OEBPS/nav.xhtml"
    toc_root = ElementTree.fromstring(content["nav"])
    documents = [(nav_path, toc_root)]
    for href, xhtml in content["sections"]:
        documents.append((href, ElementTree.fromstring(xhtml)))
    images = [
        (f"OEBPS/{asset_path}", image["data"], image["is_cover"], image["media_type"])
        for asset_path, image in content["images"].items()
    ]
    toc_entries = _read_navigation_toc(toc_root, nav_path)
    return (
        content["title"],
        content["creator"],
        content["identifier"],
        content["language"],
        content["publication_date"],
        documents,
        content["stylesheet"],
        images,
        toc_entries,
    )


def _parse_epub(epub_path, content=None):
    if content is not None:
        return _parse_epub_content(content)
    try:
        archive = ZipFile(epub_path)
    except (OSError, BadZipFile) as error:
        raise Azw3ExportError(f"Could not open EPUB: {error}") from error

    with archive:
        try:
            container = ElementTree.fromstring(archive.read("META-INF/container.xml"))
            rootfile = next(
                item.attrib["full-path"]
                for item in container.iter()
                if _local_name(item.tag) == "rootfile"
            )
            package_data = archive.read(rootfile)
            package = ElementTree.fromstring(package_data)
        except (KeyError, StopIteration, ElementTree.ParseError) as error:
            raise Azw3ExportError(
                "EPUB is missing a readable package document."
            ) from error

        manifest = {}
        spine_ids = []
        title = Path(epub_path).stem
        creator = ""
        language = ""
        publication_date = ""
        identifier = ""
        unique_identifier_id = package.attrib.get("unique-identifier")
        spine = next(
            (item for item in package.iter() if _local_name(item.tag) == "spine"),
            None,
        )
        ncx_id = spine.attrib.get("toc") if spine is not None else None
        cover_id = None
        for item in package.iter():
            name = _local_name(item.tag)
            if name == "item" and "id" in item.attrib:
                manifest[item.attrib["id"]] = {
                    "href": _safe_member_name(rootfile, item.attrib["href"]),
                    "id": item.attrib["id"],
                    "media_type": item.attrib.get("media-type", ""),
                    "properties": item.attrib.get("properties", "").split(),
                }
            elif name == "itemref" and item.attrib.get("linear", "yes") != "no":
                spine_ids.append(item.attrib.get("idref"))
            elif name == "title" and item.text:
                title = item.text.strip() or title
            elif name == "creator" and item.text:
                creator = item.text.strip()
            elif name == "language" and item.text and not language:
                language = item.text.strip()
            elif name == "date" and item.text and not publication_date:
                publication_date = item.text.strip()
            elif (
                name == "identifier"
                and item.text
                and item.attrib.get("id") == unique_identifier_id
            ):
                identifier = item.text.strip()
            elif name == "meta" and item.attrib.get("name", "").lower() == "cover":
                cover_id = item.attrib.get("content")
            elif (
                name == "meta"
                and item.attrib.get("property") == "dcterms:modified"
                and item.text
            ):
                publication_date = item.text.strip()

        documents = []
        toc_root = None
        toc_path = None
        nav_item = next(
            (item for item in manifest.values() if "nav" in item["properties"]),
            None,
        )
        ncx_item = manifest.get(ncx_id) if ncx_id else None
        navigation_item = nav_item or ncx_item
        if navigation_item:
            try:
                toc_path = navigation_item["href"]
                toc_root = ElementTree.fromstring(archive.read(toc_path))
                documents.append((toc_path, toc_root))
            except (KeyError, ElementTree.ParseError) as error:
                raise Azw3ExportError(
                    "Could not read EPUB navigation "
                    f"{navigation_item['href']!r}: {error}."
                ) from error
        for item_id in spine_ids:
            item = manifest.get(item_id)
            if not item or item["media_type"] not in {
                "application/xhtml+xml",
                "text/html",
            }:
                continue
            try:
                documents.append(
                    (item["href"], ElementTree.fromstring(archive.read(item["href"])))
                )
            except (KeyError, ElementTree.ParseError) as error:
                raise Azw3ExportError(
                    f"Could not read EPUB content {item['href']!r}: {error}."
                ) from error

        if not documents:
            raise Azw3ExportError("EPUB has no readable XHTML in its spine.")

        stylesheets = []
        images = []
        for item in manifest.values():
            if item["media_type"] == "text/css":
                try:
                    stylesheets.append(archive.read(item["href"]).decode("utf-8"))
                except (KeyError, UnicodeDecodeError) as error:
                    raise Azw3ExportError(
                        "Could not read the EPUB stylesheet."
                    ) from error
            elif item["media_type"].startswith("image/"):
                try:
                    images.append(
                        (
                            item["href"],
                            archive.read(item["href"]),
                            "cover-image" in item["properties"]
                            or item["id"] == cover_id,
                            item["media_type"],
                        )
                    )
                except KeyError as error:
                    raise Azw3ExportError(
                        f"Missing EPUB image {item['href']!r}."
                    ) from error

    toc_entries = (
        _read_navigation_toc(toc_root, toc_path) if toc_root is not None else []
    )
    return (
        title,
        creator,
        identifier,
        language,
        publication_date,
        documents,
        "\n".join(stylesheets),
        images,
        toc_entries,
    )


def _read_navigation_toc(root, nav_path):
    if _local_name(root.tag) == "ncx":
        nav_map = next(
            (
                element
                for element in root.iter()
                if _local_name(element.tag) == "navMap"
            ),
            None,
        )
        entries = []

        def walk_ncx(parent, depth):
            for point in parent:
                if _local_name(point.tag) != "navPoint":
                    continue
                label = next(
                    (
                        element
                        for element in point
                        if _local_name(element.tag) == "navLabel"
                    ),
                    None,
                )
                target = next(
                    (
                        element
                        for element in point
                        if _local_name(element.tag) == "content"
                    ),
                    None,
                )
                text = (
                    " ".join("".join(label.itertext()).split())
                    if label is not None
                    else ""
                )
                src = target.attrib.get("src", "") if target is not None else ""
                target_path, separator, fragment = src.partition("#")
                if text and src:
                    entries.append(
                        {
                            "label": text,
                            "path": _safe_member_name(nav_path, target_path)
                            if target_path
                            else nav_path,
                            "fragment": fragment if separator else "",
                            "depth": depth,
                        }
                    )
                walk_ncx(point, depth + 1)

        if nav_map is not None:
            walk_ncx(nav_map, 0)
        return entries

    toc_nav = next(
        (
            element
            for element in root.iter()
            if _local_name(element.tag) == "nav"
            and any(
                _local_name(name) == "type" and value == "toc"
                for name, value in element.attrib.items()
            )
        ),
        None,
    )
    if toc_nav is None:
        return []

    entries = []

    def walk_list(list_element, depth):
        for item in list_element:
            if _local_name(item.tag) != "li":
                continue
            anchor = next(
                (child for child in item if _local_name(child.tag) == "a"),
                None,
            )
            if anchor is not None:
                href = anchor.attrib.get("href", "")
                target, separator, fragment = href.partition("#")
                entries.append(
                    {
                        "label": " ".join("".join(anchor.itertext()).split()),
                        "path": _safe_member_name(nav_path, target)
                        if target
                        else nav_path,
                        "fragment": fragment if separator else "",
                        "depth": depth,
                    }
                )
            for child in item:
                if _local_name(child.tag) == "ol":
                    walk_list(child, depth + 1)

    for child in toc_nav:
        if _local_name(child.tag) == "ol":
            walk_list(child, 0)
    return [entry for entry in entries if entry["label"]]


def _prepare_navigation_entries(entries, content_end):
    """Add the hierarchy and byte ranges used by NCX and text-record indexes."""
    prepared = []
    parents = []
    for source in entries:
        entry = dict(source)
        depth = min(max(0, int(entry.get("depth", 0))), len(parents))
        while len(parents) > depth:
            parents.pop()
        entry["index"] = len(prepared)
        entry["parent"] = parents[-1] if depth and parents else None
        entry["first_child"] = None
        entry["last_child"] = None
        if entry["parent"] is not None:
            parent = prepared[entry["parent"]]
            if parent["first_child"] is None:
                parent["first_child"] = entry["index"]
            parent["last_child"] = entry["index"]
        prepared.append(entry)
        parents.append(entry["index"])

    open_entries = []
    for entry in prepared:
        while open_entries and prepared[open_entries[-1]]["depth"] >= entry["depth"]:
            previous = prepared[open_entries.pop()]
            previous["length"] = max(0, entry["position"] - previous["position"])
        open_entries.append(entry["index"])
    for index in open_entries:
        entry = prepared[index]
        entry["length"] = max(0, content_end - entry["position"])
    return prepared


def _as_kindle_html(element):
    for item in element.iter():
        if not isinstance(item.tag, str):
            continue

        tag = _local_name(item.tag)
        if tag in {"article", "aside", "footer", "header", "main", "nav", "section"}:
            tag = "div"
        item.tag = tag
        item.attrib = {_local_name(name): value for name, value in item.attrib.items()}

    return ElementTree.tostring(element, encoding="unicode", method="xml")


def _render_content(documents, stylesheet, images, image_numbers):
    body_parts = []
    anchor_ids = {}
    document_anchor_ids = {}

    for document_index, (document_path, root) in enumerate(documents):
        ids = {}
        document_start_id = f"ptk-doc-{document_index}"
        anchor_ids[(document_path, "")] = document_start_id
        body = next(
            (element for element in root.iter() if _local_name(element.tag) == "body"),
            None,
        )
        for element_index, element in enumerate(root.iter()):
            original_id = element.attrib.get("id")
            if original_id:
                unique_id = (
                    document_start_id
                    if element is body
                    else f"ptk-{document_index}-{element_index}"
                )
                ids[original_id] = unique_id
                anchor_ids[(document_path, original_id)] = unique_id
        document_anchor_ids[document_path] = ids

    for document_path, root in documents:
        body = next(
            (node for node in root.iter() if _local_name(node.tag) == "body"), None
        )
        if body is None:
            continue
        document_index = next(
            index for index, (path, _) in enumerate(documents) if path == document_path
        )
        body_parts.append(f'<span id="ptk-doc-{document_index}"></span>')
        for node in list(body):
            for element in node.iter():
                for attribute in ("src", "href"):
                    reference = element.attrib.get(attribute)
                    if not reference:
                        continue
                    resource_path, separator, fragment = reference.partition("#")
                    if resource_path:
                        target = _safe_member_name(document_path, resource_path)
                        if target in image_numbers and attribute == "src":
                            image_number, media_type = image_numbers[target]
                            element.attrib[attribute] = (
                                "kindle:embed:"
                                + _base32_resource(image_number)
                                + "?mime="
                                + media_type
                            )
                        elif target in document_anchor_ids:
                            replacement = anchor_ids.get(
                                (target, fragment if separator else "")
                            )
                            if replacement:
                                element.attrib[attribute] = "#" + replacement
                    elif separator:
                        replacement = anchor_ids.get((document_path, fragment))
                        if replacement:
                            element.attrib[attribute] = "#" + replacement
                original_id = element.attrib.get("id")
                if original_id:
                    element.attrib["id"] = document_anchor_ids[document_path][
                        original_id
                    ]
            body_parts.append(_as_kindle_html(node))

    if not body_parts:
        raise Azw3ExportError("EPUB content has no body elements.")

    style = (
        '<link rel="stylesheet" type="text/css" '
        'href="kindle:flow:0001?mime=text/css" />'
        if stylesheet
        else ""
    )
    skeleton = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml"><head>'
        '<meta charset="utf-8" />'
        + style
        + '</head><body aid="0000">'
        + " "
        + "</body></html>"
    )
    return (
        skeleton.encode("utf-8"),
        "\n".join(body_parts).encode("utf-8"),
        anchor_ids,
        stylesheet.encode("utf-8") if stylesheet else b"",
    )


def _build_records(
    title,
    creator,
    identifier,
    language,
    publication_date,
    skeleton,
    fragment,
    stylesheet_flow,
    images,
    image_resources,
    cover_index,
    thumbnail_index,
    toc_entries,
    anchor_ids,
):
    main_flow = skeleton + fragment
    content = main_flow + stylesheet_flow
    fragment_chunks = _split_kf8_chunks(fragment)
    chunk_records, skeleton_records, _, _, insert_at, chunk_ranges = _build_kf8_indexes(
        skeleton, fragment_chunks
    )
    flow_ranges = [(0, len(main_flow))]
    if stylesheet_flow:
        flow_ranges.append((len(main_flow), len(content)))
    record_size = 4096
    text_records = []
    record_ranges = []
    start = 0
    while start < len(content):
        end = min(start + record_size, len(content))
        while end < len(content) and content[end] & 0xC0 == 0x80:
            end -= 1
        if end == start:
            raise Azw3ExportError("Could not split UTF-8 content into text records.")
        text_records.append(_palmdoc_compress(content[start:end]))
        record_ranges.append((start, end))
        start = end
    if not text_records:
        text_records = [b""]
        record_ranges = [(0, 0)]

    fragment_text = fragment
    resolved_toc = []
    seen_positions = set()
    for entry in toc_entries:
        unique_id = anchor_ids.get((entry["path"], entry["fragment"]))
        if not unique_id:
            continue
        marker = f'id="{unique_id}"'.encode("ascii")
        offset = fragment_text.find(marker)
        if offset < 0 or offset in seen_positions:
            continue
        position = insert_at + offset
        seen_positions.add(offset)
        resolved_toc.append(
            {"label": entry["label"], "depth": entry["depth"], "position": position}
        )
    resolved_toc.sort(key=lambda entry: entry["position"])
    resolved_toc = _prepare_navigation_entries(
        resolved_toc, len(skeleton) + len(fragment)
    )

    guide_records = _build_guide_index(resolved_toc, insert_at)
    ncx_records = _build_ncx_index(resolved_toc, insert_at, chunk_ranges)
    tbs_trailers = (
        _build_text_record_trailers(resolved_toc, record_ranges)
        if ncx_records
        else [b""] * len(text_records)
    )
    text_records = [
        record + b"\x00" + trailer
        for record, trailer in zip(text_records, tbs_trailers)
    ]

    text_padding = bytes((-sum(map(len, text_records))) % 4)
    has_padding_record = bool(text_padding)
    first_non_text_record = 1 + len(text_records) + int(has_padding_record)
    resources = image_resources
    fragment_index = first_non_text_record
    skeleton_index = fragment_index + len(chunk_records)
    guide_index = (
        skeleton_index + len(skeleton_records) if guide_records else 0xFFFFFFFF
    )
    ncx_index = (
        skeleton_index + len(skeleton_records) + len(guide_records)
        if ncx_records
        else 0xFFFFFFFF
    )
    first_resource_record = (
        skeleton_index + len(skeleton_records) + len(guide_records) + len(ncx_records)
    )
    fdst_record = first_resource_record + len(resources)
    flis_record = fdst_record + 1
    fcis_record = flis_record + 1
    exth = _exth_block(
        title,
        creator,
        identifier,
        language,
        cover_index,
        thumbnail_index,
        len(resources),
        publication_date,
    )
    title_bytes = title.encode("utf-8")
    title_offset = 16 + 264 + len(exth)

    palm_doc = bytearray(16)
    struct.pack_into(">H", palm_doc, 0, 2)
    struct.pack_into(">I", palm_doc, 4, len(content))
    struct.pack_into(">H", palm_doc, 8, len(text_records))
    struct.pack_into(">H", palm_doc, 10, record_size)

    mobi = bytearray(264)
    mobi[:4] = b"MOBI"
    struct.pack_into(">I", mobi, 4, len(mobi))
    struct.pack_into(">I", mobi, 8, 2)
    struct.pack_into(">I", mobi, 12, 65001)
    struct.pack_into(
        ">I", mobi, 16, int.from_bytes(sha1(title.encode("utf-8")).digest()[:4], "big")
    )
    struct.pack_into(">I", mobi, 20, 8)
    for offset in range(24, 64, 4):
        struct.pack_into(">I", mobi, offset, 0xFFFFFFFF)
    struct.pack_into(">I", mobi, 64, first_non_text_record)
    struct.pack_into(">I", mobi, 68, title_offset)
    struct.pack_into(">I", mobi, 72, len(title_bytes))
    struct.pack_into(">I", mobi, 76, 9)
    struct.pack_into(">I", mobi, 88, 8)
    struct.pack_into(">I", mobi, 92, first_resource_record if resources else 0xFFFFFFFF)
    exth_flags = (
        0x1050 if any(resource.startswith(b"FONT") for resource in resources) else 0x50
    )
    struct.pack_into(">I", mobi, 112, exth_flags)
    struct.pack_into(">I", mobi, 148, 0xFFFFFFFF)
    struct.pack_into(">I", mobi, 152, 0xFFFFFFFF)
    struct.pack_into(">I", mobi, 176, fdst_record)
    struct.pack_into(">I", mobi, 180, len(flow_ranges))
    struct.pack_into(">I", mobi, 184, fcis_record)
    struct.pack_into(">I", mobi, 188, 1)
    struct.pack_into(">I", mobi, 192, flis_record)
    struct.pack_into(">I", mobi, 196, 1)
    struct.pack_into(">I", mobi, 208, 0xFFFFFFFF)
    struct.pack_into(">I", mobi, 212, 0)
    struct.pack_into(">I", mobi, 216, 0xFFFFFFFF)
    struct.pack_into(">I", mobi, 220, 0xFFFFFFFF)
    # Text records carry overlap markers and chapter-index trailers
    # when TOC entries exist.
    struct.pack_into(">I", mobi, 224, 3 if ncx_records else 1)
    struct.pack_into(">I", mobi, 228, ncx_index)
    struct.pack_into(">I", mobi, 232, fragment_index)
    struct.pack_into(">I", mobi, 236, skeleton_index)
    struct.pack_into(">I", mobi, 240, 0xFFFFFFFF)
    struct.pack_into(">I", mobi, 244, guide_index)
    struct.pack_into(">I", mobi, 248, 0xFFFFFFFF)
    struct.pack_into(">I", mobi, 252, 0)
    struct.pack_into(">I", mobi, 256, 0xFFFFFFFF)
    struct.pack_into(">I", mobi, 260, 0)

    record_zero = bytes(palm_doc) + bytes(mobi) + exth + title_bytes + bytes(8192)
    fdst = (
        b"FDST"
        + _u32(12)
        + _u32(len(flow_ranges))
        + b"".join(_u32(start) + _u32(end) for start, end in flow_ranges)
    )
    flis = bytes.fromhex(
        "464c4953000000080041000000000000ffffffff000100030000000300000001ffffffff"
    )
    fcis = (
        b"FCIS"
        + _u32(20)
        + _u32(16)
        + _u32(2)
        + _u32(0)
        + _u32(len(content))
        + bytes.fromhex("00000000000000280000000000000028000000080001000100000000")
    )
    eof = bytes.fromhex("e98e0d0a")
    trailing = [text_padding] if has_padding_record else []
    return [
        record_zero,
        *text_records,
        *trailing,
        *chunk_records,
        *skeleton_records,
        *guide_records,
        *ncx_records,
        *resources,
        fdst,
        flis,
        fcis,
        eof,
    ]


def write_azw3(epub_path, content=None):
    """Write an AZW3 file next to the EPUB and return its path.

    ``content`` is the EPUB content dict from ``write_epub(..., collect=True)``.
    When it is given, the EPUB archive is not read and parsed again.
    """
    epub_path = Path(epub_path)
    if not epub_path.is_file():
        raise Azw3ExportError(f"EPUB file not found: {epub_path}")

    (
        title,
        creator,
        identifier,
        language,
        publication_date,
        documents,
        stylesheet,
        images,
        toc_entries,
    ) = _parse_epub(epub_path, content)
    image_resources, image_numbers, cover_index, thumbnail_index = (
        _image_resource_layout(images)
    )
    skeleton, fragment, anchor_ids, stylesheet_flow = _render_content(
        documents, stylesheet, images, image_numbers
    )
    records = _build_records(
        title,
        creator,
        identifier.removeprefix("urn:uuid:"),
        language,
        publication_date,
        skeleton,
        fragment,
        stylesheet_flow,
        images,
        image_resources,
        cover_index,
        thumbnail_index,
        toc_entries,
        anchor_ids,
    )
    if len(records) > 0xFFFF:
        raise Azw3ExportError("EPUB is too large for the Palm database record limit.")

    output_path = default_azw3_path(epub_path)
    try:
        with output_path.open("wb") as output:
            _write_pdb_record(output, title, records)
    except OSError as error:
        raise Azw3ExportError(f"Could not write AZW3 output: {error}") from error
    return output_path
