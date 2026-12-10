"""Structural checks for unencrypted AZW3/KF8 files."""

import argparse
from dataclasses import dataclass, field
from pathlib import Path
import struct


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
    data_record_count = _uint(record, 24, 4)
    if data_record_count < 1:
        errors.append(f"{label} INDX table has no data records")
        return
    if index + data_record_count >= len(records):
        errors.append(f"{label} INDX data record points outside the Palm database")
        return
    data_record = records[index + 1]
    if len(data_record) < 192 or data_record[:4] != b"INDX":
        errors.append(f"{label} INDX data record is missing")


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
    records = [data[start:end] for start, end in zip(offsets, ends)]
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
        report.warnings.append(f"PalmDOC text record size is {record_size}, expected 4096")
    if any(not records[index] for index in range(1, min(text_count + 1, record_count))):
        report.errors.append("one or more PalmDOC text records are empty")
    elif compression == 1 and text_count + 1 <= record_count:
        uncompressed_size = sum(len(record) for record in records[1 : text_count + 1])
        if uncompressed_size != text_length:
            report.errors.append("uncompressed text length does not match the PalmDOC header")

    mobi_length = _uint(record0, 20, 4)
    version = _uint(record0, 36, 4)
    if mobi_length < 264 or 16 + mobi_length > len(record0):
        report.errors.append("MOBI header length is invalid for KF8")
    if version != 8:
        report.errors.append(f"MOBI file version is {version}, expected KF8 version 8")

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

    if len(mobi) >= 240:
        fragment_index = _uint(record0, 244, 4)
        skeleton_index = _uint(record0, 248, 4)
        _validate_index(records, fragment_index, "fragment", report.errors)
        _validate_index(records, skeleton_index, "skeleton", report.errors)
    else:
        report.errors.append("MOBI header is too short to contain KF8 indexes")

    exth_flags = _uint(record0, 128, 4)
    if exth_flags & 0x40:
        exth_start = 16 + mobi_length
        if exth_start + 12 > len(record0) or record0[exth_start : exth_start + 4] != b"EXTH":
            report.errors.append("MOBI header advertises EXTH metadata, but EXTH is missing")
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
