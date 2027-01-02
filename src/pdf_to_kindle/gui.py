# Licensed under GNU AGPL-3.0-only. See LICENSE.
"""PyQt desktop interface for converting PDFs for Kindle."""

import sys
import threading
from html import escape as escape_html
from pathlib import Path

from PyQt6.QtCore import QRectF, Qt, QThread, QUrl, pyqtSignal
from PyQt6.QtGui import (
    QColor,
    QDesktopServices,
    QFont,
    QFontDatabase,
    QFontMetricsF,
    QIcon,
    QPainter,
    QPainterPath,
)
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .batch import convert_pdfs

ACCENT = "#22c55e"
BACKGROUND = "#08080b"
PANEL = "#111116"
TEXT = "#f5f2fa"
MUTED = "#b8b3c4"
HEADING_FONT = "Lexend"
BODY_FONT = "Lexend"
SUBTITLE = "EPUB and AZW3 converter"
ASSETS_DIR = Path(__file__).resolve().parent / "assets"
FONT_DIR = ASSETS_DIR / "fonts"
CHECK_ICON = (ASSETS_DIR / "check.svg").as_posix()


def load_fonts():
    """Load the bundled app fonts and return the family names."""
    families = set()
    if not FONT_DIR.is_dir():
        return families
    for path in sorted(FONT_DIR.glob("*.ttf")):
        font_id = QFontDatabase.addApplicationFont(str(path))
        if font_id != -1:
            families.update(QFontDatabase.applicationFontFamilies(font_id))
    return families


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


