# Improvement Roadmap

This roadmap comes from a full run of the converter on 1,136 PDFs in a
personal library (see "Evaluation" below). Each step became a feature branch,
with tests, merged into `main` with `--no-ff`.

## Goals

1. Clean output text: no ligature glyphs, soft hyphens, or line-end hyphens.
2. Reliable chapter and section structure, with more than one EPUB file.
3. No silent image loss.
4. Small, focused modules with tests for each part.
5. Automated checks on every push.

## Done (merged)

| Branch | Change | Tests added |
| --- | --- | --- |
| `feature/text-cleanup` | New `text_cleanup.py`: expand ligatures, remove soft hyphens and bad characters, undo line-end hyphenation. Used in extraction and EPUB rendering. | `tests/test_text_cleanup.py` |
| `feature/image-handling` | New `images.py`: ignore masks with the wrong size, convert CMYK and other colours to RGB, warn when an image is skipped. | `tests/test_images.py` |
| `feature/outline-chapters` | New `outline.py`: read the PDF table of contents and use it for sections before font-size chapter guesses. | `tests/test_outline.py` |
| `feature/epub-split` | One XHTML file, manifest item, spine item, and navigation link per section. | `tests/test_epub_writer.py` |
| `feature/integration-tests` | End-to-end test: generate a PDF, convert to EPUB and AZW3, validate AZW3. | `tests/test_converter.py` |
| `feature/ci-lint` | Fix all ruff findings, format code, add GitHub Actions CI (`ruff check`, `ruff format --check`, `pytest`). | CI |
| `feature/split-main` | Split `main.py` (1,146 lines) into `heuristics.py`, `extraction.py`, `structure.py`; `main.py` is a thin CLI with re-exports. | existing tests |
| `docs/readme-roadmap` | README feature list, development commands, this roadmap. | docs |
| `feature/layout-tests` | Tests for `reconstruct_visual_lines`, `segment_stanzas`, and AZW3 validation error paths. | `tests/test_layout.py`, `tests/test_azw3_validation.py` |
| `feature/ocr-fallback` | New `ocr.py`: optional OCR with Tesseract through PyMuPDF for scanned pages, off by default; GUI checkbox and OCR page count in the result. | `tests/test_ocr.py` |
| `feature/split-large-sections` | Sections over 500 KB split at element boundaries into parts; each part gets its own XHTML file and contents entry ("Title (part 2 of 3)"). | `tests/test_epub_writer.py` |
| `feature/stanza-hyphenation` | Join words broken with a hyphen at the end of a stanza line (15,236 of 16,646 left cases were of this kind). | `tests/test_epub_writer.py` |
| `feature/heading-detection` | New `detect_typographic_headings`: when a book has no outline, no chapters and no cantos, short blocks set larger than the body text become section headings (`h1`). | `tests/test_heading_detection.py` |
| `feature/outline-nesting` | Deeper outline entries (level 2) become `h2` inside their chapter section (`h1`) instead of separate files. | `tests/test_outline.py` |
| `feature/ci-hardening` | Pin `actions/checkout` and `actions/setup-python` to commit SHAs; add the `github-actions` ecosystem to Dependabot. | `.github/workflows/ci.yml`, `.github/dependabot.yml` |
| `feature/agpl-license` | Relicense the project under GNU AGPL-3.0-only to match PyMuPDF (AGPL-3.0 or commercial); add license headers to source files. | `LICENSE`, `README.md` |
| `feature/clean-structure` | Readability cleanup: shared `paths.unique_output_path`; split `azw3_writer.py` into writer, records, cover and errors modules; split `heuristics.py` into heuristics, chapter headings and cantos; move `diagnostics.py` to `tools/`; thin `main.py` to the CLI only. | existing tests (all pass) |
| `feature/raise-min-versions` | Raise minimum dependency versions to `PyMuPDF>=2.3` and `Pillow>=13.0`, to exclude builds with known parser safety fixes missing. | `pyproject.toml` |
| `feature/report-unreadable-pdfs` | New `open_pdf` / `PdfOpenError`: missing, damaged and password-protected PDFs give a clear error in the GUI, the CLI and the API instead of a raw PyMuPDF error. | `tests/test_extraction.py`, `tests/test_converter.py` |
| `feature/image-warnings` | Image warnings and skipped images are recorded in the conversion result (`image_warnings`) and shown as a count in the GUI, not only printed to stdout. | `tests/test_images.py`, `tests/test_converter.py` |
| `feature/language-metadata` | Read the book language from the PDF catalog (`/Lang`); write it into the EPUB `xml:lang`, `lang` and `dc:language`. Fall back to `en` when missing or invalid. | `tests/test_extraction.py`, `tests/test_converter.py` |
| `feature/join-word-hyphen` | Join broken words like "extra- ordinary" inside one line; keep suspended compounds like "two- and three-child" and "Anglo- Saxon". | `tests/test_text_cleanup.py` |
| `feature/repeated-headers-footers` | Mark lines repeated near the top or bottom of at least 3 pages (and 30% of pages) as page furniture, so they are removed from the book text. | `tests/test_extraction.py` |
| `docs/readme-media` | Add app screenshot, demo clip and options dialog image to the README; add Python API example and Tesseract install steps; widen the description to all PDFs; fix checkbox text colour. | `README.md`, `assets/` |
| `feature/relative-heading-sizes` | Classify text blocks by font size relative to the body text (2.5x chapter title, 1.75x section, 1.25x subheading) instead of fixed 35/20/16 pt limits. Blocks are classified after all pages are read, when the body size is known. | `tests/test_heuristics.py` |
| `feature/epubcheck-ci` | CI job step builds a sample EPUB with `tools/make_sample_epub.py`, downloads EPUBCheck 5.4.0 (SHA-256 checked) and runs it on the sample. | `.github/workflows/ci.yml`, `tools/make_sample_epub.py` |
| `feature/parallel-batch` | New `batch.py`: `convert_pdfs` converts a list of PDFs in worker processes (`spawn` start method) and reports results as each book ends. The GUI conversion worker uses it. | `tests/test_batch.py` |
| `feature/front-matter-section` | Generic books (no outline, chapters or cantos) keep leading title and copyright blocks in a "Front matter" section before "Content". | `tests/test_outline.py` |
| `feature/ocr-cleanup` | New `ocr_cleanup.py`: a small whole-word correction list for common OCR errors ("vvith" -> "with", "tbe" -> "the"). It changes only text that comes from OCR pages. | `tests/test_ocr_cleanup.py` |
| `feature/dot-leaders-index` | Collapse dot leaders before page numbers ("Chapter 1 ...... 12" -> "Chapter 1 ... 12") in `clean_text`. Detect index entries (comma or leader dots before page numbers) and render each entry as its own `p.index-entry` paragraph instead of one joined paragraph. Index lines are not poetry. | `tests/test_text_cleanup.py`, `tests/test_epub_writer.py`, `tests/test_poetry.py` |
| `feature/poetry-without-cantos` | New `poetry.py`: short lines (at most 45 characters) without paragraph indents make stanza markup. Works for simple chapters, outline sections and the single-section fallback, so poetry needs no canto heading. | `tests/test_poetry.py` |
| `feature/faster-conversion` | Text extraction no longer decodes images (`get_text` flags without images); only images kept for the EPUB are decoded. PNG images without a mask pass through unchanged. Chapter-marker search keeps one best path per marker value instead of copying all paths (much less work on books with many numbered blocks). | `tests/test_extraction.py`, `tests/test_images.py`, `tests/test_heuristics.py` |

