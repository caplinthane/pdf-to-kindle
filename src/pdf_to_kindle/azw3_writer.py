"""AZW3 exporter for EPUBs produced by this project."""

import posixpath
import re
import struct
import time
from collections import defaultdict
from hashlib import sha1
from io import BytesIO
from pathlib import Path
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile


class Azw3ExportError(RuntimeError):
    """AZW3 export error."""


def default_azw3_path(epub_path):
    epub_path = Path(epub_path)
    base_path = epub_path.with_suffix(".azw3")
    if not base_path.exists():
        return base_path

    version = 2
    while True:
        candidate = base_path.with_name(f"{base_path.stem}_{version}.azw3")
        if not candidate.exists():
            return candidate
        version += 1


def _u16(value):
    return struct.pack(">H", value)


def _u32(value):
    return struct.pack(">I", value)


def _exth_record(record_type, value):
    if isinstance(value, str):
        value = value.encode("utf-8")
    return _u32(record_type) + _u32(len(value) + 8) + value


def _exth_block(
    title,
    creator,
    identifier="",
    language="",
    cover_index=None,
    thumbnail_index=None,
    resource_count=0,
    publication_date="",
):
    entries = []
    if creator:
        entries.append(_exth_record(100, creator))
    if publication_date:
        entries.append(_exth_record(106, publication_date))
    entries.append(_exth_record(112, "pdf-to-kindle"))
    if identifier:
        entries.append(_exth_record(113, identifier))
    entries.append(_exth_record(501, "EBOK"))
    entries.append(_exth_record(503, title))
    if language:
        entries.append(_exth_record(524, language))
    entries.extend(
        (
            _exth_record(131, _u32(0)),
            _exth_record(204, _u32(201)),
            _exth_record(205, _u32(2)),
            _exth_record(206, _u32(9)),
            _exth_record(207, _u32(0)),
            _exth_record(528, "true"),
            _exth_record(535, "0730-890adc2"),
        )
    )
    if resource_count:
        entries.append(_exth_record(125, _u32(resource_count)))
    if cover_index is not None:
        entries.append(_exth_record(201, _u32(cover_index)))
        entries.append(_exth_record(203, _u32(0)))
    if thumbnail_index is not None:
        entries.extend(
            (
                _exth_record(202, _u32(thumbnail_index)),
                _exth_record(
                    129,
                    "kindle:embed:" + _base32_resource(thumbnail_index + 1),
                ),
            )
        )
    body = _u32(len(entries)) + b"".join(entries)
    exth = b"EXTH" + _u32(len(body) + 8) + body
    return exth + bytes(4 - len(exth) % 4)


def _safe_member_name(base, href):
    href = href.split("#", 1)[0].split("?", 1)[0]
    joined = posixpath.normpath(posixpath.join(posixpath.dirname(base), href))
    if joined.startswith("../") or joined == ".." or joined.startswith("/"):
        raise Azw3ExportError(f"EPUB resource path escapes the archive: {href}")
    return joined


def _local_name(tag):
    return tag.rsplit("}", 1)[-1]


def _parse_epub(epub_path):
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

    for index, entry in enumerate(prepared):
        end = content_end
        for following in prepared[index + 1 :]:
            if following["depth"] <= entry["depth"]:
                end = following["position"]
                break
        entry["length"] = max(0, end - entry["position"])
    return prepared


def _base32_resource(number):
    alphabet = "0123456789abcdefghijklmnopqrstuv"
    encoded = ""
    while number:
        number, digit = divmod(number, 32)
        encoded = alphabet[digit] + encoded
    return encoded.rjust(4, "0")


def _cover_thumbnail(image_data):
    try:
        from PIL import Image, ImageOps

        with Image.open(BytesIO(image_data)) as image:
            image = ImageOps.exif_transpose(image).convert("RGB")
            image.thumbnail((300, 480), Image.Resampling.LANCZOS)
            thumbnail = BytesIO()
            image.save(thumbnail, format="JPEG", quality=88, optimize=True)
            return thumbnail.getvalue()
    except ImportError:
        return image_data
    except Exception as error:
        raise Azw3ExportError(
            f"Could not create the cover thumbnail: {error}"
        ) from error


