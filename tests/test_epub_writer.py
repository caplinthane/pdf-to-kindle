"""Tests for EPUB archive generation."""

import xml.etree.ElementTree as ET
from zipfile import ZIP_STORED, ZipFile

import pytest

from pdf_to_kindle.epub_writer import write_epub


def _block(page, text):
    return {"page": page, "text": text, "lines": [text], "category": "body"}


def _structure_with_outline():
    return {
        "content_blocks": [
            _block(1, "Front text"),
            _block(2, "First chapter text"),
            _block(4, "Second chapter text"),
        ],
        "outline_sections": [
            {"title": "One", "page": 2, "level": 1},
            {"title": "Two", "page": 4, "level": 1},
        ],
        "chapters": [],
        "cantos": [],
    }


def _read_epub(tmp_path, structure):
    output = tmp_path / "book.epub"
    write_epub(output and structure if False else structure, "Book Title", "Author", output)
    archive = ZipFile(output)
    return archive, {name: archive.read(name) for name in archive.namelist()}


class TestWriteEpub:
    def test_zip_basics_and_xml(self, tmp_path):
        archive, files = _read_epub(tmp_path, _structure_with_outline())
        names = archive.namelist()
        assert names[0] == "mimetype"
        assert archive.getinfo("mimetype").compress_type == ZIP_STORED
        for name in names:
            if name.endswith((".xhtml", ".opf", ".xml")):
                ET.fromstring(files[name])

    def test_one_xhtml_file_per_section(self, tmp_path):
        _, files = _read_epub(tmp_path, _structure_with_outline())
        section_files = sorted(n for n in files if "section-" in n)
        assert section_files == [
            "OEBPS/section-001.xhtml",
            "OEBPS/section-002.xhtml",
            "OEBPS/section-003.xhtml",
        ]
        assert b"Front text" in files["OEBPS/section-001.xhtml"]
        assert b"<h1>One</h1>" in files["OEBPS/section-002.xhtml"]
        assert b"<h1>Two</h1>" in files["OEBPS/section-003.xhtml"]

    def test_package_spine_lists_every_section(self, tmp_path):
        _, files = _read_epub(tmp_path, _structure_with_outline())
        package = ET.fromstring(files["OEBPS/package.opf"])
        spine = [e for e in package.iter() if e.tag.endswith("spine")][0]
        idrefs = [e.attrib["idref"] for e in spine]
        assert idrefs == ["section-001", "section-002", "section-003"]
        manifest = {
            e.attrib["id"]: e.attrib["href"]
            for e in package.iter()
            if e.tag.endswith("item")
        }
        assert manifest["section-001"] == "section-001.xhtml"

    def test_navigation_links_to_section_files(self, tmp_path):
        _, files = _read_epub(tmp_path, _structure_with_outline())
        nav = files["OEBPS/nav.xhtml"].decode()
        assert 'href="section-001.xhtml"' in nav
        assert 'href="section-003.xhtml"' in nav

    def test_empty_structure_raises(self, tmp_path):
        with pytest.raises(ValueError):
            write_epub({"content_blocks": []}, "T", "", tmp_path / "x.epub")
