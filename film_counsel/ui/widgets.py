"""Ground-up minimalist widgets for Film Counsel: borderless CinemaTile posters,
airy FilmRow list items, slide-over MovieDetailSheet, and centered TasteCalibrationWidget.
"""

from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPoint, QPropertyAnimation, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QCursor, QDesktopServices, QFont, QFontMetrics, QImage, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QGraphicsOpacityEffect,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from film_counsel.config import ALL_GENRES
from film_counsel.language import SUPPORTED_LANGUAGES
from film_counsel.models import Film, TasteProfile, WatchlistEntry
from film_counsel.ui.animations import AnimatedStackedWidget, fade_in_widget
from film_counsel.ui.fonts import DISPLAY_FONT, UI_FONT
from film_counsel.ui.icons import svg_icon, svg_pixmap
from film_counsel.ui.theme import PALETTE, render_placeholder_poster


def _rounded_cover_pixmap(img: QImage, width: int, height: int, radius: int = 10) -> QPixmap:
    """Scale, center-crop, and round corners cleanly for poster artwork."""
    scaled = QPixmap.fromImage(img).scaled(
        QSize(width, height),
        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
        Qt.TransformationMode.SmoothTransformation,
    )
    x = max(0, (scaled.width() - width) // 2)
    y = max(0, (scaled.height() - height) // 2)
    cropped = scaled.copy(x, y, width, height)

    out = QPixmap(width, height)
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    path = QPainterPath()
    path.addRoundedRect(0, 0, width, height, radius, radius)
    p.setClipPath(path)
    p.drawPixmap(0, 0, cropped)
    p.end()
    return out


class GenrePillBar(QWidget):
    """Spacious multi-select grid of all 26 genres."""

    selection_changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._buttons: dict[str, QPushButton] = {}
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 4, 0, 2)
        root.setSpacing(6)

        grid = QGridLayout()
        grid.setHorizontalSpacing(7)
        grid.setVerticalSpacing(7)

        cols = 9
        for idx, genre in enumerate(ALL_GENRES):
            btn = QPushButton(genre)
            btn.setObjectName("GenrePill")
            btn.setCheckable(True)
            btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            btn.toggled.connect(lambda _checked: self.selection_changed.emit())
            self._buttons[genre] = btn
            grid.addWidget(btn, idx // cols, idx % cols)

        root.addLayout(grid)

    def selected_genres(self) -> tuple[str, ...]:
        return tuple(g for g, b in self._buttons.items() if b.isChecked())

    def set_selected_genres(self, genres: tuple[str, ...] | list[str]) -> None:
        target = set(genres)
        for genre, btn in self._buttons.items():
            btn.blockSignals(True)
            btn.setChecked(genre in target)
            btn.blockSignals(False)
        self.selection_changed.emit()

    def clear_selection(self) -> None:
        self.set_selected_genres(())


POSTER_SIZES: dict[str, tuple[int, int]] = {
    "compact": (162, 238),
    "standard": (190, 278),
    "large": (222, 324),
}


class CinemaTile(QFrame):
    """Borderless, calm floating poster card with subtle top badges and clean 2-line caption."""

    clicked = Signal(object)  # Film
    watchlist_toggled = Signal(object)  # Film

    POSTER_W = 190
    POSTER_H = 278

    def __init__(
        self,
        film: Film,
        *,
        in_watchlist: bool = False,
        status: str = "",
        show_reason: bool = False,
        poster_size: str = "standard",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.film = film
        self._poster_w, self._poster_h = POSTER_SIZES.get(poster_size, POSTER_SIZES["standard"])
        self.setObjectName("CinemaTile")
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        tile_h = (self._poster_h + 74) if (show_reason and film.match_reason) else (self._poster_h + 54)
        self.setFixedSize(self._poster_w + 4, tile_h)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(2, 2, 2, 4)
        layout.setSpacing(10)

        # Poster container with subtle rim highlight on hover + overlaid rating & bookmark pills
        self.poster_frame = QFrame()
        self.poster_frame.setObjectName("PosterFrame")
        self.poster_frame.setFixedSize(self._poster_w, self._poster_h)

        self.poster_label = QLabel(self.poster_frame)
        self.poster_label.setGeometry(1, 1, self._poster_w - 2, self._poster_h - 2)
        self.poster_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.poster_label.setStyleSheet("background: transparent; border: none;")
        self.poster_label.setPixmap(
            _rounded_cover_pixmap(
                render_placeholder_poster(film, self._poster_w - 2, self._poster_h - 2).toImage(),
                self._poster_w - 2,
                self._poster_h - 2,
                radius=10,
            )
        )

        # Subtle floating rating chip (top-right inside poster)
        if film.rating is not None:
            rating_chip = QFrame(self.poster_frame)
            rating_chip.setStyleSheet(
                "QFrame { background-color: rgba(14, 16, 21, 210); "
                "border: 1px solid rgba(255, 255, 255, 26); border-radius: 7px; }"
            )
            r_row = QHBoxLayout(rating_chip)
            r_row.setContentsMargins(6, 3, 7, 3)
            r_row.setSpacing(4)
            s_lbl = QLabel()
            s_lbl.setStyleSheet("background: transparent; border: none;")
            s_lbl.setPixmap(svg_pixmap("star-filled", PALETTE["gold"], 10))
            r_row.addWidget(s_lbl)
            v_lbl = QLabel(film.formatted_rating)
            v_lbl.setStyleSheet(
                f"color: {PALETTE['text']}; font-size: 11px; font-weight: 700; "
                "background: transparent; border: none;"
            )
            r_row.addWidget(v_lbl)
            rating_chip.adjustSize()
            rating_chip.move(self._poster_w - rating_chip.width() - 8, 8)

        # Subtle floating bookmark button (top-left inside poster)
        self.save_btn = QPushButton(self.poster_frame)
        self.save_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.save_btn.setFixedSize(30, 30)
        self.save_btn.setIconSize(QSize(14, 14))
        self.save_btn.move(8, 8)
        self.save_btn.clicked.connect(lambda: self.watchlist_toggled.emit(self.film))
        self.set_watchlist_state(in_watchlist, status)

        layout.addWidget(self.poster_frame)

        # Clean, fixed-height non-overlapping caption block strictly below poster_frame
        caption = QWidget()
        caption.setStyleSheet("background: transparent;")
        text_col = QVBoxLayout(caption)
        text_col.setContentsMargins(2, 0, 2, 0)
        text_col.setSpacing(2)

        title_font = QFont(UI_FONT)
        title_font.setPixelSize(13)
        title_font.setWeight(QFont.Weight.Bold)
        elided_title = QFontMetrics(title_font).elidedText(
            film.title, Qt.TextElideMode.ElideRight, self._poster_w - 6
        )
        title_lbl = QLabel(elided_title)
        title_lbl.setFont(title_font)
        title_lbl.setFixedHeight(19)
        if elided_title != film.title:
            title_lbl.setToolTip(film.title)
        title_lbl.setStyleSheet(f"color: {PALETTE['text']}; background: transparent;")
        text_col.addWidget(title_lbl)

        sub_parts = [str(film.year) if film.year else "N/A", film.formatted_runtime]
        if film.language:
            sub_parts.append(film.language)
        sub_font = QFont(UI_FONT)
        sub_font.setPixelSize(12)
        sub_text = QFontMetrics(sub_font).elidedText(
            "  ·  ".join(sub_parts), Qt.TextElideMode.ElideRight, self._poster_w - 6
        )
        sub_lbl = QLabel(sub_text)
        sub_lbl.setFont(sub_font)
        sub_lbl.setFixedHeight(17)
        sub_lbl.setStyleSheet(f"color: {PALETTE['text_muted']}; background: transparent;")
        text_col.addWidget(sub_lbl)

        if show_reason and film.match_reason:
            reason_font = QFont(UI_FONT)
            reason_font.setPixelSize(11)
            reason_font.setItalic(True)
            elided_reason = QFontMetrics(reason_font).elidedText(
                film.match_reason, Qt.TextElideMode.ElideRight, self._poster_w - 6
            )
            reason_lbl = QLabel(elided_reason)
            reason_lbl.setFont(reason_font)
            reason_lbl.setFixedHeight(17)
            if elided_reason != film.match_reason:
                reason_lbl.setToolTip(film.match_reason)
            reason_lbl.setStyleSheet(f"color: {PALETTE['gold']}; background: transparent;")
            text_col.addWidget(reason_lbl)

        layout.addWidget(caption)

    def set_watchlist_state(self, in_watchlist: bool, status: str = "") -> None:
        if status == "watched":
            self.save_btn.setIcon(svg_icon("check-circle", PALETTE["sage"], 14))
            self.save_btn.setToolTip("Watched")
            self.save_btn.setStyleSheet(
                "QPushButton { background-color: rgba(20, 38, 28, 225); "
                f"border: 1px solid {PALETTE['sage']}; border-radius: 15px; padding: 0; }}"
            )
        elif in_watchlist:
            self.save_btn.setIcon(svg_icon("bookmark-filled", PALETTE["gold"], 14))
            self.save_btn.setToolTip("In Watchlist")
            self.save_btn.setStyleSheet(
                "QPushButton { background-color: rgba(42, 34, 22, 230); "
                f"border: 1px solid {PALETTE['gold']}; border-radius: 15px; padding: 0; }}"
            )
        else:
            self.save_btn.setIcon(svg_icon("bookmark", PALETTE["text"], 14))
            self.save_btn.setToolTip("Save to Watchlist")
            self.save_btn.setStyleSheet(
                "QPushButton { background-color: rgba(14, 16, 21, 175); "
                "border: 1px solid rgba(255, 255, 255, 28); border-radius: 15px; padding: 0; }"
                "QPushButton:hover { background-color: rgba(34, 39, 50, 235); "
                f"border-color: {PALETTE['gold']}; }}"
            )

    def set_poster_image(self, img: QImage, *, animate: bool = True) -> None:
        if img.isNull():
            return
        self.poster_label.setPixmap(
            _rounded_cover_pixmap(img, self._poster_w - 2, self._poster_h - 2, radius=10)
        )
        if animate:
            fade_in_widget(self.poster_label, duration_ms=220, start_opacity=0.25)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.film)
        super().mousePressEvent(event)


class FilmRow(QFrame):
    """Calm, spacious horizontal row for List view and Watchlist."""

    clicked = Signal(object)  # Film
    watchlist_toggled = Signal(object)  # Film

    def __init__(
        self,
        film: Film,
        *,
        in_watchlist: bool = False,
        status: str = "",
        show_reason: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.film = film
        self.setObjectName("FilmRow")
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setFixedHeight(98 if not show_reason else 110)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 10, 16, 10)
        layout.setSpacing(16)

        self.poster_label = QLabel()
        self.poster_label.setFixedSize(52, 76)
        self.poster_label.setStyleSheet("background: transparent; border: none;")
        self.poster_label.setPixmap(
            _rounded_cover_pixmap(
                render_placeholder_poster(film, 52, 76).toImage(), 52, 76, radius=6
            )
        )
        layout.addWidget(self.poster_label)

        body = QVBoxLayout()
        body.setContentsMargins(0, 2, 0, 2)
        body.setSpacing(3)

        title_lbl = QLabel(film.title)
        title_lbl.setMinimumWidth(0)
        title_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        title_lbl.setStyleSheet(
            f"font-size: 14.5px; font-weight: 600; color: {PALETTE['text']}; background: transparent;"
        )
        body.addWidget(title_lbl)

        meta_parts = [str(film.year) if film.year else "N/A", film.formatted_runtime]
        if film.language:
            meta_parts.append(film.language)
        if film.genres:
            meta_parts.append(", ".join(film.genres[:3]))
        if film.director:
            meta_parts.append(film.director)
        meta_lbl = QLabel("  ·  ".join(meta_parts))
        meta_lbl.setMinimumWidth(0)
        meta_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        meta_lbl.setStyleSheet(
            f"font-size: 12.5px; color: {PALETTE['text_secondary']}; background: transparent;"
        )
        body.addWidget(meta_lbl)

        if show_reason and film.match_reason:
            reason_lbl = QLabel(film.match_reason)
            reason_lbl.setMinimumWidth(0)
            reason_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            reason_lbl.setStyleSheet(
                f"font-size: 12px; color: {PALETTE['gold']}; font-style: italic; background: transparent;"
            )
            body.addWidget(reason_lbl)

        body.addStretch(1)
        layout.addLayout(body, 1)

        # Clean inline rating
        rating_wrap = QHBoxLayout()
        rating_wrap.setSpacing(5)
        star_lbl = QLabel()
        star_lbl.setStyleSheet("background: transparent;")
        star_lbl.setPixmap(svg_pixmap("star-filled", PALETTE["gold"], 13))
        rating_wrap.addWidget(star_lbl)
        val_lbl = QLabel(film.formatted_rating)
        val_lbl.setStyleSheet(
            f"font-size: 13.5px; font-weight: 700; color: {PALETTE['text']}; background: transparent;"
        )
        rating_wrap.addWidget(val_lbl)
        layout.addLayout(rating_wrap)

        layout.addSpacing(8)

        self.save_btn = QPushButton()
        self.save_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.save_btn.setFixedHeight(32)
        self.save_btn.setMinimumWidth(92)
        self.save_btn.setIconSize(QSize(14, 14))
        self.save_btn.clicked.connect(lambda: self.watchlist_toggled.emit(self.film))
        self.set_watchlist_state(in_watchlist, status)
        layout.addWidget(self.save_btn)

    def set_watchlist_state(self, in_watchlist: bool, status: str = "") -> None:
        if status == "watched":
            self.save_btn.setIcon(svg_icon("check-circle", PALETTE["sage"], 14))
            self.save_btn.setText("Watched")
            self.save_btn.setStyleSheet(
                f"background: {PALETTE['sage_soft']}; color: {PALETTE['sage']}; "
                f"border: 1px solid {PALETTE['sage']}; border-radius: 8px; "
                f"padding: 2px 10px; font-size: 12px; font-weight: 600;"
            )
        elif in_watchlist:
            self.save_btn.setIcon(svg_icon("bookmark-filled", PALETTE["gold"], 14))
            self.save_btn.setText("Saved")
            self.save_btn.setStyleSheet(
                f"background: {PALETTE['gold_soft']}; color: {PALETTE['gold']}; "
                f"border: 1px solid {PALETTE['gold']}; border-radius: 8px; "
                f"padding: 2px 10px; font-size: 12px; font-weight: 600;"
            )
        else:
            self.save_btn.setIcon(svg_icon("bookmark", PALETTE["text_secondary"], 14))
            self.save_btn.setText("Save")
            self.save_btn.setStyleSheet(
                f"background: transparent; color: {PALETTE['text_secondary']}; "
                f"border: 1px solid {PALETTE['border']}; border-radius: 8px; "
                f"padding: 2px 10px; font-size: 12px; font-weight: 500;"
            )

    def set_poster_image(self, img: QImage, *, animate: bool = True) -> None:
        if img.isNull():
            return
        self.poster_label.setPixmap(_rounded_cover_pixmap(img, 52, 76, radius=6))
        if animate:
            fade_in_widget(self.poster_label, duration_ms=200, start_opacity=0.25)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.film)
        super().mousePressEvent(event)


class StarRatingBar(QWidget):
    """Interactive 1-5 star rating control using crisp SVG star vectors."""

    rating_changed = Signal(object)  # int | None

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._rating: int | None = None
        self._buttons: list[QPushButton] = []

        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)

        for idx in range(1, 6):
            btn = QPushButton()
            btn.setFixedSize(34, 34)
            btn.setIconSize(QSize(16, 16))
            btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            btn.clicked.connect(lambda _=False, val=idx: self._toggle(val))
            self._buttons.append(btn)
            row.addWidget(btn)
        row.addStretch(1)
        self._refresh()

    def _toggle(self, val: int) -> None:
        self._rating = None if self._rating == val else val
        self._refresh()
        self.rating_changed.emit(self._rating)

    def set_rating(self, rating: int | None) -> None:
        self._rating = rating
        self._refresh()

    def rating(self) -> int | None:
        return self._rating

    def _refresh(self) -> None:
        current = self._rating or 0
        for idx, btn in enumerate(self._buttons, 1):
            filled = idx <= current
            btn.setIcon(
                svg_icon("star-filled", PALETTE["gold"], 16)
                if filled
                else svg_icon("star", PALETTE["text_muted"], 16)
            )
            border = PALETTE["gold"] if filled else PALETTE["border"]
            bg = PALETTE["gold_soft"] if filled else PALETTE["surface"]
            btn.setStyleSheet(
                f"background: {bg}; border: 1px solid {border}; border-radius: 8px; padding: 0;"
            )


