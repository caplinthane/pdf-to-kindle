# Licensed under GNU AGPL-3.0-only. See LICENSE.
"""Painted widgets for the desktop app."""

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QPainter,
    QPainterPath,
)
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import QWidget

from .theme import (
    ACCENT,
    ASSETS_DIR,
    BODY_FONT,
    HEADING_FONT,
    MUTED,
    SUBTITLE,
    TEXT,
)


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
