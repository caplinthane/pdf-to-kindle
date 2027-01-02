# Licensed under GNU AGPL-3.0-only. See LICENSE.
"""Batch conversion of many PDFs, with several worker processes."""

import multiprocessing
import shutil
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from pathlib import Path

from .converter import ConversionCancelled, convert_pdf, create_book_output_directory


def _convert_book(job):
    """Convert one book in a worker process and return a small result dict."""
    pdf_path, output_directory, create_epub, create_azw3, ocr, progress, cancel = job
    name = Path(pdf_path).name

    def report(percent, message):
        del percent
        if progress is None:
            return
        if callable(progress):
            progress(name, message)
        else:
            progress["name"] = name
            progress["message"] = message

    try:
        info = convert_pdf(
            pdf_path,
            output_directory,
            create_epub=create_epub,
            create_azw3=create_azw3,
            ocr=ocr,
            progress_callback=report if progress is not None else None,
            cancel_event=cancel,
        )
    except ConversionCancelled:
        return {
            "source": str(pdf_path),
            "name": name,
            "output_directory": str(output_directory),
            "error": None,
            "cancelled": True,
        }
    except Exception as error:
        return {
            "source": str(pdf_path),
            "name": name,
            "output_directory": str(output_directory),
            "error": str(error),
        }
    return {
        "source": str(pdf_path),
        "name": name,
        "output_directory": str(output_directory),
        "error": None,
        "formats": list(info.get("paths", {})),
        "ocr_pages": info.get("ocr_pages", 0),
        "image_warnings": len(info.get("image_warnings", [])),
    }


def _remove_unfinished_outputs(jobs, summary):
    """Remove output folders of books that did not finish because of a cancel."""
    if not summary["cancelled"]:
        return
    finished = {item.get("output_directory") for item in summary["results"]}
    for job in jobs:
        directory = Path(job[1])
        if str(directory) in finished:
            continue
        if directory.exists():
            shutil.rmtree(directory, ignore_errors=True)


def convert_pdfs(
    pdf_paths,
    output_root,
    create_epub=True,
    create_azw3=True,
    ocr=False,
    progress_callback=None,
    max_workers=None,
    step_callback=None,
    cancel_event=None,
):
    """Convert many PDFs and return a summary of successes and failures.

    Each book gets its own output folder. With two or more books, the work
    runs in separate worker processes using the "spawn" start method.
    ``progress_callback(done, total, name)`` is called as each book ends.
    ``step_callback(name, message)`` is called as the current step changes.
    ``cancel_event`` is an object with an ``is_set()`` method. When it is set,
    the conversion stops after the current page and pending books are skipped.
    """
    pdf_paths = [Path(path) for path in pdf_paths]
    total = len(pdf_paths)
    summary = {
        "successes": [],
        "failures": [],
        "results": [],
        "output_root": str(output_root),
        "ocr_pages": 0,
        "image_warnings": 0,
        "total": total,
        "cancelled": False,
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

    def is_cancelled():
        return cancel_event is not None and cancel_event.is_set()

    if max_workers is None:
        workers = multiprocessing.cpu_count() or 1
        max_workers = min(len(jobs), workers) if jobs else 1

    if max_workers <= 1 or len(jobs) <= 1:
        step_progress = None
        if step_callback is not None:

            def step_progress(name, message):
                step_callback(name, message)

        for job in jobs:
            if is_cancelled():
                summary["cancelled"] = True
                break
            result = _convert_book(job + (step_progress, cancel_event))
            if result.get("cancelled"):
                summary["cancelled"] = True
                break
            report(result)
        _remove_unfinished_outputs(jobs, summary)
        return summary

    context = multiprocessing.get_context("spawn")
    manager = None
    progress = None
    worker_cancel = None
    if step_callback is not None or cancel_event is not None:
        manager = context.Manager()
        progress = manager.dict({"name": "", "message": ""})
        worker_cancel = manager.Event()
    executor = ProcessPoolExecutor(max_workers=max_workers, mp_context=context)
    futures = []
    try:
        jobs = [job + (progress, worker_cancel) for job in jobs]
        futures = [executor.submit(_convert_book, job) for job in jobs]
        pending = set(futures)
        last_step = ("", "")
        while pending:
            if is_cancelled():
                summary["cancelled"] = True
                if worker_cancel is not None:
                    worker_cancel.set()
                break
            finished, pending = wait(pending, timeout=0.15, return_when=FIRST_COMPLETED)
            if progress is not None:
                current = (progress.get("name", ""), progress.get("message", ""))
                if current[0] and current != last_step and step_callback is not None:
                    last_step = current
                    step_callback(*current)
            for future in finished:
                result = future.result()
                if result.get("cancelled"):
                    summary["cancelled"] = True
                    if worker_cancel is not None:
                        worker_cancel.set()
                    break
                report(result)
            if summary["cancelled"]:
                break
    finally:
        for future in futures:
            future.cancel()
        executor.shutdown(wait=True, cancel_futures=True)
        if manager is not None:
            manager.shutdown()
    _remove_unfinished_outputs(jobs, summary)
    return summary
