# PDF to Kindle

Converts fiction and poetry PDFs into EPUB and AZW3 files for Kindle. The desktop app lets you select one or more PDFs and choose the output formats.

## Features

- PyQt desktop app for selecting one or more PDFs, output folder, and EPUB or AZW3 formats
- Sequential bulk conversion with per-file progress and errors
- Separate output subfolder for each PDF, with safe names and collision handling
- PDF text and structure analysis for chapters, poetry lines, and stanzas
- Preservation of embedded illustrations when they are separate from scanned page images
- Built-in Python AZW3 exporter, with structural validation of generated files

## Requirements

- Python 3.10 or newer
- Linux or Windows

## Install

From the project directory, create and activate a virtual environment, then install the app and dependencies:

**Linux**

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
```

**Windows PowerShell**

```powershell
py -3 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -e .
```

## Use the desktop app

Start the app with:

```bash
pdf-to-kindle
```

You can also start it as a Python module:

```bash
python -m pdf_to_kindle
```

Choose one or more PDFs, select an output folder and one or both output formats, then start the conversion. The app converts the PDFs in order, reports progress for the current file, and continues if one fails. Each PDF is saved in its own subfolder under the output folder. If a book folder or output filename already exists, a number is added to avoid overwriting it.

For example, converting `ice.pdf` into both formats creates:

```text
output/
└── ice/
    ├── ice.epub
    └── ice.azw3
```

## Command line

Run the interactive converter with:

```bash
pdf-to-kindle-cli
```

AZW3 export uses the project’s own Python writer. The EPUB is created first and remains available if AZW3 export fails.

To check the structure of an AZW3 file:

```bash
pdf-to-kindle-check-azw3 output/book.azw3
```

This checks the Palm database, KF8 indexes, and text records. It does not guarantee that a file will open on every Kindle model; device compatibility should be confirmed on the target Kindle.

## Development

The application is organized as a Python package in `src/pdf_to_kindle/`. The GUI, conversion pipeline, EPUB and AZW3 writers, validator, and PDF diagnostics are kept there. Dependencies and executable entry points are declared in `pyproject.toml`.

The `pdf-to-kindle-diagnostics` command runs the separate PDF extraction and layout diagnostics:

```bash
pdf-to-kindle-diagnostics path/to/book.pdf
```

## Project status

This project is under active development. PDF layouts vary widely, so conversion results can require review, especially for complex poetry layouts, scanned pages, and Kindle device compatibility.

## License

Copyright (C) 2026 caplinthane.

This project is licensed under AGPL-3.0-only. See [LICENSE](LICENSE). Third-party dependencies retain their own licenses.

## Security

Report vulnerabilities privately through GitHub's **Security → Report a vulnerability**. See [SECURITY.md](SECURITY.md).
