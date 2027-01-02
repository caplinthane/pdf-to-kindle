# Licensed under GNU AGPL-3.0-only. See LICENSE.
"""Measure conversion time on sample PDFs.

Run with one or more PDF paths, or with no paths to build test PDFs:
    python tools/benchmark.py [file.pdf ...]
"""

import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import pymupdf

from pdf_to_kindle.converter import convert_pdf


def make_sample_pdf(path, page_count=60):
    document = pymupdf.open()
    for page_number in range(page_count):
        page = document.new_page()
        page.insert_text((72, 72), f"Chapter {page_number + 1}", fontsize=18)
        body = (
            "The rain moved over the valley in long grey lines. "
            "Mara watched from the window and counted the seconds between thunder. "
        )
        for line in range(18):
            page.insert_text((72, 110 + line * 14), body, fontsize=10)
    document.save(path)
    document.close()
    return path


def benchmark_pdf(pdf_path, output_root):
    start = time.perf_counter()
    result = convert_pdf(pdf_path, output_root, create_epub=True, create_azw3=True)
    elapsed = time.perf_counter() - start
    return elapsed, result


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    with TemporaryDirectory() as temporary_directory:
        temporary = Path(temporary_directory)
        if args:
            pdf_paths = [Path(arg) for arg in args]
        else:
            pdf_paths = [
                make_sample_pdf(temporary / "sample-60-pages.pdf", 60),
                make_sample_pdf(temporary / "sample-200-pages.pdf", 200),
            ]
        failures = 0
        for index, pdf_path in enumerate(pdf_paths):
            try:
                elapsed, result = benchmark_pdf(pdf_path, temporary / f"out-{index}")
            except Exception as error:
                failures += 1
                print(f"FAIL {pdf_path.name}: {error}")
                continue
            print(
                f"{pdf_path.name}: {result['page_count']} pages, "
                f"{elapsed:.2f} s, "
                f"extraction {result['extraction_time']:.2f} s"
            )
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
