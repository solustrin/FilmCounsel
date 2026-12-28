"""Ground-up minimalist Film Counsel window — Top Bar navigation, full-width poster gallery,
and slide-over MovieDetailSheet for an airy, calm, clutter-free experience.
"""

from __future__ import annotations

from collections import OrderedDict, deque
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QThreadPool, QTimer, QUrl
from PySide6.QtGui import QAction, QCursor, QDesktopServices, QIcon, QImage, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QApplication,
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
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from film_counsel import __app_name__, __version__
from film_counsel.config import (
    ALL_GENRES,
    AppSettings,
    get_app_data_dir,
    get_assets_dir,
)
from film_counsel.database import FilmDatabase
from film_counsel.exporters import (
    export_watchlist_csv,
    export_watchlist_markdown,
    import_legacy_watchlist_txt,
)
from film_counsel.language import SUPPORTED_LANGUAGES
from film_counsel.models import COUNSEL_PRESETS, Film, FilterQuery, TasteProfile
from film_counsel.net import SafeHttpClient
from film_counsel.providers.enrichment import FilmEnricher
from film_counsel.providers.imdb_datasets import CATALOG_SYNC_SCHEMA_VERSION, SyncResult
from film_counsel.recommender import CounselEngine
from film_counsel.ui.animations import (
    AnimatedStackedWidget,
    CollapsiblePanel,
    SurpriseButton,
    ToastBanner,
    animate_grid_refresh,
    fade_in_widget,
)
from film_counsel.ui.icons import svg_icon, svg_pixmap
from film_counsel.ui.theme import ACCENT_THEMES, PALETTE, build_stylesheet
from film_counsel.ui.widgets import (
    POSTER_SIZES,
    CinemaTile,
    FilmRow,
    GenrePillBar,
    MovieDetailSheet,
    TasteCalibrationWidget,
)
from film_counsel.ui.workers import EnrichFilmWorker, ImdbSyncWorker, PosterWorker

_QUICK_GENRES: tuple[str, ...] = (
    "Drama",
    "Comedy",
    "Action",
    "Sci-Fi",
    "Thriller",
    "Horror",
    "Animation",
    "Mystery",
    "Romance",
    "Documentary",
)


