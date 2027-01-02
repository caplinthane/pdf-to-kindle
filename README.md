<div align="center">
  <img src="src/pdf_to_kindle/assets/app-icon.svg" alt="PDF to Kindle cat reading a book" width="170">
  <h1>PDF to Kindle</h1>
  <p>Turn PDFs into EPUB and AZW3 ebooks.</p>
  <p><strong>Desktop app / Batch conversion / Linux and Windows</strong></p>
</div>

PDF to Kindle analyzes a PDF's text and layout, then creates EPUB and/or AZW3 files.

![PDF to Kindle desktop app](assets/app-screenshot.png)

## Features

- Convert one PDF or a batch of PDFs from the PyQt desktop app. Choose files or drag and drop them. See the selected files, the progress, the current step, and the result for each book in the window. Cancel a running job, and open the output folder from the result panel.
- Choose EPUB, AZW3, or both formats and select an output folder.
- Track conversion progress and see which files need attention.
- Save each book in a separate, safely named folder without overwriting existing output.
- Detect chapters from the PDF outline, chapter labels, and poetry structure, and use the outline to split sections.
- Clean text: expand ligature glyphs, remove soft hyphens, and join words split at the line end with a hyphen.
- Preserve eligible embedded illustrations and convert images with masks or unusual colours to PNG.
- Write one XHTML file and one spine item per section, so large books stay small per file.
- Optional OCR for scanned pages with no text layer. Turn on "OCR scanned pages" in the app. This needs the Tesseract OCR program installed on your system.
- Create AZW3 with the project's Python writer and check its file structure.

## Install

Requires Python 3.10 or newer.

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

### Tesseract for OCR (optional)

OCR reads text from scanned pages. It needs the Tesseract program.
Install it before you turn on "OCR scanned pages" in the app or use `ocr=True` in the API.

Linux (Debian, Ubuntu):

```bash
sudo apt install tesseract-ocr
```

Linux (Fedora):

```bash
sudo dnf install tesseract
```

Linux (Arch):

```bash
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

Select one or more PDFs, choose the formats and output folder, then start conversion. The app processes files in order, reports progress, and continues after an individual file fails.

Each input gets its own output folder. For example, converting `ice.pdf` to both formats creates:

```text
output/
└── ice/
    ├── ice.epub
    └── ice.azw3
```

## Command line

Run the interactive converter:

```bash
pdf-to-kindle-cli
```

Check an AZW3 file's structure:

```bash
pdf-to-kindle-check-azw3 output/book.azw3
```

This checks the Palm database, KF8 indexes, and text records. It cannot guarantee compatibility with every Kindle model; verify the file on your target device.

Run PDF extraction diagnostics separately:

```bash
python tools/diagnostics.py path/to/book.pdf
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

See [ROADMAP.md](ROADMAP.md) for the improvement plan.

## Project status

The project is under active development. PDFs vary widely, so review results for complex layouts, scanned pages, and unusual typography.

## License

Copyright (C) 2026 caplinthane.

The project code is licensed under [GNU AGPL-3.0-only](LICENSE). You can redistribute it and/or modify it under the terms of the GNU Affero General Public License version 3 as published by the Free Software Foundation. This program is distributed in the hope that it will be useful, but WITHOUT ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.

Section 13 of the license applies to network use. If you run a modified version as a network service, you must offer its source to users.

Dependencies have separate license terms. PyMuPDF is available under AGPLv3 or a commercial license; PyQt is available under GPLv3 or a commercial license. Review and include applicable third-party notices when distributing a packaged app.

The app bundles the Lexend font under the SIL Open Font License 1.1. The license text is in `src/pdf_to_kindle/assets/fonts/`.

## Security

Report suspected vulnerabilities privately through GitHub's **Security → Report a vulnerability** feature. See [SECURITY.md](SECURITY.md). Do not include private PDFs in reports.