class SimilarFilmItem(QFrame):
    """Compact clickable movie row inside the MovieDetailSheet's inline Similar Movies view."""

    clicked = Signal(object)  # Film

    POSTER_W = 48
    POSTER_H = 72

    def __init__(self, film: Film, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.film = film
        self.setObjectName("SimilarFilmItem")
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setStyleSheet(
            f"QFrame#SimilarFilmItem {{ background-color: #1B1F29; border: 1px solid {PALETTE['border']}; border-radius: 11px; }}"
            f"QFrame#SimilarFilmItem:hover {{ background-color: #212633; border-color: {PALETTE['border_strong']}; }}"
        )

        row = QHBoxLayout(self)
        row.setContentsMargins(10, 10, 12, 10)
        row.setSpacing(12)

        self.poster_lbl = QLabel()
        self.poster_lbl.setFixedSize(self.POSTER_W, self.POSTER_H)
        self.poster_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.poster_lbl.setStyleSheet("background: transparent; border: none;")
        placeholder = render_placeholder_poster(film, self.POSTER_W, self.POSTER_H)
        self.poster_lbl.setPixmap(
            _rounded_cover_pixmap(placeholder.toImage(), self.POSTER_W, self.POSTER_H, radius=6)
        )
        row.addWidget(self.poster_lbl, 0, Qt.AlignmentFlag.AlignVCenter)

        info = QVBoxLayout()
        info.setContentsMargins(0, 0, 0, 0)
        info.setSpacing(3)

        top_line = QHBoxLayout()
        top_line.setContentsMargins(0, 0, 0, 0)
        top_line.setSpacing(8)

        title_lbl = QLabel()
        title_lbl.setToolTip(film.title)
        title_font = QFont(UI_FONT, 10)
        title_font.setWeight(QFont.Weight.Bold)
        title_lbl.setFont(title_font)
        title_lbl.setText(QFontMetrics(title_font).elidedText(film.title, Qt.TextElideMode.ElideRight, 232))
        title_lbl.setStyleSheet(f"color: {PALETTE['text']}; background: transparent; border: none;")
        top_line.addWidget(title_lbl, 1)

        if film.rating is not None:
            rate_wrap = QFrame()
            rate_wrap.setStyleSheet(
                "QFrame { background: rgba(212, 163, 89, 28); border: 1px solid rgba(212, 163, 89, 75); border-radius: 9px; }"
            )
            rl = QHBoxLayout(rate_wrap)
            rl.setContentsMargins(6, 2, 6, 2)
            rl.setSpacing(3)
            st = QLabel()
            st.setStyleSheet("background: transparent; border: none;")
            st.setPixmap(svg_pixmap("star-filled", PALETTE["gold"], 10))
            rl.addWidget(st)
            rv = QLabel(film.formatted_rating)
            rv.setStyleSheet(
                f"font-size: 11px; font-weight: 700; color: {PALETTE['gold']}; background: transparent; border: none;"
            )
            rl.addWidget(rv)
            top_line.addWidget(rate_wrap, 0, Qt.AlignmentFlag.AlignVCenter)

        info.addLayout(top_line)

        meta_parts: list[str] = []
        if film.year:
            meta_parts.append(str(film.year))
        if film.runtime_min:
            meta_parts.append(film.formatted_runtime)
        if film.language:
            meta_parts.append(film.language)
        meta_lbl = QLabel(" · ".join(meta_parts) if meta_parts else ", ".join(film.genres[:2]))
        meta_lbl.setStyleSheet(f"font-size: 11.5px; color: {PALETTE['text_secondary']}; background: transparent; border: none;")
        info.addWidget(meta_lbl)

        reason_text = film.match_reason or (", ".join(film.genres[:3]) if film.genres else "")
        if reason_text:
            reason_lbl = QLabel(reason_text)
            reason_lbl.setStyleSheet(
                f"font-size: 11px; color: {PALETTE['gold']}; background: transparent; border: none;"
            )
            info.addWidget(reason_lbl)

        row.addLayout(info, 1)

    def set_poster_image(self, img: QImage, *, animate: bool = True) -> None:
        if img.isNull():
            return
        self.poster_lbl.setPixmap(
            _rounded_cover_pixmap(img, self.POSTER_W, self.POSTER_H, radius=6)
        )
        if animate:
            fade_in_widget(self.poster_lbl, duration_ms=160, start_opacity=0.25)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.film)
        super().mouseReleaseEvent(event)


