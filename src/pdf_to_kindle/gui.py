"""PyQt desktop interface for converting PDFs for Kindle."""

import sys
from pathlib import Path

from PyQt6.QtCore import QThread, Qt, pyqtSignal
from PyQt6.QtGui import QPainter, QPainterPath, QPen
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
    QPushButton,
    QProgressBar,
    QVBoxLayout,
    QWidget,
)

from .converter import convert_pdf


PURPLE = "#8b43ff"
BACKGROUND = "#08080b"
PANEL = "#111116"
TEXT = "#f5f2fa"
MUTED = "#a6a1b0"


class ConversionWorker(QThread):
    progress = pyqtSignal(int, str)
    completed = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(self, pdf_path, output_directory, create_epub, create_azw3):
        super().__init__()
        self.pdf_path = pdf_path
        self.output_directory = output_directory
        self.create_epub = create_epub
        self.create_azw3 = create_azw3

    def run(self):
        try:
            result = convert_pdf(
                self.pdf_path,
                self.output_directory,
                create_epub=self.create_epub,
                create_azw3=self.create_azw3,
                progress_callback=self.progress.emit,
            )
        except Exception as error:
            self.failed.emit(str(error))
        else:
            self.completed.emit(result)


class CatLogo(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(260, 220)

    def paintEvent(self, event):
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.scale(self.width() / 260, self.height() / 220)
        pen = QPen(TEXT, 5)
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


class ConversionOptionsDialog(QDialog):
    def __init__(self, pdf_path, parent=None):
        super().__init__(parent)
        self.pdf_path = Path(pdf_path)
        self.setWindowTitle("Conversion options")
        self.setModal(True)
        self.setMinimumWidth(460)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(12)

        heading = QLabel("Conversion options")
        heading.setObjectName("dialogHeading")
        layout.addWidget(heading)

        filename = QLabel(self.pdf_path.name)
        filename.setObjectName("mutedText")
        filename.setWordWrap(True)
        layout.addWidget(filename)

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

        title_row = QHBoxLayout()
        title_row.addStretch(1)
        pdf_title = QLabel("PDF TO")
        pdf_title.setObjectName("titleText")
        kindle_title = QLabel(" KINDLE")
        kindle_title.setObjectName("brandText")
        title_row.addWidget(pdf_title)
        title_row.addWidget(kindle_title)
        title_row.addStretch(1)
        shell_layout.addLayout(title_row)

        shell_layout.addStretch(1)
        shell_layout.addWidget(CatLogo())
        shell_layout.addStretch(1)

        self.status_label = QLabel("Choose a PDF to get started.")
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
        self.convert_button.clicked.connect(self._choose_pdf)
        shell_layout.addWidget(self.convert_button)

        self.setCentralWidget(shell)
        self.setStyleSheet(APP_STYLESHEET)

    def _choose_pdf(self):
        pdf_path, _ = QFileDialog.getOpenFileName(
            self,
            "Choose a PDF",
            "",
            "PDF files (*.pdf);;All files (*)",
        )
        if not pdf_path:
            return

        dialog = ConversionOptionsDialog(pdf_path, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        output_directory, create_epub, create_azw3 = dialog.options()
        self._start_conversion(
            pdf_path, output_directory, create_epub, create_azw3
        )

    def _start_conversion(self, pdf_path, output_directory, create_epub, create_azw3):
        self.convert_button.setEnabled(False)
        self.progress_bar.setValue(0)
        self.error_label.clear()
        self.status_label.setText("Starting conversion…")

        self.worker = ConversionWorker(
            pdf_path, output_directory, create_epub, create_azw3
        )
        self.worker.progress.connect(self._show_progress)
        self.worker.completed.connect(self._show_complete)
        self.worker.failed.connect(self._show_error)
        self.worker.finished.connect(self._finish_worker)
        self.worker.start()

    def _show_progress(self, percent, message):
        self.progress_bar.setValue(percent)
        self.status_label.setText(message)

    def _show_complete(self, result):
        paths = "\n".join(str(path) for path in result["paths"].values())
        self.status_label.setText(f"Done. Saved:\n{paths}")
        self.progress_bar.setValue(100)

    def _show_error(self, message):
        self.error_label.setText(message)
        self.status_label.setText("Conversion failed.")

    def _finish_worker(self):
        self.convert_button.setEnabled(True)
        if self.worker is not None:
            self.worker.deleteLater()
            self.worker = None


APP_STYLESHEET = f"""
QMainWindow, QDialog {{ background: {BACKGROUND}; color: {TEXT}; }}
QFrame#shell {{ background: {BACKGROUND}; border: 1px solid #37343d; }}
QLabel {{ color: {TEXT}; font-size: 11pt; }}
QLabel#titleText, QLabel#brandText {{ font-size: 23pt; }}
QLabel#brandText {{ color: {PURPLE}; font-weight: 700; }}
QLabel#dialogHeading {{ font-size: 16pt; font-weight: 700; }}
QLabel#mutedText, QLabel#statusText {{ color: {MUTED}; }}
QLabel#errorText {{ color: #ff7777; }}
QLineEdit {{ background: #1b1920; color: {TEXT}; border: 1px solid #3a3542;
             border-radius: 5px; padding: 8px; }}
QCheckBox {{ spacing: 8px; }}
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
