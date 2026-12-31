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

## Next phases

### Phase 1: text quality (mostly done)

- [x] Ligatures, soft hyphens, control characters, U+FFFD.
- [x] Line-end hyphenation.
- [ ] Remove repeated page headers and footers by pattern (same line on many
  pages), not only by the 70 pt top margin rule.
- [ ] Detect dot leaders and index tables.
- [ ] Optional OCR cleanup list for common scan errors ("vvith" -> "with").

### Phase 2: structure

- [x] PDF outline first.
- [ ] Use outline levels to nest `h2` inside chapter sections.
- [ ] Normalise chapter labels from the PDF font size relative to body text
  (remove the fixed 35/20/16 pt thresholds).
- [ ] Better poetry detection: a chapter with short lines and no paragraph
  indents should use stanza markup, even when no canto heading exists.
- [ ] Keep front matter (title page, copyright) in its own section.

### Phase 3: images and output

- [x] Image mask size mismatch and unsupported colours.
- [x] One XHTML file per section.
- [ ] Record image warnings in the conversion result, not only stdout.
- [ ] Language from metadata instead of hard-coded `en`.
- [ ] Run `epubcheck` in CI on a sample output.

### Phase 4: scanned PDFs

- [ ] Detect PDFs with no text layer or mostly image pages.
- [ ] Add an optional OCR fallback (Tesseract via `pytesseract` or
  `ocrmypdf`) behind an extra, off by default.
- [ ] Report OCR use in the GUI and in the result.

### Phase 5: performance and code quality

- [x] Module split and test coverage for new code.
- [x] Lint, format, CI.
- [ ] Profile the slowest books (for example a 5,047-page collection took
  about 250 s) and reduce repeated work in block analysis.
- [ ] Add module-level tests for `heuristics.py` layout functions
  (`reconstruct_visual_lines`, `segment_stanzas`).
- [ ] Add tests for `azw3_validation.py` error paths.
- [ ] Parallel batch conversion in the GUI (worker processes).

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

Filled in after the run on the DOWNLOADED BOOKS folder completes.