def _image_resource_layout(images):
    cover_position = next(
        (index for index, (_, _, is_cover, _) in enumerate(images) if is_cover),
        None,
    )
    resources = []
    image_numbers = {}
    thumbnail_index = None

    for index, (href, image_data, _, media_type) in enumerate(images):
        resource_number = len(resources) + 1
        resources.append(image_data)
        image_numbers[href] = (resource_number, media_type)
        if index == cover_position:
            thumbnail_index = len(resources)
            resources.append(_cover_thumbnail(image_data))

    return resources, image_numbers, cover_position, thumbnail_index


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


def _align4(data):
    return data + bytes((-len(data)) % 4)


def _encode_index_integer(value):
    encoded = bytearray()
    while True:
        encoded.append(value & 0x7F)
        value >>= 7
        if not value:
            break
        encoded[0] |= 0x80
    encoded.reverse()
    encoded[-1] |= 0x80
    return bytes(encoded)


def _encode_backward_integer(value):
    encoded = bytearray()
    while True:
        encoded.append(value & 0x7F)
        value >>= 7
        if not value:
            break
    encoded[-1] |= 0x80
    encoded.reverse()
    return bytes(encoded)


def _build_text_record_trailers(toc_entries, record_ranges):
    trailers = []
    for record_start, record_end in record_ranges:
        record_length = record_end - record_start
        active = []
        for entry in toc_entries:
            start = entry["position"] - record_start
            end = start + entry["length"]
            if start >= record_length or end <= 0:
                continue
            if start < 0:
                action = "spans" if end > record_length else "ends"
            else:
                action = "starts" if end > record_length else "completes"
            active.append((entry["index"], entry, action))

        remaining = list(active)
        strands = []
        while remaining:
            first = remaining[0]
            current = first
            strand = []
            while current is not None:
                _, current_entry, _ = current
                siblings = []
                for candidate in list(remaining):
                    candidate_index, candidate_entry, _ = candidate
                    if (
                        candidate_entry["depth"] == current_entry["depth"]
                        and candidate_entry["parent"] == current_entry["parent"]
                        and (not siblings or candidate_index == siblings[-1][0] + 1)
                    ):
                        siblings.append(
                            (candidate_index, candidate_entry, candidate[2])
                        )
                        remaining.remove(candidate)
                    elif siblings:
                        break
                if not siblings:
                    break
                strand.append(siblings)
                current = next(
                    (
                        candidate
                        for _, candidate_entry, _ in siblings
                        for candidate in remaining
                        if candidate[1]["parent"] == candidate_entry["index"]
                    ),
                    None,
                )
            if strand:
                strands.append(strand)
            else:
                remaining.pop(0)

        needs_reverse_index = False
        for strand_index in range(1, len(strands)):
            previous_last = strands[strand_index - 1][-1][-1][0]
            next_first = strands[strand_index][0][0][0]
            if previous_last < next_first:
                needs_reverse_index = True
                break
        tbs_type = 5 if needs_reverse_index else 8
        encoded = bytearray()
        last_index = None
        first_sequence = True
        for strand_index, strand in enumerate(strands):
            for depth_index, siblings in enumerate(strand):
                first_index, first_entry, _ = siblings[0]
                flags = 0
                if first_sequence:
                    flags |= 0b0010
                if len(siblings) > 1:
                    flags |= 0b0100
                if strand_index and depth_index == 0:
                    delta = last_index - first_index
                    if delta >= 0:
                        flags |= 0b1000
                        index_value = delta
                    else:
                        index_value = -delta
                else:
                    index_value = first_index - (first_entry["parent"] or 0)
                if siblings[-1][2] == "spans":
                    flags |= 0b0001
                flag_size = 3 if first_sequence else 4
                encoded.extend(
                    _encode_index_integer((index_value << flag_size) | flags)
                )
                if first_sequence:
                    encoded.extend(_encode_index_integer(tbs_type))
                if len(siblings) > 1:
                    encoded.append(min(len(siblings), 0xFF))
                if flags & 1:
                    encoded.extend(_encode_index_integer(0))
                last_index = siblings[-1][0]
                first_sequence = False

        trailer_length = len(encoded) + 1
        trailers.append(bytes(encoded) + _encode_backward_integer(trailer_length))
    return trailers