class FilmCounselWindow(QMainWindow):
    """Calm, spacious, full-width desktop cinema interface for Film Counsel."""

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

        self._poster_cache: OrderedDict[str, QImage] = OrderedDict()
        self._poster_cache_max = 220
        self._poster_inflight: set[str] = set()
        self._enrich_queue: deque[tuple[Film, bool]] = deque()
        self._enrich_inflight: set[str] = set()
        self._enrich_attempted: set[str] = set()
        self._max_bg_enrich_concurrency = 4
        self._prewarm_done = False

        self._active_cards: dict[str, list[CinemaTile | FilmRow]] = {}
        self._last_discover_films: list[Film] = []
        self._discover_limit = max(24, self.settings.default_result_limit)
        self._counsel_limit = 36
        self._grid_columns = 5
        self._current_preset_key = "for_you"
        self._watchlist_tab = "to_watch"
        self._view_mode = self.settings.view_mode if self.settings.view_mode in ("grid", "list") else "grid"
        self._poster_size = (
            self.settings.poster_size if self.settings.poster_size in POSTER_SIZES else "standard"
        )
        self._editing_taste = False
        self._sync_running = False

        self.setWindowTitle(f"{__app_name__}")
        self.resize(1380, 860)
        self.setMinimumSize(880, 620)

        icon_path = get_assets_dir() / "logo.ico"
        if not icon_path.exists():
            icon_path = get_assets_dir() / "logo.png"
        if icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))

        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(180)
        self._search_timer.timeout.connect(self._on_search_triggered)

        self._resize_timer = QTimer(self)
        self._resize_timer.setSingleShot(True)
        self._resize_timer.setInterval(110)
        self._resize_timer.timeout.connect(self._on_responsive_relayout)

        self._build_ui()
        self.detail_sheet = MovieDetailSheet(self)
        self.detail_sheet.watchlist_save_requested.connect(self._on_watchlist_save)
        self.detail_sheet.watchlist_remove_requested.connect(self._on_watchlist_remove)
        self.detail_sheet.find_similar_requested.connect(self._on_find_similar)
        self.detail_sheet.similar_film_selected.connect(self._on_similar_film_opened)
        self.detail_sheet.dismiss_requested.connect(self._on_dismiss_film)

        self.toast = ToastBanner(self)
        self._setup_shortcuts()

        self._switch_page(0)
        self._apply_startup_defaults_to_discover()
        self.refresh_discover(log_session=False)
        self.refresh_counsel()
        self.refresh_watchlist()
        self.refresh_data_stats()

        # Automatically download the full movie catalog on first startup
        if self._needs_initial_full_sync():
            QTimer.singleShot(500, self._start_imdb_sync)

    def _apply_startup_defaults_to_discover(self) -> None:
        if self.settings.default_language:
            idx = self.lang_combo.findData(self.settings.default_language)
            if idx >= 0:
                self.lang_combo.blockSignals(True)
                self.lang_combo.setCurrentIndex(idx)
                self.lang_combo.blockSignals(False)
        for i in range(self.sort_combo.count()):
            data = self.sort_combo.itemData(i)
            if isinstance(data, tuple) and data == (self.settings.default_sort, self.settings.default_order):
                self.sort_combo.blockSignals(True)
                self.sort_combo.setCurrentIndex(i)
                self.sort_combo.blockSignals(False)
                break

    def _needs_initial_full_sync(self) -> bool:
        if not self.settings.enable_online_enrichment or not self.settings.auto_sync_on_startup:
            return False
        schema = self.db.get_meta("catalog_sync_schema", "")
        return schema != CATALOG_SYNC_SCHEMA_VERSION or self.db.film_count() < 1000

    # ------------------------------------------------------------------
    # Shortcuts & Responsive Grid Sizing
    # ------------------------------------------------------------------
    def _setup_shortcuts(self) -> None:
        QShortcut(QKeySequence("Ctrl+F"), self, activated=self._focus_search)
        QShortcut(QKeySequence("Escape"), self, activated=self._handle_escape)

    def _focus_search(self) -> None:
        self.search_input.setFocus()
        self.search_input.selectAll()

    def _handle_escape(self) -> None:
        if self.detail_sheet.isVisible():
            self.detail_sheet.handle_escape()
        elif self.genre_drawer.is_expanded():
            self._toggle_genres_panel()
        elif self.filters_drawer.is_expanded():
            self._toggle_filters_panel()
        elif self.search_input.text():
            self.search_input.clear()

    def _compute_poster_columns(self) -> int:
        poster_w = POSTER_SIZES.get(self._poster_size, POSTER_SIZES["standard"])[0]
        usable = max(620, self.width() - 88)
        return max(3, min(8, usable // (poster_w + 22)))

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if hasattr(self, "detail_sheet") and self.detail_sheet.isVisible():
            self.detail_sheet.sync_geometry()
        if hasattr(self, "toast") and self.toast.isVisible():
            self.toast._reposition()
        new_cols = self._compute_poster_columns()
        if new_cols != self._grid_columns:
            self._grid_columns = new_cols
            self._resize_timer.start()
        if hasattr(self, "_quick_genre_btns"):
            self._reflow_quick_genres()

    def _on_responsive_relayout(self) -> None:
        idx = self.stack.currentIndex()
        if idx == 0 and self._view_mode == "grid":
            self._populate_film_grid(
                self.discover_grid,
                self._last_discover_films,
                show_reason=False,
                use_poster_grid=True,
                show_load_more=len(self._last_discover_films) >= self._discover_limit,
                animate=False,
            )
        elif idx == 1 and self.counsel_stack.currentIndex() == 1:
            self.refresh_counsel(shuffle=False, animate=False)

    # ------------------------------------------------------------------
    # Root Layout: Calm Top Bar + Full-Width Content Stack
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        root.addWidget(self._build_top_bar())

        self.stack = AnimatedStackedWidget(duration_ms=170)
        self.stack.addWidget(self._build_discover_page())   # 0
        self.stack.addWidget(self._build_counsel_page())    # 1
        self.stack.addWidget(self._build_watchlist_page())  # 2
        self.stack.addWidget(self._build_settings_page())   # 3
        root.addWidget(self.stack, 1)

    def _build_top_bar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("TopBar")
        bar.setFixedHeight(64)

        row = QHBoxLayout(bar)
        row.setContentsMargins(28, 0, 28, 0)
        row.setSpacing(18)

        # Brand mark + Lora wordmark
        brand_row = QHBoxLayout()
        brand_row.setSpacing(10)
        logo_lbl = QLabel()
        logo_lbl.setFixedSize(32, 32)
        logo_lbl.setStyleSheet("background: transparent;")
        logo_pix = QPixmap(str(get_assets_dir() / "logo.png"))
        if not logo_pix.isNull():
            logo_lbl.setPixmap(
                logo_pix.scaled(
                    32, 32,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )
        brand_row.addWidget(logo_lbl)

        wordmark = QLabel("Film Counsel")
        wordmark.setObjectName("BrandWordmark")
        brand_row.addWidget(wordmark)
        row.addLayout(brand_row)

        row.addSpacing(12)

        # 4 Calm Pill Navigation Tabs
        self._nav_specs: list[tuple[str, str, int]] = [
            ("Discover", "compass", 0),
            ("For You", "sparkles", 1),
            ("Watchlist", "bookmark", 2),
            ("Settings", "sliders", 3),
        ]
        self._nav_buttons: list[QPushButton] = []
        nav_row = QHBoxLayout()
        nav_row.setSpacing(4)
        for label, icon_name, idx in self._nav_specs:
            btn = QPushButton(f" {label}")
            btn.setObjectName("NavTab")
            btn.setIcon(svg_icon(icon_name, PALETTE["text_secondary"], 15))
            btn.setIconSize(QSize(15, 15))
            btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            btn.clicked.connect(lambda _=False, page=idx: self._switch_page(page))
            self._nav_buttons.append(btn)
            nav_row.addWidget(btn)
        row.addLayout(nav_row)

        row.addStretch(1)

        # Compact vertically-centered catalog sync pill (only shown while updating)
        self.top_sync_pill = QLabel("")
        self.top_sync_pill.setVisible(False)
        self.top_sync_pill.setFixedHeight(26)
        self.top_sync_pill.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.top_sync_pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.top_sync_pill.setStyleSheet(
            f"font-size: 11px; font-weight: 600; color: {PALETTE['gold']}; "
            f"background: {PALETTE['gold_soft']}; border: 1px solid rgba(216, 170, 98, 0.35); "
            "border-radius: 13px; padding: 0px 11px;"
        )
        row.addWidget(self.top_sync_pill, 0, Qt.AlignmentFlag.AlignVCenter)

        # Right-aligned pill Search bar (dynamically sizeable when window shrinks)
        self.search_input = QLineEdit()
        self.search_input.setObjectName("TopSearch")
        self.search_input.setMinimumWidth(170)
        self.search_input.setMaximumWidth(280)
        self.search_input.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.search_input.setPlaceholderText("Search movies... (Ctrl+F)")
        self.search_input.setClearButtonEnabled(True)
        search_action = QAction(svg_icon("search", PALETTE["text_muted"], 14), "", self.search_input)
        self.search_input.addAction(search_action, QLineEdit.ActionPosition.LeadingPosition)
        self.search_input.textChanged.connect(lambda _: self._search_timer.start())
        row.addWidget(self.search_input)

        return bar

    def _switch_page(self, index: int) -> None:
        if self.settings.enable_animations:
            self.stack.setCurrentIndexAnimated(index)
        else:
            self.stack.setCurrentIndex(index)
        for i, btn in enumerate(self._nav_buttons):
            active = i == index
            btn.setProperty("active", active)
            icon_name = self._nav_specs[i][1]
            btn.setIcon(svg_icon(icon_name, PALETTE["gold"] if active else PALETTE["text_secondary"], 15))
            btn.style().unpolish(btn)
            btn.style().polish(btn)

        if index == 1:
            self._similar_mode_film = None
            self.refresh_counsel()
        elif index == 2:
            self.refresh_watchlist()
        elif index == 3:
            self.refresh_data_stats()

    def _on_search_triggered(self) -> None:
        if self.search_input.text().strip() and self.stack.currentIndex() != 0:
            self._switch_page(0)
        self._discover_limit = 30
        self.refresh_discover(log_session=False)

    # ------------------------------------------------------------------
    # Page 0: Discover (Full-Width Breathable Poster Gallery)
    # ------------------------------------------------------------------
    def _build_discover_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(32, 20, 32, 0)
        layout.setSpacing(14)

        # Dynamically sizeable toolbar: shows only whole rounded pills that fit cleanly + right actions
        strip = QHBoxLayout()
        strip.setSpacing(8)

        self._quick_genre_btns: dict[str, QPushButton] = {}
        all_btn = QPushButton("All")
        all_btn.setObjectName("GenrePill")
        all_btn.setCheckable(True)
        all_btn.setChecked(True)
        all_btn.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        all_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        all_btn.clicked.connect(self._clear_genres_quick)
        self._quick_genre_btns["__all__"] = all_btn
        strip.addWidget(all_btn)

        for genre in _QUICK_GENRES:
            btn = QPushButton(genre)
            btn.setObjectName("GenrePill")
            btn.setCheckable(True)
            btn.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            btn.clicked.connect(lambda _=False, g=genre: self._toggle_quick_genre(g))
            self._quick_genre_btns[genre] = btn
            strip.addWidget(btn)

        strip.addStretch(1)

        # Right-side action controls (never clip or overlap regardless of window width)
        self.genre_toggle_btn = QPushButton("All Genres")
        self.genre_toggle_btn.setObjectName("SoftButton")
        self.genre_toggle_btn.setCheckable(True)
        self.genre_toggle_btn.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.genre_toggle_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.genre_toggle_btn.clicked.connect(self._toggle_genres_panel)
        strip.addWidget(self.genre_toggle_btn)

        self.sort_combo = QComboBox()
        self.sort_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.sort_combo.setMinimumWidth(122)
        self.sort_combo.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        for label, payload in (
            ("Top Picks", ("counsel_score", "desc")),
            ("Highest Rated", ("rating", "desc")),
            ("Most Popular", ("votes", "desc")),
            ("Newest", ("year", "desc")),
            ("Classics", ("year", "asc")),
            ("Shortest", ("runtime", "asc")),
            ("Title (A-Z)", ("title", "asc")),
        ):
            self.sort_combo.addItem(label, payload)
        self.sort_combo.setToolTip("Top Picks balances IMDb rating with vote count.")
        self.sort_combo.currentIndexChanged.connect(lambda _: self._on_discover_filter_changed())
        strip.addWidget(self.sort_combo)

        self.lang_combo = QComboBox()
        self.lang_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.lang_combo.setMinimumWidth(122)
        self.lang_combo.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.lang_combo.addItem("Any Language", "")
        for lang in SUPPORTED_LANGUAGES:
            self.lang_combo.addItem(lang, lang)
        self.lang_combo.currentIndexChanged.connect(lambda _: self._on_discover_filter_changed())
        strip.addWidget(self.lang_combo)

        self.filters_toggle_btn = QPushButton("Filters")
        self.filters_toggle_btn.setObjectName("SoftButton")
        self.filters_toggle_btn.setCheckable(True)
        self.filters_toggle_btn.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.filters_toggle_btn.setIcon(svg_icon("sliders", PALETTE["text_secondary"], 14))
        self.filters_toggle_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.filters_toggle_btn.clicked.connect(self._toggle_filters_panel)
        strip.addWidget(self.filters_toggle_btn)

        self.surprise_btn = SurpriseButton("Surprise")
        self.surprise_btn.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.surprise_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.surprise_btn.clicked.connect(self._on_surprise_me)
        self.surprise_btn.roll_finished.connect(self._apply_surprise_genre)
        strip.addWidget(self.surprise_btn)

        self.view_toggle_btn = QPushButton()
        self.view_toggle_btn.setObjectName("IconButton")
        self.view_toggle_btn.setFixedSize(36, 34)
        self.view_toggle_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.view_toggle_btn.clicked.connect(self._toggle_view_mode)
        self._refresh_view_toggle_icon()
        strip.addWidget(self.view_toggle_btn)
        layout.addLayout(strip)

        # Active extra-genre / filter summary chips (hidden when clean default)
        self.active_chips_host = QWidget()
        self.active_chips_host.setVisible(False)
        self.active_chips_row = QHBoxLayout(self.active_chips_host)
        self.active_chips_row.setContentsMargins(0, 0, 0, 0)
        self.active_chips_row.setSpacing(6)
        layout.addWidget(self.active_chips_host)

        # Collapsible All-26-Genres Drawer
        self.genre_drawer = CollapsiblePanel(duration_ms=200)
        gd_layout = QVBoxLayout(self.genre_drawer)
        gd_layout.setContentsMargins(16, 12, 16, 14)
        gd_layout.setSpacing(8)

        gd_head = QHBoxLayout()
        gd_lbl = QLabel("ALL 26 GENRES")
        gd_lbl.setObjectName("SectionHeading")
        gd_head.addWidget(gd_lbl)
        gd_head.addStretch(1)

        self.match_all_chk = QCheckBox("Match all selected")
        self.match_all_chk.setChecked(True)
        self.match_all_chk.toggled.connect(lambda _: self._on_discover_filter_changed())
        gd_head.addWidget(self.match_all_chk)
        gd_layout.addLayout(gd_head)

        self.genre_bar = GenrePillBar()
        self.genre_bar.selection_changed.connect(self._on_genres_changed)
        gd_layout.addWidget(self.genre_bar)
        layout.addWidget(self.genre_drawer)

        # Collapsible Secondary Filters Drawer (Min Rating + Max Length + Reset)
        self.filters_drawer = CollapsiblePanel(duration_ms=190)
        fd_layout = QHBoxLayout(self.filters_drawer)
        fd_layout.setContentsMargins(16, 12, 16, 12)
        fd_layout.setSpacing(12)

        r_lbl = QLabel("Minimum Rating:")
        r_lbl.setStyleSheet(f"color: {PALETTE['text_secondary']}; background: transparent;")
        fd_layout.addWidget(r_lbl)

        self.min_rating_combo = QComboBox()
        for label, val in (
            ("Any Rating", 0.0),
            ("6.5+ Rated", 6.5),
            ("7.0+ Rated", 7.0),
            ("7.5+ Rated", 7.5),
            ("8.0+ Rated", 8.0),
            ("8.5+ Rated", 8.5),
        ):
            self.min_rating_combo.addItem(label, val)
        self.min_rating_combo.currentIndexChanged.connect(lambda _: self._on_discover_filter_changed())
        fd_layout.addWidget(self.min_rating_combo)

        fd_layout.addSpacing(8)
        l_lbl = QLabel("Maximum Length:")
        l_lbl.setStyleSheet(f"color: {PALETTE['text_secondary']}; background: transparent;")
        fd_layout.addWidget(l_lbl)

        self.max_runtime_combo = QComboBox()
        for label, mins in (
            ("Any Length", 0),
            ("Under 90 min", 90),
            ("Under 2 hours", 120),
            ("Under 2h 30m", 150),
            ("Under 3 hours", 180),
        ):
            self.max_runtime_combo.addItem(label, mins)
        self.max_runtime_combo.currentIndexChanged.connect(lambda _: self._on_discover_filter_changed())
        fd_layout.addWidget(self.max_runtime_combo)

        fd_layout.addStretch(1)

        reset_btn = QPushButton("Reset Filters")
        reset_btn.setObjectName("SoftButton")
        reset_btn.setIcon(svg_icon("rotate-ccw", PALETTE["text_secondary"], 14))
        reset_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        reset_btn.clicked.connect(self._reset_discover_filters)
        fd_layout.addWidget(reset_btn)
        layout.addWidget(self.filters_drawer)

        # Full-Width Scrollable Poster Canvas
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.discover_grid_host = QWidget()
        self.discover_grid = QGridLayout(self.discover_grid_host)
        self.discover_grid.setContentsMargins(0, 6, 8, 28)
        self.discover_grid.setHorizontalSpacing(18)
        self.discover_grid.setVerticalSpacing(22)
        scroll.setWidget(self.discover_grid_host)
        layout.addWidget(scroll, 1)

        return page

    def _reflow_quick_genres(self) -> None:
        """Show only whole genre pills that fit cleanly alongside right-side toolbar controls."""
        right_budget = (
            self.genre_toggle_btn.sizeHint().width()
            + self.sort_combo.sizeHint().width()
            + self.lang_combo.sizeHint().width()
            + self.filters_toggle_btn.sizeHint().width()
            + self.surprise_btn.sizeHint().width()
            + self.view_toggle_btn.width()
            + 128  # margins + spacing cushion
        )
        available = max(0, self.width() - right_budget)
        used = self._quick_genre_btns["__all__"].sizeHint().width() + 8
        for genre in _QUICK_GENRES:
            btn = self._quick_genre_btns[genre]
            w = btn.sizeHint().width() + 8
            fits = (used + w) <= available
            btn.setVisible(fits)
            if fits:
                used += w

    def _toggle_view_mode(self) -> None:
        self._view_mode = "list" if self._view_mode == "grid" else "grid"
        self.settings.view_mode = self._view_mode
        self.settings.save(self.data_dir)
        self._refresh_view_toggle_icon()
        self.refresh_discover(log_session=False)

    def _refresh_view_toggle_icon(self) -> None:
        if self._view_mode == "grid":
            self.view_toggle_btn.setIcon(svg_icon("list", PALETTE["text_secondary"], 16))
            self.view_toggle_btn.setToolTip("Switch to List View")
        else:
            self.view_toggle_btn.setIcon(svg_icon("grid", PALETTE["text_secondary"], 16))
            self.view_toggle_btn.setToolTip("Switch to Poster Grid")

    def _toggle_genres_panel(self) -> None:
        expanded = not self.genre_drawer.is_expanded()
        if expanded and self.filters_drawer.is_expanded():
            self.filters_drawer.set_expanded(False, animate=True)
            self.filters_toggle_btn.setChecked(False)
        self.genre_drawer.set_expanded(expanded, animate=True)
        self.genre_toggle_btn.setChecked(expanded)

    def _toggle_filters_panel(self) -> None:
        expanded = not self.filters_drawer.is_expanded()
        if expanded and self.genre_drawer.is_expanded():
            self.genre_drawer.set_expanded(False, animate=True)
            self.genre_toggle_btn.setChecked(False)
        self.filters_drawer.set_expanded(expanded, animate=True)
        self.filters_toggle_btn.setChecked(expanded)

    def _clear_genres_quick(self) -> None:
        self.genre_bar.clear_selection()

    def _toggle_quick_genre(self, genre: str) -> None:
        current = list(self.genre_bar.selected_genres())
        if genre in current:
            current.remove(genre)
        else:
            current.append(genre)
        self.genre_bar.set_selected_genres(tuple(current))

    def _on_genres_changed(self) -> None:
        selected = self.genre_bar.selected_genres()
        sel_set = set(selected)

        # Sync quick-genre pills cleanly
        self._quick_genre_btns["__all__"].setChecked(len(selected) == 0)
        for g in _QUICK_GENRES:
            self._quick_genre_btns[g].setChecked(g in sel_set)

        extra = [g for g in selected if g not in _QUICK_GENRES]
        if extra:
            self.genre_toggle_btn.setText(f"Genres (+{len(extra)})")
        else:
            self.genre_toggle_btn.setText("All Genres")

        self._rebuild_active_chips()
        self._on_discover_filter_changed()

    def _rebuild_active_chips(self) -> None:
        self._clear_layout(self.active_chips_row)
        selected = self.genre_bar.selected_genres()
        min_r = float(self.min_rating_combo.currentData() or 0.0)
        max_rt = int(self.max_runtime_combo.currentData() or 0)
        extra_genres = [g for g in selected if g not in _QUICK_GENRES]

        has_chips = bool(extra_genres or min_r > 0 or max_rt > 0)
        self.active_chips_host.setVisible(has_chips)
        if not has_chips:
            return

        for genre in extra_genres:
            chip = QPushButton(genre)
            chip.setObjectName("GenrePill")
            chip.setChecked(True)
            chip.setIcon(svg_icon("x", PALETTE["gold"], 11))
            chip.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
            chip.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            chip.clicked.connect(lambda _=False, g=genre: self._remove_genre(g))
            self.active_chips_row.addWidget(chip)

        if min_r > 0:
            chip = QPushButton(self.min_rating_combo.currentText())
            chip.setObjectName("GenrePill")
            chip.setChecked(True)
            chip.setIcon(svg_icon("x", PALETTE["gold"], 11))
            chip.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
            chip.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            chip.clicked.connect(lambda: self.min_rating_combo.setCurrentIndex(0))
            self.active_chips_row.addWidget(chip)

        if max_rt > 0:
            chip = QPushButton(self.max_runtime_combo.currentText())
            chip.setObjectName("GenrePill")
            chip.setChecked(True)
            chip.setIcon(svg_icon("x", PALETTE["gold"], 11))
            chip.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
            chip.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            chip.clicked.connect(lambda: self.max_runtime_combo.setCurrentIndex(0))
            self.active_chips_row.addWidget(chip)

        self.active_chips_row.addStretch(1)

    def _remove_genre(self, genre: str) -> None:
        self.genre_bar.set_selected_genres(
            tuple(g for g in self.genre_bar.selected_genres() if g != genre)
        )

    def _on_discover_filter_changed(self) -> None:
        self._discover_limit = 30
        self._rebuild_active_chips()
        self.refresh_discover(log_session=False)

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
        self.lang_combo.blockSignals(True)
        self.lang_combo.setCurrentIndex(0)
        self.lang_combo.blockSignals(False)
        self.sort_combo.blockSignals(True)
        self.sort_combo.setCurrentIndex(0)
        self.sort_combo.blockSignals(False)
        self._discover_limit = 30
        self.genre_bar.clear_selection()
        self._rebuild_active_chips()
        self.refresh_discover()
        self.toast.show_message("Filters reset")

    def _on_surprise_me(self) -> None:
        genre = self.engine.surprise_genre()
        self.surprise_btn.start_roll(genre, ALL_GENRES)

    def _apply_surprise_genre(self, genre: str) -> None:
        self._discover_limit = 30
        self.genre_bar.set_selected_genres((genre,))
        self._log_current_discover_session()
        self.toast.show_message(f"Exploring {genre}")

    def _load_more_discover(self) -> None:
        self._discover_limit += 30
        self.refresh_discover(log_session=False, animate=False)

    def refresh_discover(self, log_session: bool = False, *, animate: bool = True) -> None:
        min_r = float(self.min_rating_combo.currentData() or 0.0)
        max_rt = int(self.max_runtime_combo.currentData() or 0)
        selected_lang = str(self.lang_combo.currentData() or "")
        sort_by, order = self.sort_combo.currentData() or ("counsel_score", "desc")
        genres = self.genre_bar.selected_genres()
        search_text = self.search_input.text().strip()

        query = FilterQuery(
            search=search_text,
            genres=genres,
            genre_match_all=self.match_all_chk.isChecked(),
            language=selected_lang,
            min_rating=min_r if min_r > 0 else None,
            min_votes=self.settings.min_votes_sync if not search_text else 0,
            max_runtime=max_rt if max_rt > 0 else None,
            sort_by=str(sort_by),
            order=str(order),
            limit=self._discover_limit + 1,
        )
        fetched = self.db.query_films(query)
        has_more = len(fetched) > self._discover_limit
        films = fetched[: self._discover_limit]
        self._last_discover_films = films

        self._populate_film_grid(
            self.discover_grid,
            films,
            show_reason=False,
            use_poster_grid=(self._view_mode == "grid"),
            show_load_more=has_more,
            animate=animate,
        )
        if log_session and films:
            self.db.log_history(
                query_summary=search_text or (", ".join(genres) if genres else "All Genres"),
                genres=genres,
                sort_by=str(sort_by),
                order=str(order),
                films=films,
            )

    def _log_current_discover_session(self) -> None:
        if not self._last_discover_films:
            return
        genres = self.genre_bar.selected_genres()
        sort_by, order = self.sort_combo.currentData() or ("counsel_score", "desc")
        summary = self.search_input.text().strip() or (", ".join(genres) if genres else "All Genres")
        self.db.log_history(
            query_summary=summary,
            genres=genres,
            sort_by=str(sort_by),
            order=str(order),
            films=self._last_discover_films,
        )

    # ------------------------------------------------------------------
    # Page 1: For You (Taste-Calibrated Personal Recommendations)
    # ------------------------------------------------------------------
    def _build_counsel_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(32, 20, 32, 0)
        layout.setSpacing(14)

        self.counsel_stack = AnimatedStackedWidget(duration_ms=180)
        layout.addWidget(self.counsel_stack, 1)

        # State 0: Centered Taste Calibration Onboarding
        self.calibration_view = TasteCalibrationWidget()
        self.calibration_view.profile_saved.connect(self._on_taste_profile_saved)
        self.calibration_view.browse_discover_requested.connect(lambda: self._switch_page(0))
        self.counsel_stack.addWidget(self.calibration_view)

        # State 1: Unlocked Full-Width For You Gallery
        unlocked = QWidget()
        u_layout = QVBoxLayout(unlocked)
        u_layout.setContentsMargins(0, 0, 0, 0)
        u_layout.setSpacing(14)

        top = QHBoxLayout()
        top.setSpacing(8)
        h_col = QVBoxLayout()
        h_col.setSpacing(3)
        self.counsel_title = QLabel("For You")
        self.counsel_title.setObjectName("PageTitle")
        self.counsel_tagline = QLabel("")
        self.counsel_tagline.setObjectName("PageSubtitle")
        h_col.addWidget(self.counsel_title)
        h_col.addWidget(self.counsel_tagline)
        top.addLayout(h_col, 1)

        self.edit_taste_btn = QPushButton("Edit Taste")
        self.edit_taste_btn.setObjectName("SoftButton")
        self.edit_taste_btn.setIcon(svg_icon("sliders", PALETTE["text_secondary"], 14))
        self.edit_taste_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.edit_taste_btn.clicked.connect(self._toggle_edit_taste)
        top.addWidget(self.edit_taste_btn)

        self.fresh_picks_btn = QPushButton("Refresh Picks")
        self.fresh_picks_btn.setObjectName("PrimaryButton")
        self.fresh_picks_btn.setIcon(svg_icon("shuffle", "#121418", 14))
        self.fresh_picks_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.fresh_picks_btn.clicked.connect(lambda: self.refresh_counsel(shuffle=True))
        top.addWidget(self.fresh_picks_btn)
        u_layout.addLayout(top)

        # Single serene mood pill strip
        mood_row = QHBoxLayout()
        mood_row.setSpacing(7)
        self._preset_group = QButtonGroup(self)
        self._preset_group.setExclusive(True)
        for idx, preset in enumerate(COUNSEL_PRESETS):
            btn = QPushButton(preset.name)
            btn.setObjectName("GenrePill")
            btn.setCheckable(True)
            btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            if idx == 0:
                btn.setChecked(True)
            btn.clicked.connect(lambda _=False, key=preset.key: self._select_preset(key))
            self._preset_group.addButton(btn)
            mood_row.addWidget(btn)
        mood_row.addStretch(1)

        self.counsel_lang_combo = QComboBox()
        self.counsel_lang_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.counsel_lang_combo.addItem("Profile Language", "__profile__")
        self.counsel_lang_combo.addItem("Any Language", "")
        for lang in SUPPORTED_LANGUAGES:
            self.counsel_lang_combo.addItem(lang, lang)
        self.counsel_lang_combo.currentIndexChanged.connect(lambda _: self._on_counsel_filter_changed())
        mood_row.addWidget(self.counsel_lang_combo)

        self.counsel_genre_combo = QComboBox()
        self.counsel_genre_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.counsel_genre_combo.addItem("Any Genre", "")
        for g in ALL_GENRES:
            self.counsel_genre_combo.addItem(g, g)
        self.counsel_genre_combo.currentIndexChanged.connect(lambda _: self._on_counsel_filter_changed())
        mood_row.addWidget(self.counsel_genre_combo)
        u_layout.addLayout(mood_row)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.counsel_grid_host = QWidget()
        self.counsel_grid = QGridLayout(self.counsel_grid_host)
        self.counsel_grid.setContentsMargins(0, 6, 8, 28)
        self.counsel_grid.setHorizontalSpacing(18)
        self.counsel_grid.setVerticalSpacing(22)
        scroll.setWidget(self.counsel_grid_host)
        u_layout.addWidget(scroll, 1)

        self.counsel_stack.addWidget(unlocked)
        return page

    def _toggle_edit_taste(self) -> None:
        self._editing_taste = not self._editing_taste
        self.refresh_counsel()

    def _on_taste_profile_saved(self, profile: TasteProfile) -> None:
        self.settings.set_taste_profile(profile)
        self.settings.save(self.data_dir)
        self._editing_taste = False
        self._counsel_limit = 36
        self.refresh_counsel(shuffle=False)
        self.toast.show_message("Taste saved — For You unlocked")

    def _on_counsel_filter_changed(self) -> None:
        self._counsel_limit = 36
        self.refresh_counsel(shuffle=False)

    def _load_more_counsel(self) -> None:
        self._counsel_limit += 24
        self.refresh_counsel(shuffle=False, animate=False)

    def _select_preset(self, preset_key: str) -> None:
        self._current_preset_key = preset_key
        self._counsel_limit = 36
        self.refresh_counsel(shuffle=False)

    def refresh_counsel(self, shuffle: bool = False, *, animate: bool = True) -> None:
        profile = self.settings.get_taste_profile()
        status = self.engine.calibration_status(profile)
        is_ready = bool(status["ready"])

        if not is_ready or self._editing_taste:
            self.calibration_view.load_state(
                profile,
                library_count=int(status["library_count"]),
                required=int(status["required_library"]),
            )
            self.counsel_stack.setCurrentIndexAnimated(0)
            return

        self.counsel_stack.setCurrentIndexAnimated(1)
        preset = next((p for p in COUNSEL_PRESETS if p.key == self._current_preset_key), COUNSEL_PRESETS[0])
        self.counsel_title.setText(preset.name)

        signals: list[str] = []
        lib_n = int(status["library_count"])
        if lib_n:
            signals.append(f"{lib_n} saved")
        if profile.completed and profile.favorite_genres:
            signals.append(", ".join(profile.favorite_genres[:4]))
        self.counsel_tagline.setText(
            f"{preset.tagline}  ·  Tuned to {' + '.join(signals)}" if signals else preset.tagline
        )

        selected_genre = str(self.counsel_genre_combo.currentData() or "")
        genres = (selected_genre,) if selected_genre else ()
        lang_sel = str(self.counsel_lang_combo.currentData())
        lang_override = profile.preferred_language if lang_sel == "__profile__" else lang_sel
        fetched = self.engine.recommend(
            preset_key=self._current_preset_key,
            genres=genres,
            language=lang_override,
            count=self._counsel_limit + 1,
            shuffle_variety=shuffle,
            taste_profile=profile,
            require_calibration=True,
        )
        has_more = len(fetched) > self._counsel_limit
        picks = fetched[: self._counsel_limit]
        self._populate_film_grid(
            self.counsel_grid,
            picks,
            show_reason=True,
            use_poster_grid=True,
            show_load_more=has_more,
            load_more_cb=self._load_more_counsel,
            load_more_label="Load More Picks",
            animate=animate,
        )

    def _on_find_similar(self, seed_film: Film) -> None:
        similar = self.engine.find_similar(seed_film, count=30)
        self.detail_sheet.show_similar_films(seed_film, similar, poster_cache=self._poster_cache)

        missing: list[Film] = []
        for cand in similar:
            if cand.imdb_id in self._poster_cache:
                continue
            if cand.poster_url:
                self._queue_poster_fetch(cand.imdb_id, cand.poster_url)
            elif (
                self.settings.enable_online_enrichment
                and cand.imdb_id not in self._enrich_attempted
                and cand.imdb_id not in self._enrich_inflight
            ):
                missing.append(cand)
        if missing:
            self._queue_background_enrichment(missing, priority=True, cover_only=True)

    def _on_similar_film_opened(self, film: Film) -> None:
        self._open_film_detail(film, reset_history=False)

    # ------------------------------------------------------------------
    # Page 2: Watchlist & History (Unified Personal Library)
    # ------------------------------------------------------------------
    def _build_watchlist_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(32, 22, 32, 0)
        layout.setSpacing(14)

        header = QHBoxLayout()
        header.setSpacing(8)
        h_col = QVBoxLayout()
        h_col.setSpacing(2)
        title = QLabel("Watchlist")
        title.setObjectName("PageTitle")
        self.watchlist_sub = QLabel("")
        self.watchlist_sub.setObjectName("PageSubtitle")
        h_col.addWidget(title)
        h_col.addWidget(self.watchlist_sub)
        header.addLayout(h_col, 1)

        import_btn = QPushButton("Import .txt")
        import_btn.setObjectName("SoftButton")
        import_btn.setIcon(svg_icon("upload", PALETTE["text_secondary"], 14))
        import_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        import_btn.clicked.connect(self._on_import_legacy_watchlist)
        header.addWidget(import_btn)

        md_btn = QPushButton("Export Markdown")
        md_btn.setObjectName("SoftButton")
        md_btn.setIcon(svg_icon("download", PALETTE["text_secondary"], 14))
        md_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        md_btn.clicked.connect(lambda: self._on_export_watchlist("md"))
        header.addWidget(md_btn)

        csv_btn = QPushButton("Export CSV")
        csv_btn.setObjectName("SoftButton")
        csv_btn.setIcon(svg_icon("download", PALETTE["text_secondary"], 14))
        csv_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        csv_btn.clicked.connect(lambda: self._on_export_watchlist("csv"))
        header.addWidget(csv_btn)
        layout.addLayout(header)

        # Clean Library Tabs (To Watch / Watched / History)
        tab_row = QHBoxLayout()
        tab_row.setSpacing(7)
        self._wl_tabs: dict[str, QPushButton] = {}
        for key, label in (("to_watch", "To Watch"), ("watched", "Watched"), ("history", "Recent History")):
            btn = QPushButton(label)
            btn.setObjectName("GenrePill")
            btn.setCheckable(True)
            btn.setChecked(key == "to_watch")
            btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            btn.clicked.connect(lambda _=False, k=key: self._set_watchlist_tab(k))
            self._wl_tabs[key] = btn
            tab_row.addWidget(btn)
        tab_row.addStretch(1)

        self.clear_history_btn = QPushButton("Clear History")
        self.clear_history_btn.setObjectName("DangerButton")
        self.clear_history_btn.setIcon(svg_icon("trash", PALETTE["crimson"], 13))
        self.clear_history_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.clear_history_btn.clicked.connect(self._on_clear_history)
        self.clear_history_btn.setVisible(False)
        tab_row.addWidget(self.clear_history_btn)
        layout.addLayout(tab_row)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.watchlist_host = QWidget()
        self.watchlist_grid = QGridLayout(self.watchlist_host)
        self.watchlist_grid.setContentsMargins(0, 4, 8, 28)
        self.watchlist_grid.setHorizontalSpacing(18)
        self.watchlist_grid.setVerticalSpacing(6)
        scroll.setWidget(self.watchlist_host)
        layout.addWidget(scroll, 1)

        return page

    def _set_watchlist_tab(self, key: str) -> None:
        self._watchlist_tab = key
        for k, btn in self._wl_tabs.items():
            btn.setChecked(k == key)
        self.clear_history_btn.setVisible(key == "history")
        self.refresh_watchlist()

    def refresh_watchlist(self) -> None:
        if self._watchlist_tab == "history":
            self._render_history_in_watchlist()
            return

        entries = self.db.get_watchlist(status=self._watchlist_tab)
        label = "watched" if self._watchlist_tab == "watched" else "queued to watch"
        self.watchlist_sub.setText(f"{len(entries)} movie{'s' if len(entries) != 1 else ''} {label}.")

        films: list[Film] = []
        for entry in entries:
            f = entry.film
            if entry.user_rating:
                f.match_reason = f"Your rating: {entry.user_rating}/5"
            elif entry.notes:
                f.match_reason = entry.notes[:84]
            else:
                f.match_reason = ""
            films.append(f)

        empty_msg = (
            "No watched movies yet. Click any movie and mark it Watched to rate it."
            if self._watchlist_tab == "watched"
            else "Your Watchlist is empty. Click the bookmark on any poster in Discover to save it."
        )
        self._populate_film_grid(
            self.watchlist_grid,
            films,
            show_reason=True,
            use_poster_grid=False,
            empty_message=empty_msg,
        )

    def _render_history_in_watchlist(self) -> None:
        self._clear_layout(self.watchlist_grid)
        self._prune_dead_card_refs()
        entries = self.db.get_history(limit=40)
        self.watchlist_sub.setText(f"{len(entries)} recent discovery session{'s' if len(entries) != 1 else ''}.")
        if not entries:
            lbl = QLabel("No recent sessions yet. Use Surprise in Discover to explore.")
            lbl.setStyleSheet(f"color: {PALETTE['text_muted']}; padding: 48px; background: transparent;")
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.watchlist_grid.addWidget(lbl, 0, 0)
            return

        for idx, entry in enumerate(entries):
            box = QFrame()
            box.setObjectName("PanelBox")
            row = QHBoxLayout(box)
            row.setContentsMargins(16, 13, 16, 13)

            left = QVBoxLayout()
            left.setSpacing(3)
            head = QLabel(entry.query_summary)
            head.setStyleSheet(f"font-size: 14px; font-weight: 600; color: {PALETTE['text']}; background: transparent;")
            meta = QLabel(f"{entry.created_at} UTC  ·  {entry.result_count} movies")
            meta.setStyleSheet(f"font-size: 12px; color: {PALETTE['text_muted']}; background: transparent;")
            left.addWidget(head)
            left.addWidget(meta)
            if entry.top_titles:
                tops = QLabel(", ".join(entry.top_titles))
                tops.setStyleSheet(f"font-size: 12.5px; color: {PALETTE['text_secondary']}; background: transparent;")
                left.addWidget(tops)
            row.addLayout(left, 1)

            reopen = QPushButton("Reopen")
            reopen.setObjectName("SoftButton")
            reopen.setIcon(svg_icon("rotate-ccw", PALETTE["text_secondary"], 13))
            reopen.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            reopen.clicked.connect(lambda _=False, e=entry: self._reopen_history(e))
            row.addWidget(reopen)
            self.watchlist_grid.addWidget(box, idx, 0)

        self.watchlist_grid.setRowStretch(len(entries), 1)

    def _reopen_history(self, entry) -> None:
        self._switch_page(0)
        self.genre_bar.set_selected_genres(entry.genres)
        self.refresh_discover()

    def _on_clear_history(self) -> None:
        self.db.clear_history()
        self.refresh_watchlist()
        self.toast.show_message("History cleared")

    def _on_import_legacy_watchlist(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Import Legacy watchlist.txt", "", "Text Files (*.txt);;All Files (*)"
        )
        if not path:
            return
        imported, skipped = import_legacy_watchlist_txt(self.db, Path(path))
        self.refresh_watchlist()
        self.refresh_data_stats()
        self.toast.show_message(f"Imported {imported} movie(s) ({skipped} skipped)")

    def _on_export_watchlist(self, fmt: str) -> None:
        entries = self.db.get_watchlist()
        if fmt == "md":
            out, _ = QFileDialog.getSaveFileName(
                self, "Export Watchlist (Markdown)", "film_counsel_watchlist.md", "Markdown (*.md)"
            )
            if out:
                export_watchlist_markdown(entries, Path(out))
                self.toast.show_message("Exported watchlist to Markdown")
        else:
            out, _ = QFileDialog.getSaveFileName(
                self, "Export Watchlist (CSV)", "film_counsel_watchlist.csv", "CSV Files (*.csv)"
            )
            if out:
                export_watchlist_csv(entries, Path(out))
                self.toast.show_message("Exported watchlist to CSV")

    # ------------------------------------------------------------------
    # Page 3: Settings (Full, Spacious 2-Column Control Center)
    # ------------------------------------------------------------------
    @staticmethod
    def _settings_card(title: str, icon_name: str, subtitle: str = "") -> tuple[QFrame, QVBoxLayout]:
        card = QFrame()
        card.setObjectName("PanelBox")
        v = QVBoxLayout(card)
        v.setContentsMargins(22, 20, 22, 20)
        v.setSpacing(12)

        head = QHBoxLayout()
        head.setSpacing(9)
        ic = QLabel()
        ic.setStyleSheet("background: transparent;")
        ic.setPixmap(svg_pixmap(icon_name, PALETTE["gold"], 17))
        head.addWidget(ic)

        lbl = QLabel(title)
        lbl.setStyleSheet(
            f"font-size: 15.5px; font-weight: 700; color: {PALETTE['text']}; background: transparent;"
        )
        head.addWidget(lbl, 1)
        v.addLayout(head)

        if subtitle:
            sub = QLabel(subtitle)
            sub.setWordWrap(True)
            sub.setStyleSheet(
                f"font-size: 12.5px; color: {PALETTE['text_secondary']}; background: transparent;"
            )
            v.addWidget(sub)

        return card, v

    @staticmethod
    def _stat_tile(caption: str) -> tuple[QFrame, QLabel]:
        box = QFrame()
        box.setMinimumHeight(68)
        box.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        box.setStyleSheet(
            f"QFrame {{ background-color: {PALETTE['bg']}; "
            f"border: 1px solid {PALETTE['border']}; border-radius: 11px; }}"
        )
        col = QVBoxLayout(box)
        col.setContentsMargins(10, 10, 10, 10)
        col.setSpacing(3)
        val = QLabel("—")
        val.setAlignment(Qt.AlignmentFlag.AlignCenter)
        val.setStyleSheet(
            f"font-size: 18px; font-weight: 800; color: {PALETTE['text']}; background: transparent; border: none;"
        )
        cap = QLabel(caption.upper())
        cap.setAlignment(Qt.AlignmentFlag.AlignCenter)
        cap.setStyleSheet(
            f"font-size: 10px; font-weight: 700; color: {PALETTE['text_muted']}; "
            "letter-spacing: 1.1px; background: transparent; border: none;"
        )
        col.addWidget(val)
        col.addWidget(cap)
        return box, val

    def _build_settings_page(self) -> QWidget:
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer.addWidget(scroll)

        center_wrap = QWidget()
        center_row = QHBoxLayout(center_wrap)
        center_row.setContentsMargins(36, 24, 36, 40)
        center_row.addStretch(1)

        root_col = QWidget()
        root_col.setMaximumWidth(1080)
        root_col.setMinimumWidth(820)
        root_col.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        layout = QVBoxLayout(root_col)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(18)
        center_row.addWidget(root_col, 12)
        center_row.addStretch(1)
        scroll.setWidget(center_wrap)

        # Page Header
        head_row = QHBoxLayout()
        h_text = QVBoxLayout()
        h_text.setSpacing(2)
        title = QLabel("Settings")
        title.setObjectName("PageTitle")
        sub = QLabel(
            f"Customize how Film Counsel looks, filters movies, and manages your local library."
        )
        sub.setObjectName("PageSubtitle")
        h_text.addWidget(title)
        h_text.addWidget(sub)
        head_row.addLayout(h_text, 1)

        reset_all_btn = QPushButton("Reset Defaults")
        reset_all_btn.setObjectName("SoftButton")
        reset_all_btn.setIcon(svg_icon("rotate-ccw", PALETTE["text_secondary"], 14))
        reset_all_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        reset_all_btn.clicked.connect(self._reset_all_settings)
        head_row.addWidget(reset_all_btn)
        layout.addLayout(head_row)

        # 2-Column Balanced Settings Grid
        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(18)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)

        # ---- Card 1: Appearance & Display ----
        app_card, app_v = self._settings_card(
            "Appearance & Display",
            "palette",
            "Tune accent color, poster density, and startup motion.",
        )

        # Accent Theme Swatch Pills
        acc_lbl = QLabel("ACCENT COLOR")
        acc_lbl.setObjectName("SectionHeading")
        app_v.addWidget(acc_lbl)

        acc_row = QHBoxLayout()
        acc_row.setSpacing(8)
        self._accent_group = QButtonGroup(self)
        self._accent_group.setExclusive(True)
        for key, (name, hex_c, _hov, _soft) in ACCENT_THEMES.items():
            btn = QPushButton(name.split()[-1])
            btn.setObjectName("GenrePill")
            btn.setCheckable(True)
            btn.setChecked(self.settings.accent_theme == key)
            btn.setProperty("accent_key", key)
            btn.setToolTip(name)
            btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            btn.clicked.connect(lambda _=False, k=key: self._on_accent_changed(k))
            self._accent_group.addButton(btn)
            acc_row.addWidget(btn)
        acc_row.addStretch(1)
        app_v.addLayout(acc_row)

        # Poster Size + Default View
        disp_row = QHBoxLayout()
        disp_row.setSpacing(10)

        ps_col = QVBoxLayout()
        ps_col.setSpacing(5)
        ps_h = QLabel("POSTER SIZE")
        ps_h.setObjectName("SectionHeading")
        self.cfg_poster_size = QComboBox()
        for label, key in (("Compact", "compact"), ("Standard", "standard"), ("Large", "large")):
            self.cfg_poster_size.addItem(label, key)
        idx_ps = self.cfg_poster_size.findData(self._poster_size)
        if idx_ps >= 0:
            self.cfg_poster_size.setCurrentIndex(idx_ps)
        self.cfg_poster_size.currentIndexChanged.connect(self._on_poster_size_changed)
        ps_col.addWidget(ps_h)
        ps_col.addWidget(self.cfg_poster_size)
        disp_row.addLayout(ps_col, 1)

        vm_col = QVBoxLayout()
        vm_col.setSpacing(5)
        vm_h = QLabel("DEFAULT VIEW")
        vm_h.setObjectName("SectionHeading")
        self.cfg_view_mode = QComboBox()
        self.cfg_view_mode.addItem("Poster Grid", "grid")
        self.cfg_view_mode.addItem("List View", "list")
        self.cfg_view_mode.setCurrentIndex(1 if self._view_mode == "list" else 0)
        self.cfg_view_mode.currentIndexChanged.connect(self._on_default_view_changed)
        vm_col.addWidget(vm_h)
        vm_col.addWidget(self.cfg_view_mode)
        disp_row.addLayout(vm_col, 1)
        app_v.addLayout(disp_row)

        self.cfg_splash_chk = QCheckBox("Show animated logo splash screen on startup")
        self.cfg_splash_chk.setChecked(self.settings.show_splash)
        self.cfg_splash_chk.toggled.connect(self._on_quick_toggle_saved)
        app_v.addWidget(self.cfg_splash_chk)

        self.cfg_anim_chk = QCheckBox("Enable smooth page && poster fade animations")
        self.cfg_anim_chk.setChecked(self.settings.enable_animations)
        self.cfg_anim_chk.toggled.connect(self._on_quick_toggle_saved)
        app_v.addWidget(self.cfg_anim_chk)
        app_v.addStretch(1)
        grid.addWidget(app_card, 0, 0)

        # ---- Card 2: Discovery & Taste ----
        disc_card, disc_v = self._settings_card(
            "Discovery & Taste",
            "sparkles",
            "Set your default language, sorting preference, and For You calibration.",
        )

        lang_sort_row = QHBoxLayout()
        lang_sort_row.setSpacing(10)

        dl_col = QVBoxLayout()
        dl_col.setSpacing(5)
        dl_h = QLabel("DEFAULT LANGUAGE")
        dl_h.setObjectName("SectionHeading")
        self.cfg_default_lang = QComboBox()
        self.cfg_default_lang.addItem("Any Language", "")
        for lang in SUPPORTED_LANGUAGES:
            self.cfg_default_lang.addItem(lang, lang)
        idx_dl = self.cfg_default_lang.findData(self.settings.default_language)
        if idx_dl >= 0:
            self.cfg_default_lang.setCurrentIndex(idx_dl)
        self.cfg_default_lang.currentIndexChanged.connect(self._on_discovery_prefs_changed)
        dl_col.addWidget(dl_h)
        dl_col.addWidget(self.cfg_default_lang)
        lang_sort_row.addLayout(dl_col, 1)

        ds_col = QVBoxLayout()
        ds_col.setSpacing(5)
        ds_h = QLabel("DEFAULT SORT")
        ds_h.setObjectName("SectionHeading")
        self.cfg_default_sort = QComboBox()
        for label, payload in (
            ("Top Picks", ("counsel_score", "desc")),
            ("Highest Rated", ("rating", "desc")),
            ("Most Popular", ("votes", "desc")),
            ("Newest", ("year", "desc")),
            ("Classics", ("year", "asc")),
            ("Shortest", ("runtime", "asc")),
            ("Title (A-Z)", ("title", "asc")),
        ):
            self.cfg_default_sort.addItem(label, payload)
        for i in range(self.cfg_default_sort.count()):
            if self.cfg_default_sort.itemData(i) == (self.settings.default_sort, self.settings.default_order):
                self.cfg_default_sort.setCurrentIndex(i)
                break
        self.cfg_default_sort.currentIndexChanged.connect(self._on_discovery_prefs_changed)
        ds_col.addWidget(ds_h)
        ds_col.addWidget(self.cfg_default_sort)
        lang_sort_row.addLayout(ds_col, 1)
        disc_v.addLayout(lang_sort_row)

        per_row = QHBoxLayout()
        per_lbl = QLabel("Movies loaded per page:")
        per_lbl.setStyleSheet(f"color: {PALETTE['text_secondary']}; background: transparent;")
        self.cfg_per_page = QComboBox()
        for n in (24, 30, 48, 60):
            self.cfg_per_page.addItem(f"{n} movies", n)
        idx_pp = self.cfg_per_page.findData(self.settings.default_result_limit)
        if idx_pp >= 0:
            self.cfg_per_page.setCurrentIndex(idx_pp)
        self.cfg_per_page.currentIndexChanged.connect(self._on_discovery_prefs_changed)
        per_row.addWidget(per_lbl, 1)
        per_row.addWidget(self.cfg_per_page)
        disc_v.addLayout(per_row)

        taste_row = QHBoxLayout()
        taste_row.setSpacing(8)
        edit_taste_btn = QPushButton("Edit Taste Profile")
        edit_taste_btn.setObjectName("SoftButton")
        edit_taste_btn.setIcon(svg_icon("user-check", PALETTE["gold"], 14))
        edit_taste_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        edit_taste_btn.clicked.connect(self._open_taste_editor_from_settings)
        taste_row.addWidget(edit_taste_btn, 1)

        reset_taste_btn = QPushButton("Reset Taste")
        reset_taste_btn.setObjectName("DangerButton")
        reset_taste_btn.setIcon(svg_icon("rotate-ccw", PALETTE["crimson"], 14))
        reset_taste_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        reset_taste_btn.clicked.connect(self._reset_taste_profile)
        taste_row.addWidget(reset_taste_btn)
        disc_v.addLayout(taste_row)
        disc_v.addStretch(1)
        grid.addWidget(disc_card, 0, 1)

        # ---- Card 3: Movie Catalog & Updates ----
        cat_card, cat_v = self._settings_card(
            "Movie Catalog",
            "database",
            "Keep your local movie library fresh and adjust how deep the catalog reaches.",
        )

        tiles_row = QHBoxLayout()
        tiles_row.setSpacing(10)
        t1, self.stat_movies_lbl = self._stat_tile("Titles")
        t2, self.stat_watchlist_lbl = self._stat_tile("Watchlist")
        t3, self.stat_watched_lbl = self._stat_tile("Watched")
        tiles_row.addWidget(t1, 1)
        tiles_row.addWidget(t2, 1)
        tiles_row.addWidget(t3, 1)
        cat_v.addLayout(tiles_row)

        self.data_stats_lbl = QLabel("")
        self.data_stats_lbl.setWordWrap(True)
        self.data_stats_lbl.setStyleSheet(
            f"font-size: 12px; color: {PALETTE['text_muted']}; background: transparent;"
        )
        cat_v.addWidget(self.data_stats_lbl)

        votes_row = QHBoxLayout()
        votes_row.setSpacing(10)
        votes_lbl = QLabel("Minimum votes:")
        votes_lbl.setStyleSheet(f"color: {PALETTE['text_secondary']}; background: transparent;")
        self.sync_votes_spin = QSpinBox()
        self.sync_votes_spin.setRange(500, 100000)
        self.sync_votes_spin.setSingleStep(500)
        self.sync_votes_spin.setValue(self.settings.min_votes_sync)
        self.sync_votes_spin.setToolTip("Lower includes more indie & hidden gems; higher keeps mainstream hits.")
        self.sync_votes_spin.valueChanged.connect(self._on_min_votes_changed)
        votes_row.addWidget(votes_lbl)
        votes_row.addWidget(self.sync_votes_spin)
        votes_row.addStretch(1)

        self.sync_btn = QPushButton("Update Catalog")
        self.sync_btn.setObjectName("PrimaryButton")
        self.sync_btn.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.sync_btn.setIcon(svg_icon("refresh", "#121418", 14))
        self.sync_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.sync_btn.clicked.connect(self._start_imdb_sync)
        votes_row.addWidget(self.sync_btn)
        cat_v.addLayout(votes_row)

        self.include_tv_chk = QCheckBox("Include TV Movies in catalog updates")
        self.include_tv_chk.setChecked(self.settings.include_tv_movies)
        self.include_tv_chk.toggled.connect(self._on_quick_toggle_saved)
        cat_v.addWidget(self.include_tv_chk)

        self.auto_sync_chk = QCheckBox("Automatically download full catalog on first launch")
        self.auto_sync_chk.setChecked(self.settings.auto_sync_on_startup)
        self.auto_sync_chk.toggled.connect(self._on_quick_toggle_saved)
        cat_v.addWidget(self.auto_sync_chk)

        self.sync_progress = QProgressBar()
        self.sync_progress.setObjectName("SyncProgress")
        self.sync_progress.setRange(0, 100)
        self.sync_progress.setValue(0)
        self.sync_progress.setFormat("%p%")
        self.sync_progress.setVisible(False)
        cat_v.addWidget(self.sync_progress)

        self.sync_status_lbl = QLabel("")
        self.sync_status_lbl.setStyleSheet(f"font-size: 12px; color: {PALETTE['gold']}; background: transparent;")
        self.sync_status_lbl.setVisible(False)
        cat_v.addWidget(self.sync_status_lbl)
        cat_v.addStretch(1)
        grid.addWidget(cat_card, 1, 0)

        # ---- Card 4: Posters & Metadata ----
        api_card, api_v = self._settings_card(
            "Posters & Metadata",
            "film",
            "Control automatic poster downloads, cache duration, and optional TMDb key.",
        )

        self.enrichment_chk = QCheckBox("Automatically download movie posters && synopses")
        self.enrichment_chk.setChecked(self.settings.enable_online_enrichment)
        self.enrichment_chk.toggled.connect(self._on_quick_toggle_saved)
        api_v.addWidget(self.enrichment_chk)

        ttl_row = QHBoxLayout()
        ttl_lbl = QLabel("Poster cache duration:")
        ttl_lbl.setStyleSheet(f"color: {PALETTE['text_secondary']}; background: transparent;")
        self.cfg_ttl_combo = QComboBox()
        for label, hrs in (("3 days", 72), ("7 days", 168), ("14 days", 336), ("30 days", 720)):
            self.cfg_ttl_combo.addItem(label, hrs)
        idx_ttl = self.cfg_ttl_combo.findData(self.settings.cache_ttl_hours)
        if idx_ttl >= 0:
            self.cfg_ttl_combo.setCurrentIndex(idx_ttl)
        self.cfg_ttl_combo.currentIndexChanged.connect(self._on_discovery_prefs_changed)
        ttl_row.addWidget(ttl_lbl, 1)
        ttl_row.addWidget(self.cfg_ttl_combo)
        api_v.addLayout(ttl_row)

        tmdb_lbl = QLabel("OPTIONAL TMDB API KEY")
        tmdb_lbl.setObjectName("SectionHeading")
        api_v.addWidget(tmdb_lbl)

        tmdb_row = QHBoxLayout()
        tmdb_row.setSpacing(8)
        self.tmdb_input = QLineEdit(self.settings.tmdb_api_key)
        self.tmdb_input.setEchoMode(QLineEdit.EchoMode.PasswordEchoOnEdit)
        self.tmdb_input.setPlaceholderText("Free key from themoviedb.org/settings/api")
        save_cfg_btn = QPushButton("Save Key")
        save_cfg_btn.setObjectName("SoftButton")
        save_cfg_btn.setIcon(svg_icon("save", PALETTE["text"], 14))
        save_cfg_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        save_cfg_btn.clicked.connect(self._save_settings)
        tmdb_row.addWidget(self.tmdb_input, 1)
        tmdb_row.addWidget(save_cfg_btn)
        api_v.addLayout(tmdb_row)

        prewarm_btn = QPushButton("Pre-fetch Top 120 Posters Now")
        prewarm_btn.setObjectName("SoftButton")
        prewarm_btn.setIcon(svg_icon("download", PALETTE["gold"], 14))
        prewarm_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        prewarm_btn.clicked.connect(self._on_manual_prewarm_posters)
        api_v.addWidget(prewarm_btn)
        api_v.addStretch(1)
        grid.addWidget(api_card, 1, 1)

        # ---- Card 5: Backup & Storage ----
        stor_card, stor_v = self._settings_card(
            "Library Backup & Storage",
            "folder",
            "Export your watchlist, import legacy files, or tidy up cached storage.",
        )

        self.cache_lbl = QLabel("Storage usage: —")
        self.cache_lbl.setWordWrap(True)
        self.cache_lbl.setStyleSheet(
            f"font-size: 12.5px; color: {PALETTE['text_secondary']}; background: transparent;"
        )
        stor_v.addWidget(self.cache_lbl)

        exp_row = QHBoxLayout()
        exp_row.setSpacing(8)
        md_btn = QPushButton("Export Markdown")
        md_btn.setObjectName("SoftButton")
        md_btn.setIcon(svg_icon("download", PALETTE["text_secondary"], 14))
        md_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        md_btn.clicked.connect(lambda: self._on_export_watchlist("md"))
        exp_row.addWidget(md_btn, 1)

        csv_btn = QPushButton("Export CSV")
        csv_btn.setObjectName("SoftButton")
        csv_btn.setIcon(svg_icon("download", PALETTE["text_secondary"], 14))
        csv_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        csv_btn.clicked.connect(lambda: self._on_export_watchlist("csv"))
        exp_row.addWidget(csv_btn, 1)
        stor_v.addLayout(exp_row)

        imp_row = QHBoxLayout()
        imp_row.setSpacing(8)
        imp_btn = QPushButton("Import watchlist.txt")
        imp_btn.setObjectName("SoftButton")
        imp_btn.setIcon(svg_icon("upload", PALETTE["text_secondary"], 14))
        imp_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        imp_btn.clicked.connect(self._on_import_legacy_watchlist)
        imp_row.addWidget(imp_btn, 1)

        folder_btn = QPushButton("Open Data Folder")
        folder_btn.setObjectName("SoftButton")
        folder_btn.setIcon(svg_icon("folder", PALETTE["text_secondary"], 14))
        folder_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        folder_btn.clicked.connect(self._open_data_folder)
        imp_row.addWidget(folder_btn, 1)
        stor_v.addLayout(imp_row)

        clean_row = QHBoxLayout()
        clean_row.setSpacing(8)
        clear_cache_btn = QPushButton("Clear Cache")
        clear_cache_btn.setObjectName("SoftButton")
        clear_cache_btn.setIcon(svg_icon("trash", PALETTE["text_secondary"], 14))
        clear_cache_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        clear_cache_btn.clicked.connect(self._clear_http_cache)
        clean_row.addWidget(clear_cache_btn, 1)

        restore_btn = QPushButton("Restore Hidden")
        restore_btn.setObjectName("SoftButton")
        restore_btn.setIcon(svg_icon("rotate-ccw", PALETTE["text_secondary"], 14))
        restore_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        restore_btn.clicked.connect(self._reset_dismissed)
        clean_row.addWidget(restore_btn, 1)

        clear_hist_btn = QPushButton("Clear History")
        clear_hist_btn.setObjectName("DangerButton")
        clear_hist_btn.setIcon(svg_icon("trash", PALETTE["crimson"], 14))
        clear_hist_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        clear_hist_btn.clicked.connect(self._on_clear_history)
        clean_row.addWidget(clear_hist_btn)
        stor_v.addLayout(clean_row)
        stor_v.addStretch(1)
        grid.addWidget(stor_card, 2, 0)

        # ---- Card 6: Keyboard Shortcuts & About ----
        about_card, about_v = self._settings_card(
            "Shortcuts & About",
            "keyboard",
            "Quick keyboard navigation and app details.",
        )

        for key_txt, desc_txt in (
            ("Ctrl + F", "Jump straight to Search"),
            ("Esc", "Close movie sheet, drawers, or clear search"),
            ("Click Outside", "Dismiss the slide-over movie sheet"),
        ):
            s_row = QHBoxLayout()
            k_badge = QLabel(key_txt)
            k_badge.setFixedWidth(104)
            k_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            k_badge.setStyleSheet(
                f"background: {PALETTE['bg']}; color: {PALETTE['gold']}; "
                f"border: 1px solid {PALETTE['border']}; border-radius: 7px; "
                "padding: 4px 8px; font-size: 11.5px; font-weight: 700;"
            )
            d_lbl = QLabel(desc_txt)
            d_lbl.setWordWrap(True)
            d_lbl.setStyleSheet(f"font-size: 12.5px; color: {PALETTE['text_secondary']}; background: transparent;")
            s_row.addWidget(k_badge)
            s_row.addWidget(d_lbl, 1)
            about_v.addLayout(s_row)

        about_v.addSpacing(8)
        ver_note = QLabel(
            f"Film Counsel v{__version__}\n"
            "A movie recommendation and discovery program."
        )
        ver_note.setWordWrap(True)
        ver_note.setStyleSheet(
            f"font-size: 12px; color: {PALETTE['text_muted']}; line-height: 1.5; background: transparent;"
        )
        about_v.addWidget(ver_note)
        about_v.addStretch(1)
        grid.addWidget(about_card, 2, 1)

        layout.addLayout(grid)
        layout.addStretch(1)
        return page

    def refresh_data_stats(self) -> None:
        stats = self.db.catalog_stats()
        count_c, bytes_c = self.http.cache_stats()
        cache_mb = bytes_c / (1024 * 1024)
        db_file = self.data_dir / "catalog.db"
        db_mb = (db_file.stat().st_size / (1024 * 1024)) if db_file.exists() else 0.0

        self.stat_movies_lbl.setText(f"{stats['total_films']:,}")
        self.stat_watchlist_lbl.setText(f"{stats['watchlist_count']:,}")
        self.stat_watched_lbl.setText(f"{stats['watched_count']:,}")
        self.data_stats_lbl.setText(f"Last catalog update: {stats['last_imdb_sync']}")
        self.cache_lbl.setText(
            f"Catalog DB: {db_mb:.1f} MB  ·  Poster Cache: {cache_mb:.1f} MB ({count_c:,} items)"
        )

    def _on_accent_changed(self, theme_key: str) -> None:
        self.settings.accent_theme = theme_key
        self.settings.save(self.data_dir)
        app = QApplication.instance()
        if isinstance(app, QApplication):
            app.setStyleSheet(build_stylesheet(theme_key))
        # Refresh active nav button tint
        self._switch_page(self.stack.currentIndex())
        self.toast.show_message(f"Theme set to {ACCENT_THEMES[theme_key][0]}")

    def _on_poster_size_changed(self) -> None:
        size_key = str(self.cfg_poster_size.currentData() or "standard")
        self._poster_size = size_key
        self.settings.poster_size = size_key
        self.settings.save(self.data_dir)
        self.refresh_discover(log_session=False)
        self.toast.show_message(f"Poster size: {size_key.title()}")

    def _on_default_view_changed(self) -> None:
        mode = str(self.cfg_view_mode.currentData() or "grid")
        self._view_mode = mode
        self.settings.view_mode = mode
        self.settings.save(self.data_dir)
        self._refresh_view_toggle_icon()
        self.refresh_discover(log_session=False)
        self.toast.show_message(f"Default view: {'Poster Grid' if mode == 'grid' else 'List View'}")

    def _on_quick_toggle_saved(self) -> None:
        self.settings.show_splash = self.cfg_splash_chk.isChecked()
        self.settings.enable_animations = self.cfg_anim_chk.isChecked()
        self.settings.include_tv_movies = self.include_tv_chk.isChecked()
        self.settings.auto_sync_on_startup = self.auto_sync_chk.isChecked()
        self.settings.enable_online_enrichment = self.enrichment_chk.isChecked()
        self.settings.save(self.data_dir)

    def _on_discovery_prefs_changed(self) -> None:
        lang = str(self.cfg_default_lang.currentData() or "")
        sort_by, order = self.cfg_default_sort.currentData() or ("counsel_score", "desc")
        per_page = int(self.cfg_per_page.currentData() or 30)
        ttl_hours = int(self.cfg_ttl_combo.currentData() or 168)

        self.settings.default_language = lang
        self.settings.default_sort = str(sort_by)
        self.settings.default_order = str(order)
        self.settings.default_result_limit = per_page
        self.settings.cache_ttl_hours = ttl_hours
        self.settings.save(self.data_dir)

        self._discover_limit = per_page
        idx_l = self.lang_combo.findData(lang)
        if idx_l >= 0:
            self.lang_combo.blockSignals(True)
            self.lang_combo.setCurrentIndex(idx_l)
            self.lang_combo.blockSignals(False)
        self.refresh_discover(log_session=False)
        self.toast.show_message("Discovery defaults saved")

    def _open_taste_editor_from_settings(self) -> None:
        self._editing_taste = True
        self._switch_page(1)

    def _reset_taste_profile(self) -> None:
        self.settings.set_taste_profile(TasteProfile())
        self.settings.save(self.data_dir)
        self._editing_taste = False
        self.refresh_counsel()
        self.toast.show_message("Taste profile reset")

    def _on_manual_prewarm_posters(self) -> None:
        if not self.settings.enable_online_enrichment:
            self.toast.show_message("Enable automatic poster downloads first")
            return
        self._prewarm_done = True
        self._schedule_catalog_poster_prewarm()
        self.toast.show_message("Downloading top movie posters in background...")

    def _open_data_folder(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.data_dir)))

    def _reset_all_settings(self) -> None:
        fresh = AppSettings()
        fresh.taste_profile = self.settings.taste_profile  # preserve user's taste quiz
        self.settings = fresh
        self.settings.save(self.data_dir)
        self._poster_size = fresh.poster_size
        self._view_mode = fresh.view_mode
        self._discover_limit = fresh.default_result_limit
        self._on_accent_changed("gold")
        self.cfg_poster_size.setCurrentIndex(1)
        self.cfg_view_mode.setCurrentIndex(0)
        self.cfg_splash_chk.setChecked(True)
        self.cfg_anim_chk.setChecked(True)
        self.cfg_default_lang.setCurrentIndex(0)
        self.cfg_default_sort.setCurrentIndex(0)
        self.cfg_per_page.setCurrentIndex(1)
        self.sync_votes_spin.setValue(fresh.min_votes_sync)
        self.include_tv_chk.setChecked(fresh.include_tv_movies)
        self.auto_sync_chk.setChecked(True)
        self.enrichment_chk.setChecked(True)
        self.toast.show_message("Settings restored to defaults")

    def _on_min_votes_changed(self, value: int) -> None:
        self.settings.min_votes_sync = value
        self.settings.save(self.data_dir)
        self.refresh_discover(log_session=False)
        self.refresh_counsel()

    def _start_imdb_sync(self) -> None:
        if self._sync_running:
            return
        self._sync_running = True
        self.settings.min_votes_sync = self.sync_votes_spin.value()
        self.settings.include_tv_movies = self.include_tv_chk.isChecked()
        self.settings.save(self.data_dir)

        self.sync_btn.setEnabled(False)
        self.sync_progress.setFormat("%p%")
        self.sync_progress.setVisible(True)
        self.sync_progress.setValue(4)
        self.sync_status_lbl.setVisible(True)
        self.sync_status_lbl.setText("Updating catalog...")
        self.top_sync_pill.setText("Updating catalog...")
        self.top_sync_pill.setVisible(True)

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
        self.top_sync_pill.setText(f"Updating catalog · {current}%")

    def _on_sync_finished(self, result: SyncResult) -> None:
        self._sync_running = False
        self.sync_btn.setEnabled(True)
        self.sync_progress.setValue(100)
        self.sync_progress.setFormat("Ready")
        self.sync_status_lbl.setVisible(False)
        self.top_sync_pill.setVisible(False)
        self.refresh_data_stats()
        self.refresh_discover(log_session=False)
        self.refresh_counsel()
        self.toast.show_message("Ready")

    def _on_sync_failed(self, error_msg: str) -> None:
        self._sync_running = False
        self.sync_btn.setEnabled(True)
        self.top_sync_pill.setVisible(False)
        self.sync_status_lbl.setText(f"Update paused: {error_msg}")

    def _save_settings(self) -> None:
        self.settings.enable_online_enrichment = self.enrichment_chk.isChecked()
        self.settings.tmdb_api_key = self.tmdb_input.text().strip()
        self.settings.min_votes_sync = self.sync_votes_spin.value()
        self.settings.include_tv_movies = self.include_tv_chk.isChecked()
        self.settings.save(self.data_dir)
        self.enricher.set_tmdb_key(self.settings.tmdb_api_key)
        self.toast.show_message("Settings saved")

    def _clear_http_cache(self) -> None:
        removed = self.http.clear_cache()
        self._poster_cache.clear()
        self.refresh_data_stats()
        self.toast.show_message(f"Cleared {removed} cached items")

    def _reset_dismissed(self) -> None:
        self.db.clear_dismissed()
        self.refresh_counsel()
        self.toast.show_message("Hidden movies restored")

    # ------------------------------------------------------------------
    # Shared Gallery, Background Poster Loading, Detail Sheet & Watchlist
    # ------------------------------------------------------------------
    def _populate_film_grid(
        self,
        grid: QGridLayout,
        films: list[Film],
        *,
        show_reason: bool,
        use_poster_grid: bool = True,
        show_load_more: bool = False,
        load_more_cb=None,
        load_more_label: str = "Load More Movies",
        empty_message: str = "No movies matched those filters.",
        animate: bool = True,
    ) -> None:
        self._clear_layout(grid)
        self._prune_dead_card_refs()

        self._grid_columns = self._compute_poster_columns()
        columns = self._grid_columns if use_poster_grid else 1
        for col in range(8):
            grid.setColumnStretch(col, 1 if col < columns else 0)

        host = grid.parentWidget()

        if not films:
            empty = QLabel(empty_message)
            empty.setWordWrap(True)
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setStyleSheet(
                f"color: {PALETTE['text_muted']}; font-size: 14px; padding: 64px 20px; background: transparent;"
            )
            grid.addWidget(empty, 0, 0, 1, columns)
            if animate and self.settings.enable_animations and host is not None and host.isVisible():
                animate_grid_refresh(host, duration_ms=200, rise_px=10)
            return

        wl_map = self.db.get_watchlist_map()
        missing_covers: list[Film] = []

        for idx, film in enumerate(films):
            entry = wl_map.get(film.imdb_id)
            if use_poster_grid:
                card = CinemaTile(
                    film,
                    in_watchlist=entry is not None,
                    status=entry.status if entry else "",
                    show_reason=show_reason,
                    poster_size=self._poster_size,
                )
            else:
                card = FilmRow(
                    film,
                    in_watchlist=entry is not None,
                    status=entry.status if entry else "",
                    show_reason=show_reason,
                )
            card.clicked.connect(self._open_film_detail)
            card.watchlist_toggled.connect(self._quick_toggle_watchlist)
            align = Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter if use_poster_grid else Qt.AlignmentFlag.AlignTop
            grid.addWidget(card, idx // columns, idx % columns, align)

            self._active_cards.setdefault(film.imdb_id, []).append(card)

            if film.imdb_id in self._poster_cache:
                self._poster_cache.move_to_end(film.imdb_id)
                card.set_poster_image(self._poster_cache[film.imdb_id], animate=False)
            elif film.poster_url:
                self._queue_poster_fetch(film.imdb_id, film.poster_url)
            elif (
                self.settings.enable_online_enrichment
                and film.imdb_id not in self._enrich_attempted
                and film.imdb_id not in self._enrich_inflight
            ):
                missing_covers.append(film)

        next_row = (len(films) + columns - 1) // columns
        if show_load_more:
            more_wrap = QHBoxLayout()
            more_wrap.addStretch(1)
            more_btn = QPushButton(load_more_label)
            more_btn.setObjectName("SoftButton")
            more_btn.setFixedHeight(38)
            more_btn.setMinimumWidth(200)
            more_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            more_btn.clicked.connect(load_more_cb or self._load_more_discover)
            more_wrap.addWidget(more_btn)
            more_wrap.addStretch(1)
            more_host = QWidget()
            more_host.setLayout(more_wrap)
            grid.addWidget(more_host, next_row, 0, 1, columns)
            next_row += 1

        grid.setRowStretch(next_row, 1)

        if animate and self.settings.enable_animations and host is not None and host.isVisible():
            animate_grid_refresh(host, duration_ms=210, rise_px=12)

        if missing_covers:
            self._queue_background_enrichment(missing_covers, replace_pending=True)

    def _open_film_detail(self, film: Film, *, reset_history: bool = True) -> None:
        fresh = self.db.get_film(film.imdb_id) or film
        entry = self.db.get_watchlist_map().get(fresh.imdb_id)
        self.detail_sheet.open_film(fresh, entry, animate=True, reset_history=reset_history)

        if fresh.imdb_id in self._poster_cache:
            self.detail_sheet.set_poster_image(fresh.imdb_id, self._poster_cache[fresh.imdb_id], animate=False)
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

        if (
            not self._enrich_queue
            and not self._enrich_inflight
            and not self._prewarm_done
            and self.settings.enable_online_enrichment
        ):
            self._prewarm_done = True
            self._schedule_catalog_poster_prewarm()

    def _schedule_catalog_poster_prewarm(self) -> None:
        top_missing = [
            f
            for f in self.db.all_films(limit=250)
            if not f.poster_url and f.imdb_id not in self._enrich_attempted
        ]
        if top_missing:
            self._queue_background_enrichment(top_missing[:120], cover_only=True)

    def _on_film_enriched(self, updated: Film) -> None:
        self._enrich_inflight.discard(updated.imdb_id)
        self.detail_sheet.update_film_enrichment(updated)
        if updated.poster_url:
            if updated.imdb_id in self._poster_cache:
                self.detail_sheet.set_poster_image(updated.imdb_id, self._poster_cache[updated.imdb_id])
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
        self._poster_cache.move_to_end(imdb_id)
        while len(self._poster_cache) > self._poster_cache_max:
            self._poster_cache.popitem(last=False)
        self._prune_dead_card_refs()
        for card in self._active_cards.get(imdb_id, []):
            card.set_poster_image(image)
        self.detail_sheet.set_poster_image(imdb_id, image)

    def _quick_toggle_watchlist(self, film: Film) -> None:
        wl_map = self.db.get_watchlist_map()
        if film.imdb_id in wl_map:
            self.db.remove_from_watchlist(film.imdb_id)
            in_wl, status = False, ""
            self.toast.show_message(f"Removed \"{film.title}\"")
        else:
            self.db.add_to_watchlist(film, status="to_watch")
            in_wl, status = True, "to_watch"
            self.toast.show_message(f"Saved \"{film.title}\" to Watchlist")

        self._sync_card_watchlist_badges(film.imdb_id, in_wl, status)
        self.detail_sheet.refresh_entry(film, self.db.get_watchlist_map().get(film.imdb_id))
        if film.imdb_id in self._poster_cache:
            self.detail_sheet.set_poster_image(film.imdb_id, self._poster_cache[film.imdb_id], animate=False)
        self.refresh_data_stats()

    def _on_watchlist_save(self, film: Film, status: str, rating: int | None, notes: str) -> None:
        self.db.add_to_watchlist(film, status=status, user_rating=rating, notes=notes)
        self._sync_card_watchlist_badges(film.imdb_id, True, status)
        self.detail_sheet.refresh_entry(film, self.db.get_watchlist_map().get(film.imdb_id))
        if film.imdb_id in self._poster_cache:
            self.detail_sheet.set_poster_image(film.imdb_id, self._poster_cache[film.imdb_id], animate=False)
        self.refresh_data_stats()
        if self.stack.currentIndex() == 2:
            self.refresh_watchlist()

    def _on_watchlist_remove(self, imdb_id: str) -> None:
        self.db.remove_from_watchlist(imdb_id)
        self._sync_card_watchlist_badges(imdb_id, False, "")
        film = self.db.get_film(imdb_id)
        if film:
            self.detail_sheet.refresh_entry(film, None)
            if imdb_id in self._poster_cache:
                self.detail_sheet.set_poster_image(imdb_id, self._poster_cache[imdb_id], animate=False)
        self.refresh_data_stats()
        if self.stack.currentIndex() == 2:
            self.refresh_watchlist()

    def _on_dismiss_film(self, film: Film) -> None:
        self.db.dismiss_film(film.imdb_id)
        self.refresh_counsel()
        self.toast.show_message(f"Hid \"{film.title}\" from For You")

    def _sync_card_watchlist_badges(self, imdb_id: str, in_wl: bool, status: str) -> None:
        self._prune_dead_card_refs()
        for card in self._active_cards.get(imdb_id, []):
            card.set_watchlist_state(in_wl, status)

    def _prune_dead_card_refs(self) -> None:
        from shiboken6 import isValid

        cleaned: dict[str, list[CinemaTile | FilmRow]] = {}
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
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()
