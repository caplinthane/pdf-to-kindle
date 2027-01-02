# Licensed under GNU AGPL-3.0-only. See LICENSE.
"""Structural checks for unencrypted AZW3/KF8 files."""

import argparse
import codecs
import re
from dataclasses import dataclass, field
from pathlib import Path

_XML_PREFIX_RE = re.compile(r"</?[A-Za-z][\w.-]*:[A-Za-z]")


@dataclass
class ValidationReport:
    path: Path
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    record_count: int | None = None
    text_record_count: int | None = None

    @property
    def valid(self):
        return not self.errors


def _uint(data, offset, size):
    if offset < 0 or offset + size > len(data):
        raise ValueError("field extends past the end of the record")
    return int.from_bytes(data[offset : offset + size], "big")


def _decompress_palmdoc(data):
    decoded = bytearray()
    position = 0

    while position < len(data):
        value = data[position]
        position += 1

        if value == 0 or 9 <= value <= 0x7F:
            decoded.append(value)
        elif 1 <= value <= 8:
            end = position + value
            if end > len(data):
                raise ValueError("literal run extends past the text record")
            decoded.extend(data[position:end])
            position = end
        elif value <= 0xBF:
            if position >= len(data):
                raise ValueError("back-reference is missing its second byte")
            pair = (value << 8) | data[position]
            position += 1
            distance = (pair >> 3) & 0x7FF
            length = (pair & 0x07) + 3
            if distance == 0 or distance > len(decoded):
                raise ValueError("back-reference points before the text record")
            for _ in range(length):
                decoded.append(decoded[-distance])
        else:
            decoded.extend((0x20, value ^ 0x80))

    return bytes(decoded)


def _strip_text_record_trailers(record, flags):
    trailing_size = 0
    for bit in range(1, 16):
        if not flags & (1 << bit):
            continue
        end = len(record) - trailing_size
        value = 0
        shift = 0
        while end > 0 and shift < 35:
            byte = record[end - 1]
            end -= 1
            value |= (byte & 0x7F) << shift
            shift += 7
            if byte & 0x80:
                break
        else:
            raise ValueError("text-record trailer has an invalid length")
        if value < shift // 7 or value > len(record) - trailing_size:
            raise ValueError("text-record trailer length is outside the record")
        trailing_size += value

    if flags & 1:
        indicator = len(record) - trailing_size - 1
        if indicator < 0:
            raise ValueError("multibyte overlap indicator is missing")
        trailing_size += (record[indicator] & 0x03) + 1

    if trailing_size > len(record):
        raise ValueError("text-record trailers extend before the record")
    return record[: len(record) - trailing_size]


def _validate_index(records, index, label, errors):
    if index == 0xFFFFFFFF:
        errors.append(f"MOBI header is missing the {label} index pointer")
        return
    if index >= len(records):
        errors.append(f"{label} index points outside the Palm database")
        return
    record = records[index]
    if len(record) < 192 or record[:4] != b"INDX":
        errors.append(f"{label} index record is missing a valid INDX header")
        return
    header_length = _uint(record, 4, 4)
    if header_length < 192 or header_length > len(record):
        errors.append(f"{label} INDX header length is invalid")
        return
    if _uint(record, 12, 4) != 0:
        errors.append(f"{label} INDX header record has an invalid record type")
    data_record_count = _uint(record, 24, 4)
    entry_count = _uint(record, 36, 4)
    idxt_offset = _uint(record, 20, 4)
    if data_record_count < 1 or entry_count < 1:
        errors.append(f"{label} INDX table has no data records")
        return
    if index + data_record_count >= len(records):
        errors.append(f"{label} INDX data record points outside the Palm database")
        return
    data_record = records[index + 1]
    if len(data_record) < 192 or data_record[:4] != b"INDX":
        errors.append(f"{label} INDX data record is missing")
        return
    if _uint(data_record, 12, 4) != 1:
        errors.append(f"{label} INDX data record has an invalid record type")

    if idxt_offset < header_length or idxt_offset + 4 > len(record):
        errors.append(f"{label} INDX IDXT pointer is outside its header record")
    elif record[idxt_offset : idxt_offset + 4] != b"IDXT":
        errors.append(f"{label} INDX header has no IDXT table at its declared offset")

    data_entry_count = _uint(data_record, 24, 4)
    data_idxt_offset = _uint(data_record, 20, 4)
    if data_entry_count != entry_count:
        errors.append(f"{label} INDX entry counts do not match")
    if (
        data_idxt_offset < _uint(data_record, 4, 4)
        or data_idxt_offset + 4 + data_entry_count * 2 > len(data_record)
        or data_record[data_idxt_offset : data_idxt_offset + 4] != b"IDXT"
    ):
        errors.append(f"{label} INDX data IDXT table is invalid")
        return

    entry_offsets = [
        _uint(data_record, data_idxt_offset + 4 + item * 2, 2)
        for item in range(data_entry_count)
    ]
    if entry_offsets != sorted(set(entry_offsets)) or any(
        offset < _uint(data_record, 4, 4) or offset >= data_idxt_offset
        for offset in entry_offsets
    ):
        errors.append(f"{label} INDX entry offsets are invalid")


