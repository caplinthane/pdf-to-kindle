# Licensed under GNU AGPL-3.0-only. See LICENSE.
"""Batch conversion of many PDFs, with several worker processes."""

import multiprocessing
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from .converter import convert_pdf, create_book_output_directory


def _convert_book(job):
    """Convert one book in a worker process and return a small result dict."""
    pdf_path, output_directory, create_epub, create_azw3, ocr = job
    name = Path(pdf_path).name
    try:
        info = convert_pdf(
            pdf_path,
            output_directory,
            create_epub=create_epub,
            create_azw3=create_azw3,
            ocr=ocr,
        )
    except Exception as error:
        return {"source": str(pdf_path), "name": name, "error": str(error)}
    return {
        "source": str(pdf_path),
        "name": name,
        "error": None,
        "formats": list(info.get("paths", {})),
        "ocr_pages": info.get("ocr_pages", 0),
        "image_warnings": len(info.get("image_warnings", [])),
    }


def convert_pdfs(
    pdf_paths,
    output_root,
    create_epub=True,
    create_azw3=True,
    ocr=False,
    progress_callback=None,
    max_workers=None,
):
    """Convert many PDFs and return a summary of successes and failures.

    Each book gets its own output folder. With two or more books, the work
    runs in separate worker processes using the "spawn" start method.
    ``progress_callback(done, total, name)`` is called as each book ends.
    """
    pdf_paths = [Path(path) for path in pdf_paths]
    summary = {
        "successes": [],
        "failures": [],
        "results": [],
        "output_root": str(output_root),
        "ocr_pages": 0,
        "image_warnings": 0,
    }
    reserved_names = set()
    jobs = []
    for pdf_path in pdf_paths:
        try:
            book_output = create_book_output_directory(
                pdf_path, output_root, reserved_names
            )
        except Exception as error:
            summary["failures"].append({"source": str(pdf_path), "error": str(error)})
            continue
        jobs.append((str(pdf_path), str(book_output), create_epub, create_azw3, ocr))

    total = len(pdf_paths)
    done = len(summary["failures"])

    def report(result):
        nonlocal done
        if result["error"] is not None:
            summary["failures"].append(
                {"source": result["source"], "error": result["error"]}
            )
        else:
            summary["successes"].append(result["name"])
            summary["ocr_pages"] += result["ocr_pages"]
            summary["image_warnings"] += result["image_warnings"]
        summary["results"].append(result)
        done += 1
        if progress_callback is not None:
            progress_callback(done, total, result["name"])

    if max_workers is None:
        workers = multiprocessing.cpu_count() or 1
        max_workers = min(len(jobs), workers) if jobs else 1
    if max_workers <= 1 or len(jobs) <= 1:
        for job in jobs:
            report(_convert_book(job))
        return summary

    context = multiprocessing.get_context("spawn")
    with ProcessPoolExecutor(max_workers=max_workers, mp_context=context) as executor:
        for result in executor.map(_convert_book, jobs):
            report(result)
    return summary