def _build_index_records(tag_entries, index_entries, last_key, cnc_entries=()):
    tagx = b"TAGX" + _u32(12 + 4 * len(tag_entries)) + _u32(1)
    tagx += b"".join(bytes(entry) for entry in tag_entries)
    tagx = _align4(tagx)

    header = bytearray(192)
    header[:4] = b"INDX"
    struct.pack_into(">I", header, 4, 192)
    struct.pack_into(">I", header, 16, 2)
    struct.pack_into(">I", header, 24, 1)
    struct.pack_into(">I", header, 28, 65001)
    struct.pack_into(">I", header, 32, 0xFFFFFFFF)
    struct.pack_into(">I", header, 36, len(index_entries))
    struct.pack_into(">I", header, 52, int(bool(cnc_entries)))
    struct.pack_into(">I", header, 180, 192)

    key_bytes = last_key.encode("ascii")
    geometry = _align4(bytes((len(key_bytes),)) + key_bytes + _u16(len(index_entries)))
    idxt_offset = 192 + len(tagx) + len(geometry)
    struct.pack_into(">I", header, 20, idxt_offset)
    header_record = (
        bytes(header) + tagx + geometry + _align4(b"IDXT" + _u16(192 + len(tagx)))
    )

    entry_blob = b"".join(index_entries)
    data_header = bytearray(192)
    data_header[:4] = b"INDX"
    struct.pack_into(">I", data_header, 4, 192)
    struct.pack_into(">I", data_header, 12, 1)
    struct.pack_into(">I", data_header, 24, len(index_entries))
    data_header[28:36] = b"\xff" * 8
    idxt = b"IDXT"
    position = 192
    for entry in index_entries:
        idxt += _u16(position)
        position += len(entry)
    idxt = _align4(idxt)
    struct.pack_into(">I", data_header, 20, 192 + len(_align4(entry_blob)))
    data_record = bytes(data_header) + _align4(entry_blob) + idxt

    cnc_records = []
    cnc_offsets = []
    cnc_data = bytearray()
    for value in cnc_entries:
        cnc_offsets.append(len(cnc_data))
        raw = value.encode("utf-8")
        cnc_data.extend(_encode_index_integer(len(raw)))
        cnc_data.extend(raw)
    if cnc_entries:
        cnc_records.append(_align4(bytes(cnc_data)))
    return [header_record, data_record, *cnc_records], cnc_offsets


def _build_ncx_index(entries, chunk_insert, chunk_ranges):
    if not entries:
        return []

    index_entries = []
    labels = []
    cnc_offset = 0
    for index, entry in enumerate(entries):
        labels.append(entry["label"])
        label = f"{index:02d}"
        index_entry = bytearray((len(label),))
        index_entry.extend(label.encode("ascii"))
        control = 0x8F
        if entry["parent"] is not None:
            control |= 0x10
        if entry["first_child"] is not None:
            control |= 0x20
        if entry["last_child"] is not None:
            control |= 0x40
        index_entry.append(control)
        index_entry.extend(_encode_index_integer(entry["position"]))
        index_entry.extend(_encode_index_integer(entry["length"]))
        index_entry.extend(_encode_index_integer(cnc_offset))
        index_entry.extend(_encode_index_integer(entry["depth"]))
        if entry["parent"] is not None:
            index_entry.extend(_encode_index_integer(entry["parent"]))
        if entry["first_child"] is not None:
            index_entry.extend(_encode_index_integer(entry["first_child"]))
        if entry["last_child"] is not None:
            index_entry.extend(_encode_index_integer(entry["last_child"]))
        chunk_offset = entry["position"] - chunk_insert
        chunk_number = next(
            (
                number
                for number, (start, length) in enumerate(chunk_ranges)
                if start <= chunk_offset < start + length
            ),
            len(chunk_ranges) - 1,
        )
        offset_in_chunk = chunk_offset - chunk_ranges[chunk_number][0]
        index_entry.extend(_encode_index_integer(chunk_number))
        index_entry.extend(_encode_index_integer(offset_in_chunk))
        index_entries.append(bytes(index_entry))
        label_bytes = entry["label"].encode("utf-8")
        cnc_offset += len(_encode_index_integer(len(label_bytes))) + len(label_bytes)

    records, _ = _build_index_records(
        [
            (1, 1, 1, 0),
            (2, 1, 2, 0),
            (3, 1, 4, 0),
            (4, 1, 8, 0),
            (21, 1, 16, 0),
            (22, 1, 32, 0),
            (23, 1, 64, 0),
            (6, 2, 128, 0),
            (0, 0, 0, 1),
        ],
        index_entries,
        f"{len(index_entries) - 1:02d}",
        labels,
    )
    return records


