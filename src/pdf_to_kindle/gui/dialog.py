# Licensed under GNU AGPL-3.0-only. See LICENSE.
"""Conversion options dialog for the desktop app."""

from pathlib import Path

from PyQt6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from .theme import APP_STYLESHEET


class ConversionOptionsDialog(QDialog):
    def __init__(self, pdf_paths, parent=None, settings=None):
        super().__init__(parent)
        self.pdf_paths = [Path(path) for path in pdf_paths]
        self.settings = settings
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

        if settings is not None:
            saved_directory = settings.value("output_directory", "", type=str)
            if saved_directory:
                self.output_directory.setText(saved_directory)
            self.epub_checkbox.setChecked(
                settings.value("formats/epub", True, type=bool)
            )
            self.azw3_checkbox.setChecked(
                settings.value("formats/azw3", True, type=bool)
            )
            self.ocr_checkbox.setChecked(settings.value("ocr", False, type=bool))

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
        self._save_settings()
        self.accept()

    def _save_settings(self):
        if self.settings is None:
            return
        self.settings.setValue("output_directory", self.output_directory.text().strip())
        self.settings.setValue("formats/epub", self.epub_checkbox.isChecked())
        self.settings.setValue("formats/azw3", self.azw3_checkbox.isChecked())
        self.settings.setValue("ocr", self.ocr_checkbox.isChecked())

    def options(self):
        return (
            self.output_directory.text().strip(),
            self.epub_checkbox.isChecked(),
            self.azw3_checkbox.isChecked(),
            self.ocr_checkbox.isChecked(),
        )
