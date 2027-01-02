# Licensed under GNU AGPL-3.0-only. See LICENSE.
"""Record, index and compression builders for AZW3 output."""

import re
import struct
import time
from collections import defaultdict
from io import BytesIO

from .azw3_errors import Azw3ExportError


def _u16(value):
    return struct.pack(">H", value)


def _u32(value):
    return struct.pack(">I", value)


def _exth_record(record_type, value):
    if isinstance(value, str):
        value = value.encode("utf-8")
    return _u32(record_type) + _u32(len(value) + 8) + value


def _base32_resource(number):
    alphabet = "0123456789abcdefghijklmnopqrstuv"
    encoded = ""
    while number:
        number, digit = divmod(number, 32)
        encoded = alphabet[digit] + encoded
    return encoded.rjust(4, "0")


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


def _write_pdb_record(stream, title, records):
    """Write a complete Palm database to a binary stream, one record at a time."""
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

    stream.write(header)
    stream.write(record_table)
    stream.write(b"\x00\x00")
    for record in records:
        stream.write(record)


def _pdb_record(title, records):
    buffer = BytesIO()
    _write_pdb_record(buffer, title, records)
    return buffer.getvalue()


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