def _check_text_records(
    records, text_count, extra_data_flags, record_size, text_length
):
    """Decode text records one at a time and return the error messages."""
    errors = []
    decoded_size = 0
    xml_tag_found = False
    text_tail = ""
    decoder = codecs.getincrementaldecoder("utf-8")()
    try:
        for record in records[1 : text_count + 1]:
            text_record = _strip_text_record_trailers(record, extra_data_flags)
            decoded = _decompress_palmdoc(text_record)
            if len(decoded) > record_size:
                raise ValueError("decoded text record exceeds the declared record size")
            decoded_size += len(decoded)
            text = decoder.decode(decoded)
            window_text = text_tail + text
            if not xml_tag_found and _XML_PREFIX_RE.search(window_text):
                xml_tag_found = True
            text_tail = window_text[-256:]
        decoder.decode(b"", final=True)
    except UnicodeDecodeError:
        errors.append("PalmDOC text records do not form valid UTF-8")
        return errors
    except ValueError as error:
        errors.append(f"PalmDOC text record is malformed: {error}")
        return errors
    if decoded_size != text_length:
        errors.append("PalmDOC decoded text length does not match the MOBI header")
    if xml_tag_found:
        errors.append("KF8 text contains XML-prefixed tags that Kindle HTML cannot use")
    return errors


