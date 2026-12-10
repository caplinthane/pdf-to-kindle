"""AZW3 exporter for EPUBs produced by this project."""

from pathlib import Path
from hashlib import sha1
import posixpath
import struct
import time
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


def _exth_block(title, creator, cover_index=None):
    entries = []
    if creator:
        entries.append(_exth_record(100, creator))
    entries.append(_exth_record(112, "pdf-to-kindle"))
    entries.append(_exth_record(503, title))
    if cover_index is not None:
        entries.extend(
            (
                _exth_record(201, _u32(cover_index)),
                _exth_record(202, _u32(cover_index)),
                _exth_record(203, _u32(0)),
            )
        )
    body = _u32(len(entries)) + b"".join(entries)
    return b"EXTH" + _u32(len(body) + 8) + body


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
            raise Azw3ExportError("EPUB is missing a readable package document.") from error

        manifest = {}
        spine_ids = []
        title = Path(epub_path).stem
        creator = ""
        for item in package.iter():
            name = _local_name(item.tag)
            if name == "item" and "id" in item.attrib:
                manifest[item.attrib["id"]] = {
                    "href": _safe_member_name(rootfile, item.attrib["href"]),
                    "media_type": item.attrib.get("media-type", ""),
                    "properties": item.attrib.get("properties", "").split(),
                }
            elif name == "itemref" and item.attrib.get("linear", "yes") != "no":
                spine_ids.append(item.attrib.get("idref"))
            elif name == "title" and item.text:
                title = item.text.strip() or title
            elif name == "creator" and item.text:
                creator = item.text.strip()

        documents = []
        nav_item = next(
            (item for item in manifest.values() if "nav" in item["properties"]),
            None,
        )
        if nav_item:
            try:
                documents.append(
                    (nav_item["href"], ElementTree.fromstring(archive.read(nav_item["href"])))
                )
            except (KeyError, ElementTree.ParseError) as error:
                raise Azw3ExportError("Could not read the EPUB navigation document.") from error
        for item_id in spine_ids:
            item = manifest.get(item_id)
            if not item or item["media_type"] not in {
                "application/xhtml+xml", "text/html"
            }:
                continue
            try:
                documents.append((item["href"], ElementTree.fromstring(archive.read(item["href"]))))
            except (KeyError, ElementTree.ParseError) as error:
                raise Azw3ExportError(f"Could not read EPUB content {item['href']!r}.") from error

        if not documents:
            raise Azw3ExportError("EPUB has no readable XHTML in its spine.")

        stylesheets = []
        images = []
        for item in manifest.values():
            if item["media_type"] == "text/css":
                try:
                    stylesheets.append(archive.read(item["href"]).decode("utf-8"))
                except (KeyError, UnicodeDecodeError) as error:
                    raise Azw3ExportError("Could not read the EPUB stylesheet.") from error
            elif item["media_type"].startswith("image/"):
                try:
                    images.append(
                        (
                            item["href"],
                            archive.read(item["href"]),
                            "cover-image" in item["properties"],
                        )
                    )
                except KeyError as error:
                    raise Azw3ExportError(f"Missing EPUB image {item['href']!r}.") from error

    return title, creator, documents, "\n".join(stylesheets), images


def _base32_resource(number):
    alphabet = "0123456789abcdefghijklmnopqrstuv"
    encoded = ""
    while number:
        number, digit = divmod(number, 32)
        encoded = alphabet[digit] + encoded
    return encoded.rjust(4, "0")