class MovieDetailSheet(QWidget):
    """Slide-over right-edge movie detail overlay with inline Similar Movies explorer."""

    watchlist_save_requested = Signal(object, str, object, str)
    watchlist_remove_requested = Signal(str)
    find_similar_requested = Signal(object)
    similar_film_selected = Signal(object)
    dismiss_requested = Signal(object)
    closed = Signal()

    SHEET_W = 456

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._film: Film | None = None
        self._entry: WatchlistEntry | None = None
        self._slide_anim: QPropertyAnimation | None = None
        self._history_stack: list[Film] = []
        self._similar_cards: dict[str, SimilarFilmItem] = {}

        self._notes_timer = QTimer(self)
        self._notes_timer.setSingleShot(True)
        self._notes_timer.setInterval(650)
        self._notes_timer.timeout.connect(self._on_save_notes)

        self.setObjectName("DetailSheetOverlay")
        self.setStyleSheet("QWidget#DetailSheetOverlay { background: transparent; }")
        self.hide()

        # Translucent click-to-dismiss backdrop scrim
        self._scrim = QFrame(self)
        self._scrim.setStyleSheet("background-color: rgba(8, 10, 14, 145); border: none;")

        # Right-docked detail sheet panel
        self._panel = QFrame(self)
        self._panel.setObjectName("DetailSheetPanel")
        self._panel.setFixedWidth(self.SHEET_W)

        panel_outer = QVBoxLayout(self._panel)
        panel_outer.setContentsMargins(0, 0, 0, 0)
        panel_outer.setSpacing(0)

        self._sheet_stack = AnimatedStackedWidget(duration_ms=175)
        panel_outer.addWidget(self._sheet_stack, 1)

        # ---- Page 0: Movie Details ----
        self._detail_scroll = QScrollArea()
        self._detail_scroll.setWidgetResizable(True)
        self._detail_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._sheet_stack.addWidget(self._detail_scroll)

        body = QWidget()
        body.setObjectName("SheetBody")
        body.setStyleSheet("QWidget#SheetBody { background: #161920; }")
        self._detail_scroll.setWidget(body)

        layout = QVBoxLayout(body)
        layout.setContentsMargins(26, 22, 26, 28)
        layout.setSpacing(16)

        # Top row: Optional history Back button + Genre eyebrow + crisp Close button
        top_row = QHBoxLayout()
        top_row.setSpacing(8)

        self.history_back_btn = QPushButton("Back")
        self.history_back_btn.setObjectName("SoftButton")
        self.history_back_btn.setFixedHeight(28)
        self.history_back_btn.setIcon(svg_icon("arrow-left", PALETTE["text_secondary"], 13))
        self.history_back_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.history_back_btn.clicked.connect(self._step_back_history)
        self.history_back_btn.setVisible(False)
        top_row.addWidget(self.history_back_btn)

        self.genre_eyebrow = QLabel("")
        self.genre_eyebrow.setStyleSheet(
            f"font-size: 11px; font-weight: 700; color: {PALETTE['gold']}; "
            "letter-spacing: 1.3px; background: transparent;"
        )
        top_row.addWidget(self.genre_eyebrow, 1)

        close_btn = QPushButton()
        close_btn.setObjectName("IconButton")
        close_btn.setFixedSize(32, 32)
        close_btn.setIcon(svg_icon("x", PALETTE["text_secondary"], 16))
        close_btn.setToolTip("Close (Esc)")
        close_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        close_btn.clicked.connect(self.dismiss_sheet)
        top_row.addWidget(close_btn)
        layout.addLayout(top_row)

        # Hero Split: Rounded Poster + Lora Title & Metadata
        hero_row = QHBoxLayout()
        hero_row.setSpacing(18)

        self.poster_lbl = QLabel()
        self.poster_lbl.setFixedSize(134, 198)
        self.poster_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.poster_lbl.setStyleSheet("background: transparent; border: none;")
        hero_row.addWidget(self.poster_lbl, 0, Qt.AlignmentFlag.AlignTop)

        hero_meta = QVBoxLayout()
        hero_meta.setSpacing(7)

        self.title_lbl = QLabel()
        self.title_lbl.setWordWrap(True)
        self.title_lbl.setStyleSheet(
            f"font-family: '{DISPLAY_FONT}', Georgia, serif; font-size: 22px; "
            f"font-weight: 700; color: {PALETTE['text']}; background: transparent;"
        )
        hero_meta.addWidget(self.title_lbl)

        self.meta_lbl = QLabel()
        self.meta_lbl.setWordWrap(True)
        self.meta_lbl.setStyleSheet(
            f"font-size: 13px; color: {PALETTE['text_secondary']}; background: transparent;"
        )
        hero_meta.addWidget(self.meta_lbl)

        self.director_lbl = QLabel()
        self.director_lbl.setWordWrap(True)
        self.director_lbl.setStyleSheet(
            f"font-size: 12.5px; color: {PALETTE['text_muted']}; background: transparent;"
        )
        hero_meta.addWidget(self.director_lbl)

        hero_meta.addSpacing(4)

        # Clean inline stats strip
        stats_row = QHBoxLayout()
        stats_row.setSpacing(14)

        imdb_wrap = QHBoxLayout()
        imdb_wrap.setSpacing(5)
        star_icon = QLabel()
        star_icon.setStyleSheet("background: transparent;")
        star_icon.setPixmap(svg_pixmap("star-filled", PALETTE["gold"], 15))
        imdb_wrap.addWidget(star_icon)
        self.imdb_val = QLabel("—")
        self.imdb_val.setStyleSheet(
            f"font-size: 16px; font-weight: 700; color: {PALETTE['gold']}; background: transparent;"
        )
        imdb_wrap.addWidget(self.imdb_val)
        stats_row.addLayout(imdb_wrap)

        self.votes_val = QLabel("")
        self.votes_val.setStyleSheet(
            f"font-size: 12px; color: {PALETTE['text_muted']}; background: transparent;"
        )
        stats_row.addWidget(self.votes_val)

        self.counsel_val = QLabel("")
        self.counsel_val.setToolTip(
            "Counsel Score: IMDb weighted rating balancing score with vote count."
        )
        self.counsel_val.setStyleSheet(
            f"font-size: 12px; color: {PALETTE['text_secondary']}; background: transparent;"
        )
        stats_row.addWidget(self.counsel_val)
        stats_row.addStretch(1)
        hero_meta.addLayout(stats_row)
        hero_meta.addStretch(1)
        hero_row.addLayout(hero_meta, 1)
        layout.addLayout(hero_row)

        # Primary Actions
        action_row = QHBoxLayout()
        action_row.setSpacing(10)
        self.watchlist_btn = QPushButton("Add to Watchlist")
        self.watchlist_btn.setObjectName("PrimaryButton")
        self.watchlist_btn.setFixedHeight(38)
        self.watchlist_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.watchlist_btn.clicked.connect(self._on_watchlist_click)
        action_row.addWidget(self.watchlist_btn, 1)

        self.watched_btn = QPushButton("Mark Watched")
        self.watched_btn.setFixedHeight(38)
        self.watched_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.watched_btn.clicked.connect(self._on_watched_click)
        action_row.addWidget(self.watched_btn, 1)
        layout.addLayout(action_row)

        # Synopsis (spacious, soft line height for comfortable reading)
        syn_head = QLabel("SYNOPSIS")
        syn_head.setObjectName("SectionHeading")
        layout.addWidget(syn_head)

        self.overview_lbl = QLabel()
        self.overview_lbl.setWordWrap(True)
        self.overview_lbl.setStyleSheet(
            f"font-size: 13.5px; color: #C2C7D2; line-height: 1.65; background: transparent;"
        )
        layout.addWidget(self.overview_lbl)

        # Personal Rating & Auto-Saved Notes
        rate_head = QLabel("YOUR RATING & NOTES")
        rate_head.setObjectName("SectionHeading")
        layout.addWidget(rate_head)

        self.star_bar = StarRatingBar()
        self.star_bar.rating_changed.connect(self._on_rating_changed)
        layout.addWidget(self.star_bar)

        self.notes_edit = QPlainTextEdit()
        self.notes_edit.setPlaceholderText("Add personal notes (saved automatically)...")
        self.notes_edit.setFixedHeight(84)
        self.notes_edit.textChanged.connect(self._schedule_notes_autosave)
        layout.addWidget(self.notes_edit)

        # Clean Footer Actions
        footer_row = QHBoxLayout()
        footer_row.setSpacing(8)
        self.similar_btn = QPushButton("Similar Movies")
        self.similar_btn.setIcon(svg_icon("layers", PALETTE["text"], 14))
        self.similar_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.similar_btn.clicked.connect(self._on_similar_click)
        footer_row.addWidget(self.similar_btn, 1)

        self.imdb_btn = QPushButton("IMDb")
        self.imdb_btn.setIcon(svg_icon("external-link", PALETTE["text"], 14))
        self.imdb_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.imdb_btn.clicked.connect(self._open_imdb)
        footer_row.addWidget(self.imdb_btn)

        self.dismiss_btn = QPushButton("Hide")
        self.dismiss_btn.setObjectName("DangerButton")
        self.dismiss_btn.setIcon(svg_icon("eye-off", PALETTE["crimson"], 14))
        self.dismiss_btn.setToolTip("Hide from For You recommendations")
        self.dismiss_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.dismiss_btn.clicked.connect(self._on_hide_click)
        footer_row.addWidget(self.dismiss_btn)
        layout.addLayout(footer_row)

        layout.addStretch(1)

        # ---- Page 1: Inline Similar Movies Explorer ----
        similar_page = QWidget()
        similar_page.setObjectName("SimilarSheetBody")
        similar_page.setStyleSheet("QWidget#SimilarSheetBody { background: #161920; }")
        sim_outer = QVBoxLayout(similar_page)
        sim_outer.setContentsMargins(22, 20, 22, 0)
        sim_outer.setSpacing(12)

        sim_top = QHBoxLayout()
        sim_top.setSpacing(8)
        self._sim_back_btn = QPushButton("Back")
        self._sim_back_btn.setObjectName("SoftButton")
        self._sim_back_btn.setFixedHeight(30)
        self._sim_back_btn.setIcon(svg_icon("arrow-left", PALETTE["text_secondary"], 14))
        self._sim_back_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._sim_back_btn.clicked.connect(self.show_detail_view)
        sim_top.addWidget(self._sim_back_btn)

        sim_top.addStretch(1)

        sim_close = QPushButton()
        sim_close.setObjectName("IconButton")
        sim_close.setFixedSize(32, 32)
        sim_close.setIcon(svg_icon("x", PALETTE["text_secondary"], 16))
        sim_close.setToolTip("Close (Esc)")
        sim_close.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        sim_close.clicked.connect(self.dismiss_sheet)
        sim_top.addWidget(sim_close)
        sim_outer.addLayout(sim_top)

        self._sim_title_lbl = QLabel("Similar Movies")
        self._sim_title_lbl.setWordWrap(True)
        self._sim_title_lbl.setStyleSheet(
            f"font-family: '{DISPLAY_FONT}', sans-serif; font-size: 19px; "
            f"font-weight: 700; color: {PALETTE['text']}; background: transparent;"
        )
        sim_outer.addWidget(self._sim_title_lbl)

        self._sim_sub_lbl = QLabel("")
        self._sim_sub_lbl.setStyleSheet(
            f"font-size: 12px; color: {PALETTE['text_muted']}; background: transparent;"
        )
        sim_outer.addWidget(self._sim_sub_lbl)

        self._sim_scroll = QScrollArea()
        self._sim_scroll.setWidgetResizable(True)
        self._sim_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._sim_host = QWidget()
        self._sim_host.setObjectName("SimilarListHost")
        self._sim_host.setStyleSheet("QWidget#SimilarListHost { background: #161920; }")
        self._sim_layout = QVBoxLayout(self._sim_host)
        self._sim_layout.setContentsMargins(0, 4, 4, 24)
        self._sim_layout.setSpacing(8)
        self._sim_scroll.setWidget(self._sim_host)
        sim_outer.addWidget(self._sim_scroll, 1)

        self._sheet_stack.addWidget(similar_page)

    def sync_geometry(self) -> None:
        parent = self.parentWidget()
        if parent is None:
            return
        self.setGeometry(0, 0, parent.width(), parent.height())
        self._scrim.setGeometry(0, 0, self.width(), self.height())
        self._panel.setGeometry(self.width() - self.SHEET_W, 0, self.SHEET_W, self.height())

    def current_film_id(self) -> str | None:
        return self._film.imdb_id if self._film else None

    def open_film(
        self,
        film: Film,
        entry: WatchlistEntry | None = None,
        *,
        animate: bool = True,
        reset_history: bool = True,
    ) -> None:
        was_visible = self.isVisible()
        if reset_history:
            self._history_stack.clear()
        self._populate(film, entry)
        self.history_back_btn.setVisible(bool(self._history_stack))
        self._detail_scroll.verticalScrollBar().setValue(0)
        if was_visible and self._sheet_stack.currentIndex() != 0:
            self._sheet_stack.setCurrentIndexAnimated(0)
        else:
            self._sheet_stack.setCurrentIndex(0)
        self.sync_geometry()
        self.show()
        self.raise_()

        if animate and not was_visible:
            end_pos = QPoint(self.width() - self.SHEET_W, 0)
            start_pos = QPoint(self.width(), 0)
            self._panel.move(start_pos)
            anim = QPropertyAnimation(self._panel, b"pos", self)
            anim.setDuration(220)
            anim.setStartValue(start_pos)
            anim.setEndValue(end_pos)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            self._slide_anim = anim
            anim.start()
            fade_in_widget(self._scrim, duration_ms=180, start_opacity=0.0)

    def show_detail_view(self) -> None:
        self._sheet_stack.setCurrentIndexAnimated(0)

    def show_similar_films(
        self,
        seed_film: Film,
        similar_films: list[Film],
        poster_cache: dict[str, QImage] | None = None,
    ) -> None:
        """Display related movies cleanly inside the slide-over drawer."""
        self._similar_cards.clear()
        while self._sim_layout.count():
            item = self._sim_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        self._sim_title_lbl.setText(f"Similar to {seed_film.title}")
        count = len(similar_films)
        self._sim_sub_lbl.setText(
            f"{count} related movie{'s' if count != 1 else ''} · click any to inspect"
            if count
            else "No related movies found in the current catalog."
        )

        if not similar_films:
            empty = QLabel("Try updating your catalog or lowering minimum votes for more matches.")
            empty.setWordWrap(True)
            empty.setStyleSheet(
                f"font-size: 13px; color: {PALETTE['text_muted']}; padding: 28px 6px; background: transparent;"
            )
            self._sim_layout.addWidget(empty)
        else:
            for cand in similar_films:
                card = SimilarFilmItem(cand)
                card.clicked.connect(self._on_similar_item_clicked)
                if poster_cache and cand.imdb_id in poster_cache:
                    card.set_poster_image(poster_cache[cand.imdb_id], animate=False)
                self._sim_layout.addWidget(card)
                self._similar_cards[cand.imdb_id] = card

        self._sim_layout.addStretch(1)
        self._sim_scroll.verticalScrollBar().setValue(0)
        self._sheet_stack.setCurrentIndexAnimated(1)

    def handle_escape(self) -> None:
        if not self.isVisible():
            return
        if self._sheet_stack.currentIndex() == 1:
            self.show_detail_view()
        elif self._history_stack:
            self._step_back_history()
        else:
            self.dismiss_sheet()

    def _on_similar_item_clicked(self, chosen: Film) -> None:
        if self._film is not None and self._film.imdb_id != chosen.imdb_id:
            self._history_stack.append(self._film)
        self.similar_film_selected.emit(chosen)

    def _step_back_history(self) -> None:
        if not self._history_stack:
            return
        prev = self._history_stack.pop()
        self.similar_film_selected.emit(prev)

    def refresh_entry(self, film: Film, entry: WatchlistEntry | None) -> None:
        if self._film and self._film.imdb_id == film.imdb_id:
            self._populate(film, entry)

    def dismiss_sheet(self) -> None:
        if not self.isVisible():
            return
        end_pos = QPoint(self.width(), 0)
        anim = QPropertyAnimation(self._panel, b"pos", self)
        anim.setDuration(170)
        anim.setStartValue(self._panel.pos())
        anim.setEndValue(end_pos)
        anim.setEasingCurve(QEasingCurve.Type.InCubic)
        anim.finished.connect(self.hide)
        anim.finished.connect(self.closed.emit)
        self._slide_anim = anim
        anim.start()

    def _populate(self, film: Film, entry: WatchlistEntry | None) -> None:
        self._notes_timer.stop()
        self._film = film
        self._entry = entry

        self.genre_eyebrow.setText("  ·  ".join(film.genres).upper() if film.genres else "CINEMA")
        self.poster_lbl.setPixmap(
            _rounded_cover_pixmap(
                render_placeholder_poster(film, 134, 198).toImage(), 134, 198, radius=9
            )
        )
        self.title_lbl.setText(film.title)

        meta = [str(film.year) if film.year else "N/A", film.formatted_runtime]
        if film.language:
            meta.append(film.language)
        if film.content_rating:
            meta.append(film.content_rating)
        self.meta_lbl.setText("  ·  ".join(meta))
        self.director_lbl.setText(f"Directed by {film.director}" if film.director else "")
        self.director_lbl.setVisible(bool(film.director))

        self.imdb_val.setText(film.formatted_rating)
        self.votes_val.setText(f"{film.formatted_votes} votes" if film.votes else "")
        self.counsel_val.setText(f"Score {film.counsel_score:.2f}" if film.counsel_score else "")

        self.overview_lbl.setText(
            film.overview if film.overview else "Loading synopsis..."
        )

        if entry:
            self.watchlist_btn.setText("Remove")
            self.watchlist_btn.setObjectName("DangerButton")
            self.watchlist_btn.setIcon(svg_icon("trash", PALETTE["crimson"], 14))
            self.watched_btn.setText("Move to To-Watch" if entry.status == "watched" else "Mark Watched")
            self.watched_btn.setIcon(
                svg_icon("bookmark", PALETTE["text"], 14)
                if entry.status == "watched"
                else svg_icon("check-circle", PALETTE["sage"], 14)
            )
            self.star_bar.set_rating(entry.user_rating)
            self.notes_edit.blockSignals(True)
            self.notes_edit.setPlainText(entry.notes)
            self.notes_edit.blockSignals(False)
        else:
            self.watchlist_btn.setText("Add to Watchlist")
            self.watchlist_btn.setObjectName("PrimaryButton")
            self.watchlist_btn.setIcon(svg_icon("bookmark", "#121418", 14))
            self.watched_btn.setText("Mark Watched")
            self.watched_btn.setIcon(svg_icon("check-circle", PALETTE["text"], 14))
            self.star_bar.set_rating(None)
            self.notes_edit.blockSignals(True)
            self.notes_edit.setPlainText("")
            self.notes_edit.blockSignals(False)

        self.watchlist_btn.style().unpolish(self.watchlist_btn)
        self.watchlist_btn.style().polish(self.watchlist_btn)

    def update_film_enrichment(self, film: Film) -> None:
        if not self._film or self._film.imdb_id != film.imdb_id:
            return
        self._film = film
        if film.director:
            self.director_lbl.setText(f"Directed by {film.director}")
            self.director_lbl.setVisible(True)
        if film.content_rating:
            meta = [str(film.year) if film.year else "N/A", film.formatted_runtime, film.content_rating]
            self.meta_lbl.setText("  ·  ".join(meta))
        self.overview_lbl.setText(
            film.overview if film.overview else "No synopsis available. Open IMDb for full details."
        )

    def set_poster_image(self, imdb_id: str, img: QImage, *, animate: bool = True) -> None:
        if img.isNull():
            return
        if self._film and self._film.imdb_id == imdb_id:
            self.poster_lbl.setPixmap(_rounded_cover_pixmap(img, 134, 198, radius=9))
            if animate:
                fade_in_widget(self.poster_lbl, duration_ms=180, start_opacity=0.35)
        sim_card = self._similar_cards.get(imdb_id)
        if sim_card is not None:
            from shiboken6 import isValid

            if isValid(sim_card):
                sim_card.set_poster_image(img, animate=animate)
            else:
                self._similar_cards.pop(imdb_id, None)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if not self._panel.geometry().contains(event.pos()):
            self.dismiss_sheet()
        super().mousePressEvent(event)

    def _schedule_notes_autosave(self) -> None:
        if self._film is not None:
            self._notes_timer.start()

    def _on_watchlist_click(self) -> None:
        if not self._film:
            return
        if self._entry:
            self.watchlist_remove_requested.emit(self._film.imdb_id)
        else:
            self.watchlist_save_requested.emit(
                self._film, "to_watch", self.star_bar.rating(), self.notes_edit.toPlainText().strip()
            )

    def _on_watched_click(self) -> None:
        if not self._film:
            return
        new_status = "to_watch" if (self._entry and self._entry.status == "watched") else "watched"
        self.watchlist_save_requested.emit(
            self._film, new_status, self.star_bar.rating(), self.notes_edit.toPlainText().strip()
        )

    def _on_rating_changed(self, rating: int | None) -> None:
        if not self._film:
            return
        status = "watched" if rating is not None else (self._entry.status if self._entry else "to_watch")
        self.watchlist_save_requested.emit(
            self._film, status, rating, self.notes_edit.toPlainText().strip()
        )

    def _on_save_notes(self) -> None:
        if not self._film:
            return
        status = self._entry.status if self._entry else "to_watch"
        self.watchlist_save_requested.emit(
            self._film, status, self.star_bar.rating(), self.notes_edit.toPlainText().strip()
        )

    def _on_similar_click(self) -> None:
        if self._film:
            self.find_similar_requested.emit(self._film)

    def _on_hide_click(self) -> None:
        if self._film:
            film = self._film
            self.dismiss_sheet()
            self.dismiss_requested.emit(film)

    def _open_imdb(self) -> None:
        if self._film:
            QDesktopServices.openUrl(QUrl(self._film.imdb_url))