def _build_guide_index(toc_entries, toc_start):
    if not toc_entries:
        return []

    first_text_position = min(entry["position"] for entry in toc_entries)
    guide_entries = (
        ("other.start", "Start", first_text_position),
        ("text", "Text", first_text_position),
        ("toc", "Table of Contents", toc_start),
    )
    index_entries = []
    labels = []
    cnc_offset = 0
    for key, label, position in guide_entries:
        labels.append(label)
        encoded_key = key.encode("ascii")
        index_entries.append(
            bytes((len(encoded_key),))
            + encoded_key
            + b"\x03"
            + _encode_index_integer(cnc_offset)
            + _encode_index_integer(0)
            + _encode_index_integer(position - toc_start)
        )
        label_bytes = label.encode("utf-8")
        cnc_offset += len(_encode_index_integer(len(label_bytes))) + len(label_bytes)

    records, _ = _build_index_records(
        [(1, 1, 1, 0), (6, 2, 2, 0), (0, 0, 0, 1)],
        index_entries,
        "toc",
        labels,
    )
    return records


def _split_kf8_chunks(fragment, maximum_size=8192):
    chunks = []
    current = bytearray()

    def add_text_token(token):
        nonlocal current
        if len(token) <= maximum_size - len(current) and b"&" not in token:
            current.extend(token)
            return

        position = 0
        while position < len(token):
            if token[position] == ord("&"):
                entity_end = token.find(b";", position + 1, position + 17)
                if entity_end < 0:
                    raise Azw3ExportError("Malformed entity in rendered EPUB content.")
                atom_end = entity_end + 1
            else:
                first = token[position]
                if first < 0x80:
                    atom_end = position + 1
                elif first < 0xE0:
                    atom_end = position + 2
                elif first < 0xF0:
                    atom_end = position + 3
                else:
                    atom_end = position + 4
            atom = token[position:atom_end]
            if len(current) + len(atom) > maximum_size:
                chunks.append(bytes(current))
                current.clear()
            current.extend(atom)
            position = atom_end

    for match in re.finditer(rb"<[^>]*>|[^<]+", fragment):
        token = match.group()
        if token.startswith(b"<"):
            if len(token) > maximum_size:
                raise Azw3ExportError("An XHTML tag exceeds the KF8 chunk size limit.")
            if len(current) + len(token) > maximum_size:
                if current:
                    chunks.append(bytes(current))
                    current.clear()
            current.extend(token)
        else:
            add_text_token(token)

    if current:
        chunks.append(bytes(current))
    return chunks or [b""]


def _build_kf8_indexes(skeleton, fragment_chunks):
    chunk_ranges = []
    fragment_length = 0
    for chunk in fragment_chunks:
        chunk_ranges.append((fragment_length, len(chunk)))
        fragment_length += len(chunk)
    insert_at = len(skeleton) - len(b"</body></html>")
    label = "SKEL0000000000"
    skel_entry = (
        bytes((len(label),))
        + label.encode("ascii")
        + b"\x0a"
        + _encode_index_integer(len(fragment_chunks))
        + _encode_index_integer(len(fragment_chunks))
        + _encode_index_integer(0)
        + _encode_index_integer(len(skeleton))
        + _encode_index_integer(0)
        + _encode_index_integer(len(skeleton))
    )
    skel_records, _ = _build_index_records(
        [(1, 1, 3, 0), (6, 2, 12, 0), (0, 0, 0, 1)],
        [skel_entry],
        label,
    )

    cncx_text = "P-//*[@aid='0000']"
    chunk_entries = []
    for sequence, (start, length) in enumerate(chunk_ranges):
        insert_position = insert_at + start
        chunk_label = f"{insert_position:010d}"
        chunk_entries.append(
            bytes((len(chunk_label),))
            + chunk_label.encode("ascii")
            + b"\x0f"
            + _encode_index_integer(0)
            + _encode_index_integer(0)
            + _encode_index_integer(sequence)
            + _encode_index_integer(start)
            + _encode_index_integer(length)
        )
    chunk_records, _ = _build_index_records(
        [(2, 1, 1, 0), (3, 1, 2, 0), (4, 1, 4, 0), (6, 2, 8, 0), (0, 0, 0, 1)],
        chunk_entries,
        f"{insert_at + chunk_ranges[-1][0]:010d}",
        [cncx_text],
    )
    return (
        chunk_records,
        skel_records,
        len(skeleton),
        fragment_length,
        insert_at,
        chunk_ranges,
    )