def _render_content(documents, stylesheet, images):
    image_numbers = {href: index + 1 for index, (href, _, _) in enumerate(images)}
    body_parts = []

    for document_path, root in documents:
        body = next((node for node in root.iter() if _local_name(node.tag) == "body"), None)
        if body is None:
            continue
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
                            element.attrib[attribute] = (
                                "kindle:embed:" + _base32_resource(image_numbers[target])
                            )
                        elif target.endswith((".xhtml", ".html")) and separator:
                            element.attrib[attribute] = "#" + fragment
                    elif separator:
                        element.attrib[attribute] = "#" + fragment
            body_parts.append(ElementTree.tostring(node, encoding="unicode", method="html"))

    if not body_parts:
        raise Azw3ExportError("EPUB content has no body elements.")

    style = f"<style>{stylesheet}</style>" if stylesheet else ""
    skeleton = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml"><head>'
        '<meta charset="utf-8" />' + style + '</head><body aid="0000">'
        + ' '
        + "</body></html>"
    )
    return skeleton.encode("utf-8"), "\n".join(body_parts).encode("utf-8")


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
    return bytes(encoded)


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
    struct.pack_into(">I", header, 52, len(cnc_entries))
    struct.pack_into(">I", header, 180, 192)

    key_bytes = last_key.encode("ascii")
    geometry = _align4(bytes((len(key_bytes),)) + key_bytes + _u16(len(index_entries)))
    idxt_offset = 192 + len(tagx) + len(geometry)
    struct.pack_into(">I", header, 20, idxt_offset)
    header_record = bytes(header) + tagx + geometry + _align4(b"IDXT" + _u16(192 + len(tagx)))

    entry_blob = b"".join(index_entries)
    data_header = bytearray(192)
    data_header[:4] = b"INDX"
    struct.pack_into(">I", data_header, 4, 192)
    struct.pack_into(">I", data_header, 8, 0)
    struct.pack_into(">I", data_header, 24, len(index_entries))
    data_header[28:36] = b"\xFF" * 8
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


def _build_kf8_indexes(skeleton, fragment):
    fragment_start = len(skeleton)
    fragment_length = len(fragment)
    insert_at = len(skeleton) - len(b"</body></html>")
    label = "SKEL0000000000"
    skel_entry = (
        bytes((len(label),)) + label.encode("ascii") + b"\x03"
        + _encode_index_integer(1)
        + _encode_index_integer(0)
        + _encode_index_integer(len(skeleton))
    )
    skel_records, _ = _build_index_records(
        [(1, 1, 1, 0), (6, 2, 2, 0), (0, 0, 0, 1)],
        [skel_entry],
        label,
    )

    cncx_text = "P-//*[@aid='0000']"
    chunk_entry_label = f"{fragment_start:010d}"
    chunk_entry = (
        bytes((len(chunk_entry_label),)) + chunk_entry_label.encode("ascii") + b"\x0F"
        + _encode_index_integer(0)
        + _encode_index_integer(0)
        + _encode_index_integer(0)
        + _encode_index_integer(insert_at)
        + _encode_index_integer(fragment_length)
    )
    chunk_records, _ = _build_index_records(
        [(2, 1, 1, 0), (3, 1, 2, 0), (4, 1, 4, 0), (6, 2, 8, 0), (0, 0, 0, 1)],
        [chunk_entry],
        chunk_entry_label,
        [cncx_text],
    )
    return chunk_records, skel_records, fragment_start, fragment_length, insert_at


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
        record_table.extend(bytes((0, (index >> 16) & 0xFF, (index >> 8) & 0xFF, index & 0xFF)))
        offset += len(record)

    return bytes(header) + bytes(record_table) + b"\x00\x00" + b"".join(records)


