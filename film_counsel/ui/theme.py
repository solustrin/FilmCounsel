"""Handcrafted editorial cinema theme, color palette, and typographic poster fallback."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QLinearGradient, QPainter, QPen, QPixmap

from film_counsel.models import Film

# Editorial Cinema Palette (matte obsidian, warm ivory, antique gold, muted crimson)
PALETTE = {
    "bg": "#111216",
    "rail": "#0D0E12",
    "surface": "#181A20",
    "surface_alt": "#1F222A",
    "surface_hover": "#252933",
    "border": "#2A2E38",
    "border_strong": "#3B404E",
    "text": "#F1EEE8",
    "text_secondary": "#A0A5B0",
    "text_muted": "#6C727E",
    "gold": "#D4A359",
    "gold_soft": "#2D2519",
    "gold_hover": "#E2B56E",
    "crimson": "#C44536",
    "crimson_soft": "#2D1917",
    "sage": "#5A9B76",
    "sage_soft": "#192B22",
}

_GENRE_ACCENTS: dict[str, tuple[str, str]] = {
    "Action": ("#3B211E", "#C44536"),
    "Adventure": ("#2F271B", "#D4A359"),
    "Animation": ("#1D2B34", "#6AA0B8"),
    "Biography": ("#2A2520", "#C59E68"),
    "Comedy": ("#31291B", "#DBB25F"),
    "Crime": ("#2A1E22", "#B84C4C"),
    "Documentary": ("#1F2B28", "#659C89"),
    "Drama": ("#21242E", "#9AA8C6"),
    "Family": ("#242C24", "#7AA67C"),
    "Fantasy": ("#262033", "#9A84C2"),
    "Film-Noir": ("#1F2024", "#A4A7B0"),
    "History": ("#2E241C", "#C2925E"),
    "Horror": ("#2D1819", "#BF4343"),
    "Music": ("#2B212A", "#BA7EA8"),
    "Musical": ("#30222A", "#C97D9D"),
    "Mystery": ("#1D232E", "#7B93B8"),
    "Romance": ("#312026", "#C86F83"),
    "Sci-Fi": ("#1A2630", "#689DB5"),
    "Sport": ("#202B22", "#74A874"),
    "Thriller": ("#2A1F20", "#BD5348"),
    "War": ("#29271F", "#B09D65"),
    "Western": ("#32231A", "#C9854C"),
}


def render_placeholder_poster(film: Film, width: int = 120, height: int = 180) -> QPixmap:
    """Paint a refined editorial Criterion-style typographic poster when artwork is unavailable."""
    pix = QPixmap(width, height)
    pix.fill(QColor("#14161B"))

    primary_genre = film.genres[0] if film.genres else "Drama"
    bg_hex, accent_hex = _GENRE_ACCENTS.get(primary_genre, ("#22252E", "#D4A359"))

    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

    grad = QLinearGradient(0, 0, width, height)
    grad.setColorAt(0.0, QColor(bg_hex))
    grad.setColorAt(1.0, QColor("#101216"))
    p.fillRect(0, 0, width, height, QBrush(grad))

    # Editorial top accent rule
    p.fillRect(0, 0, width, max(3, height // 55), QColor(accent_hex))

    # Subtle inset frame
    margin = max(5, width // 16)
    inner_rect = QRectF(margin, margin, width - 2 * margin, height - 2 * margin)
    p.setPen(QPen(QColor(255, 255, 255, 24), 1))
    p.drawRect(inner_rect)

    p.save()
    p.setClipRect(inner_rect.adjusted(2, 2, -2, -2))

    # Genre eyebrow
    eyebrow_pt = 5.5 if width < 80 else max(7, width // 18)
    eyebrow_font = QFont("Segoe UI")
    eyebrow_font.setPointSizeF(eyebrow_pt)
    eyebrow_font.setWeight(QFont.Weight.DemiBold)
    eyebrow_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.8 if width < 80 else 1.1)
    p.setFont(eyebrow_font)
    p.setPen(QColor(accent_hex))
    p.drawText(
        QRectF(margin + 3, margin + 4, width - 2 * margin - 6, height * 0.18),
        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
        primary_genre.upper(),
    )

    # Serif title (scales gracefully for compact card thumbnails vs large dossier posters)
    if width < 80:
        title_pt = 6.5 if len(film.title) > 20 else 7.5
        display_title = film.title if len(film.title) <= 28 else film.title[:26].rstrip() + "…"
    else:
        title_pt = 12.5 if len(film.title) > 28 else 15.0
        display_title = film.title

    title_font = QFont("Georgia")
    title_font.setPointSizeF(title_pt)
    title_font.setWeight(QFont.Weight.Bold)
    p.setFont(title_font)
    p.setPen(QColor("#F1EEE8"))
    p.drawText(
        QRectF(margin + 3, height * 0.24, width - 2 * margin - 6, height * 0.52),
        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextWordWrap,
        display_title,
    )

    # Bottom year & rating footer
    foot_font = QFont("Segoe UI")
    foot_font.setPointSizeF(5.5 if width < 80 else max(7.5, width // 17))
    p.setFont(foot_font)
    p.setPen(QColor("#A0A5B0"))
    footer_left = str(film.year) if film.year else ""
    foot_h = 14 if width < 80 else 18
    p.drawText(
        QRectF(margin + 3, height - margin - foot_h - 1, width - 2 * margin - 6, foot_h),
        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom,
        footer_left,
    )
    if film.rating is not None:
        p.setPen(QColor("#D4A359"))
        p.drawText(
            QRectF(margin + 3, height - margin - foot_h - 1, width - 2 * margin - 6, foot_h),
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom,
            f"★ {film.rating:.1f}",
        )

    p.restore()

    p.end()
    return pix


APP_STYLESHEET = f"""
QMainWindow, QWidget {{
    background-color: {PALETTE['bg']};
    color: {PALETTE['text']};
    font-family: "Segoe UI", "Helvetica Neue", Arial, sans-serif;
    font-size: 13px;
}}