def _pdb_record(title, records):
    encoded_title = title.encode("ascii", "ignore")[:31]
    header = bytearray(78)
    header[: len(encoded_title)] = encoded_title
    palm_time = max(0, int(time.time()) + 2082844800)
    struct.pack_into(">I", header, 36, palm_time)
    struct.pack_into(">I", header, 40, palm_time)
    header[60:68] = b"BOOKMOBI"
    struct.pack_into(">I", header, 68, 0)
    struct.pack_into(">H", header, 76, len(records))

    offset = 78 + 8 * len(records) + 2
    record_table = bytearray()
    for index, record in enumerate(records):
        record_table.extend(_u32(offset))
        record_table.extend(
            bytes((0, (index >> 16) & 0xFF, (index >> 8) & 0xFF, index & 0xFF))
        )
        offset += len(record)

    return bytes(header) + bytes(record_table) + b"\x00\x00" + b"".join(records)


def _palmdoc_compress(data):
    """Compress one text record using the PalmDOC byte encoding."""
    output = bytearray()
    positions = defaultdict(list)
    position = 0

    def add_positions(start, end):
        for index in range(start, end):
            if index + 3 <= len(data):
                key = (data[index] << 16) | (data[index + 1] << 8) | data[index + 2]
                matches = positions[key]
                matches.append(index)

    def best_match(index):
        if index + 3 > len(data):
            return 0, 0

        key = (data[index] << 16) | (data[index + 1] << 8) | data[index + 2]
        matches = positions.get(key)
        if not matches:
            return 0, 0

        best_length = 0
        best_distance = 0
        maximum_length = min(10, len(data) - index)
        for previous in reversed(matches):
            distance = index - previous
            if distance > 2047:
                break
            length = 3
            while (
                length < maximum_length
                and data[index + length] == data[index + length - distance]
            ):
                length += 1
            if length > best_length:
                best_length = length
                best_distance = distance
                if length == maximum_length:
                    break
        return best_length, best_distance

    while position < len(data):
        match_length, distance = best_match(position)
        if match_length >= 3:
            encoded_match = 0x8000 | (distance << 3) | (match_length - 3)
            output.extend((encoded_match >> 8, encoded_match & 0xFF))
            start = position
            position += match_length
            add_positions(start, position)
            continue

        if (
            data[position] == 0x20
            and position + 1 < len(data)
            and 0x40 <= data[position + 1] <= 0x7F
        ):
            output.append(data[position + 1] | 0x80)
            start = position
            position += 2
            add_positions(start, position)
            continue

        start = position
        position += 1
        while position < len(data) and position - start < 8:
            if best_match(position)[0] >= 3:
                break
            if (
                data[position] == 0x20
                and position + 1 < len(data)
                and 0x40 <= data[position + 1] <= 0x7F
            ):
                break
            position += 1
        literal_length = position - start
        output.append(literal_length)
        output.extend(data[start:position])
        add_positions(start, position)

    return bytes(output)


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


def write_azw3(epub_path):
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
    ) = _parse_epub(epub_path)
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
        output_path.write_bytes(_pdb_record(title, records))
    except OSError as error:
        raise Azw3ExportError(f"Could not write AZW3 output: {error}") from error
    return output_path
