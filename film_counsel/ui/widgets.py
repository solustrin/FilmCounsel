"""Reusable handcrafted UI widgets for Film Counsel."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, QUrl, Signal
from PySide6.QtGui import QCursor, QDesktopServices, QFontMetrics, QImage, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from film_counsel.config import ALL_GENRES
from film_counsel.models import Film, WatchlistEntry
from film_counsel.ui.theme import PALETTE, render_placeholder_poster


class GenrePillBar(QWidget):
    """Clean multi-select grid of all 26 film genres with quick controls."""

    selection_changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._buttons: dict[str, QPushButton] = {}
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(6)

        grid = QGridLayout()
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(6)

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


class FilmCard(QFrame):
    """Editorial horizontal cinema card with poster thumbnail, metadata, and quick save."""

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
        self.setFixedHeight(118 if show_reason else 104)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 10, 14, 10)
        layout.setSpacing(14)

        # Poster thumbnail
        self.poster_label = QLabel()
        self.poster_label.setFixedSize(58, 84)
        self.poster_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.poster_label.setStyleSheet(
            f"border-radius: 5px; border: 1px solid {PALETTE['border']}; background: #101216;"
        )
        self.poster_label.setPixmap(render_placeholder_poster(film, 58, 84))
        layout.addWidget(self.poster_label)

        # Text column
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
            f"font-size: 14.5px; font-weight: 700; color: {PALETTE['text']}; background: transparent;"
        )
        title_lbl.setToolTip(film.title)
        top_row.addWidget(title_lbl, 1)

        # Rating badge
        rating_lbl = QLabel(f"★ {film.formatted_rating}")
        rating_lbl.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        rating_lbl.setStyleSheet(
            f"background-color: {PALETTE['gold_soft']}; color: {PALETTE['gold']}; "
            f"border: 1px solid {PALETTE['gold']}; border-radius: 4px; "
            f"padding: 2px 8px; font-size: 11.5px; font-weight: 700;"
        )
        top_row.addWidget(rating_lbl)
        body.addLayout(top_row)

        meta_parts = [
            str(film.year) if film.year else "—",
            film.formatted_runtime,
            f"{film.formatted_votes} votes",
        ]
        if film.director:
            meta_parts.append(film.director)
        meta_lbl = QLabel("  ·  ".join(meta_parts))
        meta_lbl.setMinimumWidth(0)
        meta_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        meta_lbl.setStyleSheet(
            f"font-size: 12px; color: {PALETTE['text_secondary']}; background: transparent;"
        )
        body.addWidget(meta_lbl)

        genre_lbl = QLabel(film.genre_line)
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

        # Right quick-save button
        right_col = QVBoxLayout()
        right_col.setContentsMargins(0, 0, 0, 0)
        right_col.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight)

        self.save_btn = QPushButton()
        self.save_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.save_btn.setFixedHeight(30)
        self.save_btn.setMinimumWidth(72)
        self.save_btn.clicked.connect(lambda: self.watchlist_toggled.emit(self.film))
        self.set_watchlist_state(in_watchlist, status)
        right_col.addWidget(self.save_btn)
        layout.addLayout(right_col)

    def set_watchlist_state(self, in_watchlist: bool, status: str = "") -> None:
        if status == "watched":
            self.save_btn.setText("Watched")
            self.save_btn.setStyleSheet(
                f"background: {PALETTE['sage_soft']}; color: {PALETTE['sage']}; "
                f"border: 1px solid {PALETTE['sage']}; border-radius: 5px; "
                f"padding: 2px 10px; font-size: 11px; font-weight: 600;"
            )
        elif in_watchlist:
            self.save_btn.setText("Saved")
            self.save_btn.setStyleSheet(
                f"background: {PALETTE['gold_soft']}; color: {PALETTE['gold']}; "
                f"border: 1px solid {PALETTE['gold']}; border-radius: 5px; "
                f"padding: 2px 10px; font-size: 11px; font-weight: 600;"
            )
        else:
            self.save_btn.setText("+ List")
            self.save_btn.setStyleSheet(
                f"background: transparent; color: {PALETTE['text_secondary']}; "
                f"border: 1px solid {PALETTE['border']}; border-radius: 5px; "
                f"padding: 2px 10px; font-size: 11px; font-weight: 500;"
            )

    def set_selected(self, selected: bool) -> None:
        self.setProperty("selected", selected)
        self.style().unpolish(self)
        self.style().polish(self)

    def set_poster_image(self, img: QImage) -> None:
        if img.isNull():
            return
        pix = QPixmap.fromImage(img).scaled(
            QSize(58, 84),
            Qt.AspectRatioMode.KeepAspectRatioByExpanding,
            Qt.TransformationMode.SmoothTransformation,
        )
        # Center crop to 58x84
        x = max(0, (pix.width() - 58) // 2)
        y = max(0, (pix.height() - 84) // 2)
        self.poster_label.setPixmap(pix.copy(x, y, 58, 84))

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.film)
        super().mousePressEvent(event)


class StarRatingBar(QWidget):
    """Minimal interactive 1–5 star personal rating selector."""

    rating_changed = Signal(object)  # int | None

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._rating: int | None = None
        self._buttons: list[QPushButton] = []

        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)

        for idx in range(1, 6):
            btn = QPushButton("☆")
            btn.setFixedSize(28, 28)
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
            btn.setText("★" if filled else "☆")
            color = PALETTE["gold"] if filled else PALETTE["text_muted"]
            btn.setStyleSheet(
                f"background: {PALETTE['surface']}; color: {color}; "
                f"border: 1px solid {PALETTE['border']}; border-radius: 5px; font-size: 15px; padding: 0;"
            )


class DetailInspector(QWidget):
    """Right-hand film dossier inspector with live enrichment, notes, and similar discovery."""

    watchlist_save_requested = Signal(object, str, object, str)  # film, status, rating, notes
    watchlist_remove_requested = Signal(str)  # imdb_id
    find_similar_requested = Signal(object)  # Film
    dismiss_requested = Signal(object)  # Film

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("InspectorPane")
        self.setFixedWidth(360)
        self._film: Film | None = None
        self._entry: WatchlistEntry | None = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer.addWidget(scroll)

        container = QWidget()
        container.setObjectName("InspectorBody")
        container.setMaximumWidth(346)
        container.setStyleSheet(f"QWidget#InspectorBody {{ background: {PALETTE['rail']}; }}")
        scroll.setWidget(container)

        self._layout = QVBoxLayout(container)
        self._layout.setContentsMargins(20, 20, 20, 24)
        self._layout.setSpacing(12)

        # Empty state placeholder
        self.empty_label = QLabel(
            "Select any film to inspect its dossier, synopsis, personal rating, and similar recommendations."
        )
        self.empty_label.setWordWrap(True)
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setStyleSheet(
            f"color: {PALETTE['text_muted']}; font-size: 13px; padding: 60px 12px; background: transparent;"
        )
        self._layout.addWidget(self.empty_label)

        # Detail content container
        self.content = QWidget()
        self.content.setObjectName("InspectorInner")
        self.content.setStyleSheet("QWidget#InspectorInner { background: transparent; }")
        self.content.setVisible(False)
        c_layout = QVBoxLayout(self.content)
        c_layout.setContentsMargins(0, 0, 0, 0)
        c_layout.setSpacing(12)

        # Poster
        self.poster_lbl = QLabel()
        self.poster_lbl.setFixedSize(168, 250)
        self.poster_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.poster_lbl.setStyleSheet(
            f"border-radius: 8px; border: 1px solid {PALETTE['border']}; background: #101216;"
        )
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
            f"font-family: 'Georgia', serif; font-size: 20px; font-weight: 700; "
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

        # Metrics row (IMDb rating + Counsel Score + Votes)
        stats_box = QFrame()
        stats_box.setObjectName("PanelBox")
        stats_layout = QHBoxLayout(stats_box)
        stats_layout.setContentsMargins(10, 10, 10, 10)
        self.imdb_stat = self._make_stat_col("IMDb", "Raw average IMDb user rating (out of 10).")
        self.counsel_stat = self._make_stat_col(
            "Counsel",
            "Counsel Score: IMDb Bayesian weighted rating that balances rating with vote count "
            "so high-vote classics rank reliably above low-vote outliers.",
        )
        self.votes_stat = self._make_stat_col("Votes", "Total number of user ratings on IMDb.")
        stats_layout.addLayout(self.imdb_stat[0])
        stats_layout.addLayout(self.counsel_stat[0])
        stats_layout.addLayout(self.votes_stat[0])
        c_layout.addWidget(stats_box)

        self.genres_lbl = QLabel()
        self.genres_lbl.setWordWrap(True)
        self.genres_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.genres_lbl.setStyleSheet(
            f"font-size: 11px; color: {PALETTE['gold']}; font-weight: 600; background: transparent;"
        )
        c_layout.addWidget(self.genres_lbl)

        # Overview
        ov_head = QLabel("SYNOPSIS")
        ov_head.setObjectName("SectionHeading")
        c_layout.addWidget(ov_head)

        self.overview_lbl = QLabel()
        self.overview_lbl.setWordWrap(True)
        self.overview_lbl.setStyleSheet(
            f"font-size: 12.5px; line-height: 1.5; color: {PALETTE['text_secondary']}; background: transparent;"
        )
        c_layout.addWidget(self.overview_lbl)

        # Primary Actions
        action_row = QHBoxLayout()
        action_row.setSpacing(8)
        self.watchlist_btn = QPushButton("Add to Watchlist")
        self.watchlist_btn.setObjectName("PrimaryButton")
        self.watchlist_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.watchlist_btn.clicked.connect(self._on_watchlist_click)
        action_row.addWidget(self.watchlist_btn, 1)

        self.watched_btn = QPushButton("Mark Watched")
        self.watched_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.watched_btn.clicked.connect(self._on_watched_click)
        action_row.addWidget(self.watched_btn, 1)
        c_layout.addLayout(action_row)

        # Personal Rating & Notes
        rate_head = QLabel("YOUR RATING & NOTES")
        rate_head.setObjectName("SectionHeading")
        c_layout.addWidget(rate_head)

        self.star_bar = StarRatingBar()
        self.star_bar.rating_changed.connect(self._on_rating_changed)
        c_layout.addWidget(self.star_bar)

        self.notes_edit = QPlainTextEdit()
        self.notes_edit.setPlaceholderText("Add brief personal notes or who recommended this...")
        self.notes_edit.setFixedHeight(74)
        c_layout.addWidget(self.notes_edit)

        self.save_notes_btn = QPushButton("Save Notes")
        self.save_notes_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.save_notes_btn.clicked.connect(self._on_save_notes)
        c_layout.addWidget(self.save_notes_btn)

        # Secondary Actions
        self.similar_btn = QPushButton("Find Similar Films")
        self.similar_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.similar_btn.clicked.connect(
            lambda: self._film and self.find_similar_requested.emit(self._film)
        )
        c_layout.addWidget(self.similar_btn)

        bottom_row = QHBoxLayout()
        bottom_row.setSpacing(8)
        self.imdb_btn = QPushButton("Open on IMDb")
        self.imdb_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.imdb_btn.clicked.connect(self._open_imdb)
        bottom_row.addWidget(self.imdb_btn, 1)

        self.dismiss_btn = QPushButton("Hide Pick")
        self.dismiss_btn.setObjectName("DangerButton")
        self.dismiss_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.dismiss_btn.clicked.connect(
            lambda: self._film and self.dismiss_requested.emit(self._film)
        )
        bottom_row.addWidget(self.dismiss_btn)
        c_layout.addLayout(bottom_row)

        self._layout.addWidget(self.content)
        self._layout.addStretch(1)

    @staticmethod
    def _make_stat_col(caption: str, tooltip: str = "") -> tuple[QVBoxLayout, QLabel]:
        col = QVBoxLayout()
        col.setSpacing(2)
        val_lbl = QLabel("—")
        val_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        val_lbl.setStyleSheet(
            f"font-size: 16px; font-weight: 700; color: {PALETTE['text']}; background: transparent;"
        )
        cap_lbl = QLabel(caption.upper())
        cap_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        cap_lbl.setStyleSheet(
            f"font-size: 10px; font-weight: 600; color: {PALETTE['text_muted']}; "
            f"letter-spacing: 0.9px; background: transparent;"
        )
        if tooltip:
            val_lbl.setToolTip(tooltip)
            cap_lbl.setToolTip(tooltip)
        col.addWidget(val_lbl)
        col.addWidget(cap_lbl)
        return col, val_lbl

    def current_film_id(self) -> str | None:
        return self._film.imdb_id if self._film else None

    def show_film(self, film: Film, entry: WatchlistEntry | None = None) -> None:
        self._film = film
        self._entry = entry
        self.empty_label.setVisible(False)
        self.content.setVisible(True)

        self.poster_lbl.setPixmap(render_placeholder_poster(film, 168, 250))
        self.title_lbl.setText(film.title)

        meta = [str(film.year) if film.year else "Year N/A", film.formatted_runtime]
        if film.content_rating:
            meta.append(film.content_rating)
        self.meta_lbl.setText("  ·  ".join(meta))
        self.director_lbl.setText(f"Directed by {film.director}" if film.director else "")
        self.director_lbl.setVisible(bool(film.director))

        self.imdb_stat[1].setText(f"★ {film.formatted_rating}")
        self.imdb_stat[1].setStyleSheet(
            f"font-size: 16px; font-weight: 700; color: {PALETTE['gold']}; background: transparent;"
        )
        self.counsel_stat[1].setText(f"{film.counsel_score:.2f}" if film.counsel_score else "—")
        self.votes_stat[1].setText(film.formatted_votes)
        self.genres_lbl.setText(film.genre_line)

        self.overview_lbl.setText(
            film.overview
            if film.overview
            else "Fetching synopsis from official metadata services..."
        )

        if entry:
            self.watchlist_btn.setText("Remove from List")
            self.watchlist_btn.setObjectName("DangerButton")
            self.watched_btn.setText("Move to To-Watch" if entry.status == "watched" else "Mark Watched")
            self.star_bar.set_rating(entry.user_rating)
            self.notes_edit.setPlainText(entry.notes)
        else:
            self.watchlist_btn.setText("Add to Watchlist")
            self.watchlist_btn.setObjectName("PrimaryButton")
            self.watched_btn.setText("Mark Watched")
            self.star_bar.set_rating(None)
            self.notes_edit.setPlainText("")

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
            self.meta_lbl.setText("  ·  ".join(meta))
        self.overview_lbl.setText(
            film.overview
            if film.overview
            else "No synopsis available offline. Open on IMDb for full details."
        )

    def set_poster_image(self, imdb_id: str, img: QImage) -> None:
        if not self._film or self._film.imdb_id != imdb_id or img.isNull():
            return
        pix = QPixmap.fromImage(img).scaled(
            QSize(168, 250),
            Qt.AspectRatioMode.KeepAspectRatioByExpanding,
            Qt.TransformationMode.SmoothTransformation,
        )
        x = max(0, (pix.width() - 168) // 2)
        y = max(0, (pix.height() - 250) // 2)
        self.poster_lbl.setPixmap(pix.copy(x, y, 168, 250))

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