class TasteCalibrationWidget(QWidget):
    """Centered, calm 4-question Taste Setup gating For You recommendations."""

    profile_saved = Signal(object)  # TasteProfile
    browse_discover_requested = Signal()

    CALIBRATION_GENRES: tuple[str, ...] = (
        "Action",
        "Adventure",
        "Animation",
        "Biography",
        "Comedy",
        "Crime",
        "Documentary",
        "Drama",
        "Family",
        "Fantasy",
        "Film-Noir",
        "History",
        "Horror",
        "Music",
        "Musical",
        "Mystery",
        "Romance",
        "Sci-Fi",
        "Sport",
        "Thriller",
        "War",
        "Western",
    )

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._genre_buttons: dict[str, QPushButton] = {}
        self._era_group = QButtonGroup(self)
        self._runtime_group = QButtonGroup(self)
        self._style_group = QButtonGroup(self)
        self._lang_group = QButtonGroup(self)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer.addWidget(scroll)

        center_wrap = QWidget()
        center_row = QHBoxLayout(center_wrap)
        center_row.setContentsMargins(24, 12, 24, 32)
        center_row.addStretch(1)

        column = QWidget()
        column.setMaximumWidth(740)
        column.setMinimumWidth(560)
        layout = QVBoxLayout(column)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(18)

        center_row.addWidget(column)
        center_row.addStretch(1)
        scroll.setWidget(center_wrap)

        # Header intro
        intro_box = QFrame()
        intro_box.setObjectName("PanelBox")
        il = QVBoxLayout(intro_box)
        il.setContentsMargins(24, 22, 24, 22)
        il.setSpacing(10)

        t_row = QHBoxLayout()
        t_row.setSpacing(10)
        ic = QLabel()
        ic.setStyleSheet("background: transparent;")
        ic.setPixmap(svg_pixmap("user-check", PALETTE["gold"], 22))
        t_row.addWidget(ic)

        title = QLabel("Tell Film Counsel What You Enjoy")
        title.setStyleSheet(
            f"font-family: '{DISPLAY_FONT}', Georgia, serif; font-size: 21px; "
            f"font-weight: 700; color: {PALETTE['text']}; background: transparent;"
        )
        t_row.addWidget(title, 1)
        il.addLayout(t_row)

        desc = QLabel(
            "Instead of guessing blindly, For You unlocks once you save 3 movies to your Watchlist "
            "or answer four quick questions below."
        )
        desc.setWordWrap(True)
        desc.setStyleSheet(
            f"font-size: 13.5px; color: {PALETTE['text_secondary']}; line-height: 1.6; background: transparent;"
        )
        il.addWidget(desc)

        prog_row = QHBoxLayout()
        prog_row.setSpacing(12)
        self.progress_lbl = QLabel("Watchlist: 0 / 3 saved")
        self.progress_lbl.setStyleSheet(
            f"font-size: 12.5px; font-weight: 600; color: {PALETTE['gold']}; background: transparent;"
        )
        prog_row.addWidget(self.progress_lbl)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 3)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setFixedHeight(6)
        prog_row.addWidget(self.progress_bar, 1)

        browse_btn = QPushButton("Browse Discover")
        browse_btn.setObjectName("SoftButton")
        browse_btn.setIcon(svg_icon("compass", PALETTE["text"], 14))
        browse_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        browse_btn.clicked.connect(self.browse_discover_requested.emit)
        prog_row.addWidget(browse_btn)
        il.addLayout(prog_row)
        layout.addWidget(intro_box)

        # Q1: Favorite Genres
        q1_box = QFrame()
        q1_box.setObjectName("PanelBox")
        q1 = QVBoxLayout(q1_box)
        q1.setContentsMargins(22, 18, 22, 20)
        q1.setSpacing(10)
        q1_h = QLabel("1. FAVORITE GENRES")
        q1_h.setObjectName("SectionHeading")
        q1_sub = QLabel("Pick 2 to 5 genres you naturally reach for.")
        q1_sub.setStyleSheet(f"font-size: 13px; color: {PALETTE['text_secondary']}; background: transparent;")
        q1.addWidget(q1_h)
        q1.addWidget(q1_sub)

        g_grid = QGridLayout()
        g_grid.setSpacing(8)
        for idx, genre in enumerate(self.CALIBRATION_GENRES):
            btn = QPushButton(genre)
            btn.setObjectName("GenrePill")
            btn.setCheckable(True)
            btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            btn.toggled.connect(self._update_submit_state)
            self._genre_buttons[genre] = btn
            g_grid.addWidget(btn, idx // 6, idx % 6)
        q1.addLayout(g_grid)
        layout.addWidget(q1_box)

        # Q2, Q3, Q4
        layout.addWidget(
            self._make_choice_card(
                "2. PREFERRED ERA",
                self._era_group,
                (
                    ("any", "Any Era"),
                    ("modern", "Modern (2014+)"),
                    ("nineties_2010s", "1990s - 2010s"),
                    ("classics", "Classics (Pre-1990)"),
                ),
            )
        )
        layout.addWidget(
            self._make_choice_card(
                "3. PREFERRED LENGTH",
                self._runtime_group,
                (
                    ("any", "Any Length"),
                    ("short", "Under 105 min"),
                    ("standard", "Around 2 hours"),
                    ("epic", "Long Epics (140m+)"),
                ),
            )
        )
        layout.addWidget(
            self._make_choice_card(
                "4. DISCOVERY STYLE",
                self._style_group,
                (
                    ("acclaimed", "Essential Classics"),
                    ("balanced", "Balanced Mix"),
                    ("hidden_gems", "Hidden Gems"),
                ),
            )
        )
        layout.addWidget(
            self._make_choice_card(
                "5. PREFERRED MOVIE LANGUAGE",
                self._lang_group,
                (
                    ("", "Any Language"),
                    ("English", "English"),
                    ("Japanese", "Japanese"),
                    ("Korean", "Korean"),
                    ("Hindi", "Hindi"),
                    ("French", "French"),
                ),
            )
        )

        # Footer CTA
        footer = QHBoxLayout()
        self.hint_lbl = QLabel("Pick at least 1 favorite genre above to unlock.")
        self.hint_lbl.setStyleSheet(f"font-size: 12.5px; color: {PALETTE['text_muted']}; background: transparent;")
        footer.addWidget(self.hint_lbl, 1)

        self.submit_btn = QPushButton("Unlock For You")
        self.submit_btn.setObjectName("PrimaryButton")
        self.submit_btn.setIcon(svg_icon("sparkles", "#121418", 15))
        self.submit_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.submit_btn.setFixedHeight(40)
        self.submit_btn.setEnabled(False)
        self.submit_btn.clicked.connect(self._on_submit)
        footer.addWidget(self.submit_btn)
        layout.addLayout(footer)
        layout.addStretch(1)

    @staticmethod
    def _make_choice_card(
        heading: str,
        group: QButtonGroup,
        options: tuple[tuple[str, str], ...],
    ) -> QFrame:
        box = QFrame()
        box.setObjectName("PanelBox")
        v = QVBoxLayout(box)
        v.setContentsMargins(22, 16, 22, 18)
        v.setSpacing(10)

        h = QLabel(heading)
        h.setObjectName("SectionHeading")
        v.addWidget(h)

        row = QHBoxLayout()
        row.setSpacing(8)
        group.setExclusive(True)
        for idx, (key, label) in enumerate(options):
            btn = QPushButton(label)
            btn.setObjectName("ChoiceTile")
            btn.setCheckable(True)
            btn.setProperty("choice_key", key)
            btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            if idx == 0:
                btn.setChecked(True)
            group.addButton(btn)
            row.addWidget(btn, 1)
        v.addLayout(row)
        return box

    def load_state(self, profile: TasteProfile, library_count: int, required: int) -> None:
        self.progress_bar.setMaximum(required)
        self.progress_bar.setValue(min(library_count, required))
        self.progress_lbl.setText(f"Watchlist: {library_count} / {required} saved")

        selected = set(profile.favorite_genres)
        for genre, btn in self._genre_buttons.items():
            btn.blockSignals(True)
            btn.setChecked(genre in selected)
            btn.blockSignals(False)

        self._select_group_key(self._era_group, profile.era_preference)
        self._select_group_key(self._runtime_group, profile.runtime_preference)
        self._select_group_key(self._style_group, profile.discovery_style)
        self._select_group_key(self._lang_group, profile.preferred_language)
        self._update_submit_state()

    @staticmethod
    def _select_group_key(group: QButtonGroup, target_key: str) -> None:
        for btn in group.buttons():
            if btn.property("choice_key") == target_key:
                btn.setChecked(True)
                return

    @staticmethod
    def _selected_group_key(group: QButtonGroup, default: str) -> str:
        checked = group.checkedButton()
        return str(checked.property("choice_key")) if checked else default

    def _update_submit_state(self) -> None:
        picked = [g for g, b in self._genre_buttons.items() if b.isChecked()]
        ready = len(picked) >= 1
        self.submit_btn.setEnabled(ready)
        if ready:
            self.hint_lbl.setText(f"Selected: {', '.join(picked[:5])}")
            self.hint_lbl.setStyleSheet(f"font-size: 12.5px; color: {PALETTE['gold']}; background: transparent;")
        else:
            self.hint_lbl.setText("Pick at least 1 favorite genre above to unlock.")
            self.hint_lbl.setStyleSheet(f"font-size: 12.5px; color: {PALETTE['text_muted']}; background: transparent;")

    def _on_submit(self) -> None:
        picked = tuple(g for g, b in self._genre_buttons.items() if b.isChecked())
        if not picked:
            return
        profile = TasteProfile(
            completed=True,
            favorite_genres=picked,
            era_preference=self._selected_group_key(self._era_group, "any"),
            runtime_preference=self._selected_group_key(self._runtime_group, "any"),
            discovery_style=self._selected_group_key(self._style_group, "balanced"),
            preferred_language=self._selected_group_key(self._lang_group, ""),
        )
        self.profile_saved.emit(profile)
