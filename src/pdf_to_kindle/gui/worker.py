# Licensed under GNU AGPL-3.0-only. See LICENSE.
"""Background conversion worker for the desktop app."""

import threading
from pathlib import Path

from PyQt6.QtCore import QThread, pyqtSignal

from ..batch import convert_pdfs


class ConversionWorker(QThread):
    progress = pyqtSignal(int, str)
    step = pyqtSignal(str, str)
    completed = pyqtSignal(object)

    def __init__(self, pdf_paths, output_root, create_epub, create_azw3, ocr=False):
        super().__init__()
        self.pdf_paths = [Path(path) for path in pdf_paths]
        self.output_root = output_root
        self.create_epub = create_epub
        self.create_azw3 = create_azw3
        self.ocr = ocr
        self._cancel = threading.Event()

    def cancel(self):
        self._cancel.set()

    def run(self):
        total = len(self.pdf_paths)

        def report(done, count, name):
            percent = round(done * 100 / count) if count else 100
            self.progress.emit(percent, f"Finished {done} of {count}: {name}")

        def step(name, message):
            self.step.emit(name, message)

        summary = convert_pdfs(
            self.pdf_paths,
            self.output_root,
            create_epub=self.create_epub,
            create_azw3=self.create_azw3,
            ocr=self.ocr,
            progress_callback=report,
            step_callback=step,
            cancel_event=self._cancel,
        )
        if not summary.get("cancelled"):
            success_count = len(summary["successes"])
            self.progress.emit(100, f"Finished {success_count} of {total} PDFs.")
        self.completed.emit(summary)
