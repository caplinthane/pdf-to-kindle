"""Tests for AZW3 validation error paths."""

from pdf_to_kindle.azw3_validation import validate_azw3


class TestValidateAzw3:
    def test_missing_file(self, tmp_path):
        report = validate_azw3(tmp_path / "missing.azw3")
        assert not report.valid
        assert any("cannot read" in error for error in report.errors)

    def test_too_short(self, tmp_path):
        path = tmp_path / "short.azw3"
        path.write_bytes(b"0" * 10)
        report = validate_azw3(path)
        assert not report.valid
        assert any("shorter" in error for error in report.errors)

    def test_wrong_palm_type(self, tmp_path):
        path = tmp_path / "wrong.azw3"
        data = bytearray(78)
        data[60:68] = b"NOTBOOK!"
        path.write_bytes(bytes(data))
        report = validate_azw3(path)
        assert not report.valid
        assert any("BOOKMOBI" in error for error in report.errors)

    def test_too_few_records(self, tmp_path):
        path = tmp_path / "empty.azw3"
        data = bytearray(78)
        data[60:68] = b"BOOKMOBI"
        data[76:78] = (1).to_bytes(2, "big")
        path.write_bytes(bytes(data))
        report = validate_azw3(path)
        assert not report.valid
        assert any("fewer than two records" in error for error in report.errors)