QWidget#NavRail {{
    background-color: {PALETTE['rail']};
    border-right: 1px solid {PALETTE['border']};
}}

QWidget#InspectorPane {{
    background-color: {PALETTE['rail']};
    border-left: 1px solid {PALETTE['border']};
}}

QLabel#BrandTitle {{
    font-family: "Georgia", "Times New Roman", serif;
    font-size: 18px;
    font-weight: 700;
    color: {PALETTE['text']};
    letter-spacing: 0.4px;
    background: transparent;
}}

QLabel#BrandSub {{
    font-size: 10px;
    font-weight: 600;
    color: {PALETTE['gold']};
    letter-spacing: 1.6px;
    background: transparent;
}}

QLabel#PageTitle {{
    font-family: "Georgia", "Times New Roman", serif;
    font-size: 24px;
    font-weight: 700;
    color: {PALETTE['text']};
    background: transparent;
}}

QLabel#PageSubtitle {{
    font-size: 13px;
    color: {PALETTE['text_secondary']};
    background: transparent;
}}

QLabel#SectionHeading {{
    font-size: 11px;
    font-weight: 700;
    color: {PALETTE['text_muted']};
    letter-spacing: 1.3px;
    background: transparent;
}}

QPushButton#NavButton {{
    text-align: left;
    padding: 10px 14px;
    border-radius: 6px;
    border: 1px solid transparent;
    background: transparent;
    color: {PALETTE['text_secondary']};
    font-size: 13px;
    font-weight: 500;
}}

QPushButton#NavButton:hover {{
    background-color: {PALETTE['surface']};
    color: {PALETTE['text']};
}}

QPushButton#NavButton[active="true"] {{
    background-color: {PALETTE['surface_alt']};
    border: 1px solid {PALETTE['border']};
    border-left: 3px solid {PALETTE['gold']};
    color: {PALETTE['text']};
    font-weight: 600;
}}

QPushButton {{
    background-color: {PALETTE['surface_alt']};
    color: {PALETTE['text']};
    border: 1px solid {PALETTE['border']};
    border-radius: 6px;
    padding: 7px 14px;
    font-weight: 500;
}}

QPushButton:hover {{
    background-color: {PALETTE['surface_hover']};
    border-color: {PALETTE['border_strong']};
}}

QPushButton:pressed {{
    background-color: {PALETTE['surface']};
}}

QPushButton:disabled {{
    color: {PALETTE['text_muted']};
    background-color: {PALETTE['surface']};
}}

QPushButton#PrimaryButton {{
    background-color: {PALETTE['gold']};
    color: #111216;
    border: 1px solid {PALETTE['gold']};
    font-weight: 700;
}}

QPushButton#PrimaryButton:hover {{
    background-color: {PALETTE['gold_hover']};
    border-color: {PALETTE['gold_hover']};
}}

QPushButton#DangerButton {{
    background-color: transparent;
    color: {PALETTE['crimson']};
    border: 1px solid {PALETTE['crimson_soft']};
}}

QPushButton#DangerButton:hover {{
    background-color: {PALETTE['crimson_soft']};
    border-color: {PALETTE['crimson']};
}}

QPushButton#GenrePill {{
    background-color: {PALETTE['surface']};
    color: {PALETTE['text_secondary']};
    border: 1px solid {PALETTE['border']};
    border-radius: 14px;
    padding: 4px 11px;
    font-size: 12px;
    font-weight: 500;
}}

QPushButton#GenrePill:hover {{
    color: {PALETTE['text']};
    border-color: {PALETTE['border_strong']};
}}

QPushButton#GenrePill:checked {{
    background-color: {PALETTE['gold_soft']};
    color: {PALETTE['gold']};
    border: 1px solid {PALETTE['gold']};
    font-weight: 600;
}}

