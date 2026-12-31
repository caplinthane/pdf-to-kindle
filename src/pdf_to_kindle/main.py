"""Command line entry point and shared exports for the converter."""

import sys
from pathlib import Path

from .azw3_validation import validate_azw3
from .azw3_writer import Azw3ExportError, write_azw3
from .epub_writer import default_epub_path, write_epub
from .extraction import PdfOpenError, extract_pdf
from .heuristics import (
    classify_block,
    detect_canto_headings,
    detect_fiction_chapter_headings,
    is_valid_roman_numeral,
    normalise_canto_numeral,
    reconstruct_visual_lines,
    roman_numeral_to_int,
    segment_stanzas,
)
from .structure import analyze_structure

__all__ = [
    "analyze_structure",
    "classify_block",
    "detect_canto_headings",
    "detect_fiction_chapter_headings",
    "extract_pdf",
    "is_valid_roman_numeral",
    "normalise_canto_numeral",
    "reconstruct_visual_lines",
    "roman_numeral_to_int",
    "segment_stanzas",
]


def main():
    filename = input("Enter PDF filename: ")
    try:
        document, extracted_blocks, extraction_time = extract_pdf(filename)
    except (PdfOpenError, FileNotFoundError) as error:
        print(f"Could not convert: {error}")
        return 1
    structure = analyze_structure(extracted_blocks, document)
    metadata = document.metadata or {}
    title = metadata.get("title") or Path(filename).stem
    creator = metadata.get("author") or ""
    epub_path = default_epub_path(filename)
    write_epub(structure, title, creator, epub_path)

    print(f"\nExtracted {len(extracted_blocks)} blocks from {len(document)} pages.")
    print(
        f"Organised {len(structure['chapters'])} chapters and "
        f"{len(structure['cantos'])} Cantos."
    )
    stanza_count = sum(
        len(stanzas) for stanzas in structure["stanzas_by_canto"].values()
    )
    image_count = sum(
        block["category"] == "image" for block in structure["content_blocks"]
    )
    print(f"Detected {stanza_count} stanzas.")
    print(f"Included {image_count} images.")
    print(f"PDF extraction completed in {extraction_time:.2f} seconds.")
    print(f"EPUB saved to {epub_path}.")
    document.close()

    try:
        azw3_path = write_azw3(epub_path)
    except Azw3ExportError as error:
        print(f"AZW3 export failed: {error}")
        return 1

    validation = validate_azw3(azw3_path)
    if not validation.valid:
        print(f"AZW3 validation failed for {azw3_path}:")
        for error in validation.errors:
            print(f"  {error}")
        return 1

    print(
        f"AZW3 structure checked: {validation.record_count} records, "
        f"{validation.text_record_count} text records."
    )
    print(f"AZW3 saved to {azw3_path}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
