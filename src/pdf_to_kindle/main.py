# Licensed under GNU AGPL-3.0-only. See LICENSE.
"""Command line entry point for the converter."""

import sys
from pathlib import Path

from .converter import convert_pdf, create_book_output_directory


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if args:
        pdf_path = Path(args[0])
    else:
        pdf_path = Path(input("Enter PDF filename: ").strip())
    output_root = Path(args[1]) if len(args) > 1 else Path.cwd() / "output"

    def report(percent, message):
        print(f"\r{percent:3d}% {message}", end="", flush=True)

    try:
        book_output = create_book_output_directory(pdf_path, output_root)
        result = convert_pdf(
            pdf_path,
            book_output,
            create_epub=True,
            create_azw3=True,
            progress_callback=report,
        )
    except Exception as error:
        print(f"\nCould not convert: {error}")
        return 1

    print()
    for name, path in result["paths"].items():
        print(f"{name} saved to {path}")
    print(f"Pages: {result['page_count']}. OCR pages: {result['ocr_pages']}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
