"""Warm, eye-friendly editorial cinema theme with bundled Plus Jakarta Sans + Lora typography."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QLinearGradient, QPainter, QPen, QPixmap

from film_counsel.models import Film
from film_counsel.ui.fonts import DISPLAY_FONT, UI_FONT
from film_counsel.ui.icons import ensure_qss_control_svgs, svg_pixmap

# Warm low-glare cinema palette (gentle on the eyes, avoids harsh #000/#FFF contrast)
ACCENT_THEMES: dict[str, tuple[str, str, str, str]] = {
    # key: (label, primary, hover, soft_bg)
    "gold": ("Champagne Gold", "#D8AA62", "#E6BB76", "#2A2317"),
    "crimson": ("Cinema Crimson", "#D66558", "#E37B6F", "#2D1A19"),
    "emerald": ("Sage Emerald", "#63B086", "#78C299", "#182B21"),
    "slate": ("Nordic Blue", "#6CA4D4", "#84B6E0", "#192633"),
}

PALETTE = {
    "bg": "#111317",
    "topbar": "#14171D",
    "surface": "#191C23",
    "surface_alt": "#21252F",
    "surface_hover": "#282D39",
    "border": "#262B36",
    "border_strong": "#373E4F",
    "text": "#EAE7E0",
    "text_secondary": "#9EA4B2",
    "text_muted": "#6E7484",
    "gold": "#D8AA62",
    "gold_soft": "#2A2317",
    "gold_hover": "#E6BB76",
    "crimson": "#D1584A",
    "crimson_soft": "#2B1918",
    "sage": "#65AC84",
    "sage_soft": "#182A21",
}


def apply_accent_theme(theme_key: str) -> None:
    """Update active accent tokens in PALETTE to the selected cinema theme."""
    _, primary, hover, soft = ACCENT_THEMES.get(theme_key, ACCENT_THEMES["gold"])
    PALETTE["gold"] = primary
    PALETTE["gold_hover"] = hover
    PALETTE["gold_soft"] = soft

_GENRE_ACCENTS: dict[str, tuple[str, str]] = {
    "Action": ("#331E1C", "#D1584A"),
    "Adventure": ("#2C2418", "#D8AA62"),
    "Animation": ("#1B2832", "#6FA5BE"),
    "Biography": ("#28221D", "#C8A16C"),
    "Comedy": ("#2E271A", "#DFB766"),
    "Crime": ("#281C20", "#C35656"),
    "Documentary": ("#1C2825", "#6BA28F"),
    "Drama": ("#1E222D", "#9DAAC8"),
    "Family": ("#212A22", "#7EAB80"),
    "Fantasy": ("#241E30", "#9E89C6"),
    "Film-Noir": ("#1C1E23", "#A6AAB4"),
    "History": ("#2A221A", "#C69764"),
    "Horror": ("#2B1718", "#C44A4A"),
    "Music": ("#291F28", "#BE82AC"),
    "Musical": ("#2E2028", "#CD81A1"),
    "Mystery": ("#1B212D", "#8098BD"),
    "Romance": ("#2E1E24", "#CC7488"),
    "Sci-Fi": ("#18242E", "#6CA2BA"),
    "Sport": ("#1E2920", "#78AC78"),
    "Thriller": ("#281D1E", "#C1594E"),
    "War": ("#27251D", "#B4A16A"),
    "Western": ("#2F2118", "#CD8950"),
}


def render_placeholder_poster(film: Film, width: int = 196, height: int = 288) -> QPixmap:
    """Paint a refined typographic poster fallback using Lora and Plus Jakarta Sans."""
    pix = QPixmap(width, height)
    pix.fill(QColor("#151820"))

    primary_genre = film.genres[0] if film.genres else "Cinema"
    bg_hex, accent_hex = _GENRE_ACCENTS.get(primary_genre, ("#1E222D", "#D8AA62"))

    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

    grad = QLinearGradient(0, 0, width, height)
    grad.setColorAt(0.0, QColor(bg_hex))
    grad.setColorAt(1.0, QColor("#111317"))
    p.fillRect(0, 0, width, height, QBrush(grad))

    p.fillRect(0, 0, width, max(3, height // 65), QColor(accent_hex))

    margin = max(7, width // 13)
    inner_rect = QRectF(margin, margin, width - 2 * margin, height - 2 * margin)
    p.setPen(QPen(QColor(255, 255, 255, 20), 1))
    p.drawRect(inner_rect)

    p.save()
    p.setClipRect(inner_rect.adjusted(2, 2, -2, -2))

    eyebrow_font = QFont(UI_FONT)
    eyebrow_font.setPointSizeF(5.5 if width < 80 else max(7.5, width / 24.0))
    eyebrow_font.setWeight(QFont.Weight.DemiBold)
    eyebrow_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.8 if width < 80 else 1.3)
    p.setFont(eyebrow_font)
    p.setPen(QColor(accent_hex))
    p.drawText(
        QRectF(margin + 5, margin + 7, width - 2 * margin - 10, height * 0.16),
        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
        primary_genre.upper(),
    )

    if width < 80:
        title_pt = 6.5 if len(film.title) > 18 else 7.5
        display_title = film.title if len(film.title) <= 24 else film.title[:22].rstrip() + "..."
    else:
        title_pt = 12.0 if len(film.title) > 28 else 15.0
        display_title = film.title

    title_font = QFont(DISPLAY_FONT)
    title_font.setPointSizeF(title_pt)
    title_font.setWeight(QFont.Weight.Bold)
    p.setFont(title_font)
    p.setPen(QColor(PALETTE["text"]))
    p.drawText(
        QRectF(margin + 5, height * 0.24, width - 2 * margin - 10, height * 0.52),
        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextWordWrap,
        display_title,
    )

    foot_font = QFont(UI_FONT)
    foot_font.setPointSizeF(5.5 if width < 80 else max(8.0, width / 22.0))
    p.setFont(foot_font)
    p.setPen(QColor(PALETTE["text_secondary"]))
    foot_h = 14 if width < 80 else 18
    foot_y = height - margin - foot_h - 3
    if film.year:
        p.drawText(
            QRectF(margin + 5, foot_y, width * 0.45, foot_h),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            str(film.year),
        )
    if film.rating is not None:
        star_sz = 8 if width < 80 else 11
        star_pix = svg_pixmap("star-filled", PALETTE["gold"], star_sz)
        text_w = 24 if width < 80 else 28
        p.drawPixmap(
            int(width - margin - text_w - star_sz - 4),
            int(foot_y + (foot_h - star_sz) / 2),
            star_pix,
        )
        p.setPen(QColor(PALETTE["gold"]))
        p.drawText(
            QRectF(width - margin - text_w - 3, foot_y, text_w, foot_h),
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            f"{film.rating:.1f}",
        )

    p.restore()
    p.end()
    return pix


def build_stylesheet(accent_theme: str | None = None) -> str:
    """Build the clean, spacious Film Counsel QSS using custom fonts and SVG controls."""
    if accent_theme:
        apply_accent_theme(accent_theme)
    svgs = ensure_qss_control_svgs()
    return f"""
