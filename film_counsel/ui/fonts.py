"""Bundled rounded static custom typography loader (Nunito) for effortless readability."""

from __future__ import annotations

from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import QApplication

from film_counsel.config import get_assets_dir

UI_FONT = "Nunito"
DISPLAY_FONT = "Nunito"

_LOADED = False


def load_custom_fonts(app: QApplication | None = None) -> tuple[str, str]:
    """Register bundled static Nunito TTF weights with Qt and set clean app defaults."""
    global _LOADED
    if not _LOADED:
        fonts_dir = get_assets_dir() / "fonts"
        if fonts_dir.exists():
            for ttf in sorted(fonts_dir.glob("*.ttf")):
                QFontDatabase.addApplicationFont(str(ttf))
        _LOADED = True

    if app is not None:
        base_font = QFont(UI_FONT, 10)
        base_font.setWeight(QFont.Weight.Medium)
        base_font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
        app.setFont(base_font)

    return UI_FONT, DISPLAY_FONT
