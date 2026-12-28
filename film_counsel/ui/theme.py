"""Handcrafted editorial cinema theme, SVG-backed QSS controls, and typographic poster painter."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QLinearGradient, QPainter, QPen, QPixmap

from film_counsel.models import Film
from film_counsel.ui.icons import ensure_qss_control_svgs, svg_pixmap

# Refined Matte Obsidian & Warm Gold Cinema Palette
PALETTE = {
    "bg": "#0E1015",
    "rail": "#0A0C10",
    "surface": "#151820",
    "surface_alt": "#1C202B",
    "surface_hover": "#232836",
    "border": "#242936",
    "border_strong": "#363D4F",
    "text": "#F2EFE9",
    "text_secondary": "#A3A8B5",
    "text_muted": "#6E7484",
    "gold": "#D4A359",
    "gold_soft": "#282115",
    "gold_hover": "#E2B56E",
    "crimson": "#C94B3C",
    "crimson_soft": "#2A1816",
    "sage": "#5DA37D",
    "sage_soft": "#172A20",
}

_GENRE_ACCENTS: dict[str, tuple[str, str]] = {
    "Action": ("#361F1C", "#C94B3C"),
    "Adventure": ("#2D2518", "#D4A359"),
    "Animation": ("#1B2933", "#6AA0B8"),
    "Biography": ("#29231D", "#C59E68"),
    "Comedy": ("#2F281A", "#DBB25F"),
    "Crime": ("#291C20", "#BE5050"),
    "Documentary": ("#1C2926", "#659C89"),
    "Drama": ("#1F222D", "#9AA8C6"),
    "Family": ("#212A22", "#7AA67C"),
    "Fantasy": ("#241E30", "#9A84C2"),
    "Film-Noir": ("#1C1E23", "#A4A7B0"),
    "History": ("#2B221A", "#C2925E"),
    "Horror": ("#2B1617", "#BF4343"),
    "Music": ("#291F28", "#BA7EA8"),
    "Musical": ("#2E2028", "#C97D9D"),
    "Mystery": ("#1B212D", "#7B93B8"),
    "Romance": ("#2E1E24", "#C86F83"),
    "Sci-Fi": ("#18242E", "#689DB5"),
    "Sport": ("#1E2920", "#74A874"),
    "Thriller": ("#281D1E", "#BD5348"),
    "War": ("#27251D", "#B09D65"),
    "Western": ("#2F2118", "#C9854C"),
}


def render_placeholder_poster(film: Film, width: int = 176, height: int = 264) -> QPixmap:
    """Paint a Criterion-style typographic fallback poster using crisp vector accents."""
    pix = QPixmap(width, height)
    pix.fill(QColor("#13151B"))

    primary_genre = film.genres[0] if film.genres else "Drama"
    bg_hex, accent_hex = _GENRE_ACCENTS.get(primary_genre, ("#1F222D", "#D4A359"))

    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

    grad = QLinearGradient(0, 0, width, height)
    grad.setColorAt(0.0, QColor(bg_hex))
    grad.setColorAt(1.0, QColor("#0E1015"))
    p.fillRect(0, 0, width, height, QBrush(grad))

    # Top accent bar
    p.fillRect(0, 0, width, max(3, height // 60), QColor(accent_hex))

    margin = max(6, width // 14)
    inner_rect = QRectF(margin, margin, width - 2 * margin, height - 2 * margin)
    p.setPen(QPen(QColor(255, 255, 255, 22), 1))
    p.drawRect(inner_rect)

    p.save()
    p.setClipRect(inner_rect.adjusted(2, 2, -2, -2))

    # Genre eyebrow
    eyebrow_font = QFont("Segoe UI")
    eyebrow_font.setPointSizeF(5.5 if width < 80 else max(7.5, width / 22.0))
    eyebrow_font.setWeight(QFont.Weight.DemiBold)
    eyebrow_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.8 if width < 80 else 1.2)
    p.setFont(eyebrow_font)
    p.setPen(QColor(accent_hex))
    p.drawText(
        QRectF(margin + 4, margin + 6, width - 2 * margin - 8, height * 0.16),
        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
        primary_genre.upper(),
    )

    # Serif title
    if width < 80:
        title_pt = 6.5 if len(film.title) > 18 else 7.5
        display_title = film.title if len(film.title) <= 26 else film.title[:24].rstrip() + "..."
    else:
        title_pt = 11.5 if len(film.title) > 28 else 14.5
        display_title = film.title

    title_font = QFont("Georgia")
    title_font.setPointSizeF(title_pt)
    title_font.setWeight(QFont.Weight.Bold)
    p.setFont(title_font)
    p.setPen(QColor("#F2EFE9"))
    p.drawText(
        QRectF(margin + 4, height * 0.24, width - 2 * margin - 8, height * 0.50),
        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextWordWrap,
        display_title,
    )

    # Bottom metadata footer with crisp SVG star
    foot_font = QFont("Segoe UI")
    foot_font.setPointSizeF(5.5 if width < 80 else max(8.0, width / 20.0))
    p.setFont(foot_font)
    p.setPen(QColor("#A3A8B5"))
    foot_h = 14 if width < 80 else 18
    foot_y = height - margin - foot_h - 2
    if film.year:
        p.drawText(
            QRectF(margin + 4, foot_y, width * 0.45, foot_h),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            str(film.year),
        )
    if film.rating is not None:
        star_sz = 8 if width < 80 else 12
        star_pix = svg_pixmap("star-filled", PALETTE["gold"], star_sz)
        rating_str = f"{film.rating:.1f}"
        text_w = 24 if width < 80 else 30
        p.drawPixmap(int(width - margin - text_w - star_sz - 3), int(foot_y + (foot_h - star_sz) / 2), star_pix)
        p.setPen(QColor(PALETTE["gold"]))
        p.drawText(
            QRectF(width - margin - text_w - 2, foot_y, text_w, foot_h),
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            rating_str,
        )

    p.restore()
    p.end()
    return pix


def build_stylesheet() -> str:
    """Build the complete Film Counsel QSS using real SVG assets for all form controls."""
    svgs = ensure_qss_control_svgs()
    return f"""