QMainWindow, QWidget {{
    background-color: {PALETTE['bg']};
    color: {PALETTE['text']};
    font-family: "{UI_FONT}", "Segoe UI", Arial, sans-serif;
    font-size: 13.5px;
}}

QToolTip {{
    background-color: #1F2430;
    color: {PALETTE['text']};
    border: 1px solid {PALETTE['border_strong']};
    border-radius: 7px;
    padding: 7px 11px;
    font-size: 12px;
}}

/* Calm Top Navigation Bar */
QFrame#TopBar {{
    background-color: {PALETTE['topbar']};
    border-bottom: 1px solid {PALETTE['border']};
}}

QLabel#BrandWordmark {{
    font-family: "{DISPLAY_FONT}", Georgia, serif;
    font-size: 19px;
    font-weight: 700;
    color: {PALETTE['text']};
    letter-spacing: 0.2px;
    background: transparent;
}}

QPushButton#NavTab {{
    background: transparent;
    color: {PALETTE['text_secondary']};
    border: none;
    min-height: 34px;
    max-height: 34px;
    border-radius: 17px;
    padding: 0px 16px;
    font-size: 13.5px;
    font-weight: 600;
}}

QPushButton#NavTab:hover {{
    color: {PALETTE['text']};
    background-color: rgba(255, 255, 255, 0.05);
}}

