# PDF to Kindle

Converts fiction/poetry PDFs into EPUB and AZW3 files for Kindles. The desktop app lets you choose a PDF and select the output formats.

## Features

- PyQt desktop app for choosing a PDF, output folder, and EPUB or AZW3 formats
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

Choose a PDF, select an output folder and one or both output formats, then start the conversion. Existing output files are kept; the app adds a number to the new filename when needed.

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
