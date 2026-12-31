# Licensed under GNU AGPL-3.0-only. See LICENSE.
"""Canto heading detection and roman numeral helpers."""

import re


def is_valid_roman_numeral(text):
    # check whether text follows standard roman numeral rules
    pattern = re.compile(
        r"^(?=[MDCLXVI]+$)M{0,4}(CM|CD|D?C{0,3})"
        r"(XC|XL|L?X{0,3})"
        r"(IX|IV|V?I{0,3})$",
        re.IGNORECASE,
    )

    return bool(pattern.fullmatch(text))


def roman_numeral_to_int(numeral):
    # convert a valid roman numeral into an integer

    if not is_valid_roman_numeral(numeral):
        return None

    values = {
        "I": 1,
        "V": 5,
        "X": 10,
        "L": 50,
        "C": 100,
        "D": 500,
        "M": 1000,
    }

    numeral = numeral.upper()
    total = 0

    for index, character in enumerate(numeral):
        value = values[character]

        if index + 1 < len(numeral):
            next_value = values[numeral[index + 1]]

            if value < next_value:
                total -= value
            else:
                total += value
        else:
            total += value

    return total


def normalise_canto_numeral(text):
    # corrects any known OCR substitutions in canto headings

    numeral = text.strip().upper()

    # keeps corrections limited to observed heading errors
    # applying broad OCR corrections to body text can alter content that is legitimate
    corrections = {
        "EXIII": "CXIII",
        "EX": "CX",
        "ELL": "CII",
        "ELLI": "CIII",
    }

    return corrections.get(numeral, numeral)


def detect_canto_headings(extracted_blocks, document):
    # detects canto headings using typography, position, and text

    candidates = []
    page_heights = {}

    for block in extracted_blocks:
        page_number = block["page"]
        if page_number not in page_heights:
            page_heights[page_number] = document[page_number - 1].rect.height
        page_height = page_heights[page_number]

        # inspects individual spans
        # blocks can contain both a large decorative character
        # and a smaller roman numeral
        numeral_span = None

        for span in block["spans"]:
            original_text = span["text"].strip()
            numeral = normalise_canto_numeral(original_text)

            if is_valid_roman_numeral(numeral):
                numeral_span = span
                break

        if numeral_span is None:
            continue

        original_text = numeral_span["text"].strip()
        numeral = normalise_canto_numeral(original_text)

        # uses the numeral's own geometry rather than the whole text block's
        # this avoids misclassifying headings with oversized drop caps
        span_y0 = numeral_span["bbox"][1]
        normalized_y = span_y0 / page_height
        font_size = numeral_span["size"]

        # requires both suitable typography and a position near the page top
        if not (20 <= font_size <= 40 and normalized_y <= 0.17):
            continue

        candidates.append(
            {
                "page": block["page"],
                "number": numeral,
                "value": roman_numeral_to_int(numeral),
                "type": (
                    "ocr_corrected"
                    if numeral != original_text.upper()
                    else "standalone"
                ),
                "block": block,
            }
        )

    candidates.sort(key=lambda candidate: candidate["page"])

    return candidates
