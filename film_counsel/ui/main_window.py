"""Main desktop window for Film Counsel — poster-forward editorial cinema UI with real SVG icons."""

from __future__ import annotations

from collections import deque
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QThreadPool, QTimer
from PySide6.QtGui import QAction, QCursor, QIcon, QImage, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from film_counsel import __app_name__, __version__
from film_counsel.config import (
    ALL_GENRES,
    SORT_OPTIONS,
    AppSettings,
    get_app_data_dir,
    get_assets_dir,
)
from film_counsel.database import FilmDatabase
from film_counsel.exporters import (
    export_films_json,
    export_watchlist_csv,
    export_watchlist_markdown,
    import_legacy_watchlist_txt,
)
from film_counsel.models import COUNSEL_PRESETS, Film, FilterQuery, TasteProfile
from film_counsel.net import SafeHttpClient
from film_counsel.providers.enrichment import FilmEnricher
from film_counsel.providers.imdb_datasets import CATALOG_SYNC_SCHEMA_VERSION, SyncResult
from film_counsel.recommender import CounselEngine
from film_counsel.ui.animations import AnimatedStackedWidget, CollapsiblePanel, fade_in_widget
from film_counsel.ui.icons import svg_icon, svg_pixmap
from film_counsel.ui.theme import PALETTE
from film_counsel.ui.widgets import (
    DetailInspector,
    FilmCard,
    GenrePillBar,
    PosterCard,
    TasteCalibrationWidget,
)
from film_counsel.ui.workers import EnrichFilmWorker, ImdbSyncWorker, PosterWorker


