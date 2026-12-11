"""Conversion pipeline shared by the command line and desktop app."""

from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

from .azw3_writer import write_azw3
from .azw3_validation import validate_azw3
from .epub_writer import write_epub
from .main import analyze_structure, extract_pdf


def _new_output_path(directory, stem, suffix):
    candidate = directory / f"{stem}{suffix}"
    if not candidate.exists():
        return candidate

    version = 2
    while True:
        candidate = directory / f"{stem}_{version}{suffix}"
        if not candidate.exists():
            return candidate
        version += 1


def convert_pdf(
    pdf_path,
    output_directory,
    create_epub=True,
    create_azw3=True,
    progress_callback=None,
):
    """Convert a PDF to the selected formats and return the generated paths."""
    pdf_path = Path(pdf_path)
    output_directory = Path(output_directory)
    if not pdf_path.is_file():
        raise FileNotFoundError(f"PDF file not found: {pdf_path}")
    if not create_epub and not create_azw3:
        raise ValueError("Choose EPUB, AZW3, or both as the output format.")

    output_directory.mkdir(parents=True, exist_ok=True)

    def report(percent, message):
        if progress_callback:
            progress_callback(percent, message)

    report(0, "Opening PDF…")
    document, extracted_blocks, extraction_time = extract_pdf(
        pdf_path,
        progress_callback=lambda page, total: report(
            5 + int(65 * page / total), f"Reading PDF: page {page} of {total}"
        ),
    )
    try:
        report(72, "Organising chapters and stanzas…")
        structure = analyze_structure(extracted_blocks, document)
        page_count = len(document)
        metadata = document.metadata or {}
        title = metadata.get("title") or pdf_path.stem
        creator = metadata.get("author") or ""
    finally:
        document.close()

    generated_paths = {}
    epub_path = None
    if create_epub:
        epub_path = _new_output_path(output_directory, pdf_path.stem, ".epub")
        report(78, "Creating EPUB…")
        write_epub(structure, title, creator, epub_path)
        generated_paths["EPUB"] = epub_path

    if create_azw3:
        report(88, "Creating AZW3…")
        if epub_path is not None:
            azw3_path = write_azw3(epub_path)
        else:
            with TemporaryDirectory() as temporary_directory:
                temporary_epub = Path(temporary_directory) / f"{pdf_path.stem}.epub"
                write_epub(structure, title, creator, temporary_epub)
                temporary_azw3 = write_azw3(temporary_epub)
                validation = validate_azw3(temporary_azw3)
                if not validation.valid:
                    raise ValueError("AZW3 validation failed: " + "; ".join(validation.errors))
                azw3_path = _new_output_path(
                    output_directory, pdf_path.stem, ".azw3"
                )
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
    }
