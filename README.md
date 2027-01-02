<div align="center">
  <img src="src/pdf_to_kindle/assets/app-icon.svg" alt="PDF to Kindle cat reading a book" width="110">
  <h1>PDF to Kindle</h1>
  <p>Turn PDFs into EPUB and AZW3 ebooks. Desktop app and batch converter for Linux and Windows.</p>
  <p>
    <a href="https://github.com/caplinthane/pdf-to-kindle/actions/workflows/ci.yml"><img src="https://github.com/caplinthane/pdf-to-kindle/actions/workflows/ci.yml/badge.svg" alt="CI status"></a>
    <img src="https://img.shields.io/badge/license-AGPL--3.0-4493f8" alt="License: AGPL-3.0">
    <img src="https://img.shields.io/badge/python-3.11%2B-a371f7" alt="Python 3.11 or newer">
    <img src="https://img.shields.io/badge/platform-Linux%20%7C%20Windows-f0883e" alt="Linux and Windows">
    <img src="https://img.shields.io/badge/formats-EPUB%20%7C%20AZW3-22c55e" alt="EPUB and AZW3">
  </p>
</div>

![PDF to Kindle desktop app](assets/app-screenshot.png)

## Features

- **Drop PDFs and convert.** Choose files or drag them onto the window. Watch each step, stop a job, and open the output folder from the result panel.
- **Keeps the book structure.** Finds chapters from the PDF outline and chapter labels, and keeps poems as stanzas. Moves front matter and indexes to their own sections, and removes repeated page headers.
- **Cleans the text.** Fixes ligature symbols and soft hyphens, and joins words that were split across lines.
- **Keeps the pictures.** Copies useful illustrations and turns images with masks or odd colour formats into PNG files.
- **Reads scans when you ask.** Turn on "OCR scanned pages" for pages with no text layer. This needs the Tesseract program on your system.
- **Checks what it writes.** Each section is its own small XHTML file, and the AZW3 writer verifies the file structure after writing.

## Install

Requires Python 3.11 or newer.

### Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
```

### Windows PowerShell

```powershell
py -3 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -e .
```

### Packaged app (no Python needed)

Download the latest `pdf-to-kindle-linux-x64.zip` or `pdf-to-kindle-windows-x64.zip` from the [Releases page](https://github.com/caplinthane/pdf-to-kindle/releases). Extract the zip and run `pdf-to-kindle` inside the folder. On Linux, install `libegl1`, `libgl1` and `libxkbcommon0` if the app does not start. OCR still needs Tesseract.

Build the package yourself with:

```bash
python -m pip install pyinstaller
pyinstaller --noconfirm pdf-to-kindle.spec
```

### Tesseract for OCR (optional)

OCR reads text from scanned pages. Install Tesseract before you turn on "OCR scanned pages" in the app.

Linux (Debian, Ubuntu):

```bash
sudo apt install tesseract-ocr
```

Linux (Fedora and Arch):

```bash
sudo dnf install tesseract
# or
sudo pacman -S tesseract
```

Windows (with winget):

```powershell
winget install UB-Mannheim.TesseractOCR
```

You can also download the Windows installer from the UB Mannheim Tesseract page. To check that Tesseract is installed, run `tesseract --version`.

## Use the desktop app

![Conversion options dialog](assets/options-dialog.png)

![Short demo of the desktop app](assets/app-demo.gif)

Start the app:

```bash
pdf-to-kindle
```

Or run it as a module:

```bash
python -m pdf_to_kindle
```

Select one or more PDFs and choose the formats and output folder. The app converts books in parallel and continues when one book fails.

Each input gets its own output folder. For example, converting `ice.pdf` to both formats creates:

```text
output/
└── ice/
    ├── ice.epub
    └── ice.azw3
```

## Command line

Convert a PDF:

```bash
pdf-to-kindle-cli book.pdf
```

Pass an output root as the second argument to change where the book folder goes:

```bash
pdf-to-kindle-cli book.pdf ~/Books/output
```

Check an AZW3 file's structure:

```bash
pdf-to-kindle-check-azw3 output/book/book.azw3
```

This checks the Palm database, KF8 indexes and text records. It cannot guarantee compatibility with every Kindle model; verify the file on your target device.

Run PDF extraction diagnostics separately:

```bash
python tools/diagnostics.py path/to/book.pdf
```

Measure conversion time on sample PDFs:

```bash
python tools/benchmark.py
```

## Python API

Use `convert_pdf` to convert a PDF from your own Python code:

```python
from pdf_to_kindle.converter import convert_pdf

result = convert_pdf(
    "book.pdf",
    "output/book",
    create_epub=True,
    create_azw3=True,
)
print(result["paths"]["EPUB"])
print(result["paths"]["AZW3"])
print(result["page_count"], result["ocr_pages"])
```

Pass `ocr=True` to read scanned pages with Tesseract. `create_epub` and `create_azw3` choose the output formats. The result also contains `block_count`, `extraction_time` and `image_warnings`. Add `progress_callback=my_function` to receive `(percent, message)` updates.

## Development

Install the development dependencies and run the checks:

```bash
python -m pip install -e ".[dev]"
ruff check src tests
ruff format --check src tests
pytest
```

See [CHANGELOG.md](CHANGELOG.md) for recent changes and [ROADMAP.md](ROADMAP.md) for the improvement plan.

## Project status

The project is under active development. PDFs vary widely, so review results for complex layouts, scanned pages and unusual typography.

## License

Copyright (C) 2026 caplinthane.

The project code is licensed under [GNU AGPL-3.0-only](LICENSE). You can redistribute it and/or modify it under the terms of the GNU Affero General Public License version 3 as published by the Free Software Foundation. This program is distributed in the hope that it will be useful, but WITHOUT ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.

Section 13 of the license applies to network use. If you run a modified version as a network service, you must offer its source to users.

Dependencies have separate license terms. PyMuPDF is available under AGPLv3 or a commercial license; PyQt is available under GPLv3 or a commercial license. Review and include applicable third-party notices when distributing a packaged app.

The app bundles the Lexend font under the SIL Open Font License 1.1. The license text is in `src/pdf_to_kindle/assets/fonts/`.

## Security

Report suspected vulnerabilities privately through GitHub's **Security → Report a vulnerability** feature. See [SECURITY.md](SECURITY.md). Do not include private PDFs in reports.
