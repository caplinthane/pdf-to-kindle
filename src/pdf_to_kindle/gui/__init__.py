# Licensed under GNU AGPL-3.0-only. See LICENSE.
"""PyQt desktop interface for converting PDFs for Kindle."""

import sys

from PyQt6.QtGui import QFont, QIcon
from PyQt6.QtWidgets import QApplication

from .dialog import ConversionOptionsDialog
from .theme import (
    ACCENT,
    APP_STYLESHEET,
    ASSETS_DIR,
    BACKGROUND,
    BODY_FONT,
    CHECK_ICON,
    FONT_DIR,
    HEADING_FONT,
    MUTED,
    PANEL,
    SUBTITLE,
    TEXT,
    load_fonts,
)
from .widgets import BrandTitle, CatLogo
from .window import KindleConverterWindow
from .worker import ConversionWorker

__all__ = [
    "ACCENT",
    "APP_STYLESHEET",
    "ASSETS_DIR",
    "BACKGROUND",
    "BODY_FONT",
    "BrandTitle",
    "CHECK_ICON",
    "CatLogo",
    "ConversionOptionsDialog",
    "ConversionWorker",
    "FONT_DIR",
    "HEADING_FONT",
    "KindleConverterWindow",
    "MUTED",
    "PANEL",
    "QFont",
    "SUBTITLE",
    "TEXT",
    "load_fonts",
    "main",
]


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
