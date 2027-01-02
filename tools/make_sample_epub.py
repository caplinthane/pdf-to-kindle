#!/usr/bin/env python3
# Licensed under GNU AGPL-3.0-only. See LICENSE.
"""Build a small sample EPUB with the converter, for EPUB validation in CI."""

import sys
import tempfile
from pathlib import Path

import pymupdf

from pdf_to_kindle.converter import convert_pdf


def make_sample_pdf(path):
    """Write a small two-page PDF with a title page and one chapter."""
    document = pymupdf.open()
    title_page = document.new_page()
    title_page.insert_text((72, 72), "Sample Book", fontsize=24)
    title_page.insert_text(
        (72, 140), "A short sample book used to check the EPUB output.", fontsize=11
    )
    chapter_page = document.new_page()
    chapter_page.insert_text((72, 72), "Chapter One", fontsize=24)
    for index in range(8):
        chapter_page.insert_text(
            (72, 130 + index * 16),
            f"Line {index} of the sample chapter with some words.",
            fontsize=11,
        )
    document.set_toc([[1, "Chapter One", 2]])
    document.save(path)
    document.close()


def main():
    directory = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("sample-output")
    with tempfile.TemporaryDirectory() as temporary:
        pdf = Path(temporary) / "sample.pdf"
        make_sample_pdf(pdf)
        info = convert_pdf(pdf, directory, create_epub=True, create_azw3=False)
        print(info["paths"]["EPUB"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