QPushButton#NavTab[active="true"] {{
    background-color: {PALETTE['surface_alt']};
    color: {PALETTE['text']};
    font-weight: 600;
}}

QLabel#PageTitle {{
    font-family: "{DISPLAY_FONT}", Georgia, serif;
    font-size: 26px;
    font-weight: 700;
    color: {PALETTE['text']};
    background: transparent;
}}

QLabel#PageSubtitle {{
    font-size: 13.5px;
    color: {PALETTE['text_secondary']};
    background: transparent;
}}

QLabel#SectionHeading {{
    font-size: 10.5px;
    font-weight: 700;
    color: {PALETTE['text_muted']};
    letter-spacing: 1.5px;
    background: transparent;
}}

/* Buttons — guaranteed smooth rounded radii (<= height / 2) */
QPushButton {{
    background-color: {PALETTE['surface']};
    color: {PALETTE['text']};
    border: 1px solid {PALETTE['border']};
    min-height: 34px;
    border-radius: 11px;
    padding: 0px 14px;
    font-size: 13px;
    font-weight: 600;
}}

QPushButton:hover {{
    background-color: {PALETTE['surface_alt']};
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
    color: #121418;
    border: 1px solid {PALETTE['gold']};
    min-height: 34px;
    border-radius: 11px;
    padding: 0px 15px;
    font-weight: 700;
}}

QPushButton#PrimaryButton:hover {{
    background-color: {PALETTE['gold_hover']};
    border-color: {PALETTE['gold_hover']};
}}

QPushButton#PrimaryButton:disabled {{
    background-color: #3B3426;
    border-color: #3B3426;
    color: #847B68;
}}

QPushButton#SoftButton {{
    background-color: {PALETTE['surface']};
    color: {PALETTE['text_secondary']};
    border: 1px solid {PALETTE['border']};
    min-height: 34px;
    border-radius: 11px;
    padding: 0px 14px;
    font-weight: 600;
}}

QPushButton#SoftButton:hover {{
    background-color: {PALETTE['surface_alt']};
    color: {PALETTE['text']};
    border-color: {PALETTE['border_strong']};
}}

QPushButton#SoftButton:checked {{
    background-color: {PALETTE['gold_soft']};
    color: {PALETTE['gold']};
    border-color: {PALETTE['gold']};
}}

QPushButton#IconButton {{
    background-color: {PALETTE['surface']};
    border: 1px solid {PALETTE['border']};
    min-height: 34px;
    max-height: 34px;
    border-radius: 11px;
    padding: 0px;
}}

QPushButton#IconButton:hover {{
    background-color: {PALETTE['surface_alt']};
    border-color: {PALETTE['border_strong']};
}}

QPushButton#IconButton:checked {{
    background-color: {PALETTE['gold_soft']};
    border-color: rgba(216, 170, 98, 0.55);
}}

QPushButton#DangerButton {{
    background-color: transparent;
    color: {PALETTE['crimson']};
    border: 1px solid #4A2724;
    min-height: 34px;
    border-radius: 11px;
    padding: 0px 14px;
}}

QPushButton#DangerButton:hover {{
    background-color: {PALETTE['crimson_soft']};
    border-color: {PALETTE['crimson']};
}}