class CatLogo(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(180, 150)
        self.setFixedHeight(200)
        self.setAccessibleName("Cat reading a book")
        icon_path = ASSETS_DIR / "app-icon.svg"
        self.renderer = QSvgRenderer(str(icon_path)) if icon_path.is_file() else None

    def paintEvent(self, event):
        del event
        if self.renderer is None or not self.renderer.isValid():
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        scale = min(self.width() / 260, self.height() / 220)
        width = 260 * scale
        height = 220 * scale
        self.renderer.render(
            painter,
            QRectF(
                (self.width() - width) / 2,
                (self.height() - height) / 2,
                width,
                height,
            ),
        )
        painter.end()


class BrandTitle(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(96)
        self.setAccessibleName(f"PDF to Kindle. {SUBTITLE}")

    def paintEvent(self, event):
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        size = 48
        available_width = max(1, self.width() - 32)
        while True:
            font = QFont(HEADING_FONT)
            font.setPixelSize(size)
            font.setWeight(QFont.Weight.DemiBold)
            small_font = QFont(HEADING_FONT)
            small_font.setPixelSize(max(10, round(size * 0.7)))
            small_font.setWeight(QFont.Weight.Medium)
            main_metrics = QFontMetricsF(font)
            small_metrics = QFontMetricsF(small_font)
            first_gap = round(size * 0.22)
            second_gap = round(size * 0.26)
            widths = (
                main_metrics.horizontalAdvance("PDF"),
                small_metrics.horizontalAdvance("to"),
                main_metrics.horizontalAdvance("Kindle"),
            )
            title_width = sum(widths) + first_gap + second_gap
            if title_width <= available_width or size <= 24:
                break
            size -= 2

        start_x = (self.width() - title_width) / 2
        baseline = round(self.height() * 0.6)
        painter.setFont(font)
        painter.setPen(QColor(TEXT))
        painter.drawText(round(start_x), baseline, "PDF")
        to_x = start_x + widths[0] + first_gap
        painter.setFont(small_font)
        painter.setPen(QColor(MUTED))
        painter.drawText(round(to_x), baseline, "to")
        kindle_x = to_x + widths[1] + second_gap
        kindle_path = QPainterPath()
        kindle_path.addText(kindle_x, baseline, font, "Kindle")
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(ACCENT))
        painter.drawPath(kindle_path)

        subtitle_font = QFont(BODY_FONT)
        subtitle_font.setPixelSize(13)
        subtitle_font.setWeight(QFont.Weight.Medium)
        painter.setFont(subtitle_font)
        painter.setPen(QColor(ACCENT))
        subtitle_metrics = QFontMetricsF(subtitle_font)
        painter.drawText(
            round((self.width() - subtitle_metrics.horizontalAdvance(SUBTITLE)) / 2),
            baseline + round(size * 0.5),
            SUBTITLE,
        )
        painter.end()


class ConversionOptionsDialog(QDialog):
    def __init__(self, pdf_paths, parent=None):
        super().__init__(parent)
        self.pdf_paths = [Path(path) for path in pdf_paths]
        self.setWindowTitle("Conversion options")
        self.setAccessibleName("Conversion options")
        self.setModal(True)
        self.setMinimumWidth(460)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(12)

        heading = QLabel("Conversion options")
        heading.setObjectName("dialogHeading")
        layout.addWidget(heading)

        count = len(self.pdf_paths)
        selection_label = QLabel(f"{count} PDF{'s' if count != 1 else ''} selected")
        selection_label.setObjectName("mutedText")
        layout.addWidget(selection_label)
        selected_names = [path.name for path in self.pdf_paths[:5]]
        if count > 5:
            selected_names.append(f"…and {count - 5} more")
        filenames = QLabel("\n".join(selected_names))
        filenames.setObjectName("mutedText")
        filenames.setWordWrap(True)
        filenames.setAccessibleName("Selected files")
        layout.addWidget(filenames)

        output_label = QLabel("Save to")
        layout.addWidget(output_label)
        folder_row = QHBoxLayout()
        self.output_directory = QLineEdit(str(Path.cwd() / "output"))
        self.output_directory.setAccessibleName("Output folder")
        output_label.setBuddy(self.output_directory)
        folder_row.addWidget(self.output_directory, 1)
        browse_button = QPushButton("Browse")
        browse_button.setAccessibleName("Browse output folder")
        browse_button.clicked.connect(self._choose_directory)
        folder_row.addWidget(browse_button)
        layout.addLayout(folder_row)

        formats_label = QLabel("Formats")
        layout.addWidget(formats_label)
        self.epub_checkbox = QCheckBox("EPUB")
        self.epub_checkbox.setChecked(True)
        self.epub_checkbox.setAccessibleName("EPUB format")
        self.azw3_checkbox = QCheckBox("AZW3 for Kindle")
        self.azw3_checkbox.setChecked(True)
        self.azw3_checkbox.setAccessibleName("AZW3 format for Kindle")
        layout.addWidget(self.epub_checkbox)
        layout.addWidget(self.azw3_checkbox)
        self.ocr_checkbox = QCheckBox("OCR scanned pages (needs Tesseract)")
        self.ocr_checkbox.setChecked(False)
        self.ocr_checkbox.setAccessibleName("OCR scanned pages")
        self.ocr_checkbox.setToolTip(
            "Read text from pages that have no text layer. "
            "This needs the Tesseract OCR program."
        )
        layout.addWidget(self.ocr_checkbox)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel_button = QPushButton("Cancel")
        cancel_button.setAutoDefault(False)
        cancel_button.clicked.connect(self.reject)
        buttons.addWidget(cancel_button)
        start_button = QPushButton("Start conversion")
        start_button.setObjectName("primaryButton")
        start_button.setDefault(True)
        start_button.clicked.connect(self._start)
        buttons.addWidget(start_button)
        layout.addLayout(buttons)

        self.setTabOrder(self.output_directory, browse_button)
        self.setTabOrder(browse_button, self.epub_checkbox)
        self.setTabOrder(self.epub_checkbox, self.azw3_checkbox)
        self.setTabOrder(self.azw3_checkbox, self.ocr_checkbox)
        self.setTabOrder(self.ocr_checkbox, cancel_button)
        self.setTabOrder(cancel_button, start_button)

        self.setStyleSheet(APP_STYLESHEET)

    def _choose_directory(self):
        selected = QFileDialog.getExistingDirectory(
            self, "Choose output folder", self.output_directory.text()
        )
        if selected:
            self.output_directory.setText(selected)

    def _start(self):
        if not self.output_directory.text().strip():
            QMessageBox.warning(
                self,
                "Choose an output folder",
                "Select where the converted files should be saved.",
            )
            return
        if not self.epub_checkbox.isChecked() and not self.azw3_checkbox.isChecked():
            QMessageBox.warning(
                self,
                "Choose a format",
                "Select EPUB, AZW3, or both.",
            )
            return
        self.accept()

    def options(self):
        return (
            self.output_directory.text().strip(),
            self.epub_checkbox.isChecked(),
            self.azw3_checkbox.isChecked(),
            self.ocr_checkbox.isChecked(),
        )


class KindleConverterWindow(QMainWindow):
    def __init__(self):
        super().__init__()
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
        self.files_label = QLabel("")
        self.files_label.setObjectName("cardText")
        self.files_label.setWordWrap(True)
        self.files_label.setAccessibleName("Selected PDFs")
        files_layout.addWidget(self.files_label)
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
        self.setTabOrder(self.convert_button, self.files_label)
        self.setTabOrder(self.files_label, self.clear_button)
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
        names = [path.name for path in self.selected_paths[:6]]
        if count > 6:
            names.append(f"…and {count - 6} more")
        self.files_label.setText("\n".join(names))
        self.convert_button.setEnabled(count > 0 and self.worker is None)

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
        dialog = ConversionOptionsDialog(self.selected_paths, self)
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


APP_STYLESHEET = f"""
QMainWindow, QDialog {{ background: {BACKGROUND}; color: {TEXT}; }}
QFrame#shell {{ background: {BACKGROUND}; border: 1px solid #37343d; }}
QFrame#card {{ background: {PANEL}; border: 1px solid #2d2936; border-radius: 10px; }}
QLabel {{ color: {TEXT}; font-size: 11pt; }}
QLabel#dialogHeading {{ font-size: 16pt; font-weight: 700; }}
QLabel#mutedText, QLabel#statusText {{ color: {MUTED}; }}
QLabel#cardTitle {{ color: {MUTED}; font-size: 9pt; font-weight: 600; }}
QLabel#cardText {{ color: {TEXT}; font-size: 10pt; }}
QLabel#stepText {{ color: {ACCENT}; font-size: 9pt; }}
QLineEdit {{ background: #1b1920; color: {TEXT}; border: 1px solid #3a3542;
             border-radius: 5px; padding: 8px; }}
QLineEdit:focus {{ border: 1px solid {ACCENT}; }}
QCheckBox {{ color: {TEXT}; spacing: 8px; }}
QCheckBox::indicator {{ width: 18px; height: 18px; border: 1px solid #5a5566;
                        border-radius: 5px; background: #1b1920; }}
QCheckBox::indicator:hover {{ border-color: {ACCENT}; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT};
                                image: url({CHECK_ICON}); }}
QCheckBox:focus {{ color: {ACCENT}; }}
QProgressBar {{ background: #29252f; color: white; font-size: 9pt;
                font-weight: 600; border: 0; border-radius: 8px; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 8px; }}
QPushButton {{ background: #24212a; color: {TEXT}; border: 0; border-radius: 6px;
               padding: 9px 14px; }}
QPushButton:hover {{ background: #34303a; }}
QPushButton:focus {{ border: 2px solid #ffffff; }}
QPushButton:disabled {{ color: #c2bdcb; background: #393640; }}
QPushButton#smallButton {{ font-size: 9pt; padding: 4px 10px; }}
QPushButton#primaryButton {{ background: {ACCENT}; color: white; font-weight: 700;
                             padding: 8px 18px; }}
QPushButton#primaryButton:hover {{ background: #4ade80; }}
QPushButton#cancelButton {{ background: #3b1f2a; color: #ffc2c2; font-weight: 700;
                            padding: 8px 18px; }}
QPushButton#cancelButton:hover {{ background: #4d2837; }}
QPushButton#cancelButton:disabled {{ color: #d9b3b3; background: #3b1f2a; }}
"""


def main():
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("PDF to Kindle")
    load_fonts()
    app.setFont(QFont(BODY_FONT, 11))
    icon_path = ASSETS_DIR / "app-icon.svg"
    if icon_path.is_file():
        app.setWindowIcon(QIcon(str(icon_path)))
    window = KindleConverterWindow()
    window.show()
    return app.exec()
