# Licensed under GNU AGPL-3.0-only. See LICENSE.
"""Conversion pipeline shared by the command line and desktop app."""

import re
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

from .azw3_validation import validate_azw3
from .azw3_writer import write_azw3
from .epub_writer import write_epub
from .extraction import extract_pdf, get_document_language
from .ocr import ensure_available
from .paths import unique_output_path
from .structure import analyze_structure


class ConversionCancelled(Exception):
    """Raised when a conversion is stopped by the user."""


def _safe_book_name(name):
    name = re.sub(r"^_?OceanofPDF\.com[_\s]*", "", name, flags=re.IGNORECASE)
    name = re.sub(r"_+-_+", " - ", name)
    name = name.replace("_", " ")
    name = re.sub(r"\s+", " ", name).strip().rstrip(".")
    invalid_characters = '<>:"/\\|?*'
    folder_name = (
        "".join(
            "_" if ord(character) < 32 or character in invalid_characters else character
            for character in name
        )
        .strip()
        .rstrip(".")[:120]
        .strip()
        .rstrip(".")
    )
    folder_name = folder_name or "book"
    reserved_device_names = {"CON", "PRN", "AUX", "NUL"}
    reserved_device_names.update(f"COM{number}" for number in range(1, 10))
    reserved_device_names.update(f"LPT{number}" for number in range(1, 10))
    if folder_name.upper() in reserved_device_names:
        folder_name = f"_{folder_name}"
    return folder_name


def create_book_output_directory(pdf_path, output_root, reserved_names=None):
    """Create a unique, filesystem-safe output folder for one PDF."""
    output_root = Path(output_root)
    output_root.mkdir(parents=True, exist_ok=True)
    folder_name = _safe_book_name(Path(pdf_path).stem)

    if reserved_names is None:
        reserved_names = set()

    candidate_name = folder_name
    version = 2
    while (
        candidate_name.casefold() in reserved_names
        or (output_root / candidate_name).exists()
    ):
        candidate_name = f"{folder_name}_{version}"
        version += 1

    reserved_names.add(candidate_name.casefold())
    output_directory = output_root / candidate_name
    output_directory.mkdir()
    return output_directory


def convert_pdf(
    pdf_path,
    output_directory,
    create_epub=True,
    create_azw3=True,
    progress_callback=None,
    ocr=False,
    cancel_event=None,
):
    """Convert a PDF to the selected formats and return the generated paths."""
    pdf_path = Path(pdf_path)
    output_directory = Path(output_directory)
    if not pdf_path.is_file():
        raise FileNotFoundError(f"PDF file not found: {pdf_path}")
    if not create_epub and not create_azw3:
        raise ValueError("Choose EPUB, AZW3, or both as the output format.")
    if ocr:
        ensure_available()

    output_directory.mkdir(parents=True, exist_ok=True)
    output_stem = _safe_book_name(pdf_path.stem)

    def report(percent, message):
        if cancel_event is not None and cancel_event.is_set():
            raise ConversionCancelled()
        if progress_callback:
            progress_callback(percent, message)

    report(0, "Opening PDF…")
    stats = {"ocr_pages": 0}
    ocr_note = " (OCR)" if ocr else ""
    document, extracted_blocks, extraction_time = extract_pdf(
        pdf_path,
        progress_callback=lambda page, total: report(
            5 + int(65 * page / total),
            f"Reading PDF: page {page} of {total}{ocr_note}",
        ),
        ocr=ocr,
        stats=stats,
    )
    try:
        report(72, "Organising chapters and stanzas…")
        structure = analyze_structure(extracted_blocks, document)
        page_count = len(document)
        metadata = document.metadata or {}
        title = metadata.get("title") or pdf_path.stem
        creator = metadata.get("author") or ""
        language = get_document_language(document)
    finally:
        document.close()

    generated_paths = {}
    epub_path = None
    epub_content = None
    if create_epub:
        epub_path = unique_output_path(output_directory, output_stem, ".epub")
        report(78, "Creating EPUB…")
        epub_path, epub_content = write_epub(
            structure, title, creator, epub_path, language=language, collect=True
        )
        generated_paths["EPUB"] = epub_path

    if create_azw3:
        report(88, "Creating AZW3…")
        if epub_path is not None:
            azw3_path = write_azw3(epub_path, content=epub_content)
        else:
            with TemporaryDirectory() as temporary_directory:
                temporary_epub = Path(temporary_directory) / f"{output_stem}.epub"
                temporary_epub, epub_content = write_epub(
                    structure,
                    title,
                    creator,
                    temporary_epub,
                    language=language,
                    collect=True,
                )
                temporary_azw3 = write_azw3(temporary_epub, content=epub_content)
                validation = validate_azw3(temporary_azw3)
                if not validation.valid:
                    raise ValueError(
                        "AZW3 validation failed: " + "; ".join(validation.errors)
                    )
                azw3_path = unique_output_path(output_directory, output_stem, ".azw3")
                copyfile(temporary_azw3, azw3_path)

        validation = validate_azw3(azw3_path)
        if not validation.valid:
            raise ValueError("AZW3 validation failed: " + "; ".join(validation.errors))
        generated_paths["AZW3"] = azw3_path

    report(100, "Conversion complete")
    return {
        "paths": generated_paths,
        "page_count": page_count,
        "block_count": len(extracted_blocks),
        "extraction_time": extraction_time,
        "ocr_pages": stats.get("ocr_pages", 0),
        "image_warnings": list(stats.get("image_warnings", [])),
    }