def validate_azw3(path):
    """Check the PalmDB and KF8 record structure of an AZW3 file."""
    path = Path(path)
    report = ValidationReport(path=path)
    try:
        data = path.read_bytes()
    except OSError as error:
        report.errors.append(f"cannot read file: {error}")
        return report

    if len(data) < 78:
        report.errors.append("file is shorter than a Palm database header")
        return report
    if data[60:68] != b"BOOKMOBI":
        report.errors.append("Palm database type is not BOOKMOBI")
        return report

    record_count = _uint(data, 76, 2)
    report.record_count = record_count
    table_end = 78 + record_count * 8 + 2
    if record_count < 2:
        report.errors.append("Palm database has fewer than two records")
        return report
    if table_end > len(data):
        report.errors.append("Palm database record table is truncated")
        return report

    offsets = [_uint(data, 78 + index * 8, 4) for index in range(record_count)]
    if any(offset < table_end or offset >= len(data) for offset in offsets):
        report.errors.append("Palm database contains an invalid record offset")
        return report
    if offsets != sorted(set(offsets)):
        report.errors.append("Palm database record offsets are not strictly increasing")
        return report

    ends = offsets[1:] + [len(data)]
    view = memoryview(data)
    records = [view[start:end] for start, end in zip(offsets, ends)]
    record0 = records[0]
    if len(record0) < 16 + 264 or record0[16:20] != b"MOBI":
        report.errors.append("record 0 is missing a complete KF8 MOBI header")
        return report

    compression = _uint(record0, 0, 2)
    text_length = _uint(record0, 4, 4)
    text_count = _uint(record0, 8, 2)
    record_size = _uint(record0, 10, 2)
    encryption = _uint(record0, 12, 2)
    report.text_record_count = text_count
    if compression not in (1, 2):
        report.errors.append(f"unsupported PalmDOC compression value: {compression}")
    if encryption != 0:
        report.errors.append("encrypted AZW3 files cannot be checked")
    if text_length == 0:
        report.errors.append("book has no text content")
    if text_count == 0 or text_count + 1 > record_count:
        report.errors.append("PalmDOC text record count is invalid")
    if record_size == 0:
        report.errors.append("PalmDOC text record size is zero")
    elif record_size != 4096:
        report.warnings.append(
            f"PalmDOC text record size is {record_size}, expected 4096"
        )
    if any(not records[index] for index in range(1, min(text_count + 1, record_count))):
        report.errors.append("one or more PalmDOC text records are empty")
    elif compression == 1 and text_count + 1 <= record_count:
        uncompressed_size = sum(len(record) for record in records[1 : text_count + 1])
        if uncompressed_size != text_length:
            report.errors.append(
                "uncompressed text length does not match the PalmDOC header"
            )

    extra_data_flags = _uint(record0, 240, 4)
    if extra_data_flags & ~0x07:
        report.errors.append(
            "MOBI extra text-record flags contain unsupported bits: "
            f"0x{extra_data_flags:08x}"
        )
    elif compression == 2 and text_count + 1 <= record_count:
        report.errors.extend(
            _check_text_records(
                records, text_count, extra_data_flags, record_size, text_length
            )
        )

    for offset, expected in (
        (224, 0xFFFFFFFF),
        (228, 0),
        (232, 0xFFFFFFFF),
        (236, 0xFFFFFFFF),
        (264, 0xFFFFFFFF),
        (268, 0),
        (272, 0xFFFFFFFF),
        (276, 0),
    ):
        actual = _uint(record0, offset, 4)
        if actual != expected:
            report.errors.append(
                f"MOBI reserved field at record-0 offset {offset} is "
                f"0x{actual:08x}, expected 0x{expected:08x}"
            )

    mobi_length = _uint(record0, 20, 4)
    version = _uint(record0, 36, 4)
    if mobi_length < 264 or 16 + mobi_length > len(record0):
        report.errors.append("MOBI header length is invalid for KF8")
    if version != 8:
        report.errors.append(f"MOBI file version is {version}, expected KF8 version 8")

    full_name_offset = _uint(record0, 84, 4)
    full_name_length = _uint(record0, 88, 4)
    if full_name_offset % 4:
        report.errors.append(
            "MOBI full-name offset is not aligned to a 4-byte boundary"
        )
    if full_name_offset + full_name_length > len(record0):
        report.errors.append("MOBI full-name range extends past record 0")
    elif full_name_length:
        try:
            bytes(
                record0[full_name_offset : full_name_offset + full_name_length]
            ).decode("utf-8")
        except UnicodeDecodeError:
            report.errors.append("MOBI full name is not valid UTF-8")

    first_non_text = _uint(record0, 80, 4)
    if first_non_text < text_count + 1 or first_non_text >= record_count:
        report.errors.append("first non-text record index is invalid")

    mobi = record0[16 : 16 + min(mobi_length, len(record0) - 16)]
    if len(mobi) >= 200:
        fdst_index = _uint(record0, 192, 4)
        fcis_index = _uint(record0, 200, 4)
        flis_index = _uint(record0, 208, 4)
        fdst_count = _uint(record0, 196, 4)
        fcis_count = _uint(record0, 204, 4)
        flis_count = _uint(record0, 212, 4)
        for label, index, count, marker in (
            ("FDST", fdst_index, fdst_count, b"FDST"),
            ("FCIS", fcis_index, fcis_count, b"FCIS"),
            ("FLIS", flis_index, flis_count, b"FLIS"),
        ):
            if count < 1:
                report.errors.append(f"MOBI header declares no {label} records")
            elif index >= record_count or records[index][:4] != marker:
                report.errors.append(f"{label} record pointer is invalid")

        if fdst_index < record_count and records[fdst_index][:4] == b"FDST":
            fdst = records[fdst_index]
            flow_count = _uint(fdst, 8, 4) if len(fdst) >= 12 else 0
            if flow_count < 1 or 12 + flow_count * 8 > len(fdst):
                report.errors.append("FDST flow table is truncated or empty")
            else:
                ranges = [
                    (_uint(fdst, 12 + i * 8, 4), _uint(fdst, 16 + i * 8, 4))
                    for i in range(flow_count)
                ]
                if ranges[0][0] != 0 or ranges[-1][1] > text_length:
                    report.errors.append("FDST flow ranges exceed the text stream")
                if any(start > end for start, end in ranges):
                    report.errors.append("FDST contains a reversed flow range")
                if fdst_count != flow_count:
                    report.errors.append(
                        "FDST flow count does not match the MOBI header"
                    )
                if any(
                    ranges[index][1] != ranges[index + 1][0]
                    for index in range(len(ranges) - 1)
                ):
                    report.errors.append("FDST flow ranges are not contiguous")
                if ranges[-1][1] != text_length:
                    report.errors.append(
                        "FDST flows do not cover the complete text stream"
                    )

    if len(mobi) >= 248:
        fragment_index = _uint(record0, 248, 4)
        skeleton_index = _uint(record0, 252, 4)
        _validate_index(records, fragment_index, "fragment", report.errors)
        _validate_index(records, skeleton_index, "skeleton", report.errors)
    else:
        report.errors.append("MOBI header is too short to contain KF8 indexes")

    for label, offset in (("NCX", 244), ("guide", 260)):
        index = _uint(record0, offset, 4)
        if index == 0xFFFFFFFF:
            continue
        if index >= record_count or records[index][:4] != b"INDX":
            report.errors.append(f"{label} index pointer is invalid")
        else:
            _validate_index(records, index, label, report.errors)

    exth_flags = _uint(record0, 128, 4)
    if exth_flags & 0x40:
        exth_start = 16 + mobi_length
        if (
            exth_start + 12 > len(record0)
            or record0[exth_start : exth_start + 4] != b"EXTH"
        ):
            report.errors.append(
                "MOBI header advertises EXTH metadata, but EXTH is missing"
            )
        else:
            exth_length = _uint(record0, exth_start + 4, 4)
            if exth_length < 12 or exth_start + exth_length > len(record0):
                report.errors.append("EXTH metadata length is invalid")
            else:
                entry_count = _uint(record0, exth_start + 8, 4)
                entry_offset = exth_start + 12
                exth_end = exth_start + exth_length
                for _ in range(entry_count):
                    if entry_offset + 8 > exth_end:
                        report.errors.append("EXTH record table is truncated")
                        break
                    entry_length = _uint(record0, entry_offset + 4, 4)
                    if entry_length < 8 or entry_offset + entry_length > exth_end:
                        report.errors.append("EXTH record length is invalid")
                        break
                    entry_offset += entry_length

    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description="Check AZW3/KF8 file structure.")
    parser.add_argument("files", nargs="+", type=Path, help="AZW3 files to check")
    args = parser.parse_args(argv)

    all_valid = True
    for path in args.files:
        report = validate_azw3(path)
        if report.valid:
            print(
                f"PASS {path}: KF8, {report.record_count} records, "
                f"{report.text_record_count} text records"
            )
        else:
            all_valid = False
            print(f"FAIL {path}")
            for error in report.errors:
                print(f"  {error}")
        for warning in report.warnings:
            print(f"  WARNING {warning}")

    return 0 if all_valid else 1


if __name__ == "__main__":
    raise SystemExit(main())
