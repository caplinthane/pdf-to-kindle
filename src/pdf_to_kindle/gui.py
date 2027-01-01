# Licensed under GNU AGPL-3.0-only. See LICENSE.
"""PyQt desktop interface for converting PDFs for Kindle."""

import sys
from pathlib import Path

from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen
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

from .converter import convert_pdf, create_book_output_directory

PURPLE = "#8b43ff"
BACKGROUND = "#08080b"
PANEL = "#111116"
TEXT = "#f5f2fa"
MUTED = "#a6a1b0"


class ConversionWorker(QThread):
    progress = pyqtSignal(int, str)
    completed = pyqtSignal(object)

    def __init__(self, pdf_paths, output_root, create_epub, create_azw3, ocr=False):
        super().__init__()
        self.pdf_paths = [Path(path) for path in pdf_paths]
        self.output_root = output_root
        self.create_epub = create_epub
        self.create_azw3 = create_azw3
        self.ocr = ocr

    def run(self):
        total = len(self.pdf_paths)
        reserved_names = set()
        summary = {
            "successes": [],
            "failures": [],
            "output_root": self.output_root,
            "ocr_pages": 0,
            "image_warnings": 0,
        }

        for index, pdf_path in enumerate(self.pdf_paths):
            label = f"{index + 1}/{total}: {pdf_path.name}"
            self.progress.emit(round(index * 100 / total), f"Preparing {label}…")

            def report_progress(percent, message, index=index, label=label):
                self.progress.emit(
                    round((index * 100 + percent) / total),
                    f"{label} — {message}",
                )

            try:
                book_output = create_book_output_directory(
                    pdf_path, self.output_root, reserved_names
                )
                info = convert_pdf(
                    pdf_path,
                    book_output,
                    create_epub=self.create_epub,
                    create_azw3=self.create_azw3,
                    progress_callback=report_progress,
                    ocr=self.ocr,
                )
            except Exception as error:
                summary["failures"].append(
                    {"source": str(pdf_path), "error": str(error)}
                )
            else:
                summary["successes"].append(pdf_path.name)
                summary["ocr_pages"] += info.get("ocr_pages", 0)
                summary["image_warnings"] += len(info.get("image_warnings", []))

        success_count = len(summary["successes"])
        self.progress.emit(100, f"Finished {success_count} of {total} PDFs.")
        self.completed.emit(summary)


class CatLogo(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(260, 220)
        self.setFixedHeight(300)

    def paintEvent(self, event):
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        scale = min(self.width() / 260, self.height() / 220)
        painter.translate(
            (self.width() - 260 * scale) / 2,
            (self.height() - 220 * scale) / 2,
        )
        painter.scale(scale, scale)
        pen = QPen(QColor(TEXT), 5)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)

        face = QPainterPath()
        face.moveTo(48, 92)
        face.lineTo(31, 35)
        face.lineTo(88, 60)
        face.quadTo(130, 36, 172, 60)
        face.lineTo(229, 35)
        face.lineTo(212, 92)
        face.cubicTo(226, 144, 189, 183, 130, 185)
        face.cubicTo(71, 183, 34, 144, 48, 92)
        painter.drawPath(face)

        painter.drawLine(82, 112, 103, 112)
        painter.drawLine(157, 112, 178, 112)
        nose = QPainterPath()
        nose.moveTo(122, 133)
        nose.lineTo(130, 139)
        nose.lineTo(138, 133)
        painter.drawPath(nose)
        painter.end()


