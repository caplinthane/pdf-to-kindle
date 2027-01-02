"""Round-trip checks between the AZW3 writer and the validator."""

import struct

import pymupdf

from pdf_to_kindle.azw3_validation import validate_azw3
from pdf_to_kindle.converter import convert_pdf


def _convert_sample(tmp_path):
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), "Chapter One", fontsize=18)
    page.insert_text((72, 110), "Body text for the sample book.", fontsize=11)
    pdf_path = tmp_path / "book.pdf"
    document.save(pdf_path)
    document.close()
    result = convert_pdf(
        pdf_path, tmp_path / "out", create_epub=False, create_azw3=True
    )
    return result["paths"]["AZW3"]


def test_validator_accepts_writer_output(tmp_path):
    azw3_path = _convert_sample(tmp_path)
    report = validate_azw3(azw3_path)
    assert report.valid, report.errors
    assert report.warnings == []


def test_validator_rejects_wrong_version(tmp_path):
    azw3_path = _convert_sample(tmp_path)
    data = bytearray(azw3_path.read_bytes())
    record_count = struct.unpack_from(">H", data, 76)[0]
    record0_offset = struct.unpack_from(">I", data, 78)[0]
    struct.pack_into(">I", data, record0_offset + 36, 7)
    broken = tmp_path / "broken-version.azw3"
    broken.write_bytes(bytes(data))
    report = validate_azw3(broken)
    assert not report.valid
    assert any("version" in error for error in report.errors)
    assert record_count >= 2


def test_validator_rejects_missing_index_pointer(tmp_path):
    azw3_path = _convert_sample(tmp_path)
    data = bytearray(azw3_path.read_bytes())
    record0_offset = struct.unpack_from(">I", data, 78)[0]
    struct.pack_into(">I", data, record0_offset + 248, 0xFFFFFFFF)
    broken = tmp_path / "broken-index.azw3"
    broken.write_bytes(bytes(data))
    report = validate_azw3(broken)
    assert not report.valid
    assert any("fragment" in error for error in report.errors)
