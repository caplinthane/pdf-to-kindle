# Licensed under GNU AGPL-3.0-only. See LICENSE.
"""Main window for the desktop app."""

from html import escape as escape_html
from pathlib import Path

from PyQt6.QtCore import Qt, QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .dialog import ConversionOptionsDialog
from .theme import ACCENT, APP_STYLESHEET, MUTED
from .widgets import BrandTitle, CatLogo
from .worker import ConversionWorker


class KindleConverterWindow(QMainWindow):
    def __init__(self, settings=None):
        super().__init__()
        self.settings = settings
        self.worker = None
        self.selected_paths = []
        self.last_output_root = None
        self._cancelling = False
        self._close_after_cancel = False
        self.setWindowTitle("PDF to Kindle")
        self.setAccessibleName("PDF to Kindle")
        self.resize(760, 700)
        self.setMinimumSize(620, 560)
        self.setAcceptDrops(True)
        if settings is not None:
            saved_geometry = settings.value("window/geometry")
            if saved_geometry:
                self.restoreGeometry(saved_geometry)

        shell = QFrame()
        shell.setObjectName("shell")
        shell_layout = QVBoxLayout(shell)
        shell_layout.setContentsMargins(34, 24, 34, 24)
        shell_layout.setSpacing(12)

        shell_layout.addWidget(BrandTitle())
        shell_layout.addWidget(CatLogo(), 0, Qt.AlignmentFlag.AlignHCenter)
        shell_layout.addStretch(1)

        self.status_label = QLabel()
        self.status_label.setObjectName("statusText")
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_label.setWordWrap(True)
        self.status_label.setAccessibleName("Status")
        shell_layout.addWidget(self.status_label)

        self.files_card = QFrame()
        self.files_card.setObjectName("card")
        files_layout = QVBoxLayout(self.files_card)
        files_layout.setContentsMargins(14, 12, 14, 12)
        files_layout.setSpacing(6)
        files_header = QHBoxLayout()
        files_title = QLabel("Selected PDFs")
        files_title.setObjectName("cardTitle")
        files_header.addWidget(files_title)
        files_header.addStretch(1)
        self.clear_button = QPushButton("Clear")
        self.clear_button.setObjectName("smallButton")
        self.clear_button.setAccessibleName("Clear selected PDFs")
        self.clear_button.setToolTip("Remove all PDFs from the list.")
        self.clear_button.clicked.connect(self._clear_selection)
        files_header.addWidget(self.clear_button)
        files_layout.addLayout(files_header)
        self.files_box = QVBoxLayout()
        self.files_box.setContentsMargins(0, 0, 0, 0)
        self.files_box.setSpacing(2)
        files_layout.addLayout(self.files_box)
        self.files_card.setVisible(False)
        shell_layout.addWidget(self.files_card)

        self.result_card = QFrame()
        self.result_card.setObjectName("card")
        result_layout = QVBoxLayout(self.result_card)
        result_layout.setContentsMargins(14, 12, 14, 12)
        result_layout.setSpacing(6)
        result_header = QHBoxLayout()
        result_title = QLabel("Results")
        result_title.setObjectName("cardTitle")
        result_header.addWidget(result_title)
        result_header.addStretch(1)
        self.open_output_button = QPushButton("Open output folder")
        self.open_output_button.setObjectName("smallButton")
        self.open_output_button.setAccessibleName("Open output folder")
        self.open_output_button.setEnabled(False)
        self.open_output_button.clicked.connect(self._open_output_folder)
        result_header.addWidget(self.open_output_button)
        result_layout.addLayout(result_header)
        self.result_label = QLabel("")
        self.result_label.setObjectName("cardText")
        self.result_label.setWordWrap(True)
        self.result_label.setTextFormat(Qt.TextFormat.RichText)
        self.result_label.setAccessibleName("Conversion results")
        result_layout.addWidget(self.result_label)
        self.result_card.setVisible(False)
        shell_layout.addWidget(self.result_card)

        shell_layout.addStretch(1)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(True)
        self.progress_bar.setFormat("%p%")
        self.progress_bar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.progress_bar.setFixedHeight(20)
        self.progress_bar.setAccessibleName("Conversion progress")
        self.progress_bar.setAccessibleDescription("Shows how many PDFs are converted.")
        shell_layout.addWidget(self.progress_bar)

        self.step_label = QLabel("")
        self.step_label.setObjectName("stepText")
        self.step_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.step_label.setWordWrap(True)
        self.step_label.setAccessibleName("Current step")
        self.step_label.setVisible(False)
        shell_layout.addWidget(self.step_label)

        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        buttons.addStretch(1)
        self.choose_button = QPushButton("Choose PDFs")
        self.choose_button.setFixedSize(150, 36)
        self.choose_button.setAccessibleName("Choose PDFs")
        self.choose_button.setAccessibleDescription(
            "Add PDF files to the list. You can also drag and drop PDFs on this window."
        )
        self.choose_button.clicked.connect(self._choose_pdfs)
        buttons.addWidget(self.choose_button)
        self.convert_button = QPushButton("CONVERT   ↓")
        self.convert_button.setObjectName("primaryButton")
        self.convert_button.setFixedSize(150, 36)
        self.convert_button.setAccessibleName("Convert PDFs")
        self.convert_button.setAccessibleDescription(
            "Open the options and start the conversion."
        )
        self.convert_button.setEnabled(False)
        self.convert_button.clicked.connect(self._convert_action)
        buttons.addWidget(self.convert_button)
        buttons.addStretch(1)
        shell_layout.addLayout(buttons)

        self.setTabOrder(self.choose_button, self.convert_button)
        self.setTabOrder(self.convert_button, self.clear_button)
        self.setTabOrder(self.clear_button, self.open_output_button)

        self._refresh_status()
        self.setCentralWidget(shell)
        self.setStyleSheet(APP_STYLESHEET)

    def _refresh_status(self):
        count = len(self.selected_paths)
        if count:
            noun = "PDF" if count == 1 else "PDFs"
            self.status_label.setText(
                f"{count} {noun} ready. Choose a folder and start."
            )
        else:
            self.status_label.setText("Choose or drop PDFs to get started.")

    def _set_selected_files(self, paths):
        existing = {str(path) for path in self.selected_paths}
        for path in paths:
            if str(path) not in existing:
                self.selected_paths.append(Path(path))
                existing.add(str(path))
        self.result_card.setVisible(False)
        self._show_selected_files()
        self._refresh_status()

    def _show_selected_files(self):
        count = len(self.selected_paths)
        self.files_card.setVisible(count > 0)
        while self.files_box.count():
            item = self.files_box.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        for path in self.selected_paths[:6]:
            self.files_box.addWidget(self._file_row(path))
        if count > 6:
            more_label = QLabel(f"…and {count - 6} more")
            more_label.setObjectName("cardText")
            self.files_box.addWidget(more_label)
        self.convert_button.setEnabled(count > 0 and self.worker is None)

    def _file_row(self, path):
        row = QWidget()
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        row_layout.setSpacing(6)
        name_label = QLabel(path.name)
        name_label.setObjectName("cardText")
        name_label.setToolTip(str(path))
        row_layout.addWidget(name_label, 1)
        remove_button = QPushButton("✕")
        remove_button.setObjectName("smallButton")
        remove_button.setFixedSize(26, 22)
        remove_button.setAccessibleName(f"Remove {path.name}")
        remove_button.setToolTip("Remove this PDF from the list.")
        remove_button.clicked.connect(
            lambda checked=False, target=path: self._remove_selected_file(target)
        )
        row_layout.addWidget(remove_button)
        return row

    def _remove_selected_file(self, path):
        if self.worker is not None:
            return
        target = Path(path)
        self.selected_paths = [item for item in self.selected_paths if item != target]
        if not self.selected_paths:
            self.result_card.setVisible(False)
            self.open_output_button.setEnabled(False)
        self._show_selected_files()
        self._refresh_status()

    def _clear_selection(self):
        if self.worker is not None:
            return
        self.selected_paths = []
        self.result_card.setVisible(False)
        self.open_output_button.setEnabled(False)
        self.progress_bar.setValue(0)
        self._show_selected_files()
        self._refresh_status()

    def _choose_pdfs(self):
        pdf_paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Choose PDFs",
            "",
            "PDF files (*.pdf)",
        )
        if pdf_paths:
            self._set_selected_files(pdf_paths)

    def _start_from_selection(self):
        if not self.selected_paths or self.worker is not None:
            return
        dialog = ConversionOptionsDialog(self.selected_paths, self, self.settings)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        output_directory, create_epub, create_azw3, ocr = dialog.options()
        self._start_conversion(
            self.selected_paths, output_directory, create_epub, create_azw3, ocr
        )

    def _convert_action(self):
        if self.worker is not None:
            self._cancel_conversion()
        else:
            self._start_from_selection()

    def _set_convert_mode(self, running):
        self.choose_button.setEnabled(not running)
        self.clear_button.setEnabled(not running)
        if running:
            self.convert_button.setText("Cancel")
            self.convert_button.setObjectName("cancelButton")
            self.convert_button.setAccessibleName("Cancel conversion")
            self.convert_button.setAccessibleDescription(
                "Stop the conversion after the current page."
            )
            self.convert_button.setEnabled(True)
        else:
            self.convert_button.setText("CONVERT   ↓")
            self.convert_button.setObjectName("primaryButton")
            self.convert_button.setAccessibleName("Convert PDFs")
            self.convert_button.setAccessibleDescription(
                "Open the options and start the conversion."
            )
            self.convert_button.setEnabled(bool(self.selected_paths))
        self.convert_button.style().unpolish(self.convert_button)
        self.convert_button.style().polish(self.convert_button)
        self.convert_button.update()

    def _cancel_conversion(self):
        if self.worker is None or self._cancelling:
            return
        self._cancelling = True
        self.worker.cancel()
        self.convert_button.setText("Stopping…")
        self.convert_button.setEnabled(False)
        self.status_label.setText("Cancelling conversion…")
        self.step_label.setVisible(False)

    def _open_output_folder(self):
        if not self.last_output_root:
            return
        folder = Path(self.last_output_root)
        if not folder.is_dir():
            self.status_label.setText("The output folder does not exist.")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def closeEvent(self, event):
        if self.settings is not None:
            self.settings.setValue("window/geometry", self.saveGeometry())
        if self.worker is not None:
            self._close_after_cancel = True
            self._cancel_conversion()
            event.ignore()
            return
        super().closeEvent(event)

    def _pdf_paths_from_mime(self, mime_data):
        if not mime_data or not mime_data.hasUrls():
            return []
        paths = []
        for url in mime_data.urls():
            path = Path(url.toLocalFile())
            if path.is_file() and path.suffix.lower() == ".pdf":
                paths.append(path)
        return paths

    def dragEnterEvent(self, event):
        if self.worker is not None:
            event.ignore()
            return
        if self._pdf_paths_from_mime(event.mimeData()):
            event.acceptProposedAction()
            self.status_label.setText("Drop the PDFs to add them.")
        else:
            event.ignore()

    def dragLeaveEvent(self, event):
        del event
        self._refresh_status()

    def dropEvent(self, event):
        paths = self._pdf_paths_from_mime(event.mimeData())
        if paths:
            event.acceptProposedAction()
            self._set_selected_files(paths)
        else:
            event.ignore()

    def _start_conversion(
        self, pdf_paths, output_directory, create_epub, create_azw3, ocr=False
    ):
        self._cancelling = False
        self.last_output_root = None
        self.open_output_button.setEnabled(False)
        self.progress_bar.setValue(0)
        self.result_card.setVisible(False)
        self.result_label.clear()
        self.step_label.clear()
        self.step_label.setVisible(False)
        self._set_convert_mode(True)
        self.status_label.setText("Starting conversion…")

        self.worker = ConversionWorker(
            pdf_paths, output_directory, create_epub, create_azw3, ocr
        )
        self.worker.progress.connect(self._show_progress)
        self.worker.step.connect(self._show_step)
        self.worker.completed.connect(self._show_complete)
        self.worker.finished.connect(self._finish_worker)
        self.worker.start()

    def _show_progress(self, percent, message):
        self.progress_bar.setValue(percent)
        self.status_label.setText(message)

    def _show_step(self, name, message):
        if self._cancelling:
            return
        self.step_label.setText(f"{name} — {message}")
        self.step_label.setVisible(True)

    def _show_complete(self, result):
        successes = result["successes"]
        failures = result["failures"]
        total = len(successes) + len(failures)
        cancelled = bool(result.get("cancelled"))
        planned = result.get("total", total)
        lines = []
        for item in result.get("results", []):
            name = escape_html(item["name"])
            if item.get("error") is not None:
                lines.append(
                    f'<span style="color:#ff7777">✗ {name} — '
                    f"{escape_html(item['error'])}</span>"
                )
            else:
                formats = ", ".join(item.get("formats", [])) or "done"
                lines.append(
                    f'<span style="color:{ACCENT}">✓ {name} — '
                    f"{escape_html(formats)}</span>"
                )
        if not lines:
            for name in successes:
                lines.append(
                    f'<span style="color:{ACCENT}">✓ {escape_html(name)}</span>'
                )
            for failure in failures:
                lines.append(
                    f'<span style="color:#ff7777">✗ '
                    f"{escape_html(Path(failure['source']).name)} — "
                    f"{escape_html(failure['error'])}</span>"
                )
        if cancelled and not result.get("results") and not lines:
            lines.append(
                f'<span style="color:{MUTED}">'
                "No PDFs were converted before the cancel.</span>"
            )
        saved_line = escape_html(str(result["output_root"]))
        lines.append(f'<span style="color:{MUTED}">Saved to: {saved_line}</span>')
        self.result_label.setText("<br>".join(lines))
        self.result_card.setVisible(True)
        self.last_output_root = str(result["output_root"])
        self.open_output_button.setEnabled(True)
        self.step_label.setVisible(False)

        ocr_pages = result.get("ocr_pages", 0)
        image_warnings = result.get("image_warnings", 0)
        if cancelled:
            summary = "Conversion cancelled: "
            summary += f"{len(successes)} of {planned} PDFs converted."
        else:
            summary = f"Finished: {len(successes)} of {total} PDFs converted."
        if ocr_pages:
            summary += f" OCR read {ocr_pages} pages."
        if image_warnings:
            summary += f" Image warnings: {image_warnings}."
        self.status_label.setText(summary)
        if not cancelled:
            self.progress_bar.setValue(100)

    def _finish_worker(self):
        if self.worker is not None:
            self.worker.deleteLater()
            self.worker = None
        self._cancelling = False
        self.step_label.setVisible(False)
        self._set_convert_mode(False)
        if self._close_after_cancel:
            self._close_after_cancel = False
            self.close()