## Next phases

### Phase 1: text quality (mostly done)

- [x] Ligatures, soft hyphens, control characters, U+FFFD.
- [x] Line-end hyphenation.
- [x] Remove repeated page headers and footers by pattern (same line on many
  pages), not only by the 70 pt top margin rule
  (`feature/repeated-headers-footers`).
- [x] Detect dot leaders and index tables (`feature/dot-leaders-index`).
- [x] Optional OCR cleanup list for common scan errors ("vvith" -> "with")
  (`feature/ocr-cleanup`).

### Phase 2: structure

- [x] PDF outline first.
- [x] Split sections over about 500 KB into parts (107 books had one section
  over 500 KB; the largest is 9 MB).
- [x] Join hyphenated lines across block and page boundaries (stanza lines).
- [x] Join "word- word" inside one PDF line where the space is not a real
  compound break such as "two- and three-child"
  (`feature/join-word-hyphen`).
- [x] Use outline levels to nest `h2` inside chapter sections.
- [x] Normalise chapter labels from the PDF font size relative to body text
  (remove the fixed 35/20/16 pt thresholds)
  (`feature/relative-heading-sizes`).
- [x] Heading fallback by typography: short blocks larger than the body text
  become sections when a book has no outline, chapters, or cantos.
- [x] Better poetry detection: a chapter with short lines and no paragraph
  indents should use stanza markup, even when no canto heading exists
  (`feature/poetry-without-cantos`).
- [x] Keep front matter (title page, copyright) in its own section
  (`feature/front-matter-section`).

### Phase 3: images and output

- [x] Image mask size mismatch and unsupported colours.
- [x] One XHTML file per section.
- [x] Record image warnings in the conversion result, not only stdout
  (450 images had a mask size mismatch and 9 had another problem).
- [x] Report unreadable PDF files to the user (4 files in this library could
  not be opened).
- [x] Language from metadata instead of hard-coded `en`
  (`feature/language-metadata`).
- [x] Run `epubcheck` in CI on a sample output (`feature/epubcheck-ci`).

### Phase 4: scanned PDFs

- [x] Detect pages with no text layer but with images (67 books in this
  library need OCR; 33 have no text at all).
- [x] Add an optional OCR fallback with Tesseract through PyMuPDF
  (`feature/ocr-fallback`). It is off by default and needs Tesseract.
