# Changelog

All notable changes to this project are listed in this file.

## Unreleased

### Added

- Offscreen GUI tests for the main window, conversion dialog, worker and drag-and-drop filter.
- Layout helpers for the diagnostics tool now live in `pdf_to_kindle/diagnostics.py`, with tests.
- `tools/benchmark.py` measures conversion time on sample PDFs.
- `CHANGELOG.md` for release notes.

### Added

- Saved settings: the app remembers the output folder, format choices, OCR choice and window size.
- A small remove button next to each selected PDF.
- PyInstaller spec, app icon and a release workflow that builds Linux and Windows zips and attaches them to a GitHub release.

### Fixed

- A severe slowdown in text cleanup: the dot-leader pattern could hang for minutes on long runs of dots and spaces. It now uses a linear scan.

### Changed

- EPUB styles now use serif body text, justified paragraphs, sized headings, and clearer stanza and illustration spacing.

- The cat in the app icon has round, full cheeks instead of the hollow, skeletal outline, and white whiskers.

- The CLI uses `convert_pdf`, so it now shares OCR support, language metadata, per-book output folders and validation with the app.
- The desktop code is split into the `pdf_to_kindle/gui/` package: theme, widgets, dialog, window and worker.
- The AZW3 writer reuses the EPUB content built in the same run instead of reading and parsing the EPUB archive again.
- The PDB is written one record at a time, and validation checks text records one at a time.
- Both the text-record check and the table-of-contents length pass are now linear or streaming, so large books use less memory.
- Library code logs image and OCR warnings with `logging` instead of printing them.
- Cancelled or skipped books no longer leave empty output folders behind.
- Python 3.11 is now the minimum version, because Pillow 13 and PyMuPDF 2.3 need it.
- CI runs Python 3.11, 3.13 and 3.14 on Linux, plus Python 3.13 on Windows.
- README rewritten with badges and shorter feature text; old merged branches removed.

## 0.1.0

- First version: convert PDFs to EPUB and AZW3 with a desktop app and a command line tool.
