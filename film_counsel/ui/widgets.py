"""Handcrafted UI widgets for Film Counsel using crisp SVG vector icons (zero ASCII/emoji icons)."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QCursor, QDesktopServices, QImage, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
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
from film_counsel.models import Film, TasteProfile, WatchlistEntry
from film_counsel.ui.animations import fade_in_widget
from film_counsel.ui.icons import svg_icon, svg_pixmap
from film_counsel.ui.theme import PALETTE, render_placeholder_poster


def _rounded_cover_pixmap(img: QImage, width: int, height: int, radius: int = 8) -> QPixmap:
    """Scale, center-crop, and smoothly round corners of a poster image."""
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


class RatingBadge(QFrame):
    """Crisp gold rating pill pairing an SVG star icon with a numeric IMDb score."""

    def __init__(self, rating_text: str, *, compact: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setStyleSheet(
            f"QFrame {{ background-color: {PALETTE['gold_soft']}; "
            f"border: 1px solid rgba(212, 163, 89, 0.45); border-radius: 5px; }}"
        )
        row = QHBoxLayout(self)
        row.setContentsMargins(6 if compact else 7, 2, 7 if compact else 8, 2)
        row.setSpacing(4)

        star_lbl = QLabel()
        star_lbl.setStyleSheet("background: transparent; border: none;")
        star_lbl.setPixmap(svg_pixmap("star-filled", PALETTE["gold"], 11 if compact else 12))
        row.addWidget(star_lbl)

        val_lbl = QLabel(rating_text)
        val_lbl.setStyleSheet(
            f"color: {PALETTE['gold']}; font-size: {11 if compact else 11.5}px; "
            f"font-weight: 700; background: transparent; border: none;"
        )
        row.addWidget(val_lbl)


class GenrePillBar(QWidget):
    """Clean collapsible multi-select grid of all 26 film genres."""

    selection_changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._buttons: dict[str, QPushButton] = {}
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 6, 0, 2)
        root.setSpacing(6)

        grid = QGridLayout()
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(6)

        cols = 7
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


class PosterCard(QFrame):
    """Sleek cinema poster-first card for Discover and Counsel Picks grid views."""

    clicked = Signal(object)  # Film
    watchlist_toggled = Signal(object)  # Film

    POSTER_W = 200
    POSTER_H = 286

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
        self.setObjectName("PosterCard")
        self.setProperty("selected", False)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 11)
        layout.setSpacing(8)

        # Poster frame
        self.poster_label = QLabel()
        self.poster_label.setFixedSize(self.POSTER_W, self.POSTER_H)
        self.poster_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.poster_label.setStyleSheet("background: transparent; border: none;")
        self.poster_label.setPixmap(
            _rounded_cover_pixmap(
                render_placeholder_poster(film, self.POSTER_W, self.POSTER_H).toImage(),
                self.POSTER_W,
                self.POSTER_H,
                radius=7,
            )
        )
        poster_wrap = QHBoxLayout()
        poster_wrap.setContentsMargins(0, 0, 0, 0)
        poster_wrap.addStretch(1)
        poster_wrap.addWidget(self.poster_label)
        poster_wrap.addStretch(1)
        layout.addLayout(poster_wrap)

        # Title
        title_lbl = QLabel(film.title)
        title_lbl.setMinimumWidth(0)
        title_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        title_lbl.setStyleSheet(
            f"font-size: 13.5px; font-weight: 700; color: {PALETTE['text']}; background: transparent;"
        )
        layout.addWidget(title_lbl)

        # Year + Runtime + Genre
        meta_text = f"{film.year or 'N/A'}  /  {film.formatted_runtime}"
        if film.genres:
            meta_text += f"  /  {film.genres[0]}"
        meta_lbl = QLabel(meta_text)
        meta_lbl.setMinimumWidth(0)
        meta_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        meta_lbl.setStyleSheet(
            f"font-size: 11.5px; color: {PALETTE['text_secondary']}; background: transparent;"
        )
        layout.addWidget(meta_lbl)

        if show_reason and film.match_reason:
            reason_lbl = QLabel(film.match_reason)
            reason_lbl.setWordWrap(True)
            reason_lbl.setStyleSheet(
                f"font-size: 11px; color: {PALETTE['gold']}; font-style: italic; background: transparent;"
            )
            layout.addWidget(reason_lbl)

        # Bottom action strip: RatingBadge + Bookmark Icon Button
        bottom = QHBoxLayout()
        bottom.setContentsMargins(0, 2, 0, 0)
        bottom.setSpacing(6)
        bottom.addWidget(RatingBadge(film.formatted_rating, compact=True))
        bottom.addStretch(1)

        self.save_btn = QPushButton()
        self.save_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.save_btn.setFixedHeight(28)
        self.save_btn.setIconSize(QSize(13, 13))
        self.save_btn.clicked.connect(lambda: self.watchlist_toggled.emit(self.film))
        self.set_watchlist_state(in_watchlist, status)
        bottom.addWidget(self.save_btn)
        layout.addLayout(bottom)

    def set_watchlist_state(self, in_watchlist: bool, status: str = "") -> None:
        if status == "watched":
            self.save_btn.setIcon(svg_icon("check-circle", PALETTE["sage"], 14))
            self.save_btn.setText("Watched")
            self.save_btn.setStyleSheet(
                f"background: {PALETTE['sage_soft']}; color: {PALETTE['sage']}; "
                f"border: 1px solid {PALETTE['sage']}; border-radius: 6px; "
                f"padding: 2px 9px; font-size: 11px; font-weight: 600;"
            )
        elif in_watchlist:
            self.save_btn.setIcon(svg_icon("bookmark-filled", PALETTE["gold"], 14))
            self.save_btn.setText("Saved")
            self.save_btn.setStyleSheet(
                f"background: {PALETTE['gold_soft']}; color: {PALETTE['gold']}; "
                f"border: 1px solid {PALETTE['gold']}; border-radius: 6px; "
                f"padding: 2px 9px; font-size: 11px; font-weight: 600;"
            )
        else:
            self.save_btn.setIcon(svg_icon("bookmark", PALETTE["text_secondary"], 14))
            self.save_btn.setText("Save")
            self.save_btn.setStyleSheet(
                f"background: transparent; color: {PALETTE['text_secondary']}; "
                f"border: 1px solid {PALETTE['border']}; border-radius: 6px; "
                f"padding: 2px 9px; font-size: 11px; font-weight: 500;"
            )

    def set_selected(self, selected: bool) -> None:
        self.setProperty("selected", selected)
        self.style().unpolish(self)
        self.style().polish(self)

    def set_poster_image(self, img: QImage, *, animate: bool = True) -> None:
        if img.isNull():
            return
        self.poster_label.setPixmap(
            _rounded_cover_pixmap(img, self.POSTER_W, self.POSTER_H, radius=7)
        )
        if animate:
            fade_in_widget(self.poster_label, duration_ms=220, start_opacity=0.25)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.film)
        super().mousePressEvent(event)


class FilmCard(QFrame):
    """Sleek horizontal editorial row card for List view and Watchlist."""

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
        self.setObjectName("FilmCard")
        self.setProperty("selected", False)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setFixedHeight(114 if show_reason else 100)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 9, 14, 9)
        layout.setSpacing(14)

        self.poster_label = QLabel()
        self.poster_label.setFixedSize(56, 82)
        self.poster_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.poster_label.setStyleSheet("background: transparent; border: none;")
        self.poster_label.setPixmap(
            _rounded_cover_pixmap(
                render_placeholder_poster(film, 56, 82).toImage(), 56, 82, radius=5
            )
        )
        layout.addWidget(self.poster_label)

        body = QVBoxLayout()
        body.setContentsMargins(0, 2, 0, 2)
        body.setSpacing(4)

        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(10)

        title_lbl = QLabel(film.title)
        title_lbl.setMinimumWidth(0)
        title_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        title_lbl.setStyleSheet(
            f"font-size: 14px; font-weight: 700; color: {PALETTE['text']}; background: transparent;"
        )
        top_row.addWidget(title_lbl, 1)
        top_row.addWidget(RatingBadge(film.formatted_rating))
        body.addLayout(top_row)

        meta_parts = [
            str(film.year) if film.year else "N/A",
            film.formatted_runtime,
            f"{film.formatted_votes} votes",
        ]
        if film.director:
            meta_parts.append(film.director)
        meta_lbl = QLabel("  /  ".join(meta_parts))
        meta_lbl.setMinimumWidth(0)
        meta_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        meta_lbl.setStyleSheet(
            f"font-size: 12px; color: {PALETTE['text_secondary']}; background: transparent;"
        )
        body.addWidget(meta_lbl)

        genre_lbl = QLabel(", ".join(film.genres) if film.genres else "Unclassified")
        genre_lbl.setMinimumWidth(0)
        genre_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        genre_lbl.setStyleSheet(
            f"font-size: 11.5px; color: {PALETTE['text_muted']}; background: transparent;"
        )
        body.addWidget(genre_lbl)

        if show_reason and film.match_reason:
            reason_lbl = QLabel(film.match_reason)
            reason_lbl.setMinimumWidth(0)
            reason_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            reason_lbl.setStyleSheet(
                f"font-size: 11.5px; color: {PALETTE['gold']}; font-style: italic; background: transparent;"
            )
            body.addWidget(reason_lbl)

        body.addStretch(1)
        layout.addLayout(body, 1)

        right_col = QVBoxLayout()
        right_col.setContentsMargins(0, 0, 0, 0)
        right_col.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight)

        self.save_btn = QPushButton()
        self.save_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.save_btn.setFixedHeight(30)
        self.save_btn.setMinimumWidth(84)
        self.save_btn.setIconSize(QSize(14, 14))
        self.save_btn.clicked.connect(lambda: self.watchlist_toggled.emit(self.film))
        self.set_watchlist_state(in_watchlist, status)
        right_col.addWidget(self.save_btn)
        layout.addLayout(right_col)

    def set_watchlist_state(self, in_watchlist: bool, status: str = "") -> None:
        if status == "watched":
            self.save_btn.setIcon(svg_icon("check-circle", PALETTE["sage"], 14))
            self.save_btn.setText("Watched")
            self.save_btn.setStyleSheet(
                f"background: {PALETTE['sage_soft']}; color: {PALETTE['sage']}; "
                f"border: 1px solid {PALETTE['sage']}; border-radius: 7px; "
                f"padding: 2px 10px; font-size: 11.5px; font-weight: 600;"
            )
        elif in_watchlist:
            self.save_btn.setIcon(svg_icon("bookmark-filled", PALETTE["gold"], 14))
            self.save_btn.setText("Saved")
            self.save_btn.setStyleSheet(
                f"background: {PALETTE['gold_soft']}; color: {PALETTE['gold']}; "
                f"border: 1px solid {PALETTE['gold']}; border-radius: 7px; "
                f"padding: 2px 10px; font-size: 11.5px; font-weight: 600;"
            )
        else:
            self.save_btn.setIcon(svg_icon("bookmark", PALETTE["text_secondary"], 14))
            self.save_btn.setText("Save")
            self.save_btn.setStyleSheet(
                f"background: transparent; color: {PALETTE['text_secondary']}; "
                f"border: 1px solid {PALETTE['border']}; border-radius: 7px; "
                f"padding: 2px 10px; font-size: 11.5px; font-weight: 500;"
            )

    def set_selected(self, selected: bool) -> None:
        self.setProperty("selected", selected)
        self.style().unpolish(self)
        self.style().polish(self)

    def set_poster_image(self, img: QImage, *, animate: bool = True) -> None:
        if img.isNull():
            return
        self.poster_label.setPixmap(_rounded_cover_pixmap(img, 56, 82, radius=5))
        if animate:
            fade_in_widget(self.poster_label, duration_ms=200, start_opacity=0.25)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.film)
        super().mousePressEvent(event)


class StarRatingBar(QWidget):
    """Interactive 1-5 personal rating bar using crisp SVG star icons."""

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
            btn.setFixedSize(32, 32)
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
                f"background: {bg}; border: 1px solid {border}; border-radius: 7px; padding: 0;"
            )


class TasteCalibrationWidget(QWidget):
    """Interactive Taste Profile onboarding & editor gating Counsel recommendations."""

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

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer.addWidget(scroll)

        host = QWidget()
        layout = QVBoxLayout(host)
        layout.setContentsMargins(0, 4, 8, 24)
        layout.setSpacing(16)
        scroll.setWidget(host)

        # Hero notice card: explain WHY Counsel is locked until taste is known
        hero = QFrame()
        hero.setObjectName("PanelBox")
        h_layout = QVBoxLayout(hero)
        h_layout.setContentsMargins(20, 18, 20, 18)
        h_layout.setSpacing(10)

        title_row = QHBoxLayout()
        title_row.setSpacing(10)
        icon_lbl = QLabel()
        icon_lbl.setStyleSheet("background: transparent;")
        icon_lbl.setPixmap(svg_pixmap("user-check", PALETTE["gold"], 22))
        title_row.addWidget(icon_lbl)

        self.hero_title = QLabel("Calibrate Counsel to Your Taste")
        self.hero_title.setStyleSheet(
            f"font-family: 'Georgia', serif; font-size: 19px; font-weight: 700; "
            f"color: {PALETTE['text']}; background: transparent;"
        )
        title_row.addWidget(self.hero_title, 1)
        h_layout.addLayout(title_row)

        desc = QLabel(
            "Film Counsel does not push generic picks before knowing what you enjoy. "
            "Unlock tailored recommendations either by saving at least 3 films to your Watchlist, "
            "or by answering four quick preference questions below."
        )
        desc.setWordWrap(True)
        desc.setStyleSheet(
            f"font-size: 13px; color: {PALETTE['text_secondary']}; line-height: 1.5; background: transparent;"
        )
        h_layout.addWidget(desc)

        prog_row = QHBoxLayout()
        prog_row.setSpacing(12)
        self.progress_lbl = QLabel("Library signal: 0 / 3 films saved")
        self.progress_lbl.setStyleSheet(
            f"font-size: 12px; font-weight: 600; color: {PALETTE['gold']}; background: transparent;"
        )
        prog_row.addWidget(self.progress_lbl)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 3)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setFixedHeight(7)
        prog_row.addWidget(self.progress_bar, 1)

        browse_btn = QPushButton("Browse Discover")
        browse_btn.setIcon(svg_icon("compass", PALETTE["text"], 14))
        browse_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        browse_btn.clicked.connect(self.browse_discover_requested.emit)
        prog_row.addWidget(browse_btn)
        h_layout.addLayout(prog_row)
        layout.addWidget(hero)

        # Question 1: Favorite Genres
        q1_box = QFrame()
        q1_box.setObjectName("PanelBox")
        q1 = QVBoxLayout(q1_box)
        q1.setContentsMargins(18, 16, 18, 16)
        q1.setSpacing(10)
        q1_h = QLabel("1. WHICH GENRES DO YOU GRAVITATE TOWARD?")
        q1_h.setObjectName("SectionHeading")
        q1_sub = QLabel("Pick 2 to 5 favorites so Counsel knows your core wheelhouse.")
        q1_sub.setStyleSheet(f"font-size: 12px; color: {PALETTE['text_secondary']}; background: transparent;")
        q1.addWidget(q1_h)
        q1.addWidget(q1_sub)

        g_grid = QGridLayout()
        g_grid.setSpacing(7)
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

        # Question 2: Era Preference
        layout.addWidget(
            self._make_choice_card(
                "2. WHAT CINEMA ERA FEELS MOST AT HOME?",
                self._era_group,
                (
                    ("any", "Open to Any Era"),
                    ("modern", "Modern Cinema (2014+)"),
                    ("nineties_2010s", "1990s to Early 2010s"),
                    ("classics", "Golden Classics (Pre-1990)"),
                ),
            )
        )

        # Question 3: Runtime Comfort
        layout.addWidget(
            self._make_choice_card(
                "3. HOW LONG DO YOU USUALLY WANT A FILM TO BE?",
                self._runtime_group,
                (
                    ("any", "Any Runtime"),
                    ("short", "Tight && Punchy (Under 105m)"),
                    ("standard", "Standard Feature (100 - 140m)"),
                    ("epic", "Immersive Epics (140m+)"),
                ),
            )
        )

        # Question 4: Discovery Style
        layout.addWidget(
            self._make_choice_card(
                "4. HOW ADVENTUROUS SHOULD COUNSEL PICKS BE?",
                self._style_group,
                (
                    ("acclaimed", "Essential Masterpieces"),
                    ("balanced", "Balanced Acclaim && Discovery"),
                    ("hidden_gems", "Hidden Gems && Cult Picks"),
                ),
            )
        )

        # Footer Submit Row
        footer = QHBoxLayout()
        self.hint_lbl = QLabel("Select at least 1 favorite genre above to unlock Counsel Picks.")
        self.hint_lbl.setStyleSheet(f"font-size: 12px; color: {PALETTE['text_muted']}; background: transparent;")
        footer.addWidget(self.hint_lbl, 1)

        self.submit_btn = QPushButton("Save Taste Profile && Unlock Counsel")
        self.submit_btn.setObjectName("PrimaryButton")
        self.submit_btn.setIcon(svg_icon("sparkles", "#101217", 15))
        self.submit_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.submit_btn.setFixedHeight(38)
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
        v.setContentsMargins(18, 14, 18, 16)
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
        self.progress_lbl.setText(f"Library signal: {library_count} / {required} films saved")

        selected = set(profile.favorite_genres)
        for genre, btn in self._genre_buttons.items():
            btn.blockSignals(True)
            btn.setChecked(genre in selected)
            btn.blockSignals(False)

        self._select_group_key(self._era_group, profile.era_preference)
        self._select_group_key(self._runtime_group, profile.runtime_preference)
        self._select_group_key(self._style_group, profile.discovery_style)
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
            self.hint_lbl.setStyleSheet(f"font-size: 12px; color: {PALETTE['gold']}; background: transparent;")
        else:
            self.hint_lbl.setText("Select at least 1 favorite genre above to unlock Counsel Picks.")
            self.hint_lbl.setStyleSheet(f"font-size: 12px; color: {PALETTE['text_muted']}; background: transparent;")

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
        )
        self.profile_saved.emit(profile)


class DetailInspector(QWidget):
    """Right-hand film dossier inspector with crisp SVG icons, ratings, notes, and similar films."""

    watchlist_save_requested = Signal(object, str, object, str)
    watchlist_remove_requested = Signal(str)
    find_similar_requested = Signal(object)
    dismiss_requested = Signal(object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("InspectorPane")
        self.setFixedWidth(342)
        self._film: Film | None = None
        self._entry: WatchlistEntry | None = None
        self._notes_timer = QTimer(self)
        self._notes_timer.setSingleShot(True)
        self._notes_timer.setInterval(650)
        self._notes_timer.timeout.connect(self._on_save_notes)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer.addWidget(scroll)

        container = QWidget()
        container.setObjectName("InspectorBody")
        container.setMaximumWidth(332)
        container.setStyleSheet(f"QWidget#InspectorBody {{ background: {PALETTE['rail']}; }}")
        scroll.setWidget(container)

        self._layout = QVBoxLayout(container)
        self._layout.setContentsMargins(18, 16, 18, 18)
        self._layout.setSpacing(10)

        self.empty_label = QLabel(
            "Select any film to view its dossier, synopsis, personal rating, and similar titles."
        )
        self.empty_label.setWordWrap(True)
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setStyleSheet(
            f"color: {PALETTE['text_muted']}; font-size: 13px; padding: 60px 12px; background: transparent;"
        )
        self._layout.addWidget(self.empty_label)

        self.content = QWidget()
        self.content.setObjectName("InspectorInner")
        self.content.setStyleSheet("QWidget#InspectorInner { background: transparent; }")
        self.content.setVisible(False)
        c_layout = QVBoxLayout(self.content)
        c_layout.setContentsMargins(0, 0, 0, 0)
        c_layout.setSpacing(12)

        # Poster
        self.poster_lbl = QLabel()
        self.poster_lbl.setFixedSize(148, 218)
        self.poster_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.poster_lbl.setStyleSheet("background: transparent; border: none;")
        poster_row = QHBoxLayout()
        poster_row.addStretch(1)
        poster_row.addWidget(self.poster_lbl)
        poster_row.addStretch(1)
        c_layout.addLayout(poster_row)

        # Title & Meta
        self.title_lbl = QLabel()
        self.title_lbl.setWordWrap(True)
        self.title_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title_lbl.setStyleSheet(
            f"font-family: 'Georgia', serif; font-size: 18px; font-weight: 700; "
            f"color: {PALETTE['text']}; background: transparent;"
        )
        c_layout.addWidget(self.title_lbl)

        self.meta_lbl = QLabel()
        self.meta_lbl.setWordWrap(True)
        self.meta_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.meta_lbl.setStyleSheet(
            f"font-size: 12px; color: {PALETTE['text_secondary']}; background: transparent;"
        )
        c_layout.addWidget(self.meta_lbl)

        self.director_lbl = QLabel()
        self.director_lbl.setWordWrap(True)
        self.director_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.director_lbl.setStyleSheet(
            f"font-size: 12px; color: {PALETTE['text_muted']}; background: transparent;"
        )
        c_layout.addWidget(self.director_lbl)

        # Metrics row (IMDb with SVG star + Counsel Score + Votes)
        stats_box = QFrame()
        stats_box.setObjectName("PanelBox")
        stats_layout = QHBoxLayout(stats_box)
        stats_layout.setContentsMargins(10, 10, 10, 10)
        self.imdb_stat = self._make_stat_col("IMDb", "Average IMDb rating out of 10.", with_star=True)
        self.counsel_stat = self._make_stat_col(
            "Counsel",
            "IMDb Bayesian weighted score balancing rating with vote count so high-vote classics rank above small-sample outliers.",
        )
        self.votes_stat = self._make_stat_col("Votes", "Total IMDb user ratings.")
        stats_layout.addLayout(self.imdb_stat[0])
        stats_layout.addLayout(self.counsel_stat[0])
        stats_layout.addLayout(self.votes_stat[0])
        c_layout.addWidget(stats_box)

        self.genres_lbl = QLabel()
        self.genres_lbl.setWordWrap(True)
        self.genres_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.genres_lbl.setStyleSheet(
            f"font-size: 11.5px; color: {PALETTE['gold']}; font-weight: 600; background: transparent;"
        )
        c_layout.addWidget(self.genres_lbl)

        ov_head = QLabel("SYNOPSIS")
        ov_head.setObjectName("SectionHeading")
        c_layout.addWidget(ov_head)

        self.overview_lbl = QLabel()
        self.overview_lbl.setWordWrap(True)
        self.overview_lbl.setStyleSheet(
            f"font-size: 12.5px; line-height: 1.5; color: {PALETTE['text_secondary']}; background: transparent;"
        )
        c_layout.addWidget(self.overview_lbl)

        # Primary Actions with SVG icons
        action_row = QHBoxLayout()
        action_row.setSpacing(8)
        self.watchlist_btn = QPushButton("Watchlist")
        self.watchlist_btn.setObjectName("PrimaryButton")
        self.watchlist_btn.setIconSize(QSize(14, 14))
        self.watchlist_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.watchlist_btn.clicked.connect(self._on_watchlist_click)
        action_row.addWidget(self.watchlist_btn, 1)

        self.watched_btn = QPushButton("Watched")
        self.watched_btn.setIcon(svg_icon("check-circle", PALETTE["text"], 14))
        self.watched_btn.setIconSize(QSize(14, 14))
        self.watched_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.watched_btn.clicked.connect(self._on_watched_click)
        action_row.addWidget(self.watched_btn, 1)
        c_layout.addLayout(action_row)

        rate_head = QLabel("YOUR RATING & NOTES")
        rate_head.setObjectName("SectionHeading")
        c_layout.addWidget(rate_head)

        self.star_bar = StarRatingBar()
        self.star_bar.rating_changed.connect(self._on_rating_changed)
        c_layout.addWidget(self.star_bar)

        self.notes_edit = QPlainTextEdit()
        self.notes_edit.setPlaceholderText("Personal notes (auto-saved)...")
        self.notes_edit.setFixedHeight(64)
        self.notes_edit.textChanged.connect(self._schedule_notes_autosave)
        c_layout.addWidget(self.notes_edit)

        # Compact 3-button bottom action strip (Similar / IMDb / Hide)
        bottom_row = QHBoxLayout()
        bottom_row.setSpacing(6)
        self.similar_btn = QPushButton("Similar")
        self.similar_btn.setIcon(svg_icon("layers", PALETTE["text"], 13))
        self.similar_btn.setToolTip("Find similar movies")
        self.similar_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.similar_btn.clicked.connect(
            lambda: self._film and self.find_similar_requested.emit(self._film)
        )
        bottom_row.addWidget(self.similar_btn, 1)

        self.imdb_btn = QPushButton("IMDb")
        self.imdb_btn.setIcon(svg_icon("external-link", PALETTE["text"], 13))
        self.imdb_btn.setToolTip("Open IMDb page in browser")
        self.imdb_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.imdb_btn.clicked.connect(self._open_imdb)
        bottom_row.addWidget(self.imdb_btn, 1)

        self.dismiss_btn = QPushButton("Hide")
        self.dismiss_btn.setObjectName("DangerButton")
        self.dismiss_btn.setIcon(svg_icon("eye-off", PALETTE["crimson"], 13))
        self.dismiss_btn.setToolTip("Hide from Counsel recommendations")
        self.dismiss_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.dismiss_btn.clicked.connect(
            lambda: self._film and self.dismiss_requested.emit(self._film)
        )
        bottom_row.addWidget(self.dismiss_btn)
        c_layout.addLayout(bottom_row)

        self._layout.addWidget(self.content)
        self._layout.addStretch(1)

    @staticmethod
    def _make_stat_col(
        caption: str, tooltip: str = "", *, with_star: bool = False
    ) -> tuple[QVBoxLayout, QLabel]:
        col = QVBoxLayout()
        col.setSpacing(3)

        val_row = QHBoxLayout()
        val_row.setContentsMargins(0, 0, 0, 0)
        val_row.setSpacing(4)
        val_row.addStretch(1)
        if with_star:
            s_lbl = QLabel()
            s_lbl.setStyleSheet("background: transparent;")
            s_lbl.setPixmap(svg_pixmap("star-filled", PALETTE["gold"], 14))
            val_row.addWidget(s_lbl)
        val_lbl = QLabel("—")
        val_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        val_lbl.setStyleSheet(
            f"font-size: 16px; font-weight: 700; "
            f"color: {PALETTE['gold'] if with_star else PALETTE['text']}; background: transparent;"
        )
        val_row.addWidget(val_lbl)
        val_row.addStretch(1)

        cap_lbl = QLabel(caption.upper())
        cap_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        cap_lbl.setStyleSheet(
            f"font-size: 10px; font-weight: 600; color: {PALETTE['text_muted']}; "
            f"letter-spacing: 0.9px; background: transparent;"
        )
        if tooltip:
            val_lbl.setToolTip(tooltip)
            cap_lbl.setToolTip(tooltip)
        col.addLayout(val_row)
        col.addWidget(cap_lbl)
        return col, val_lbl

    def current_film_id(self) -> str | None:
        return self._film.imdb_id if self._film else None

    def show_film(self, film: Film, entry: WatchlistEntry | None = None, *, animate: bool = True) -> None:
        film_changed = self._film is None or self._film.imdb_id != film.imdb_id
        self._film = film
        self._entry = entry
        self.empty_label.setVisible(False)
        self.content.setVisible(True)
        if animate and film_changed:
            fade_in_widget(self.content, duration_ms=160, start_opacity=0.2)

        self._notes_timer.stop()
        self.poster_lbl.setPixmap(
            _rounded_cover_pixmap(
                render_placeholder_poster(film, 148, 218).toImage(), 148, 218, radius=8
            )
        )
        self.title_lbl.setText(film.title)

        meta = [str(film.year) if film.year else "Year N/A", film.formatted_runtime]
        if film.content_rating:
            meta.append(film.content_rating)
        self.meta_lbl.setText("  /  ".join(meta))
        self.director_lbl.setText(f"Directed by {film.director}" if film.director else "")
        self.director_lbl.setVisible(bool(film.director))

        self.imdb_stat[1].setText(film.formatted_rating)
        self.counsel_stat[1].setText(f"{film.counsel_score:.2f}" if film.counsel_score else "—")
        self.votes_stat[1].setText(film.formatted_votes)
        self.genres_lbl.setText(", ".join(film.genres) if film.genres else "Unclassified")

        self.overview_lbl.setText(
            film.overview
            if film.overview
            else "Fetching synopsis from official metadata services..."
        )

        if entry:
            self.watchlist_btn.setText("Remove")
            self.watchlist_btn.setObjectName("DangerButton")
            self.watchlist_btn.setIcon(svg_icon("trash", PALETTE["crimson"], 14))
            self.watched_btn.setText("To Watch" if entry.status == "watched" else "Mark Watched")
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
            self.watchlist_btn.setText("Watchlist")
            self.watchlist_btn.setObjectName("PrimaryButton")
            self.watchlist_btn.setIcon(svg_icon("bookmark", "#101217", 14))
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
            meta = [str(film.year) if film.year else "Year N/A", film.formatted_runtime, film.content_rating]
            self.meta_lbl.setText("  /  ".join(meta))
        self.overview_lbl.setText(
            film.overview
            if film.overview
            else "No synopsis available offline. Open IMDb for full details."
        )

    def set_poster_image(self, imdb_id: str, img: QImage, *, animate: bool = True) -> None:
        if not self._film or self._film.imdb_id != imdb_id or img.isNull():
            return
        self.poster_lbl.setPixmap(_rounded_cover_pixmap(img, 148, 218, radius=8))
        if animate:
            fade_in_widget(self.poster_lbl, duration_ms=200, start_opacity=0.3)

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
                self._film,
                "to_watch",
                self.star_bar.rating(),
                self.notes_edit.toPlainText().strip(),
            )

    def _on_watched_click(self) -> None:
        if not self._film:
            return
        new_status = "to_watch" if (self._entry and self._entry.status == "watched") else "watched"
        self.watchlist_save_requested.emit(
            self._film,
            new_status,
            self.star_bar.rating(),
            self.notes_edit.toPlainText().strip(),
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
            self._film,
            status,
            self.star_bar.rating(),
            self.notes_edit.toPlainText().strip(),
        )

    def _open_imdb(self) -> None:
        if self._film:
            QDesktopServices.openUrl(QUrl(self._film.imdb_url))