def _build_records(title, creator, skeleton, fragment, images):
    content = skeleton + fragment
    record_size = 4096
    text_records = []
    start = 0
    while start < len(content):
        end = min(start + record_size, len(content))
        while end < len(content) and content[end] & 0xC0 == 0x80:
            end -= 1
        if end == start:
            raise Azw3ExportError("Could not split UTF-8 content into text records.")
        text_records.append(content[start:end])
        start = end
    if not text_records:
        text_records = [b""]

    text_padding = bytes((-sum(map(len, text_records))) % 4)
    has_padding_record = bool(text_padding)
    first_resource_record = 1 + len(text_records) + int(has_padding_record)
    resources = [data for _, data, _ in images]
    chunk_records, skeleton_records, _, _, _ = _build_kf8_indexes(skeleton, fragment)
    fragment_index = first_resource_record + len(resources)
    skeleton_index = fragment_index + len(chunk_records)
    fdst_record = skeleton_index + len(skeleton_records)
    flis_record = fdst_record + 1
    fcis_record = flis_record + 1
    cover_index = next(
        (index for index, (_, _, is_cover) in enumerate(images) if is_cover),
        None,
    )
    exth = _exth_block(title, creator, cover_index)
    title_bytes = title.encode("utf-8")
    title_offset = 16 + 264 + len(exth)

    palm_doc = bytearray(16)
    struct.pack_into(">H", palm_doc, 0, 1)
    struct.pack_into(">I", palm_doc, 4, len(content))
    struct.pack_into(">H", palm_doc, 8, len(text_records))
    struct.pack_into(">H", palm_doc, 10, record_size)

    mobi = bytearray(264)
    mobi[:4] = b"MOBI"
    struct.pack_into(">I", mobi, 4, len(mobi))
    struct.pack_into(">I", mobi, 8, 2)
    struct.pack_into(">I", mobi, 12, 65001)
    struct.pack_into(">I", mobi, 16, int.from_bytes(sha1(title.encode("utf-8")).digest()[:4], "big"))
    struct.pack_into(">I", mobi, 20, 8)
    for offset in range(24, 64, 4):
        struct.pack_into(">I", mobi, offset, 0xFFFFFFFF)
    struct.pack_into(">I", mobi, 64, first_resource_record)
    struct.pack_into(">I", mobi, 68, title_offset)
    struct.pack_into(">I", mobi, 72, len(title_bytes))
    struct.pack_into(">I", mobi, 76, 9)
    struct.pack_into(">I", mobi, 88, 8)
    struct.pack_into(">I", mobi, 92, first_resource_record if resources else 0xFFFFFFFF)
    struct.pack_into(">I", mobi, 112, 0x50)
    struct.pack_into(">I", mobi, 176, fdst_record)
    struct.pack_into(">I", mobi, 180, 1)
    struct.pack_into(">I", mobi, 184, fcis_record)
    struct.pack_into(">I", mobi, 188, 1)
    struct.pack_into(">I", mobi, 192, flis_record)
    struct.pack_into(">I", mobi, 196, 1)
    struct.pack_into(">I", mobi, 220, 0)
    struct.pack_into(">I", mobi, 224, 0xFFFFFFFF)
    struct.pack_into(">I", mobi, 228, fragment_index)
    struct.pack_into(">I", mobi, 232, skeleton_index)
    struct.pack_into(">I", mobi, 236, 0xFFFFFFFF)
    struct.pack_into(">I", mobi, 240, 0xFFFFFFFF)

    record_zero = bytes(palm_doc) + bytes(mobi) + exth + title_bytes + bytes(8192)
    fdst = b"FDST" + _u32(12) + _u32(1) + _u32(0) + _u32(len(content))
    flis = bytes.fromhex("464c4953000000080041000000000000ffffffff000100030000000300000001ffffffff")
    fcis = (
        b"FCIS" + _u32(20) + _u32(16) + _u32(2) + _u32(0) + _u32(len(content))
        + bytes.fromhex("00000000000000280000000000000028000000080001000100000000")
    )
    eof = bytes.fromhex("e98e0d0a")
    trailing = [text_padding] if has_padding_record else []
    return [
        record_zero,
        *text_records,
        *trailing,
        *resources,
        *chunk_records,
        *skeleton_records,
        fdst,
        flis,
        fcis,
        eof,
    ]


def write_azw3(epub_path):
    epub_path = Path(epub_path)
    if not epub_path.is_file():
        raise Azw3ExportError(f"EPUB file not found: {epub_path}")

    title, creator, documents, stylesheet, images = _parse_epub(epub_path)
    skeleton, fragment = _render_content(documents, stylesheet, images)
    records = _build_records(title, creator, skeleton, fragment, images)
    if len(records) > 0xFFFF:
        raise Azw3ExportError("EPUB is too large for the Palm database record limit.")

    output_path = default_azw3_path(epub_path)
    try:
        output_path.write_bytes(_pdb_record(title, records))
    except OSError as error:
        raise Azw3ExportError(f"Could not write AZW3 output: {error}") from error
    return output_path