QMainWindow, QWidget {{
    background-color: {PALETTE['bg']};
    color: {PALETTE['text']};
    font-family: "Segoe UI", "Helvetica Neue", Arial, sans-serif;
    font-size: 13px;
}}

QToolTip {{
    background-color: #1D2230;
    color: {PALETTE['text']};
    border: 1px solid {PALETTE['border_strong']};
    border-radius: 6px;
    padding: 6px 10px;
    font-size: 12px;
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
    letter-spacing: 0.3px;
    background: transparent;
}}

QLabel#BrandSub {{
    font-size: 9.5px;
    font-weight: 700;
    color: {PALETTE['gold']};
    letter-spacing: 1.8px;
    background: transparent;
}}

QLabel#PageTitle {{
    font-family: "Georgia", "Times New Roman", serif;
    font-size: 25px;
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
    font-size: 10.5px;
    font-weight: 700;
    color: {PALETTE['text_muted']};
    letter-spacing: 1.4px;
    background: transparent;
}}

QPushButton#NavButton {{
    text-align: left;
    padding: 10px 12px;
    border-radius: 8px;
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
    color: {PALETTE['text']};
    font-weight: 600;
}}

QPushButton {{
    background-color: {PALETTE['surface']};
    color: {PALETTE['text']};
    border: 1px solid {PALETTE['border']};
    border-radius: 8px;
    padding: 7px 14px;
    font-weight: 500;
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
    border-color: {PALETTE['border']};
}}

QPushButton#PrimaryButton {{
    background-color: {PALETTE['gold']};
    color: #101217;
    border: 1px solid {PALETTE['gold']};
    font-weight: 700;
}}

QPushButton#PrimaryButton:hover {{
    background-color: {PALETTE['gold_hover']};
    border-color: {PALETTE['gold_hover']};
}}

QPushButton#PrimaryButton:disabled {{
    background-color: #3D3525;
    border-color: #3D3525;
    color: #887E68;
}}

QPushButton#GhostButton {{
    background-color: transparent;
    color: {PALETTE['text_secondary']};
    border: 1px solid {PALETTE['border']};
    border-radius: 8px;
    padding: 6px 12px;
}}

QPushButton#GhostButton:hover {{
    background-color: {PALETTE['surface']};
    color: {PALETTE['text']};
    border-color: {PALETTE['border_strong']};
}}

QPushButton#IconToggle {{
    background-color: {PALETTE['surface']};
    border: 1px solid {PALETTE['border']};
    border-radius: 7px;
    padding: 6px;
}}

QPushButton#IconToggle:hover {{
    background-color: {PALETTE['surface_alt']};
    border-color: {PALETTE['border_strong']};
}}

QPushButton#IconToggle:checked {{
    background-color: {PALETTE['gold_soft']};
    border: 1px solid {PALETTE['gold']};
}}

QPushButton#DangerButton {{
    background-color: transparent;
    color: {PALETTE['crimson']};
    border: 1px solid #4A2420;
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
    padding: 5px 12px;
    font-size: 12px;
    font-weight: 500;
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
    font-weight: 600;
}}

