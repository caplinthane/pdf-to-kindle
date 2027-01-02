"""Offscreen tests for the desktop window, dialog and worker."""

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PyQt6.QtCore import QMimeData, QSettings, QUrl
from PyQt6.QtWidgets import QApplication, QDialog, QLabel

from pdf_to_kindle import gui
from pdf_to_kindle.gui import dialog as dialog_module


@pytest.fixture(scope="module")
def app():
    application = QApplication.instance() or QApplication([])
    gui.load_fonts()
    yield application


@pytest.fixture
def window(app):
    win = gui.KindleConverterWindow()
    win.resize(760, 700)
    win.show()
    app.processEvents()
    yield win
    win.close()
    app.processEvents()


def _file_row_names(window):
    names = []
    for index in range(window.files_box.count()):
        widget = window.files_box.itemAt(index).widget()
        if widget is None:
            continue
        label = widget.findChild(QLabel)
        if label is not None:
            names.append(label.text())
    return names


def test_selected_files_and_clear(window, tmp_path):
    first = tmp_path / "one.pdf"
    second = tmp_path / "two.pdf"
    first.write_bytes(b"%PDF")
    second.write_bytes(b"%PDF")

    window._set_selected_files([first, second, first])
    assert [path.name for path in window.selected_paths] == ["one.pdf", "two.pdf"]
    assert window.files_card.isVisible()
    assert _file_row_names(window) == ["one.pdf", "two.pdf"]
    assert window.convert_button.isEnabled()
    assert window.worker is None

    window._clear_selection()
    assert window.selected_paths == []
    assert not window.files_card.isVisible()
    assert not window.convert_button.isEnabled()
    assert "Choose or drop PDFs" in window.status_label.text()


def test_remove_one_file(window, tmp_path):
    first = tmp_path / "one.pdf"
    second = tmp_path / "two.pdf"
    first.write_bytes(b"%PDF")
    second.write_bytes(b"%PDF")
    window._set_selected_files([first, second])

    window._remove_selected_file(second)
    assert [path.name for path in window.selected_paths] == ["one.pdf"]
    assert _file_row_names(window) == ["one.pdf"]
    assert window.convert_button.isEnabled()

    window._remove_selected_file(first)
    assert window.selected_paths == []
    assert not window.files_card.isVisible()
    assert not window.convert_button.isEnabled()


def test_drag_accepts_only_pdf_files(window, tmp_path):
    pdf = tmp_path / "book.pdf"
    other = tmp_path / "notes.txt"
    pdf.write_bytes(b"%PDF")
    other.write_text("notes")

    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(pdf)), QUrl.fromLocalFile(str(other))])
    paths = window._pdf_paths_from_mime(mime)
    assert paths == [pdf]

    window._set_selected_files(paths)
    assert [path.name for path in window.selected_paths] == ["book.pdf"]


def test_progress_and_step_label(window):
    window._show_progress(40, "Finished 2 of 5: book.pdf")
    window._show_step("book.pdf", "Creating EPUB…")
    assert window.progress_bar.value() == 40
    assert window.status_label.text() == "Finished 2 of 5: book.pdf"
    assert window.step_label.isVisible()
    assert "book.pdf — Creating EPUB…" == window.step_label.text()


def test_result_panel_shows_success_and_failure(window, tmp_path):
    window._show_complete(
        {
            "successes": ["good.pdf"],
            "failures": [{"source": "/x/bad.pdf", "error": "damaged file"}],
            "results": [
                {"name": "good.pdf", "error": None, "formats": ["EPUB", "AZW3"]},
                {"name": "bad.pdf", "error": "damaged file"},
            ],
            "output_root": str(tmp_path),
            "ocr_pages": 3,
            "image_warnings": 1,
            "total": 2,
            "cancelled": False,
        }
    )
    text = window.result_label.text()
    assert window.result_card.isVisible()
    assert "good.pdf" in text and "EPUB, AZW3" in text
    assert "bad.pdf" in text and "damaged file" in text
    assert "Finished: 1 of 2 PDFs converted." in window.status_label.text()
    assert "OCR read 3 pages." in window.status_label.text()
    assert window.progress_bar.value() == 100
    assert window.open_output_button.isEnabled()
    assert window.last_output_root == str(tmp_path)