/* True Rounded Pills (30px height + 15px radius -> genuine semicircular ends) */
QPushButton#GenrePill {{
    background-color: {PALETTE['surface']};
    color: {PALETTE['text_secondary']};
    border: 1px solid {PALETTE['border']};
    min-height: 30px;
    max-height: 30px;
    border-radius: 15px;
    padding: 0px 14px;
    font-size: 12.5px;
    font-weight: 600;
}}

QPushButton#GenrePill:hover {{
    background-color: {PALETTE['surface_alt']};
    color: {PALETTE['text']};
    border-color: {PALETTE['border_strong']};
}}

QPushButton#GenrePill:checked {{
    background-color: {PALETTE['gold_soft']};
    color: {PALETTE['gold']};
    border: 1px solid {PALETTE['gold']};
    font-weight: 700;
}}

QPushButton#ChoiceTile {{
    text-align: left;
    background-color: {PALETTE['surface']};
    color: {PALETTE['text_secondary']};
    border: 1px solid {PALETTE['border']};
    min-height: 36px;
    border-radius: 11px;
    padding: 4px 14px;
    font-size: 13px;
    font-weight: 600;
}}

QPushButton#ChoiceTile:hover {{
    background-color: {PALETTE['surface_alt']};
    color: {PALETTE['text']};
    border-color: {PALETTE['border_strong']};
}}

QPushButton#ChoiceTile:checked {{
    background-color: {PALETTE['gold_soft']};
    color: {PALETTE['gold']};
    border: 1px solid {PALETTE['gold']};
    font-weight: 700;
}}

/* Search & Text Inputs */
QLineEdit, QPlainTextEdit {{
    background-color: {PALETTE['surface']};
    color: {PALETTE['text']};
    border: 1px solid {PALETTE['border']};
    border-radius: 11px;
    padding: 7px 13px;
    font-size: 13px;
    selection-background-color: {PALETTE['gold']};
    selection-color: #121418;
}}

QLineEdit#TopSearch {{
    background-color: {PALETTE['bg']};
    border: 1px solid {PALETTE['border']};
    min-height: 34px;
    max-height: 34px;
    border-radius: 17px;
    padding: 0px 14px;
    font-size: 13px;
}}

QLineEdit#TopSearch:hover {{
    border-color: {PALETTE['border_strong']};
}}

QLineEdit#TopSearch:focus {{
    border: 1px solid {PALETTE['gold']};
    background-color: {PALETTE['surface']};
}}

QLineEdit:focus, QPlainTextEdit:focus {{
    border: 1px solid {PALETTE['gold']};
}}

/* Seamless Rounded Dropdowns */
QComboBox {{
    background-color: {PALETTE['surface']};
    color: {PALETTE['text']};
    border: 1px solid {PALETTE['border']};
    min-height: 34px;
    max-height: 34px;
    border-radius: 11px;
    padding: 0px 30px 0px 13px;
    font-size: 13px;
    font-weight: 600;
}}

QComboBox:hover {{
    background-color: {PALETTE['surface_alt']};
    border-color: {PALETTE['border_strong']};
}}

QComboBox:focus, QComboBox:on {{
    border: 1px solid {PALETTE['gold']};
}}

QComboBox::drop-down {{
    subcontrol-origin: padding;
    subcontrol-position: center right;
    width: 28px;
    border: none;
    background: transparent;
}}

QComboBox::down-arrow {{
    image: url("{svgs['chevron_down']}");
    width: 14px;
    height: 14px;
}}

QComboBox::down-arrow:on {{
    image: url("{svgs['chevron_down_gold']}");
}}

QComboBox QAbstractItemView {{
    background-color: #1B1F29;
    color: {PALETTE['text']};
    border: 1px solid {PALETTE['border_strong']};
    border-radius: 10px;
    padding: 5px;
    outline: none;
    selection-background-color: {PALETTE['gold_soft']};
    selection-color: {PALETTE['gold']};
}}

