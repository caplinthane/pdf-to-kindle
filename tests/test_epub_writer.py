"""Tests for EPUB archive generation."""

import xml.etree.ElementTree as ET
from zipfile import ZIP_STORED, ZipFile

import pytest

from pdf_to_kindle.epub_writer import MAX_SECTION_BYTES, _split_sections, write_epub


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
    write_epub(structure, "Book Title", "Author", output)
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


def _stanza_structure(*rows):
    return {
        "content_blocks": [],
        "chapters": [],
        "cantos": [
            {
                "number": "I",
                "heading": {"text": "Canto I"},
                "blocks": [],
                "stanzas": [
                    {
                        "rows": [
                            {
                                "page": 1,
                                "bbox": (72, 100 + index * 12, 300, 112 + index * 12),
                                "lines": [{"text": text}],
                            }
                            for index, text in enumerate(rows)
                        ]
                    }
                ],
            }
        ],
    }


class TestStanzaHyphenation:
    def test_joins_word_broken_at_line_end(self, tmp_path):
        _, files = _read_epub(
            tmp_path,
            _stanza_structure("the marvellous com-", "pelled to follow the tale"),
        )
        section = files["OEBPS/section-001.xhtml"].decode()
        assert "compelled to follow the tale" in section
        assert "com-<br />" not in section

    def test_keeps_hyphen_before_capital_or_dash(self, tmp_path):
        _, files = _read_epub(
            tmp_path,
            _stanza_structure("the Anglo-", "Saxon tale"),
        )
        section = files["OEBPS/section-001.xhtml"].decode()
        assert "Anglo-<br />Saxon tale" in section

    def test_ordinary_lines_are_not_joined(self, tmp_path):
        _, files = _read_epub(
            tmp_path,
            _stanza_structure("first line", "second line"),
        )
        section = files["OEBPS/section-001.xhtml"].decode()
        assert "first line<br />second line" in section


class TestIndexRendering:
    def test_index_block_keeps_one_entry_per_paragraph(self, tmp_path):
        structure = {
            "content_blocks": [
                {
                    "page": 1,
                    "text": "Alpha, 12\nBeta, 15\nGamma, 20",
                    "lines": ["Alpha, 12", "Beta, 15", "Gamma, 20"],
                    "category": "body",
                }
            ],
            "outline_sections": [],
            "chapters": [],
            "cantos": [],
        }
        _, files = _read_epub(tmp_path, structure)
        section = files["OEBPS/section-001.xhtml"].decode()
        assert '<p class="index-entry">Alpha, 12</p>' in section
        assert '<p class="index-entry">Beta, 15</p>' in section
        assert "Alpha, 12 Beta, 15" not in section


class TestSplitSections:
    def test_small_section_is_unchanged(self):
        sections = [("One", "<h1>One</h1>\n<p>short</p>")]
        assert _split_sections(sections, max_bytes=MAX_SECTION_BYTES) == sections

    def test_large_section_splits_on_element_lines(self):
        body = "<h1>Big</h1>\n" + "\n".join(f"<p>{'word ' * 20}</p>" for _ in range(10))
        parts = _split_sections([("Big", body)], max_bytes=200)
        assert len(parts) > 1
        titles = [title for title, _ in parts]
        assert titles[0] == f"Big (part 1 of {len(parts)})"
        assert titles[-1] == f"Big (part {len(parts)} of {len(parts)})"
        for _, part in parts:
            for line in part.split("\n"):
                assert line.startswith("<") and line.endswith(">")
        joined = "\n".join(part for _, part in parts)
        assert joined == body

    def test_epub_gets_one_file_per_part(self, tmp_path):
        body = "\n".join(f"<p>{'x' * 100}</p>" for _ in range(40))
        with pytest.MonkeyPatch.context() as patch:
            import pdf_to_kindle.epub_writer as module

            patch.setattr(module, "MAX_SECTION_BYTES", 500)
            _, files = _read_epub(
                tmp_path,
                {"content_blocks": [_block(1, body)], "chapters": [], "cantos": []},
            )
        section_files = sorted(n for n in files if "section-" in n)
        assert len(section_files) > 1
        nav = files["OEBPS/nav.xhtml"].decode()
        assert "(part 1 of " in nav
        for name in section_files:
            assert len(files[name]) < 2000