- [x] Report OCR use in the GUI and in the result (`ocr_pages`).
- [x] Detect and extract inline images (xref 0). Scans from XSane store pages
  as inline images, so OCR skipped them and no images were kept
  (`feature/inline-image-ocr`).
- [ ] Run OCR on the 67 scanned books when Tesseract is installed and check
  the text quality. 48 books are done (see "OCR evaluation" below); 19 are
  not started.

### Phase 5: performance and code quality

- [x] Module split and test coverage for new code.
- [x] Lint, format, CI.
- [x] Profile the slowest books (the slowest took 2,046 s for 660 pages) and
  reduce repeated work in block analysis and image conversion: image decoding
  was most of the time; see `feature/faster-conversion`.
- [x] Add module-level tests for `heuristics.py` layout functions
  (`reconstruct_visual_lines`, `segment_stanzas`).
- [x] Add tests for `azw3_validation.py` error paths.
- [x] Parallel batch conversion in the GUI (worker processes)
  (`feature/parallel-batch`).

## Test coverage plan

- Unit tests for pure helpers: text cleanup, roman numerals, block classes,
  outline reading, image conversion, section grouping.
- Archive tests: EPUB zip basics, XML parse, manifest, spine, navigation.
- End-to-end test: generated PDF -> EPUB + AZW3 -> AZW3 validation.
- Next: layout heuristics and AZW3 error paths.

## Merge process

1. Branch from `main`: `feature/<name>`.
2. Add code and tests for that one change.
3. Run `ruff check src tests`, `ruff format --check src tests`, `pytest`.
4. Merge into `main` with `--no-ff` and a short merge message.

## Evaluation

Run on 1,136 PDFs in `~/Desktop/DOWNLOADED BOOKS` with the improved code.
Outputs are in `/home/caplin/p2k_eval2/out`; one JSON result per book is in
`/home/caplin/p2k_eval2/results`.

### Results

- 1,132 of 1,136 converted to EPUB and AZW3 and passed AZW3 validation.
- 4 PDFs could not be opened (damaged files): Constraint Processing, Fundamentals
  of Computational Neuroscience, Linear Programming and Theory of Games,
  Mocked with Death.
- Total conversion time: 35,951 s (about 10 hours of CPU time with 8 workers).
  Median: 7.0 s per book. The slowest books took 2,046 s (660 pages), 1,957 s
  (930 pages), and 1,686 s (842 pages).
- Word recall from PDF to EPUB: median near 1.0. 3 books have recall below
  0.90, all image-only scans.

### Quality after the changes

| Measure | Count |
| --- | --- |
| Ligature glyphs | 0 files |
| Soft hyphens | 0 files |
| Bad characters (U+FFFD, control chars) | 0 files |
| End-of-line hyphenation left | 31 files, 16,638 cases |
| No `h1` heading | 163 books |
| One section only | 122 books |
| One section over 500 KB | 107 books (largest 9.1 MB) |
| Stanza markup used | 156 books |
| Books with images | 1,120 (122,976 images) |
| Image mask warnings (image kept) | 450 images in 16 books |
| Needs OCR (no text or image-only pages) | 67 books (33 have no text) |

### Before and after (171 books run with old and new code)

| Measure | Old code | New code |
| --- | --- | --- |
| No heading | 91 | 20 |
| One section only | 87 | 18 |
| Ligature files | 15 | 0 |
| Hyphenation cases | 28,582 | 1,664 |
| Files with a section over 500 KB | 86 | 17 |
| Stanza books | 21 | 21 |

### Next from these results

1. OCR fallback for the 67 scanned books.
2. Split large sections and remove hyphenation across block and page boundaries.
3. Heading detection for the 163 books without a heading (no outline and no
  detected chapter label).
4. Reduce conversion time for large illustrated books.

### OCR evaluation

An OCR run on 48 of the 67 scanned books stopped early (19 books not
started). Script and results are in `/home/caplin/p2k_ocr`; outputs are in
`/home/caplin/p2k_ocr/out`.

- 48 of 48 books converted, 0 failed. 19,110 pages; OCR read 10,756 pages.
- Time: 64,692 s in total (about 18 hours with one worker); median 798 s
  per book; slowest 6,630 s (Delphi Complete Works of William Blake, 2,488
  pages).
- Output size: 1.6 GB.
- Word coverage of the PDF dictionary text layer: median 0.893, minimum
  0.000.
- 20 books had no text before OCR. 19 gained text (median coverage 0.863).
  One book still had no text: `Introduction to Algorithms - Udi Manber`.
  It has no text layer and stores each scan as an inline image, so both OCR
  and image extraction skipped every page. Fixed in
  `feature/inline-image-ocr`.
- Lowest coverage: anatomy and drawing books (0.716–0.828), where pages
  have few words and many labels or drawings. Text is still usable.
- The 339-page Manber book was skipped by OCR entirely. After the inline
  image fix, OCR reads its pages.

Next from OCR: run the remaining 19 books; test OCR on the Manber book and
other inline-image scans; improve OCR for anatomy and drawing books is low
priority because the missing text is mostly labels.