QPushButton#PresetCard {{
    text-align: left;
    background-color: {PALETTE['surface']};
    border: 1px solid {PALETTE['border']};
    border-radius: 8px;
    padding: 10px 14px;
}}

QPushButton#PresetCard:hover {{
    background-color: {PALETTE['surface_alt']};
    border-color: {PALETTE['border_strong']};
}}

QPushButton#PresetCard:checked {{
    background-color: {PALETTE['gold_soft']};
    border: 1px solid {PALETTE['gold']};
    color: {PALETTE['gold']};
}}

QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QPlainTextEdit {{
    background-color: {PALETTE['surface']};
    color: {PALETTE['text']};
    border: 1px solid {PALETTE['border']};
    border-radius: 6px;
    padding: 6px 10px;
    selection-background-color: {PALETTE['gold']};
    selection-color: #111216;
}}

QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QPlainTextEdit:focus {{
    border: 1px solid {PALETTE['gold']};
}}

QComboBox {{
    padding-right: 26px;
}}

QComboBox::drop-down {{
    subcontrol-origin: padding;
    subcontrol-position: top right;
    width: 24px;
    border-left: 1px solid {PALETTE['border']};
    border-top-right-radius: 6px;
    border-bottom-right-radius: 6px;
    background-color: {PALETTE['surface_alt']};
}}

QComboBox::down-arrow {{
    width: 0px;
    height: 0px;
    border-left: 5px solid transparent;
    border-right: 5px solid transparent;
    border-top: 6px solid {PALETTE['gold']};
}}

QSpinBox, QDoubleSpinBox {{
    padding-right: 24px;
}}

QSpinBox::up-button, QDoubleSpinBox::up-button {{
    subcontrol-origin: border;
    subcontrol-position: top right;
    width: 22px;
    border-left: 1px solid {PALETTE['border']};
    border-bottom: 1px solid {PALETTE['border']};
    border-top-right-radius: 6px;
    background-color: {PALETTE['surface_alt']};
}}

QSpinBox::down-button, QDoubleSpinBox::down-button {{
    subcontrol-origin: border;
    subcontrol-position: bottom right;
    width: 22px;
    border-left: 1px solid {PALETTE['border']};
    border-bottom-right-radius: 6px;
    background-color: {PALETTE['surface_alt']};
}}

QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover,
QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover {{
    background-color: {PALETTE['surface_hover']};
}}

QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{
    width: 0px;
    height: 0px;
    border-left: 4px solid transparent;
    border-right: 4px solid transparent;
    border-bottom: 5px solid {PALETTE['gold']};
}}

QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{
    width: 0px;
    height: 0px;
    border-left: 4px solid transparent;
    border-right: 4px solid transparent;
    border-top: 5px solid {PALETTE['gold']};
}}

QComboBox QAbstractItemView {{
    background-color: {PALETTE['surface_alt']};
    color: {PALETTE['text']};
    border: 1px solid {PALETTE['border_strong']};
    selection-background-color: {PALETTE['gold_soft']};
    selection-color: {PALETTE['gold']};
    padding: 4px;
}}

QFrame#FilmCard {{
    background-color: {PALETTE['surface']};
    border: 1px solid {PALETTE['border']};
    border-radius: 8px;
}}

QFrame#FilmCard:hover {{
    background-color: {PALETTE['surface_alt']};
    border-color: {PALETTE['border_strong']};
}}

QFrame#FilmCard[selected="true"] {{
    background-color: {PALETTE['surface_alt']};
    border: 1px solid {PALETTE['gold']};
}}

QFrame#PanelBox {{
    background-color: {PALETTE['surface']};
    border: 1px solid {PALETTE['border']};
    border-radius: 8px;
}}

QProgressBar {{
    background-color: {PALETTE['surface_alt']};
    border: 1px solid {PALETTE['border']};
    border-radius: 4px;
    height: 8px;
    text-align: center;
}}

QProgressBar::chunk {{
    background-color: {PALETTE['gold']};
    border-radius: 3px;
}}

QScrollArea {{
    border: none;
    background: transparent;
}}

QScrollBar:vertical {{
    background: transparent;
    width: 9px;
    margin: 2px;
}}

QScrollBar::handle:vertical {{
    background: {PALETTE['border_strong']};
    min-height: 28px;
    border-radius: 4px;
}}

QScrollBar::handle:vertical:hover {{
    background: {PALETTE['text_muted']};
}}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}

QCheckBox {{
    spacing: 8px;
    color: {PALETTE['text_secondary']};
    background: transparent;
}}

QCheckBox::indicator {{
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1px solid {PALETTE['border_strong']};
    background-color: {PALETTE['surface']};
}}

QCheckBox::indicator:checked {{
    background-color: {PALETTE['gold']};
    border-color: {PALETTE['gold']};
}}
"""