def test_cancelled_result_keeps_progress(window, tmp_path):
    window.progress_bar.setValue(60)
    window._show_complete(
        {
            "successes": ["one.pdf"],
            "failures": [],
            "results": [{"name": "one.pdf", "error": None, "formats": ["EPUB"]}],
            "output_root": str(tmp_path),
            "ocr_pages": 0,
            "image_warnings": 0,
            "total": 3,
            "cancelled": True,
        }
    )
    assert "Conversion cancelled: 1 of 3 PDFs converted." in window.status_label.text()
    assert window.progress_bar.value() == 60


def test_cancel_button_switches_mode(window):
    class FakeWorker:
        cancelled = False

        def cancel(self):
            self.cancelled = True

    window.selected_paths = [Path("book.pdf")]
    window.worker = FakeWorker()
    window._set_convert_mode(True)
    assert window.convert_button.text() == "Cancel"
    assert not window.choose_button.isEnabled()
    assert window.convert_button.isEnabled()

    window._convert_action()
    assert window.worker.cancelled is True
    assert window._cancelling is True
    assert window.convert_button.text() == "Stopping…"
    assert not window.convert_button.isEnabled()
    assert "Cancelling conversion…" in window.status_label.text()

    window.worker = None
    window._cancelling = False
    window._set_convert_mode(False)
    assert window.convert_button.text() == "CONVERT   ↓"
    assert window.choose_button.isEnabled()
    assert window.convert_button.isEnabled()


def test_dialog_saves_and_restores_settings(app, tmp_path):
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    dialog = gui.ConversionOptionsDialog(["one.pdf"], None, settings)
    dialog.output_directory.setText(str(tmp_path / "books"))
    dialog.azw3_checkbox.setChecked(False)
    dialog.ocr_checkbox.setChecked(True)
    dialog._start()
    assert dialog.result() == QDialog.DialogCode.Accepted
    dialog.close()

    second = gui.ConversionOptionsDialog(["one.pdf"], None, settings)
    assert second.output_directory.text() == str(tmp_path / "books")
    assert second.epub_checkbox.isChecked()
    assert not second.azw3_checkbox.isChecked()
    assert second.ocr_checkbox.isChecked()
    second.close()


def test_window_saves_geometry(app, tmp_path):
    settings = QSettings(str(tmp_path / "window.ini"), QSettings.Format.IniFormat)
    first = gui.KindleConverterWindow(settings)
    first.resize(700, 620)
    first.show()
    app.processEvents()
    first.close()
    app.processEvents()
    assert settings.value("window/geometry") is not None

    second = gui.KindleConverterWindow(settings)
    second.show()
    app.processEvents()
    assert second.size().width() == 700
    assert second.size().height() == 620
    second.close()


def test_dialog_options_and_validation(app, tmp_path, monkeypatch):
    warnings = []
    monkeypatch.setattr(
        dialog_module.QMessageBox,
        "warning",
        lambda *args: warnings.append(args),
    )
    dialog = gui.ConversionOptionsDialog(["one.pdf", "two.pdf"])
    dialog.output_directory.setText(str(tmp_path))
    dialog.azw3_checkbox.setChecked(False)
    assert dialog.options() == (str(tmp_path), True, False, False)

    dialog.epub_checkbox.setChecked(False)
    dialog._start()
    assert dialog.result() == 0
    assert warnings
    dialog.epub_checkbox.setChecked(True)
    dialog._start()
    assert dialog.result() == QDialog.DialogCode.Accepted
    dialog.close()