QComboBox QAbstractItemView::item {{
    padding: 8px 12px;
    border-radius: 6px;
    min-height: 22px;
}}

/* Clean SpinBox */
QSpinBox {{
    background-color: {PALETTE['surface']};
    color: {PALETTE['text']};
    border: 1px solid {PALETTE['border']};
    border-radius: 9px;
    padding: 7px 28px 7px 12px;
}}

QSpinBox:focus {{
    border: 1px solid {PALETTE['gold']};
}}

QSpinBox::up-button, QSpinBox::down-button {{
    subcontrol-origin: border;
    width: 24px;
    border: none;
    background: transparent;
}}

QSpinBox::up-button {{ subcontrol-position: top right; }}
QSpinBox::down-button {{ subcontrol-position: bottom right; }}
QSpinBox::up-arrow {{ image: url("{svgs['chevron_up']}"); width: 11px; height: 11px; }}
QSpinBox::down-arrow {{ image: url("{svgs['chevron_down']}"); width: 11px; height: 11px; }}

/* Crisp Checkbox */
QCheckBox {{
    spacing: 8px;
    color: {PALETTE['text_secondary']};
    background: transparent;
}}

QCheckBox:hover {{ color: {PALETTE['text']}; }}

QCheckBox::indicator {{
    width: 17px;
    height: 17px;
    border-radius: 5px;
    border: 1px solid {PALETTE['border_strong']};
    background-color: {PALETTE['surface']};
}}

QCheckBox::indicator:checked {{
    background-color: {PALETTE['gold']};
    border-color: {PALETTE['gold']};
    image: url("{svgs['check_dark']}");
}}

/* Borderless Floating Poster Tile & Airy Panels */
QFrame#CinemaTile {{
    background: transparent;
    border: none;
}}

QFrame#PosterFrame {{
    background-color: {PALETTE['surface']};
    border: 1.5px solid rgba(255, 255, 255, 0.06);
    border-radius: 12px;
}}

QFrame#CinemaTile:hover QFrame#PosterFrame {{
    border: 1.5px solid {PALETTE['gold']};
}}

QFrame#FilmRow {{
    background-color: transparent;
    border: none;
    border-bottom: 1px solid {PALETTE['border']};
    border-radius: 0px;
}}

QFrame#FilmRow:hover {{
    background-color: {PALETTE['surface']};
    border-radius: 10px;
}}

QFrame#PanelBox {{
    background-color: {PALETTE['surface']};
    border: 1px solid {PALETTE['border']};
    border-radius: 12px;
}}

QFrame#DetailSheetPanel {{
    background-color: #161920;
    border-left: 1px solid {PALETTE['border_strong']};
}}

QProgressBar {{
    background-color: {PALETTE['surface_alt']};
    border: none;
    border-radius: 3px;
    height: 6px;
    text-align: center;
}}

QProgressBar::chunk {{
    background-color: {PALETTE['gold']};
    border-radius: 3px;
}}

QProgressBar#SyncProgress {{
    background-color: {PALETTE['surface_alt']};
    color: #121418;
    border: none;
    border-radius: 9px;
    min-height: 22px;
    max-height: 22px;
    font-size: 12px;
    font-weight: 700;
    text-align: center;
}}

QProgressBar#SyncProgress::chunk {{
    background-color: {PALETTE['gold']};
    border-radius: 9px;
}}

QScrollArea {{
    border: none;
    background: transparent;
}}

QScrollBar:vertical {{
    background: transparent;
    width: 8px;
    margin: 2px;
}}

QScrollBar::handle:vertical {{
    background: #2C3140;
    min-height: 36px;
    border-radius: 4px;
}}

QScrollBar::handle:vertical:hover {{
    background: #424A5E;
}}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}
"""


APP_STYLESHEET = build_stylesheet()