QPushButton#ChoiceTile {{
    text-align: left;
    background-color: {PALETTE['surface']};
    color: {PALETTE['text_secondary']};
    border: 1px solid {PALETTE['border']};
    border-radius: 9px;
    padding: 10px 14px;
    font-size: 12.5px;
    font-weight: 500;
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
    font-weight: 600;
}}

QLineEdit, QPlainTextEdit {{
    background-color: {PALETTE['surface']};
    color: {PALETTE['text']};
    border: 1px solid {PALETTE['border']};
    border-radius: 8px;
    padding: 8px 12px;
    selection-background-color: {PALETTE['gold']};
    selection-color: #101217;
}}

QLineEdit:hover, QPlainTextEdit:hover {{
    border-color: {PALETTE['border_strong']};
}}

QLineEdit:focus, QPlainTextEdit:focus {{
    border: 1px solid {PALETTE['gold']};
    background-color: #171B24;
}}

/* Seamless Modern Dropdowns with Crisp SVG Chevron */
QComboBox {{
    background-color: {PALETTE['surface']};
    color: {PALETTE['text']};
    border: 1px solid {PALETTE['border']};
    border-radius: 8px;
    padding: 7px 30px 7px 12px;
    min-height: 20px;
}}

QComboBox:hover {{
    background-color: {PALETTE['surface_alt']};
    border-color: {PALETTE['border_strong']};
}}

QComboBox:focus, QComboBox:on {{
    border: 1px solid {PALETTE['gold']};
    background-color: {PALETTE['surface_alt']};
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
    background-color: #181C26;
    color: {PALETTE['text']};
    border: 1px solid {PALETTE['border_strong']};
    border-radius: 8px;
    padding: 4px;
    outline: none;
    selection-background-color: {PALETTE['gold_soft']};
    selection-color: {PALETTE['gold']};
}}

QComboBox QAbstractItemView::item {{
    padding: 7px 12px;
    border-radius: 5px;
    min-height: 22px;
}}

QComboBox QAbstractItemView::item:hover {{
    background-color: {PALETTE['surface_hover']};
}}

/* Clean SpinBox with SVG Chevrons */
QSpinBox {{
    background-color: {PALETTE['surface']};
    color: {PALETTE['text']};
    border: 1px solid {PALETTE['border']};
    border-radius: 8px;
    padding: 7px 28px 7px 12px;
}}

QSpinBox:hover {{
    border-color: {PALETTE['border_strong']};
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

QSpinBox::up-button {{
    subcontrol-position: top right;
}}

QSpinBox::down-button {{
    subcontrol-position: bottom right;
}}

QSpinBox::up-arrow {{
    image: url("{svgs['chevron_up']}");
    width: 11px;
    height: 11px;
}}

QSpinBox::down-arrow {{
    image: url("{svgs['chevron_down']}");
    width: 11px;
    height: 11px;
}}

/* Crisp Checkbox with Real SVG Checkmark */
QCheckBox {{
    spacing: 8px;
    color: {PALETTE['text_secondary']};
    background: transparent;
}}

QCheckBox:hover {{
    color: {PALETTE['text']};
}}

QCheckBox::indicator {{
    width: 17px;
    height: 17px;
    border-radius: 5px;
    border: 1px solid {PALETTE['border_strong']};
    background-color: {PALETTE['surface']};
}}

QCheckBox::indicator:hover {{
    border-color: {PALETTE['gold']};
}}

QCheckBox::indicator:checked {{
    background-color: {PALETTE['gold']};
    border-color: {PALETTE['gold']};
    image: url("{svgs['check_dark']}");
}}

/* Cards & Panels */
QFrame#PosterCard, QFrame#FilmCard {{
    background-color: {PALETTE['surface']};
    border: 1px solid {PALETTE['border']};
    border-radius: 10px;
}}

QFrame#PosterCard:hover, QFrame#FilmCard:hover {{
    background-color: {PALETTE['surface_alt']};
    border-color: {PALETTE['border_strong']};
}}

QFrame#PosterCard[selected="true"], QFrame#FilmCard[selected="true"] {{
    background-color: {PALETTE['surface_alt']};
    border: 1.5px solid {PALETTE['gold']};
}}

QFrame#PanelBox {{
    background-color: {PALETTE['surface']};
    border: 1px solid {PALETTE['border']};
    border-radius: 10px;
}}

QFrame#SubtleBar {{
    background-color: {PALETTE['surface']};
    border: 1px solid {PALETTE['border']};
    border-radius: 10px;
}}

QProgressBar {{
    background-color: {PALETTE['surface_alt']};
    border: 1px solid {PALETTE['border']};
    border-radius: 4px;
    height: 7px;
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
    width: 8px;
    margin: 2px;
}}

QScrollBar::handle:vertical {{
    background: #2C3242;
    min-height: 30px;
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