class FilmCounselWindow(QMainWindow):
    """Handcrafted three-column desktop interface for Film Counsel."""

    def __init__(
        self,
        *,
        db: FilmDatabase,
        http: SafeHttpClient,
        settings: AppSettings,
        data_dir: Path | None = None,
    ) -> None:
        super().__init__()
        self.db = db
        self.http = http
        self.settings = settings
        self.data_dir = data_dir or get_app_data_dir()
        self.engine = CounselEngine(self.db)
        self.enricher = FilmEnricher(self.db, self.http, tmdb_api_key=self.settings.tmdb_api_key)
        self.pool = QThreadPool.globalInstance()
        self.pool.setMaxThreadCount(8)

        self._poster_cache: dict[str, QImage] = {}
        self._poster_inflight: set[str] = set()
        self._enrich_queue: deque[tuple[Film, bool]] = deque()
        self._enrich_inflight: set[str] = set()
        self._enrich_attempted: set[str] = set()
        self._max_bg_enrich_concurrency = 4
        self._prewarm_done = False
        self._active_cards: dict[str, list[PosterCard | FilmCard]] = {}
        self._selected_imdb_id: str | None = None
        self._last_discover_films: list[Film] = []
        self._current_preset_key = "for_you"
        self._watchlist_filter = "all"
        self._view_mode = self.settings.view_mode if self.settings.view_mode in ("grid", "list") else "grid"
        self._editing_taste = False
        self._similar_mode_film: Film | None = None
        self._sync_running = False

        self.setWindowTitle(f"{__app_name__}")
        self.resize(1400, 880)
        self.setMinimumSize(1120, 700)

        icon_path = get_assets_dir() / "logo.ico"
        if not icon_path.exists():
            icon_path = get_assets_dir() / "logo.png"
        if icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))

        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(200)
        self._search_timer.timeout.connect(self.refresh_discover)

        self._build_ui()
        self._switch_page(0)
        self.refresh_discover(log_session=False)
        self.refresh_counsel()
        self.refresh_watchlist()
        self.refresh_history()
        self.refresh_data_stats()

        if self._last_discover_films:
            self._select_film(self._last_discover_films[0])

        # Automatically download the full movie catalog on startup if not yet synced (or needs schema upgrade)
        if self._needs_initial_full_sync():
            QTimer.singleShot(500, self._start_imdb_sync)

    def _needs_initial_full_sync(self) -> bool:
        if not self.settings.enable_online_enrichment:
            return False
        schema = self.db.get_meta("catalog_sync_schema", "")
        return schema != CATALOG_SYNC_SCHEMA_VERSION or self.db.film_count() < 1000

    # ------------------------------------------------------------------
    # Root Layout
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        root.addWidget(self._build_nav_rail())

        self.stack = AnimatedStackedWidget(duration_ms=170)
        self.stack.addWidget(self._build_discover_page())   # 0
        self.stack.addWidget(self._build_counsel_page())    # 1
        self.stack.addWidget(self._build_watchlist_page())  # 2
        self.stack.addWidget(self._build_history_page())    # 3
        self.stack.addWidget(self._build_data_page())       # 4
        root.addWidget(self.stack, 1)

        self.inspector = DetailInspector()
        self.inspector.watchlist_save_requested.connect(self._on_watchlist_save)
        self.inspector.watchlist_remove_requested.connect(self._on_watchlist_remove)
        self.inspector.find_similar_requested.connect(self._on_find_similar)
        self.inspector.dismiss_requested.connect(self._on_dismiss_film)
        root.addWidget(self.inspector)

    def _build_nav_rail(self) -> QWidget:
        rail = QWidget()
        rail.setObjectName("NavRail")
        rail.setFixedWidth(220)

        layout = QVBoxLayout(rail)
        layout.setContentsMargins(16, 20, 16, 18)
        layout.setSpacing(5)

        brand_row = QHBoxLayout()
        brand_row.setSpacing(10)
        logo_lbl = QLabel()
        logo_lbl.setFixedSize(38, 38)
        logo_lbl.setStyleSheet("background: transparent;")
        logo_pix = QPixmap(str(get_assets_dir() / "logo.png"))
        if not logo_pix.isNull():
            logo_lbl.setPixmap(
                logo_pix.scaled(
                    38,
                    38,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )
        brand_row.addWidget(logo_lbl)

        brand_text = QVBoxLayout()
        brand_text.setSpacing(1)
        t_lbl = QLabel("Film Counsel")
        t_lbl.setObjectName("BrandTitle")
        s_lbl = QLabel("CURATED CINEMA")
        s_lbl.setObjectName("BrandSub")
        brand_text.addWidget(t_lbl)
        brand_text.addWidget(s_lbl)
        brand_row.addLayout(brand_text)
        layout.addLayout(brand_row)

        layout.addSpacing(22)

        sec_lbl = QLabel("NAVIGATION")
        sec_lbl.setObjectName("SectionHeading")
        layout.addWidget(sec_lbl)
        layout.addSpacing(4)

        self._nav_specs: list[tuple[str, str, int]] = [
            ("Discover", "compass", 0),
            ("Counsel Picks", "sparkles", 1),
            ("Watchlist", "bookmark", 2),
            ("History", "clock", 3),
            ("Catalog", "database", 4),
        ]
        self._nav_buttons: list[QPushButton] = []
        for label, icon_name, idx in self._nav_specs:
            btn = QPushButton(f"  {label}")
            btn.setObjectName("NavButton")
            btn.setIcon(svg_icon(icon_name, PALETTE["text_secondary"], 16))
            btn.setIconSize(QSize(16, 16))
            btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            btn.clicked.connect(lambda _=False, page=idx: self._switch_page(page))
            self._nav_buttons.append(btn)
            layout.addWidget(btn)

        layout.addStretch(1)

        # Simple catalog summary card
        status_card = QFrame()
        status_card.setObjectName("PanelBox")
        sc_layout = QVBoxLayout(status_card)
        sc_layout.setContentsMargins(12, 11, 12, 11)
        sc_layout.setSpacing(5)

        mode_row = QHBoxLayout()
        mode_row.setContentsMargins(0, 0, 0, 0)
        mode_row.setSpacing(6)
        film_lbl = QLabel()
        film_lbl.setStyleSheet("background: transparent;")
        film_lbl.setPixmap(svg_pixmap("film", PALETTE["gold"], 13))
        mode_row.addWidget(film_lbl)

        mode_lbl = QLabel("CATALOG")
        mode_lbl.setStyleSheet(
            f"font-size: 9.5px; font-weight: 700; color: {PALETTE['gold']}; "
            f"letter-spacing: 1.2px; background: transparent;"
        )
        mode_row.addWidget(mode_lbl, 1)
        sc_layout.addLayout(mode_row)

        self.rail_count_lbl = QLabel("Loading catalog...")
        self.rail_count_lbl.setStyleSheet(
            f"font-size: 12px; color: {PALETTE['text']}; font-weight: 600; background: transparent;"
        )
        self.rail_sync_bar = QProgressBar()
        self.rail_sync_bar.setRange(0, 100)
        self.rail_sync_bar.setValue(0)
        self.rail_sync_bar.setTextVisible(False)
        self.rail_sync_bar.setFixedHeight(5)
        self.rail_sync_bar.setVisible(False)

        ver_lbl = QLabel(f"Film Counsel v{__version__}")
        ver_lbl.setStyleSheet(
            f"font-size: 10.5px; color: {PALETTE['text_muted']}; background: transparent;"
        )
        sc_layout.addWidget(self.rail_count_lbl)
        sc_layout.addWidget(self.rail_sync_bar)
        sc_layout.addWidget(ver_lbl)
        layout.addWidget(status_card)

        return rail

    def _switch_page(self, index: int) -> None:
        self.stack.setCurrentIndexAnimated(index)
        for i, btn in enumerate(self._nav_buttons):
            active = i == index
            btn.setProperty("active", active)
            icon_name = self._nav_specs[i][1]
            icon_color = PALETTE["gold"] if active else PALETTE["text_secondary"]
            btn.setIcon(svg_icon(icon_name, icon_color, 16))
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        if index == 1:
            self._similar_mode_film = None
            self.refresh_counsel()
        elif index == 2:
            self.refresh_watchlist()
        elif index == 3:
            self.refresh_history()
        elif index == 4:
            self.refresh_data_stats()

    # ------------------------------------------------------------------
    # Page 0: Discover (Poster-Forward Modern Cinema Browser)
    # ------------------------------------------------------------------
    def _build_discover_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 20, 24, 14)
        layout.setSpacing(12)

        # Header
        header_row = QHBoxLayout()
        header_row.setSpacing(8)
        h_col = QVBoxLayout()
        h_col.setSpacing(2)
        title = QLabel("Discover")
        title.setObjectName("PageTitle")
        sub = QLabel("Browse your local cinema catalog with instant filtering and sorting.")
        sub.setObjectName("PageSubtitle")
        h_col.addWidget(title)
        h_col.addWidget(sub)
        header_row.addLayout(h_col, 1)

        # Grid / List view switcher with real icons
        self.grid_view_btn = QPushButton()
        self.grid_view_btn.setObjectName("IconToggle")
        self.grid_view_btn.setCheckable(True)
        self.grid_view_btn.setChecked(self._view_mode == "grid")
        self.grid_view_btn.setFixedSize(34, 34)
        self.grid_view_btn.setToolTip("Poster Grid View")
        self.grid_view_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.grid_view_btn.clicked.connect(lambda: self._set_view_mode("grid"))
        header_row.addWidget(self.grid_view_btn)

        self.list_view_btn = QPushButton()
        self.list_view_btn.setObjectName("IconToggle")
        self.list_view_btn.setCheckable(True)
        self.list_view_btn.setChecked(self._view_mode == "list")
        self.list_view_btn.setFixedSize(34, 34)
        self.list_view_btn.setToolTip("Editorial List View")
        self.list_view_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.list_view_btn.clicked.connect(lambda: self._set_view_mode("list"))
        header_row.addWidget(self.list_view_btn)
        self._refresh_view_toggle_icons()

        self.surprise_btn = QPushButton("Surprise Me")
        self.surprise_btn.setObjectName("PrimaryButton")
        self.surprise_btn.setIcon(svg_icon("shuffle", "#101217", 14))
        self.surprise_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.surprise_btn.clicked.connect(self._on_surprise_me)
        header_row.addWidget(self.surprise_btn)

        export_btn = QPushButton("Export")
        export_btn.setIcon(svg_icon("download", PALETTE["text"], 14))
        export_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        export_btn.clicked.connect(self._on_export_discover_json)
        header_row.addWidget(export_btn)
        layout.addLayout(header_row)

        # Compact Search + Seamless Filter Row
        controls_col = QVBoxLayout()
        controls_col.setSpacing(8)

        search_row = QHBoxLayout()
        search_row.setSpacing(8)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search by film title, director, or synopsis...")
        self.search_input.setClearButtonEnabled(True)
        search_action = QAction(svg_icon("search", PALETTE["text_muted"], 15), "", self.search_input)
        self.search_input.addAction(search_action, QLineEdit.ActionPosition.LeadingPosition)
        self.search_input.textChanged.connect(lambda _: self._search_timer.start())
        search_row.addWidget(self.search_input, 1)

        self.genre_toggle_btn = QPushButton("Genres")
        self.genre_toggle_btn.setCheckable(True)
        self.genre_toggle_btn.setIcon(svg_icon("sliders", PALETTE["text"], 14))
        self.genre_toggle_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.genre_toggle_btn.clicked.connect(self._toggle_genres_panel)
        search_row.addWidget(self.genre_toggle_btn)

        reset_btn = QPushButton("Reset")
        reset_btn.setObjectName("GhostButton")
        reset_btn.setIcon(svg_icon("rotate-ccw", PALETTE["text_secondary"], 14))
        reset_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        reset_btn.clicked.connect(self._reset_discover_filters)
        search_row.addWidget(reset_btn)
        controls_col.addLayout(search_row)

        # Clean seamless dropdown strip
        filter_row = QHBoxLayout()
        filter_row.setSpacing(8)

        self.sort_combo = QComboBox()
        for key, label in SORT_OPTIONS:
            self.sort_combo.addItem(label, key)
        self.sort_combo.setToolTip(
            "Counsel Score balances IMDb rating with vote confidence so high-vote classics rank reliably."
        )
        self.sort_combo.currentIndexChanged.connect(lambda _: self.refresh_discover())
        filter_row.addWidget(self.sort_combo, 2)

        self.order_combo = QComboBox()
        self.order_combo.addItem("Highest First", "desc")
        self.order_combo.addItem("Lowest First", "asc")
        self.order_combo.currentIndexChanged.connect(lambda _: self.refresh_discover())
        filter_row.addWidget(self.order_combo, 1)

        self.min_rating_combo = QComboBox()
        for label, val in (
            ("Any Rating", 0.0),
            ("6.0+ Rated", 6.0),
            ("6.5+ Rated", 6.5),
            ("7.0+ Rated", 7.0),
            ("7.5+ Rated", 7.5),
            ("8.0+ Rated", 8.0),
            ("8.5+ Rated", 8.5),
            ("9.0+ Rated", 9.0),
        ):
            self.min_rating_combo.addItem(label, val)
        self.min_rating_combo.currentIndexChanged.connect(lambda _: self.refresh_discover())
        filter_row.addWidget(self.min_rating_combo, 1)

        self.max_runtime_combo = QComboBox()
        for label, mins in (
            ("Any Runtime", 0),
            ("Under 90 min", 90),
            ("Under 105 min", 105),
            ("Under 2 hours", 120),
            ("Under 2h 30m", 150),
            ("Under 3 hours", 180),
        ):
            self.max_runtime_combo.addItem(label, mins)
        self.max_runtime_combo.currentIndexChanged.connect(lambda _: self.refresh_discover())
        filter_row.addWidget(self.max_runtime_combo, 1)

        self.limit_combo = QComboBox()
        for lim in (21, 36, 60, 100):
            self.limit_combo.addItem(f"Show {lim}", lim)
        self.limit_combo.setCurrentIndex(1)
        self.limit_combo.currentIndexChanged.connect(lambda _: self.refresh_discover())
        filter_row.addWidget(self.limit_combo, 1)
        controls_col.addLayout(filter_row)

        # Smoothly Collapsible Genre Drawer (collapsed by default so posters take center stage)
        self.genre_drawer = CollapsiblePanel(duration_ms=210)
        gd_layout = QVBoxLayout(self.genre_drawer)
        gd_layout.setContentsMargins(14, 10, 14, 12)
        gd_layout.setSpacing(6)

        gd_head = QHBoxLayout()
        gd_lbl = QLabel("FILTER BY GENRE")
        gd_lbl.setObjectName("SectionHeading")
        gd_head.addWidget(gd_lbl)
        gd_head.addStretch(1)

        self.match_all_chk = QCheckBox("Match all selected genres")
        self.match_all_chk.setChecked(True)
        self.match_all_chk.toggled.connect(lambda _: self.refresh_discover())
        gd_head.addWidget(self.match_all_chk)
        gd_layout.addLayout(gd_head)

        self.genre_bar = GenrePillBar()
        self.genre_bar.selection_changed.connect(self._on_genres_changed)
        gd_layout.addWidget(self.genre_bar)
        controls_col.addWidget(self.genre_drawer)

        layout.addLayout(controls_col)

        # Subtle result status row
        summary_row = QHBoxLayout()
        self.discover_summary_lbl = QLabel("Showing results")
        self.discover_summary_lbl.setStyleSheet(
            f"font-size: 12px; color: {PALETTE['text_secondary']}; background: transparent;"
        )
        summary_row.addWidget(self.discover_summary_lbl, 1)

        save_session_btn = QPushButton("Save to History")
        save_session_btn.setObjectName("GhostButton")
        save_session_btn.setIcon(svg_icon("clock", PALETTE["text_secondary"], 13))
        save_session_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        save_session_btn.clicked.connect(self._log_current_discover_session)
        summary_row.addWidget(save_session_btn)
        layout.addLayout(summary_row)

        # Scrollable poster grid / list
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.discover_grid_host = QWidget()
        self.discover_grid = QGridLayout(self.discover_grid_host)
        self.discover_grid.setContentsMargins(0, 2, 8, 16)
        self.discover_grid.setHorizontalSpacing(12)
        self.discover_grid.setVerticalSpacing(12)
        scroll.setWidget(self.discover_grid_host)
        layout.addWidget(scroll, 1)

        return page

    def _set_view_mode(self, mode: str) -> None:
        self._view_mode = mode
        self.settings.view_mode = mode
        self.settings.save(self.data_dir)
        self.grid_view_btn.setChecked(mode == "grid")
        self.list_view_btn.setChecked(mode == "list")
        self._refresh_view_toggle_icons()
        self.refresh_discover(log_session=False)

    def _refresh_view_toggle_icons(self) -> None:
        self.grid_view_btn.setIcon(
            svg_icon("grid", PALETTE["gold"] if self._view_mode == "grid" else PALETTE["text_secondary"], 15)
        )
        self.list_view_btn.setIcon(
            svg_icon("list", PALETTE["gold"] if self._view_mode == "list" else PALETTE["text_secondary"], 15)
        )

    def _toggle_genres_panel(self) -> None:
        expanded = not self.genre_drawer.is_expanded()
        self.genre_drawer.set_expanded(expanded, animate=True)
        self.genre_toggle_btn.setChecked(expanded)

    def _on_genres_changed(self) -> None:
        selected = self.genre_bar.selected_genres()
        if selected:
            self.genre_toggle_btn.setText(f"Genres ({len(selected)})")
            self.genre_toggle_btn.setIcon(svg_icon("sliders", PALETTE["gold"], 14))
        else:
            self.genre_toggle_btn.setText("Genres")
            self.genre_toggle_btn.setIcon(svg_icon("sliders", PALETTE["text"], 14))
        self.refresh_discover()

    def _reset_discover_filters(self) -> None:
        self.search_input.blockSignals(True)
        self.search_input.clear()
        self.search_input.blockSignals(False)
        self.min_rating_combo.blockSignals(True)
        self.min_rating_combo.setCurrentIndex(0)
        self.min_rating_combo.blockSignals(False)
        self.max_runtime_combo.blockSignals(True)
        self.max_runtime_combo.setCurrentIndex(0)
        self.max_runtime_combo.blockSignals(False)
        self.sort_combo.setCurrentIndex(0)
        self.order_combo.setCurrentIndex(0)
        self.genre_bar.clear_selection()
        self.refresh_discover()

    def _on_surprise_me(self) -> None:
        genre = self.engine.surprise_genre()
        self.genre_bar.set_selected_genres((genre,))
        self.discover_summary_lbl.setText(f"Surprise genre: {genre}")
        self._log_current_discover_session()

    def refresh_discover(self, log_session: bool = False) -> None:
        min_r = float(self.min_rating_combo.currentData() or 0.0)
        max_rt = int(self.max_runtime_combo.currentData() or 0)
        query = FilterQuery(
            search=self.search_input.text().strip(),
            genres=self.genre_bar.selected_genres(),
            genre_match_all=self.match_all_chk.isChecked(),
            min_rating=min_r if min_r > 0 else None,
            max_runtime=max_rt if max_rt > 0 else None,
            sort_by=str(self.sort_combo.currentData()),
            order=str(self.order_combo.currentData()),
            limit=int(self.limit_combo.currentData()),
        )
        films = self.db.query_films(query)
        self._last_discover_films = films

        genre_desc = ", ".join(query.genres) if query.genres else "All Genres"
        self.discover_summary_lbl.setText(
            f"{len(films)} films  /  {genre_desc}  /  Sorted by {self.sort_combo.currentText()}"
        )
        self._populate_film_grid(
            self.discover_grid,
            films,
            show_reason=False,
            use_poster_grid=(self._view_mode == "grid"),
        )
        if log_session and films:
            self.db.log_history(
                query_summary=query.search or genre_desc,
                genres=query.genres,
                sort_by=query.sort_by,
                order=query.order,
                films=films,
            )

    def _log_current_discover_session(self) -> None:
        if not self._last_discover_films:
            return
        genres = self.genre_bar.selected_genres()
        summary = self.search_input.text().strip() or (", ".join(genres) if genres else "All Genres")
        self.db.log_history(
            query_summary=summary,
            genres=genres,
            sort_by=str(self.sort_combo.currentData()),
            order=str(self.order_combo.currentData()),
            films=self._last_discover_films,
        )
        self.refresh_history()
        self.discover_summary_lbl.setText(
            f"Saved '{summary}' ({len(self._last_discover_films)} films) to History."
        )

    def _on_export_discover_json(self) -> None:
        if not self._last_discover_films:
            return
        out, _ = QFileDialog.getSaveFileName(
            self, "Export Discovery Results", "film_counsel_results.json", "JSON Files (*.json)"
        )
        if out:
            export_films_json(self._last_discover_films, Path(out))
            QMessageBox.information(
                self, "Export Complete", f"Exported {len(self._last_discover_films)} films to:\n{out}"
            )

    # ------------------------------------------------------------------
    # Page 1: Counsel Picks (Gated by Real Taste Profile / Library Signal)
    # ------------------------------------------------------------------
    def _build_counsel_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 20, 24, 14)
        layout.setSpacing(12)

        header = QHBoxLayout()
        header.setSpacing(8)
        h_col = QVBoxLayout()
        h_col.setSpacing(2)
        title = QLabel("Counsel Picks")
        title.setObjectName("PageTitle")
        self.counsel_tagline = QLabel(
            "Personalized recommendations unlocked once Film Counsel learns your taste."
        )
        self.counsel_tagline.setWordWrap(True)
        self.counsel_tagline.setObjectName("PageSubtitle")
        h_col.addWidget(title)
        h_col.addWidget(self.counsel_tagline)
        header.addLayout(h_col, 1)

        self.edit_taste_btn = QPushButton("Edit Taste")
        self.edit_taste_btn.setIcon(svg_icon("sliders", PALETTE["text"], 14))
        self.edit_taste_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.edit_taste_btn.clicked.connect(self._toggle_edit_taste)
        header.addWidget(self.edit_taste_btn)

        self.counsel_genre_combo = QComboBox()
        self.counsel_genre_combo.addItem("Any Genre", "")
        for g in ALL_GENRES:
            self.counsel_genre_combo.addItem(g, g)
        self.counsel_genre_combo.currentIndexChanged.connect(lambda _: self.refresh_counsel())
        header.addWidget(self.counsel_genre_combo)

        self.fresh_picks_btn = QPushButton("Fresh Picks")
        self.fresh_picks_btn.setObjectName("PrimaryButton")
        self.fresh_picks_btn.setIcon(svg_icon("shuffle", "#101217", 14))
        self.fresh_picks_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.fresh_picks_btn.clicked.connect(lambda: self.refresh_counsel(shuffle=True))
        header.addWidget(self.fresh_picks_btn)
        layout.addLayout(header)

        # Internal 2-state stack: 0 = Taste Calibration Gate, 1 = Unlocked Counsel Recommendations
        self.counsel_stack = AnimatedStackedWidget(duration_ms=190)
        layout.addWidget(self.counsel_stack, 1)

        # State 0: Interactive Taste Calibration Interview
        self.calibration_view = TasteCalibrationWidget()
        self.calibration_view.profile_saved.connect(self._on_taste_profile_saved)
        self.calibration_view.browse_discover_requested.connect(lambda: self._switch_page(0))
        self.counsel_stack.addWidget(self.calibration_view)

        # State 1: Unlocked Recommendations View
        unlocked = QWidget()
        u_layout = QVBoxLayout(unlocked)
        u_layout.setContentsMargins(0, 0, 0, 0)
        u_layout.setSpacing(12)

        # Taste signal summary pill bar
        self.taste_summary_lbl = QLabel("")
        self.taste_summary_lbl.setStyleSheet(
            f"font-size: 12px; color: {PALETTE['gold']}; background: {PALETTE['gold_soft']}; "
            f"border: 1px solid rgba(212, 163, 89, 0.35); border-radius: 8px; padding: 7px 12px;"
        )
        u_layout.addWidget(self.taste_summary_lbl)

        preset_grid = QGridLayout()
        preset_grid.setSpacing(8)
        self._preset_group = QButtonGroup(self)
        self._preset_group.setExclusive(True)
        for idx, preset in enumerate(COUNSEL_PRESETS):
            btn = QPushButton(preset.name)
            btn.setObjectName("ChoiceTile")
            btn.setCheckable(True)
            btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            if idx == 0:
                btn.setChecked(True)
            btn.clicked.connect(lambda _=False, key=preset.key: self._select_preset(key))
            self._preset_group.addButton(btn)
            preset_grid.addWidget(btn, idx // 3, idx % 3)
        u_layout.addLayout(preset_grid)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.counsel_grid_host = QWidget()
        self.counsel_grid = QGridLayout(self.counsel_grid_host)
        self.counsel_grid.setContentsMargins(0, 2, 8, 16)
        self.counsel_grid.setHorizontalSpacing(12)
        self.counsel_grid.setVerticalSpacing(12)
        scroll.setWidget(self.counsel_grid_host)
        u_layout.addWidget(scroll, 1)

        self.counsel_stack.addWidget(unlocked)
        return page

    def _toggle_edit_taste(self) -> None:
        self._editing_taste = not self._editing_taste
        self._similar_mode_film = None
        self.refresh_counsel()

    def _on_taste_profile_saved(self, profile: TasteProfile) -> None:
        self.settings.set_taste_profile(profile)
        self.settings.save(self.data_dir)
        self._editing_taste = False
        self._similar_mode_film = None
        self.refresh_counsel(shuffle=False)

    def _select_preset(self, preset_key: str) -> None:
        self._current_preset_key = preset_key
        self._similar_mode_film = None
        self.refresh_counsel(shuffle=False)

    def refresh_counsel(self, shuffle: bool = False) -> None:
        profile = self.settings.get_taste_profile()
        status = self.engine.calibration_status(profile)
        is_ready = bool(status["ready"])

        # Similar-film requests always work because the user chose an explicit seed film
        if self._similar_mode_film is not None:
            seed = self._similar_mode_film
            similar = self.engine.find_similar(seed, count=9)
            self.counsel_stack.setCurrentIndexAnimated(1)
            self.counsel_tagline.setText(f"Films closely related to \"{seed.title}\" ({seed.year or 'N/A'}).")
            self.taste_summary_lbl.setText(
                f"Similarity Match: Showing {len(similar)} films sharing genres, tone, or direction with {seed.title}."
            )
            self.edit_taste_btn.setVisible(is_ready)
            self.counsel_genre_combo.setVisible(True)
            self.fresh_picks_btn.setVisible(True)
            self._populate_film_grid(self.counsel_grid, similar, show_reason=True, use_poster_grid=True)
            return

        # Gate recommendations until user calibrates Taste Profile OR saves >= 3 films
        if not is_ready or self._editing_taste:
            self.calibration_view.load_state(
                profile,
                library_count=int(status["library_count"]),
                required=int(status["required_library"]),
            )
            self.counsel_stack.setCurrentIndexAnimated(0)
            self.counsel_tagline.setText(
                "Tell Film Counsel what you enjoy — or save 3 films to your Watchlist — to unlock tailored picks."
            )
            self.edit_taste_btn.setText("Back to Picks" if self._editing_taste and is_ready else "Edit Taste")
            self.edit_taste_btn.setVisible(self._editing_taste and is_ready)
            self.counsel_genre_combo.setVisible(False)
            self.fresh_picks_btn.setVisible(False)
            return

        # Calibrated & Unlocked
        self.counsel_stack.setCurrentIndexAnimated(1)
        self.edit_taste_btn.setText("Edit Taste")
        self.edit_taste_btn.setVisible(True)
        self.counsel_genre_combo.setVisible(True)
        self.fresh_picks_btn.setVisible(True)

        preset = next((p for p in COUNSEL_PRESETS if p.key == self._current_preset_key), COUNSEL_PRESETS[0])
        self.counsel_tagline.setText(preset.tagline)

        signals: list[str] = []
        lib_n = int(status["library_count"])
        if lib_n:
            signals.append(f"{lib_n} film{'s' if lib_n != 1 else ''} in your library")
        if profile.completed and profile.favorite_genres:
            signals.append(f"Taste Profile ({', '.join(profile.favorite_genres[:4])})")
        self.taste_summary_lbl.setText("Calibrated from " + " and ".join(signals))

        selected_genre = str(self.counsel_genre_combo.currentData() or "")
        genres = (selected_genre,) if selected_genre else ()
        picks = self.engine.recommend(
            preset_key=self._current_preset_key,
            genres=genres,
            count=9,
            shuffle_variety=shuffle,
            taste_profile=profile,
            require_calibration=True,
        )
        self._populate_film_grid(self.counsel_grid, picks, show_reason=True, use_poster_grid=True)

    def _on_find_similar(self, seed_film: Film) -> None:
        self._similar_mode_film = seed_film
        self._editing_taste = False
        self.stack.setCurrentIndexAnimated(1)
        for i, btn in enumerate(self._nav_buttons):
            active = i == 1
            btn.setProperty("active", active)
            btn.setIcon(svg_icon(self._nav_specs[i][1], PALETTE["gold"] if active else PALETTE["text_secondary"], 16))
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        self.refresh_counsel()

    # ------------------------------------------------------------------
    # Page 2: Watchlist
    # ------------------------------------------------------------------
    def _build_watchlist_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 20, 24, 14)
        layout.setSpacing(12)

        header = QHBoxLayout()
        header.setSpacing(8)
        h_col = QVBoxLayout()
        h_col.setSpacing(2)
        title = QLabel("Watchlist")
        title.setObjectName("PageTitle")
        self.watchlist_sub = QLabel(
            "Save films to watch, rate completed viewings, and teach Counsel your taste."
        )
        self.watchlist_sub.setObjectName("PageSubtitle")
        h_col.addWidget(title)
        h_col.addWidget(self.watchlist_sub)
        header.addLayout(h_col, 1)

        import_btn = QPushButton("Import .txt")
        import_btn.setIcon(svg_icon("upload", PALETTE["text"], 14))
        import_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        import_btn.clicked.connect(self._on_import_legacy_watchlist)
        header.addWidget(import_btn)

        md_btn = QPushButton("Markdown")
        md_btn.setIcon(svg_icon("download", PALETTE["text"], 14))
        md_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        md_btn.clicked.connect(lambda: self._on_export_watchlist("md"))
        header.addWidget(md_btn)

        csv_btn = QPushButton("CSV")
        csv_btn.setIcon(svg_icon("download", PALETTE["text"], 14))
        csv_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        csv_btn.clicked.connect(lambda: self._on_export_watchlist("csv"))
        header.addWidget(csv_btn)
        layout.addLayout(header)

        tab_row = QHBoxLayout()
        tab_row.setSpacing(8)
        self._wl_tabs: dict[str, QPushButton] = {}
        for key, label in (("all", "All Saved"), ("to_watch", "To Watch"), ("watched", "Watched")):
            btn = QPushButton(label)
            btn.setObjectName("GenrePill")
            btn.setCheckable(True)
            btn.setChecked(key == "all")
            btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            btn.clicked.connect(lambda _=False, k=key: self._set_watchlist_filter(k))
            self._wl_tabs[key] = btn
            tab_row.addWidget(btn)
        tab_row.addStretch(1)
        layout.addLayout(tab_row)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.watchlist_host = QWidget()
        self.watchlist_grid = QGridLayout(self.watchlist_host)
        self.watchlist_grid.setContentsMargins(0, 2, 8, 16)
        self.watchlist_grid.setHorizontalSpacing(12)
        self.watchlist_grid.setVerticalSpacing(10)
        scroll.setWidget(self.watchlist_host)
        layout.addWidget(scroll, 1)

        return page

    def _set_watchlist_filter(self, key: str) -> None:
        self._watchlist_filter = key
        for k, btn in self._wl_tabs.items():
            btn.setChecked(k == key)
        self.refresh_watchlist()

    def refresh_watchlist(self) -> None:
        status = None if self._watchlist_filter == "all" else self._watchlist_filter
        entries = self.db.get_watchlist(status=status)
        self.watchlist_sub.setText(
            f"{len(entries)} film{'s' if len(entries) != 1 else ''} in this view  /  "
            "Your library directly sharpens Counsel Picks."
        )
        films: list[Film] = []
        for entry in entries:
            f = entry.film
            if entry.user_rating:
                f.match_reason = f"Rated {entry.user_rating}/5 by you"
            elif entry.notes:
                f.match_reason = entry.notes[:72]
            else:
                f.match_reason = "Watched" if entry.status == "watched" else "Queued to watch"
            films.append(f)
        self._populate_film_grid(
            self.watchlist_grid,
            films,
            show_reason=True,
            use_poster_grid=False,
            empty_message="Your watchlist is empty. Save 3 films from Discover to unlock personalized Counsel Picks.",
        )

    def _on_import_legacy_watchlist(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Import Legacy watchlist.txt", "", "Text Files (*.txt);;All Files (*)"
        )
        if not path:
            return
        imported, skipped = import_legacy_watchlist_txt(self.db, Path(path))
        self.refresh_watchlist()
        self.refresh_data_stats()
        QMessageBox.information(
            self,
            "Legacy Import Complete",
            f"Imported {imported} film(s) into your Film Counsel watchlist ({skipped} duplicates/skipped).",
        )

    def _on_export_watchlist(self, fmt: str) -> None:
        entries = self.db.get_watchlist()
        if fmt == "md":
            out, _ = QFileDialog.getSaveFileName(
                self, "Export Watchlist (Markdown)", "film_counsel_watchlist.md", "Markdown (*.md)"
            )
            if out:
                export_watchlist_markdown(entries, Path(out))
        else:
            out, _ = QFileDialog.getSaveFileName(
                self, "Export Watchlist (CSV)", "film_counsel_watchlist.csv", "CSV Files (*.csv)"
            )
            if out:
                export_watchlist_csv(entries, Path(out))

    # ------------------------------------------------------------------
    # Page 3: History
    # ------------------------------------------------------------------
    def _build_history_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 20, 24, 14)
        layout.setSpacing(12)

        header = QHBoxLayout()
        h_col = QVBoxLayout()
        h_col.setSpacing(2)
        title = QLabel("Session History")
        title.setObjectName("PageTitle")
        sub = QLabel("Reopen past discovery sessions stored cleanly in SQLite.")
        sub.setObjectName("PageSubtitle")
        h_col.addWidget(title)
        h_col.addWidget(sub)
        header.addLayout(h_col, 1)

        clear_btn = QPushButton("Clear History")
        clear_btn.setObjectName("DangerButton")
        clear_btn.setIcon(svg_icon("trash", PALETTE["crimson"], 14))
        clear_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        clear_btn.clicked.connect(self._on_clear_history)
        header.addWidget(clear_btn)
        layout.addLayout(header)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self.history_host = QWidget()
        self.history_list = QVBoxLayout(self.history_host)
        self.history_list.setContentsMargins(0, 2, 8, 16)
        self.history_list.setSpacing(8)
        scroll.setWidget(self.history_host)
        layout.addWidget(scroll, 1)

        return page

    def refresh_history(self) -> None:
        self._clear_layout(self.history_list)
        entries = self.db.get_history(limit=50)
        if not entries:
            lbl = QLabel("No saved discovery sessions yet. Click 'Save to History' or 'Surprise Me' in Discover.")
            lbl.setStyleSheet(f"color: {PALETTE['text_muted']}; padding: 36px; background: transparent;")
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.history_list.addWidget(lbl)
            self.history_list.addStretch(1)
            return

        for entry in entries:
            box = QFrame()
            box.setObjectName("PanelBox")
            row = QHBoxLayout(box)
            row.setContentsMargins(14, 12, 14, 12)

            left = QVBoxLayout()
            left.setSpacing(3)
            head = QLabel(entry.query_summary)
            head.setStyleSheet(f"font-size: 14px; font-weight: 700; color: {PALETTE['text']}; background: transparent;")
            meta = QLabel(
                f"{entry.created_at} UTC  /  {entry.result_count} results  /  sorted by {entry.sort_by} ({entry.order})"
            )
            meta.setStyleSheet(f"font-size: 11.5px; color: {PALETTE['text_muted']}; background: transparent;")
            left.addWidget(head)
            left.addWidget(meta)
            if entry.top_titles:
                tops = QLabel("Top titles: " + ", ".join(entry.top_titles))
                tops.setStyleSheet(f"font-size: 12px; color: {PALETTE['text_secondary']}; background: transparent;")
                left.addWidget(tops)
            row.addLayout(left, 1)

            reopen = QPushButton("Reopen")
            reopen.setIcon(svg_icon("rotate-ccw", PALETTE["text"], 13))
            reopen.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            reopen.clicked.connect(lambda _=False, e=entry: self._reopen_history(e))
            row.addWidget(reopen)
            self.history_list.addWidget(box)

        self.history_list.addStretch(1)

    def _reopen_history(self, entry) -> None:
        self._switch_page(0)
        self.genre_bar.set_selected_genres(entry.genres)
        for i in range(self.sort_combo.count()):
            if self.sort_combo.itemData(i) == entry.sort_by:
                self.sort_combo.setCurrentIndex(i)
                break
        self.order_combo.setCurrentIndex(1 if entry.order == "asc" else 0)
        self.refresh_discover()

    def _on_clear_history(self) -> None:
        self.db.clear_history()
        self.refresh_history()

    # ------------------------------------------------------------------
    # Page 4: Data & Sync
    # ------------------------------------------------------------------
    def _build_data_page(self) -> QWidget:
        page = QWidget()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(24, 20, 24, 24)
        layout.setSpacing(14)
        scroll.setWidget(body)

        title = QLabel("Catalog")
        title.setObjectName("PageTitle")
        sub = QLabel("Manage your movie library, expand the catalog, and configure poster lookups.")
        sub.setWordWrap(True)
        sub.setObjectName("PageSubtitle")
        layout.addWidget(title)
        layout.addWidget(sub)

        # Catalog Status Card
        stats_box = QFrame()
        stats_box.setObjectName("PanelBox")
        sb_layout = QVBoxLayout(stats_box)
        sb_layout.setContentsMargins(16, 14, 16, 14)
        sb_layout.setSpacing(6)
        h1 = QLabel("YOUR LIBRARY")
        h1.setObjectName("SectionHeading")
        sb_layout.addWidget(h1)

        self.data_stats_lbl = QLabel()
        self.data_stats_lbl.setWordWrap(True)
        self.data_stats_lbl.setStyleSheet(
            f"font-size: 13px; color: {PALETTE['text']}; line-height: 1.5; background: transparent;"
        )
        sb_layout.addWidget(self.data_stats_lbl)
        layout.addWidget(stats_box)

        # Expand Movie Catalog Card
        sync_box = QFrame()
        sync_box.setObjectName("PanelBox")
        sy_layout = QVBoxLayout(sync_box)
        sy_layout.setContentsMargins(16, 14, 16, 14)
        sy_layout.setSpacing(10)

        h2 = QLabel("EXPAND MOVIE CATALOG")
        h2.setObjectName("SectionHeading")
        sy_layout.addWidget(h2)

        desc2 = QLabel(
            "Download the full IMDb movie catalog locally to browse 25,000+ feature films with instant search and filtering."
        )
        desc2.setWordWrap(True)
        desc2.setStyleSheet(f"font-size: 12.5px; color: {PALETTE['text_secondary']}; background: transparent;")
        sy_layout.addWidget(desc2)

        sync_controls = QHBoxLayout()
        sync_controls.setSpacing(10)
        votes_lbl = QLabel("Minimum votes:")
        votes_lbl.setStyleSheet("background: transparent;")
        self.sync_votes_spin = QSpinBox()
        self.sync_votes_spin.setRange(500, 100000)
        self.sync_votes_spin.setSingleStep(1000)
        self.sync_votes_spin.setValue(self.settings.min_votes_sync)

        self.include_tv_chk = QCheckBox("Include TV Movies")
        self.include_tv_chk.setChecked(self.settings.include_tv_movies)

        self.sync_btn = QPushButton("Update Full Catalog")
        self.sync_btn.setObjectName("PrimaryButton")
        self.sync_btn.setIcon(svg_icon("refresh", "#101217", 14))
        self.sync_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.sync_btn.clicked.connect(self._start_imdb_sync)

        sync_controls.addWidget(votes_lbl)
        sync_controls.addWidget(self.sync_votes_spin)
        sync_controls.addWidget(self.include_tv_chk)
        sync_controls.addStretch(1)
        sync_controls.addWidget(self.sync_btn)
        sy_layout.addLayout(sync_controls)

        self.sync_progress = QProgressBar()
        self.sync_progress.setRange(0, 100)
        self.sync_progress.setValue(0)
        self.sync_progress.setVisible(False)
        sy_layout.addWidget(self.sync_progress)

        self.sync_status_lbl = QLabel("")
        self.sync_status_lbl.setStyleSheet(f"font-size: 12px; color: {PALETTE['gold']}; background: transparent;")
        self.sync_status_lbl.setVisible(False)
        sy_layout.addWidget(self.sync_status_lbl)
        layout.addWidget(sync_box)

        # Posters & Details Card
        api_box = QFrame()
        api_box.setObjectName("PanelBox")
        ap_layout = QVBoxLayout(api_box)
        ap_layout.setContentsMargins(16, 14, 16, 14)
        ap_layout.setSpacing(10)

        h3 = QLabel("POSTERS & DETAILS")
        h3.setObjectName("SectionHeading")
        ap_layout.addWidget(h3)

        self.enrichment_chk = QCheckBox("Automatically fetch movie posters && synopses")
        self.enrichment_chk.setChecked(self.settings.enable_online_enrichment)
        ap_layout.addWidget(self.enrichment_chk)

        enrich_note = QLabel(
            "Downloads movie covers and summaries in the background and saves them locally for fast loading."
        )
        enrich_note.setWordWrap(True)
        enrich_note.setStyleSheet(f"font-size: 12px; color: {PALETTE['text_muted']}; background: transparent;")
        ap_layout.addWidget(enrich_note)

        tmdb_row = QHBoxLayout()
        tmdb_lbl = QLabel("TMDb API Key (optional):")
        tmdb_lbl.setStyleSheet("background: transparent;")
        self.tmdb_input = QLineEdit(self.settings.tmdb_api_key)
        self.tmdb_input.setEchoMode(QLineEdit.EchoMode.PasswordEchoOnEdit)
        self.tmdb_input.setPlaceholderText("Optional free key from themoviedb.org/settings/api")
        save_cfg_btn = QPushButton("Save Settings")
        save_cfg_btn.setIcon(svg_icon("save", PALETTE["text"], 14))
        save_cfg_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        save_cfg_btn.clicked.connect(self._save_settings)
        tmdb_row.addWidget(tmdb_lbl)
        tmdb_row.addWidget(self.tmdb_input, 1)
        tmdb_row.addWidget(save_cfg_btn)
        ap_layout.addLayout(tmdb_row)
        layout.addWidget(api_box)

        # Storage Card
        maint_box = QFrame()
        maint_box.setObjectName("PanelBox")
        m_layout = QHBoxLayout(maint_box)
        m_layout.setContentsMargins(16, 14, 16, 14)
        m_layout.setSpacing(10)

        self.cache_lbl = QLabel("Cached data: —")
        self.cache_lbl.setStyleSheet(f"color: {PALETTE['text_secondary']}; background: transparent;")
        m_layout.addWidget(self.cache_lbl, 1)

        clear_cache_btn = QPushButton("Clear Cache")
        clear_cache_btn.setIcon(svg_icon("trash", PALETTE["text"], 14))
        clear_cache_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        clear_cache_btn.clicked.connect(self._clear_http_cache)
        m_layout.addWidget(clear_cache_btn)

        reset_dismiss_btn = QPushButton("Restore Hidden Films")
        reset_dismiss_btn.setIcon(svg_icon("rotate-ccw", PALETTE["text"], 14))
        reset_dismiss_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        reset_dismiss_btn.clicked.connect(self._reset_dismissed)
        m_layout.addWidget(reset_dismiss_btn)
        layout.addWidget(maint_box)

        layout.addStretch(1)
        return page

    def refresh_data_stats(self) -> None:
        stats = self.db.catalog_stats()
        count_c, bytes_c = self.http.cache_stats()
        mb = bytes_c / (1024 * 1024)
        self.rail_count_lbl.setText(f"{stats['total_films']:,} movies")
        self.data_stats_lbl.setText(
            f"Movies in Catalog: {stats['total_films']:,}\n"
            f"Movies with Posters & Details: {stats['enriched_films']:,}\n"
            f"Watchlist: {stats['watchlist_count']} ({stats['watched_count']} watched)\n"
            f"Catalog Updated: {stats['last_imdb_sync']}"
        )
        self.cache_lbl.setText(f"Cached Posters & Data: {count_c} items ({mb:.2f} MB)")

    def _start_imdb_sync(self) -> None:
        if self._sync_running:
            return
        self._sync_running = True
        self.settings.min_votes_sync = self.sync_votes_spin.value()
        self.settings.include_tv_movies = self.include_tv_chk.isChecked()
        self.settings.save(self.data_dir)

        self.sync_btn.setEnabled(False)
        self.sync_progress.setVisible(True)
        self.sync_progress.setValue(4)
        self.sync_status_lbl.setVisible(True)
        self.sync_status_lbl.setText("Downloading full movie catalog...")
        self.rail_sync_bar.setVisible(True)
        self.rail_sync_bar.setValue(4)
        self.rail_count_lbl.setText("Updating catalog...")

        worker = ImdbSyncWorker(
            self.db,
            self.http,
            min_votes=self.settings.min_votes_sync,
            include_tv_movies=self.settings.include_tv_movies,
        )
        worker.signals.progress.connect(self._on_sync_progress)
        worker.signals.finished.connect(self._on_sync_finished)
        worker.signals.failed.connect(self._on_sync_failed)
        self.pool.start(worker)

    def _on_sync_progress(self, stage: str, current: int, total: int) -> None:
        self.sync_progress.setMaximum(max(1, total))
        self.sync_progress.setValue(current)
        self.sync_status_lbl.setText(stage)
        self.rail_sync_bar.setMaximum(max(1, total))
        self.rail_sync_bar.setValue(current)
        self.rail_count_lbl.setText(f"Updating catalog... {current}%")

    def _on_sync_finished(self, result: SyncResult) -> None:
        self._sync_running = False
        self.sync_btn.setEnabled(True)
        self.sync_progress.setValue(100)
        self.sync_status_lbl.setText(
            f"Complete — {result.films_indexed:,} titles ready in your catalog."
        )
        self.rail_sync_bar.setVisible(False)
        self.refresh_data_stats()
        self.refresh_discover(log_session=False)
        self.refresh_counsel()

    def _on_sync_failed(self, error_msg: str) -> None:
        self._sync_running = False
        self.sync_btn.setEnabled(True)
        self.rail_sync_bar.setVisible(False)
        self.refresh_data_stats()
        self.sync_status_lbl.setText(f"Update paused: {error_msg}")

    def _save_settings(self) -> None:
        self.settings.enable_online_enrichment = self.enrichment_chk.isChecked()
        self.settings.tmdb_api_key = self.tmdb_input.text().strip()
        self.settings.min_votes_sync = self.sync_votes_spin.value()
        self.settings.include_tv_movies = self.include_tv_chk.isChecked()
        self.settings.save(self.data_dir)
        self.enricher.set_tmdb_key(self.settings.tmdb_api_key)
        QMessageBox.information(self, "Settings Saved", "Your Film Counsel preferences have been updated.")

    def _clear_http_cache(self) -> None:
        removed = self.http.clear_cache()
        self._poster_cache.clear()
        self.refresh_data_stats()
        QMessageBox.information(self, "Cache Cleared", f"Removed {removed} cached HTTP entries.")

    def _reset_dismissed(self) -> None:
        self.db.clear_dismissed()
        self.refresh_counsel()
        QMessageBox.information(
            self, "Hidden Picks Restored", "All hidden films are eligible for Counsel Picks again."
        )

    # ------------------------------------------------------------------
    # Shared Grid, Selection, Background Cover Loading & Watchlist Sync
    # ------------------------------------------------------------------
    def _populate_film_grid(
        self,
        grid: QGridLayout,
        films: list[Film],
        *,
        show_reason: bool,
        use_poster_grid: bool = True,
        empty_message: str = "No films matched your current filters. Try widening your genres or rating floor.",
    ) -> None:
        self._clear_layout(grid)
        self._prune_dead_card_refs()

        columns = 3 if use_poster_grid else 1
        for col in range(3):
            grid.setColumnStretch(col, 1 if col < columns else 0)

        if not films:
            empty = QLabel(empty_message)
            empty.setWordWrap(True)
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setStyleSheet(
                f"color: {PALETTE['text_muted']}; font-size: 13px; padding: 48px 20px; background: transparent;"
            )
            grid.addWidget(empty, 0, 0, 1, columns)
            return

        wl_map = self.db.get_watchlist_map()
        missing_covers: list[Film] = []
        card_cls = PosterCard if use_poster_grid else FilmCard

        for idx, film in enumerate(films):
            entry = wl_map.get(film.imdb_id)
            card = card_cls(
                film,
                in_watchlist=entry is not None,
                status=entry.status if entry else "",
                show_reason=show_reason,
            )
            card.set_selected(film.imdb_id == self._selected_imdb_id)
            card.clicked.connect(self._select_film)
            card.watchlist_toggled.connect(self._quick_toggle_watchlist)
            grid.addWidget(card, idx // columns, idx % columns)

            self._active_cards.setdefault(film.imdb_id, []).append(card)

            if film.imdb_id in self._poster_cache:
                card.set_poster_image(self._poster_cache[film.imdb_id], animate=False)
            elif film.poster_url:
                self._queue_poster_fetch(film.imdb_id, film.poster_url)
            elif (
                self.settings.enable_online_enrichment
                and film.imdb_id not in self._enrich_attempted
                and film.imdb_id not in self._enrich_inflight
            ):
                missing_covers.append(film)

        grid.setRowStretch((len(films) // columns) + 1, 1)

        if missing_covers:
            # Prioritize currently visible titles ahead of any older view's queued covers
            self._queue_background_enrichment(missing_covers, replace_pending=True)

    def _select_film(self, film: Film) -> None:
        self._selected_imdb_id = film.imdb_id
        self._prune_dead_card_refs()
        for imdb_id, cards in self._active_cards.items():
            for card in cards:
                card.set_selected(imdb_id == film.imdb_id)

        fresh = self.db.get_film(film.imdb_id) or film
        entry = self.db.get_watchlist_map().get(fresh.imdb_id)
        self.inspector.show_film(fresh, entry)

        if fresh.imdb_id in self._poster_cache:
            self.inspector.set_poster_image(fresh.imdb_id, self._poster_cache[fresh.imdb_id], animate=False)
        elif fresh.poster_url:
            self._queue_poster_fetch(fresh.imdb_id, fresh.poster_url)

        if self.settings.enable_online_enrichment and (not fresh.poster_url or not fresh.overview):
            self._queue_background_enrichment([fresh], priority=True, cover_only=False)

    def _queue_background_enrichment(
        self,
        films: list[Film],
        *,
        priority: bool = False,
        cover_only: bool = True,
        replace_pending: bool = False,
    ) -> None:
        if replace_pending and not priority:
            # Keep only full-detail (clicked) tasks, replace old view's background cover queue
            self._enrich_queue = deque(item for item in self._enrich_queue if not item[1])

        queued_ids = {f.imdb_id for f, _ in self._enrich_queue}
        for film in films:
            if film.imdb_id in self._enrich_inflight:
                continue
            if not priority and (film.imdb_id in self._enrich_attempted or film.imdb_id in queued_ids):
                continue
            if priority:
                self._enrich_queue.appendleft((film, cover_only))
            else:
                self._enrich_queue.append((film, cover_only))
            queued_ids.add(film.imdb_id)
        self._drain_enrich_queue()

    def _drain_enrich_queue(self) -> None:
        while (
            len(self._enrich_inflight) < self._max_bg_enrich_concurrency
            and self._enrich_queue
        ):
            film, cover_only = self._enrich_queue.popleft()
            if film.imdb_id in self._enrich_inflight:
                continue
            self._enrich_inflight.add(film.imdb_id)
            self._enrich_attempted.add(film.imdb_id)
            worker = EnrichFilmWorker(
                self.enricher,
                film,
                allow_network=self.settings.enable_online_enrichment,
                cover_only=cover_only,
            )
            worker.signals.finished.connect(self._on_film_enriched)
            self.pool.start(worker)

        # Once visible covers are done, gently pre-warm posters for top titles across the catalog
        if (
            not self._enrich_queue
            and not self._enrich_inflight
            and not self._prewarm_done
            and self.settings.enable_online_enrichment
        ):
            self._prewarm_done = True
            self._schedule_catalog_poster_prewarm()

    def _schedule_catalog_poster_prewarm(self) -> None:
        """Background warm-up: fetch & cache posters for top catalog titles across genres."""
        top_missing = [
            f
            for f in self.db.all_films(limit=250)
            if not f.poster_url and f.imdb_id not in self._enrich_attempted
        ]
        if top_missing:
            self._queue_background_enrichment(top_missing[:120], cover_only=True)

    def _on_film_enriched(self, updated: Film) -> None:
        self._enrich_inflight.discard(updated.imdb_id)
        self.inspector.update_film_enrichment(updated)
        if updated.poster_url:
            if updated.imdb_id in self._poster_cache:
                self.inspector.set_poster_image(updated.imdb_id, self._poster_cache[updated.imdb_id])
                self._prune_dead_card_refs()
                for card in self._active_cards.get(updated.imdb_id, []):
                    card.set_poster_image(self._poster_cache[updated.imdb_id])
            else:
                self._queue_poster_fetch(updated.imdb_id, updated.poster_url)
        self._drain_enrich_queue()

    def _queue_poster_fetch(self, imdb_id: str, poster_url: str) -> None:
        if not poster_url or imdb_id in self._poster_cache or imdb_id in self._poster_inflight:
            return
        self._poster_inflight.add(imdb_id)
        worker = PosterWorker(self.enricher, imdb_id, poster_url)
        worker.signals.loaded.connect(self._on_poster_loaded)
        self.pool.start(worker)

    def _on_poster_loaded(self, imdb_id: str, image: QImage | None) -> None:
        self._poster_inflight.discard(imdb_id)
        if image is None or image.isNull():
            return
        self._poster_cache[imdb_id] = image
        self._prune_dead_card_refs()
        for card in self._active_cards.get(imdb_id, []):
            card.set_poster_image(image)
        self.inspector.set_poster_image(imdb_id, image)

    def _quick_toggle_watchlist(self, film: Film) -> None:
        wl_map = self.db.get_watchlist_map()
        if film.imdb_id in wl_map:
            self.db.remove_from_watchlist(film.imdb_id)
            in_wl, status = False, ""
        else:
            self.db.add_to_watchlist(film, status="to_watch")
            in_wl, status = True, "to_watch"

        self._sync_card_watchlist_badges(film.imdb_id, in_wl, status)
        if self.inspector.current_film_id() == film.imdb_id:
            self.inspector.show_film(film, self.db.get_watchlist_map().get(film.imdb_id), animate=False)
            if film.imdb_id in self._poster_cache:
                self.inspector.set_poster_image(film.imdb_id, self._poster_cache[film.imdb_id], animate=False)
        self.refresh_data_stats()

    def _on_watchlist_save(self, film: Film, status: str, rating: int | None, notes: str) -> None:
        self.db.add_to_watchlist(film, status=status, user_rating=rating, notes=notes)
        self._sync_card_watchlist_badges(film.imdb_id, True, status)
        self.inspector.show_film(film, self.db.get_watchlist_map().get(film.imdb_id), animate=False)
        if film.imdb_id in self._poster_cache:
            self.inspector.set_poster_image(film.imdb_id, self._poster_cache[film.imdb_id], animate=False)
        self.refresh_data_stats()
        if self.stack.currentIndex() == 2:
            self.refresh_watchlist()

    def _on_watchlist_remove(self, imdb_id: str) -> None:
        self.db.remove_from_watchlist(imdb_id)
        self._sync_card_watchlist_badges(imdb_id, False, "")
        film = self.db.get_film(imdb_id)
        if film and self.inspector.current_film_id() == imdb_id:
            self.inspector.show_film(film, None, animate=False)
            if imdb_id in self._poster_cache:
                self.inspector.set_poster_image(imdb_id, self._poster_cache[imdb_id], animate=False)
        self.refresh_data_stats()
        if self.stack.currentIndex() == 2:
            self.refresh_watchlist()

    def _on_dismiss_film(self, film: Film) -> None:
        self.db.dismiss_film(film.imdb_id)
        self.refresh_counsel()

    def _sync_card_watchlist_badges(self, imdb_id: str, in_wl: bool, status: str) -> None:
        self._prune_dead_card_refs()
        for card in self._active_cards.get(imdb_id, []):
            card.set_watchlist_state(in_wl, status)

    def _prune_dead_card_refs(self) -> None:
        from shiboken6 import isValid

        cleaned: dict[str, list[PosterCard | FilmCard]] = {}
        for imdb_id, cards in self._active_cards.items():
            alive = [c for c in cards if isValid(c)]
            if alive:
                cleaned[imdb_id] = alive
        self._active_cards = cleaned

    @staticmethod
    def _clear_layout(layout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