class BrandTitle(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(110)

    def paintEvent(self, event):
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        font = QFont("Sans Serif")
        font.setPointSize(64)
        font.setWeight(QFont.Weight.Medium)
        words = ("PDF", "TO", "KINDLE")
        available_width = max(1, self.width() - 32)
        while True:
            painter.setFont(font)
            metrics = painter.fontMetrics()
            widths = [metrics.horizontalAdvance(word) for word in words]
            pdf_to_gap = max(12, round(font.pointSize() * 0.22))
            to_kindle_gap = max(10, round(font.pointSize() * 0.30))
            title_width = sum(widths) + pdf_to_gap + to_kindle_gap
            if title_width <= available_width or font.pointSize() <= 24:
                break
            font.setPointSize(font.pointSize() - 1)

        start_x = (self.width() - title_width) / 2
        baseline = round((self.height() - metrics.height()) / 2 + metrics.ascent())

        painter.setPen(QColor(TEXT))
        painter.drawText(round(start_x), baseline, words[0])
        to_x = start_x + widths[0] + pdf_to_gap
        painter.drawText(round(to_x), baseline, words[1])
        kindle_x = to_x + widths[1] + to_kindle_gap
        kindle_path = QPainterPath()
        kindle_path.addText(kindle_x, baseline, font, words[2])
        gradient = QLinearGradient(
            kindle_x,
            baseline - metrics.ascent(),
            kindle_x + widths[2],
            baseline - metrics.ascent(),
        )
        gradient.setColorAt(0, QColor("#6f2bff"))
        gradient.setColorAt(1, QColor("#c48fff"))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(gradient)
        painter.drawPath(kindle_path)
        painter.end()


class ConversionOptionsDialog(QDialog):
    def __init__(self, pdf_paths, parent=None):
        super().__init__(parent)
        self.pdf_paths = [Path(path) for path in pdf_paths]
        self.setWindowTitle("Conversion options")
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
        layout.addWidget(filenames)

        output_label = QLabel("Save to")
        layout.addWidget(output_label)
        folder_row = QHBoxLayout()
        self.output_directory = QLineEdit(str(Path.cwd() / "output"))
        folder_row.addWidget(self.output_directory, 1)
        browse_button = QPushButton("Browse")
        browse_button.clicked.connect(self._choose_directory)
        folder_row.addWidget(browse_button)
        layout.addLayout(folder_row)

        layout.addWidget(QLabel("Formats"))
        self.epub_checkbox = QCheckBox("EPUB")
        self.epub_checkbox.setChecked(True)
        self.azw3_checkbox = QCheckBox("AZW3 for Kindle")
        self.azw3_checkbox.setChecked(True)
        layout.addWidget(self.epub_checkbox)
        layout.addWidget(self.azw3_checkbox)
        self.ocr_checkbox = QCheckBox("OCR scanned pages (needs Tesseract)")
        self.ocr_checkbox.setChecked(False)
        self.ocr_checkbox.setToolTip(
            "Read text from pages that have no text layer. "
            "This needs the Tesseract OCR program."
        )
        layout.addWidget(self.ocr_checkbox)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel_button = QPushButton("Cancel")
        cancel_button.clicked.connect(self.reject)
        buttons.addWidget(cancel_button)
        start_button = QPushButton("Start conversion")
        start_button.setObjectName("primaryButton")
        start_button.clicked.connect(self._start)
        buttons.addWidget(start_button)
        layout.addLayout(buttons)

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
        self.setWindowTitle("PDF to Kindle")
        self.resize(760, 700)
        self.setMinimumSize(620, 560)

        shell = QFrame()
        shell.setObjectName("shell")
        shell_layout = QVBoxLayout(shell)
        shell_layout.setContentsMargins(34, 28, 34, 28)
        shell_layout.setSpacing(12)

        shell_layout.addWidget(BrandTitle())

        shell_layout.addStretch(1)
        shell_layout.addWidget(CatLogo())
        shell_layout.addStretch(1)

        self.status_label = QLabel("Choose one or more PDFs to get started.")
        self.status_label.setObjectName("statusText")
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_label.setWordWrap(True)
        shell_layout.addWidget(self.status_label)

        self.error_label = QLabel("")
        self.error_label.setObjectName("errorText")
        self.error_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.error_label.setWordWrap(True)
        shell_layout.addWidget(self.error_label)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(False)
        shell_layout.addWidget(self.progress_bar)

        self.convert_button = QPushButton("CONVERT   ↓")
        self.convert_button.setObjectName("primaryButton")
        self.convert_button.clicked.connect(self._choose_pdfs)
        shell_layout.addWidget(self.convert_button)

        self.setCentralWidget(shell)
        self.setStyleSheet(APP_STYLESHEET)

    def _choose_pdfs(self):
        pdf_paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Choose PDFs",
            "",
            "PDF files (*.pdf)",
        )
        if not pdf_paths:
            return

        dialog = ConversionOptionsDialog(pdf_paths, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        output_directory, create_epub, create_azw3, ocr = dialog.options()
        self._start_conversion(
            pdf_paths, output_directory, create_epub, create_azw3, ocr
        )

    def _start_conversion(
        self, pdf_paths, output_directory, create_epub, create_azw3, ocr=False
    ):
        self.convert_button.setEnabled(False)
        self.progress_bar.setValue(0)
        self.error_label.clear()
        self.status_label.setText("Starting conversion…")

        self.worker = ConversionWorker(
            pdf_paths, output_directory, create_epub, create_azw3, ocr
        )
        self.worker.progress.connect(self._show_progress)
        self.worker.completed.connect(self._show_complete)
        self.worker.finished.connect(self._finish_worker)
        self.worker.start()

    def _show_progress(self, percent, message):
        self.progress_bar.setValue(percent)
        self.status_label.setText(message)

    def _show_complete(self, result):
        successes = result["successes"]
        failures = result["failures"]
        total = len(successes) + len(failures)
        ocr_pages = result.get("ocr_pages", 0)
        ocr_line = f"\nOCR read {ocr_pages} pages." if ocr_pages else ""
        image_warnings = result.get("image_warnings", 0)
        warning_line = f"\nImage warnings: {image_warnings}." if image_warnings else ""
        self.status_label.setText(
            f"Finished: {len(successes)} of {total} PDFs converted."
            f"{ocr_line}{warning_line}\n"
            f"Output folder: {result['output_root']}"
        )
        self.error_label.setText(
            "\n".join(
                f"{failure['source']}: {failure['error']}" for failure in failures
            )
        )
        self.progress_bar.setValue(100)

    def _finish_worker(self):
        self.convert_button.setEnabled(True)
        if self.worker is not None:
            self.worker.deleteLater()
            self.worker = None


APP_STYLESHEET = f"""
QMainWindow, QDialog {{ background: {BACKGROUND}; color: {TEXT}; }}
QFrame#shell {{ background: {BACKGROUND}; border: 1px solid #37343d; }}
QLabel {{ color: {TEXT}; font-size: 11pt; }}
QLabel#dialogHeading {{ font-size: 16pt; font-weight: 700; }}
QLabel#mutedText, QLabel#statusText {{ color: {MUTED}; }}
QLabel#errorText {{ color: #ff7777; }}
QLineEdit {{ background: #1b1920; color: {TEXT}; border: 1px solid #3a3542;
             border-radius: 5px; padding: 8px; }}
QCheckBox {{ color: {TEXT}; spacing: 8px; }}
QCheckBox::indicator {{ width: 16px; height: 16px; }}
QProgressBar {{ background: #29252f; border: 0; border-radius: 5px; height: 10px; }}
QProgressBar::chunk {{ background: {PURPLE}; border-radius: 5px; }}
QPushButton {{ background: #24212a; color: {TEXT}; border: 0; border-radius: 6px;
               padding: 9px 14px; }}
QPushButton:hover {{ background: #34303a; }}
QPushButton:disabled {{ color: #aaa; background: #393640; }}
QPushButton#primaryButton {{ background: {PURPLE}; color: white; font-weight: 700;
                             padding: 13px 24px; }}
QPushButton#primaryButton:hover {{ background: #a46aff; }}
"""


def main():
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("PDF to Kindle")
    window = KindleConverterWindow()
    window.show()
    return app.exec()
