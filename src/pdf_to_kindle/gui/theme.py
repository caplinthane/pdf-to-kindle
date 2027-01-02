# Licensed under GNU AGPL-3.0-only. See LICENSE.
"""Colours, fonts and stylesheet for the desktop app."""

from pathlib import Path

from PyQt6.QtGui import QFontDatabase

ACCENT = "#22c55e"
BACKGROUND = "#08080b"
PANEL = "#111116"
TEXT = "#f5f2fa"
MUTED = "#b8b3c4"
HEADING_FONT = "Lexend"
BODY_FONT = "Lexend"
SUBTITLE = "EPUB and AZW3 converter"
ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"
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
