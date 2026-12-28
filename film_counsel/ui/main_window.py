"""Main desktop window for Film Counsel."""

from __future__ import annotations

from collections import deque
from pathlib import Path

from PySide6.QtCore import Qt, QThreadPool, QTimer
from PySide6.QtGui import QCursor, QIcon, QImage, QPixmap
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
    QStackedWidget,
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
from film_counsel.models import COUNSEL_PRESETS, Film, FilterQuery
from film_counsel.net import SafeHttpClient
from film_counsel.providers.enrichment import FilmEnricher
from film_counsel.providers.imdb_datasets import SyncResult
from film_counsel.recommender import CounselEngine
from film_counsel.ui.theme import PALETTE
from film_counsel.ui.widgets import DetailInspector, FilmCard, GenrePillBar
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
        self.pool.setMaxThreadCount(4)

        self._poster_cache: dict[str, QImage] = {}
        self._poster_inflight: set[str] = set()
        self._enrich_queue: deque[tuple[Film, bool]] = deque()
        self._enrich_inflight: set[str] = set()
        self._enrich_attempted: set[str] = set()
        self._max_bg_enrich_concurrency = 2
        self._active_cards: dict[str, list[FilmCard]] = {}
        self._selected_imdb_id: str | None = None
        self._last_discover_films: list[Film] = []
        self._current_preset_key = "for_you"
        self._watchlist_filter = "all"
        self._sync_running = False

        self.setWindowTitle(f"{__app_name__}")
        self.resize(1380, 860)
        self.setMinimumSize(1080, 680)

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

        # Pre-select top film so the right dossier opens alive and informative
        if self._last_discover_films:
            self._select_film(self._last_discover_films[0])

    # ------------------------------------------------------------------
    # Root Layout Construction
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        root.addWidget(self._build_nav_rail())

        self.stack = QStackedWidget()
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
        rail.setFixedWidth(214)

        layout = QVBoxLayout(rail)
        layout.setContentsMargins(16, 20, 16, 18)
        layout.setSpacing(6)

        # Brand lockup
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

        layout.addSpacing(20)

        sec_lbl = QLabel("LIBRARY")
        sec_lbl.setObjectName("SectionHeading")
        layout.addWidget(sec_lbl)
        layout.addSpacing(4)

        nav_items = [
            ("Discover", 0),
            ("Counsel Picks", 1),
            ("Watchlist", 2),
            ("History", 3),
            ("Data && Sync", 4),
        ]
        self._nav_buttons: list[QPushButton] = []
        for label, idx in nav_items:
            btn = QPushButton(label)
            btn.setObjectName("NavButton")
            btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            btn.clicked.connect(lambda _=False, page=idx: self._switch_page(page))
            self._nav_buttons.append(btn)
            layout.addWidget(btn)

        layout.addStretch(1)

        # Bottom subtle status card
        status_card = QFrame()
        status_card.setObjectName("PanelBox")
        sc_layout = QVBoxLayout(status_card)
        sc_layout.setContentsMargins(12, 10, 12, 10)
        sc_layout.setSpacing(4)

        mode_lbl = QLabel("ZERO-SCRAPING MODE")
        mode_lbl.setStyleSheet(
            f"font-size: 9.5px; font-weight: 700; color: {PALETTE['sage']}; "
            f"letter-spacing: 1.1px; background: transparent;"
        )
        self.rail_count_lbl = QLabel("Loading catalog...")
        self.rail_count_lbl.setStyleSheet(
            f"font-size: 12px; color: {PALETTE['text']}; font-weight: 600; background: transparent;"
        )
        ver_lbl = QLabel(f"Film Counsel v{__version__}")
        ver_lbl.setStyleSheet(
            f"font-size: 10.5px; color: {PALETTE['text_muted']}; background: transparent;"
        )
        sc_layout.addWidget(mode_lbl)
        sc_layout.addWidget(self.rail_count_lbl)
        sc_layout.addWidget(ver_lbl)
        layout.addWidget(status_card)

        return rail

    def _switch_page(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        for i, btn in enumerate(self._nav_buttons):
            btn.setProperty("active", i == index)
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        if index == 2:
            self.refresh_watchlist()
        elif index == 3:
            self.refresh_history()
        elif index == 4:
            self.refresh_data_stats()

    # ------------------------------------------------------------------
    # Page 0: Discover
    # ------------------------------------------------------------------
    def _build_discover_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 20, 24, 16)
        layout.setSpacing(12)

        # Header
        header_row = QHBoxLayout()
        h_col = QVBoxLayout()
        h_col.setSpacing(2)
        title = QLabel("Discover")
        title.setObjectName("PageTitle")
        sub = QLabel("Browse your local cinema index across all 26 genres with instant sorting and filtering.")
        sub.setObjectName("PageSubtitle")
        h_col.addWidget(title)
        h_col.addWidget(sub)
        header_row.addLayout(h_col, 1)

        self.surprise_btn = QPushButton("Surprise Me")
        self.surprise_btn.setObjectName("PrimaryButton")
        self.surprise_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.surprise_btn.clicked.connect(self._on_surprise_me)
        header_row.addWidget(self.surprise_btn)

        export_btn = QPushButton("Export JSON")
        export_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        export_btn.clicked.connect(self._on_export_discover_json)
        header_row.addWidget(export_btn)
        layout.addLayout(header_row)

        # Search & Filter controls bar
        filter_box = QFrame()
        filter_box.setObjectName("PanelBox")
        fb_layout = QVBoxLayout(filter_box)
        fb_layout.setContentsMargins(12, 12, 12, 12)
        fb_layout.setSpacing(10)

        # Row 1: Full-width search input
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search by film title, director, or synopsis...")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(lambda _: self._search_timer.start())
        fb_layout.addWidget(self.search_input)

        # Row 2: Spacious filter & sort dropdowns
        top_controls = QHBoxLayout()
        top_controls.setSpacing(8)

        self.sort_combo = QComboBox()
        for key, label in SORT_OPTIONS:
            self.sort_combo.addItem(label, key)
        self.sort_combo.setToolTip(
            "Counsel Score uses IMDb's Bayesian weighted rating formula to balance raw rating with vote confidence."
        )
        self.sort_combo.currentIndexChanged.connect(lambda _: self.refresh_discover())
        top_controls.addWidget(self.sort_combo, 2)

        self.order_combo = QComboBox()
        self.order_combo.addItem("Descending", "desc")
        self.order_combo.addItem("Ascending", "asc")
        self.order_combo.currentIndexChanged.connect(lambda _: self.refresh_discover())
        top_controls.addWidget(self.order_combo, 1)

        self.min_rating_combo = QComboBox()
        for label, val in (
            ("Min ★: Any", 0.0),
            ("Min ★ 6.0+", 6.0),
            ("Min ★ 6.5+", 6.5),
            ("Min ★ 7.0+", 7.0),
            ("Min ★ 7.5+", 7.5),
            ("Min ★ 8.0+", 8.0),
            ("Min ★ 8.5+", 8.5),
            ("Min ★ 9.0+", 9.0),
        ):
            self.min_rating_combo.addItem(label, val)
        self.min_rating_combo.currentIndexChanged.connect(lambda _: self.refresh_discover())
        top_controls.addWidget(self.min_rating_combo, 1)

        self.max_runtime_combo = QComboBox()
        for label, mins in (
            ("Length: Any", 0),
            ("≤ 90 min (1h 30m)", 90),
            ("≤ 105 min (1h 45m)", 105),
            ("≤ 120 min (2h)", 120),
            ("≤ 150 min (2h 30m)", 150),
            ("≤ 180 min (3h)", 180),
            ("≤ 210 min (3h 30m)", 210),
        ):
            self.max_runtime_combo.addItem(label, mins)
        self.max_runtime_combo.currentIndexChanged.connect(lambda _: self.refresh_discover())
        top_controls.addWidget(self.max_runtime_combo, 2)

        self.limit_combo = QComboBox()
        for lim in (20, 36, 60, 100):
            self.limit_combo.addItem(f"Top {lim}", lim)
        self.limit_combo.setCurrentIndex(1)
        self.limit_combo.currentIndexChanged.connect(lambda _: self.refresh_discover())
        top_controls.addWidget(self.limit_combo, 1)
        fb_layout.addLayout(top_controls)

        # Collapsible Genres Header + Bar
        g_header = QHBoxLayout()
        self.genre_toggle_btn = QPushButton("Genres (All 26)")
        self.genre_toggle_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.genre_toggle_btn.clicked.connect(self._toggle_genres_panel)
        g_header.addWidget(self.genre_toggle_btn)

        self.match_all_chk = QCheckBox("Match all selected genres")
        self.match_all_chk.setChecked(True)
        self.match_all_chk.toggled.connect(lambda _: self.refresh_discover())
        g_header.addWidget(self.match_all_chk)

        g_header.addStretch(1)

        clear_btn = QPushButton("Reset Filters")
        clear_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        clear_btn.clicked.connect(self._reset_discover_filters)
        g_header.addWidget(clear_btn)
        fb_layout.addLayout(g_header)

        self.genre_bar = GenrePillBar()
        self.genre_bar.selection_changed.connect(self._on_genres_changed)
        fb_layout.addWidget(self.genre_bar)
        layout.addWidget(filter_box)

        # Result summary row
        summary_row = QHBoxLayout()
        self.discover_summary_lbl = QLabel("Showing results")
        self.discover_summary_lbl.setStyleSheet(
            f"font-size: 12px; color: {PALETTE['text_secondary']}; background: transparent;"
        )
        summary_row.addWidget(self.discover_summary_lbl, 1)

        save_session_btn = QPushButton("Log to History")
        save_session_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        save_session_btn.clicked.connect(self._log_current_discover_session)
        summary_row.addWidget(save_session_btn)
        layout.addLayout(summary_row)

        # Scrollable cards grid
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.discover_grid_host = QWidget()
        self.discover_grid = QGridLayout(self.discover_grid_host)
        self.discover_grid.setContentsMargins(0, 0, 8, 12)
        self.discover_grid.setHorizontalSpacing(10)
        self.discover_grid.setVerticalSpacing(10)
        scroll.setWidget(self.discover_grid_host)
        layout.addWidget(scroll, 1)

        return page

    def _toggle_genres_panel(self) -> None:
        self.genre_bar.setVisible(not self.genre_bar.isVisible())

    def _on_genres_changed(self) -> None:
        selected = self.genre_bar.selected_genres()
        if selected:
            self.genre_toggle_btn.setText(f"Genres ({len(selected)} selected)")
        else:
            self.genre_toggle_btn.setText("Genres (All 26)")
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
        self.discover_summary_lbl.setText(f"Surprise selection: {genre}")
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
            f"{len(films)} films  ·  {genre_desc}  ·  Sorted by {self.sort_combo.currentText()}"
        )
        self._populate_film_grid(self.discover_grid, films, show_reason=False, columns=1)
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
        self.discover_summary_lbl.setText(f"Saved '{summary}' ({len(self._last_discover_films)} films) to History.")

    def _on_export_discover_json(self) -> None:
        if not self._last_discover_films:
            return
        out, _ = QFileDialog.getSaveFileName(
            self, "Export Discovery Results", "film_counsel_results.json", "JSON Files (*.json)"
        )
        if out:
            export_films_json(self._last_discover_films, Path(out))
            QMessageBox.information(self, "Export Complete", f"Exported {len(self._last_discover_films)} films to:\n{out}")

    # ------------------------------------------------------------------
    # Page 1: Counsel Picks
    # ------------------------------------------------------------------
    def _build_counsel_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 20, 24, 16)
        layout.setSpacing(14)

        header = QHBoxLayout()
        h_col = QVBoxLayout()
        h_col.setSpacing(2)
        title = QLabel("Counsel Picks")
        title.setObjectName("PageTitle")
        self.counsel_tagline = QLabel(COUNSEL_PRESETS[0].tagline)
        self.counsel_tagline.setObjectName("PageSubtitle")
        h_col.addWidget(title)
        h_col.addWidget(self.counsel_tagline)
        header.addLayout(h_col, 1)

        self.counsel_genre_combo = QComboBox()
        self.counsel_genre_combo.addItem("Any Genre", "")
        for g in ALL_GENRES:
            self.counsel_genre_combo.addItem(g, g)
        self.counsel_genre_combo.currentIndexChanged.connect(lambda _: self.refresh_counsel())
        header.addWidget(self.counsel_genre_combo)

        shuffle_btn = QPushButton("Fresh Picks")
        shuffle_btn.setObjectName("PrimaryButton")
        shuffle_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        shuffle_btn.clicked.connect(lambda: self.refresh_counsel(shuffle=True))
        header.addWidget(shuffle_btn)
        layout.addLayout(header)

        # Curated 6-preset selector strip
        preset_grid = QGridLayout()
        preset_grid.setSpacing(8)
        self._preset_group = QButtonGroup(self)
        self._preset_group.setExclusive(True)
        for idx, preset in enumerate(COUNSEL_PRESETS):
            btn = QPushButton(f"{preset.name}")
            btn.setObjectName("PresetCard")
            btn.setCheckable(True)
            btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            if idx == 0:
                btn.setChecked(True)
            btn.clicked.connect(lambda _=False, key=preset.key: self._select_preset(key))
            self._preset_group.addButton(btn)
            preset_grid.addWidget(btn, idx // 3, idx % 3)
        layout.addLayout(preset_grid)

        self.counsel_banner = QLabel("")
        self.counsel_banner.setStyleSheet(
            f"font-size: 12px; color: {PALETTE['gold']}; background: transparent;"
        )
        self.counsel_banner.setVisible(False)
        layout.addWidget(self.counsel_banner)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.counsel_grid_host = QWidget()
        self.counsel_grid = QGridLayout(self.counsel_grid_host)
        self.counsel_grid.setContentsMargins(0, 0, 8, 12)
        self.counsel_grid.setHorizontalSpacing(10)
        self.counsel_grid.setVerticalSpacing(10)
        scroll.setWidget(self.counsel_grid_host)
        layout.addWidget(scroll, 1)

        return page

    def _select_preset(self, preset_key: str) -> None:
        self._current_preset_key = preset_key
        preset = next((p for p in COUNSEL_PRESETS if p.key == preset_key), COUNSEL_PRESETS[0])
        self.counsel_tagline.setText(preset.tagline)
        self.counsel_banner.setVisible(False)
        self.refresh_counsel(shuffle=False)

    def refresh_counsel(self, shuffle: bool = False) -> None:
        selected_genre = str(self.counsel_genre_combo.currentData() or "")
        genres = (selected_genre,) if selected_genre else ()
        picks = self.engine.recommend(
            preset_key=self._current_preset_key,
            genres=genres,
            count=12,
            shuffle_variety=shuffle,
        )
        self._populate_film_grid(self.counsel_grid, picks, show_reason=True, columns=1)

    def _on_find_similar(self, seed_film: Film) -> None:
        similar = self.engine.find_similar(seed_film, count=10)
        self._switch_page(1)
        self.counsel_banner.setText(
            f"Showing {len(similar)} films similar to \"{seed_film.title}\" ({seed_film.year or '—'})"
        )
        self.counsel_banner.setVisible(True)
        self._populate_film_grid(self.counsel_grid, similar, show_reason=True, columns=1)

    # ------------------------------------------------------------------
    # Page 2: Watchlist
    # ------------------------------------------------------------------
    def _build_watchlist_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 20, 24, 16)
        layout.setSpacing(12)

        header = QHBoxLayout()
        h_col = QVBoxLayout()
        h_col.setSpacing(2)
        title = QLabel("Watchlist")
        title.setObjectName("PageTitle")
        self.watchlist_sub = QLabel("Track films to watch, mark completed viewings, and teach Counsel your taste.")
        self.watchlist_sub.setObjectName("PageSubtitle")
        h_col.addWidget(title)
        h_col.addWidget(self.watchlist_sub)
        header.addLayout(h_col, 1)

        import_btn = QPushButton("Import watchlist.txt")
        import_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        import_btn.clicked.connect(self._on_import_legacy_watchlist)
        header.addWidget(import_btn)

        md_btn = QPushButton("Export Markdown")
        md_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        md_btn.clicked.connect(lambda: self._on_export_watchlist("md"))
        header.addWidget(md_btn)

        csv_btn = QPushButton("Export CSV")
        csv_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        csv_btn.clicked.connect(lambda: self._on_export_watchlist("csv"))
        header.addWidget(csv_btn)
        layout.addLayout(header)

        # Status filter pills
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
        self.watchlist_grid.setContentsMargins(0, 0, 8, 12)
        self.watchlist_grid.setHorizontalSpacing(10)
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
            f"{len(entries)} film{'s' if len(entries) != 1 else ''} in this view  ·  "
            "Your ratings directly personalize Counsel Picks."
        )
        films: list[Film] = []
        for entry in entries:
            f = entry.film
            if entry.user_rating:
                f.match_reason = f"Your rating: {'★' * entry.user_rating} ({entry.user_rating}/5)"
            elif entry.notes:
                f.match_reason = entry.notes[:72]
            else:
                f.match_reason = "Watched" if entry.status == "watched" else "Queued to watch"
            films.append(f)
        self._populate_film_grid(
            self.watchlist_grid,
            films,
            show_reason=True,
            columns=1,
            empty_message="Your watchlist is empty. Click '+ List' on any film to start curating.",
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
        layout.setContentsMargins(24, 20, 24, 16)
        layout.setSpacing(12)

        header = QHBoxLayout()
        h_col = QVBoxLayout()
        h_col.setSpacing(2)
        title = QLabel("Session History")
        title.setObjectName("PageTitle")
        sub = QLabel("Reopen past discovery sessions without cluttering your workspace with text files.")
        sub.setObjectName("PageSubtitle")
        h_col.addWidget(title)
        h_col.addWidget(sub)
        header.addLayout(h_col, 1)

        clear_btn = QPushButton("Clear History")
        clear_btn.setObjectName("DangerButton")
        clear_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        clear_btn.clicked.connect(self._on_clear_history)
        header.addWidget(clear_btn)
        layout.addLayout(header)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self.history_host = QWidget()
        self.history_list = QVBoxLayout(self.history_host)
        self.history_list.setContentsMargins(0, 0, 8, 12)
        self.history_list.setSpacing(8)
        scroll.setWidget(self.history_host)
        layout.addWidget(scroll, 1)

        return page

    def refresh_history(self) -> None:
        self._clear_layout(self.history_list)
        entries = self.db.get_history(limit=50)
        if not entries:
            lbl = QLabel("No saved discovery sessions yet. Click 'Log to History' or 'Surprise Me' in Discover.")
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
                f"{entry.created_at} UTC  ·  {entry.result_count} results  ·  sorted by {entry.sort_by} ({entry.order})"
            )
            meta.setStyleSheet(f"font-size: 11.5px; color: {PALETTE['text_muted']}; background: transparent;")
            tops = QLabel("Top titles: " + ", ".join(entry.top_titles)) if entry.top_titles else QLabel("")
            tops.setStyleSheet(f"font-size: 12px; color: {PALETTE['text_secondary']}; background: transparent;")
            left.addWidget(head)
            left.addWidget(meta)
            if entry.top_titles:
                left.addWidget(tops)
            row.addLayout(left, 1)

            reopen = QPushButton("Reopen")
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
    # Page 4: Data & Sync (Zero-Scraping Architecture Control Center)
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
        layout.setSpacing(16)
        scroll.setWidget(body)

        title = QLabel("Data & Sync")
        title.setObjectName("PageTitle")
        sub = QLabel(
            "Film Counsel replaces brittle HTML scraping with official IMDb non-commercial datasets, "
            "cached official APIs, rate limiting, and circuit breakers so you never get blocked."
        )
        sub.setWordWrap(True)
        sub.setObjectName("PageSubtitle")
        layout.addWidget(title)
        layout.addWidget(sub)

        # Local Catalog Status Card
        stats_box = QFrame()
        stats_box.setObjectName("PanelBox")
        sb_layout = QVBoxLayout(stats_box)
        sb_layout.setContentsMargins(16, 14, 16, 14)
        sb_layout.setSpacing(6)
        h1 = QLabel("LOCAL CATALOG STATUS")
        h1.setObjectName("SectionHeading")
        sb_layout.addWidget(h1)

        self.data_stats_lbl = QLabel()
        self.data_stats_lbl.setWordWrap(True)
        self.data_stats_lbl.setStyleSheet(
            f"font-size: 13px; color: {PALETTE['text']}; line-height: 1.5; background: transparent;"
        )
        sb_layout.addWidget(self.data_stats_lbl)
        layout.addWidget(stats_box)

        # Official IMDb Non-Commercial Dataset Sync Card
        sync_box = QFrame()
        sync_box.setObjectName("PanelBox")
        sy_layout = QVBoxLayout(sync_box)
        sy_layout.setContentsMargins(16, 14, 16, 14)
        sy_layout.setSpacing(10)

        h2 = QLabel("OFFICIAL IMDB NON-COMMERCIAL DATASET SYNC")
        h2.setObjectName("SectionHeading")
        sy_layout.addWidget(h2)

        desc2 = QLabel(
            "Stream official daily snapshots directly from datasets.imdbws.com into your local SQLite database. "
            "Once synced, browsing 25,000+ feature films takes milliseconds and makes zero requests to imdb.com."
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

        self.sync_btn = QPushButton("Sync Official IMDb Dataset")
        self.sync_btn.setObjectName("PrimaryButton")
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

        # Official Enrichment & TMDb Key Card
        api_box = QFrame()
        api_box.setObjectName("PanelBox")
        ap_layout = QVBoxLayout(api_box)
        ap_layout.setContentsMargins(16, 14, 16, 14)
        ap_layout.setSpacing(10)

        h3 = QLabel("ONLINE ENRICHMENT & OPTIONAL TMDB API")
        h3.setObjectName("SectionHeading")
        ap_layout.addWidget(h3)

        self.enrichment_chk = QCheckBox("Enable polite on-demand poster && synopsis enrichment")
        self.enrichment_chk.setChecked(self.settings.enable_online_enrichment)
        ap_layout.addWidget(self.enrichment_chk)

        enrich_note = QLabel(
            "Uses official public JSON APIs (Apple iTunes Search API, Wikipedia REST API, and optional TMDb API v3) "
            "with persistent local caching and strict per-host rate limits."
        )
        enrich_note.setWordWrap(True)
        enrich_note.setStyleSheet(f"font-size: 12px; color: {PALETTE['text_muted']}; background: transparent;")
        ap_layout.addWidget(enrich_note)

        tmdb_row = QHBoxLayout()
        tmdb_lbl = QLabel("TMDb API Key (optional):")
        tmdb_lbl.setStyleSheet("background: transparent;")
        self.tmdb_input = QLineEdit(self.settings.tmdb_api_key)
        self.tmdb_input.setEchoMode(QLineEdit.EchoMode.PasswordEchoOnEdit)
        self.tmdb_input.setPlaceholderText("Optional free v3 key from themoviedb.org/settings/api")
        save_cfg_btn = QPushButton("Save Settings")
        save_cfg_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        save_cfg_btn.clicked.connect(self._save_settings)
        tmdb_row.addWidget(tmdb_lbl)
        tmdb_row.addWidget(self.tmdb_input, 1)
        tmdb_row.addWidget(save_cfg_btn)
        ap_layout.addLayout(tmdb_row)
        layout.addWidget(api_box)

        # Maintenance Card
        maint_box = QFrame()
        maint_box.setObjectName("PanelBox")
        m_layout = QHBoxLayout(maint_box)
        m_layout.setContentsMargins(16, 14, 16, 14)
        m_layout.setSpacing(10)

        self.cache_lbl = QLabel("HTTP Cache: —")
        self.cache_lbl.setStyleSheet(f"color: {PALETTE['text_secondary']}; background: transparent;")
        m_layout.addWidget(self.cache_lbl, 1)

        clear_cache_btn = QPushButton("Clear HTTP Cache")
        clear_cache_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        clear_cache_btn.clicked.connect(self._clear_http_cache)
        m_layout.addWidget(clear_cache_btn)

        reset_dismiss_btn = QPushButton("Restore Hidden Picks")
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
        self.rail_count_lbl.setText(f"{stats['total_films']:,} films indexed")
        self.data_stats_lbl.setText(
            f"Indexed Feature Films: {stats['total_films']:,}\n"
            f"Enriched with Synopsis / Poster: {stats['enriched_films']:,}\n"
            f"Watchlist Entries: {stats['watchlist_count']} ({stats['watched_count']} watched)\n"
            f"Last Official IMDb Sync: {stats['last_imdb_sync']}"
        )
        self.cache_lbl.setText(f"SQLite HTTP Cache: {count_c} cached responses ({mb:.2f} MB)")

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
        self.sync_status_lbl.setText("Connecting to datasets.imdbws.com...")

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

    def _on_sync_finished(self, result: SyncResult) -> None:
        self._sync_running = False
        self.sync_btn.setEnabled(True)
        self.sync_progress.setValue(100)
        self.sync_status_lbl.setText(
            f"Complete — indexed {result.films_indexed:,} official feature films locally."
        )
        self.refresh_data_stats()
        self.refresh_discover(log_session=False)
        self.refresh_counsel()

    def _on_sync_failed(self, error_msg: str) -> None:
        self._sync_running = False
        self.sync_btn.setEnabled(True)
        self.sync_status_lbl.setText(f"Sync paused: {error_msg}")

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
        QMessageBox.information(self, "Hidden Picks Restored", "All hidden films are eligible for Counsel Picks again.")

    # ------------------------------------------------------------------
    # Shared Card Grid, Selection, Enrichment & Watchlist Synchronization
    # ------------------------------------------------------------------
    def _populate_film_grid(
        self,
        grid: QGridLayout,
        films: list[Film],
        *,
        show_reason: bool,
        columns: int = 2,
        empty_message: str = "No films matched your current filters. Try widening your genres or rating floor.",
    ) -> None:
        # Remove previously registered cards belonging to this layout
        self._clear_layout(grid)
        self._prune_dead_card_refs()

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
        for idx, film in enumerate(films):
            entry = wl_map.get(film.imdb_id)
            card = FilmCard(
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
                card.set_poster_image(self._poster_cache[film.imdb_id])
            elif film.poster_url:
                self._queue_poster_fetch(film.imdb_id, film.poster_url)
            elif (
                self.settings.enable_online_enrichment
                and film.imdb_id not in self._enrich_attempted
                and film.imdb_id not in self._enrich_inflight
            ):
                missing_covers.append(film)

        grid.setRowStretch((len(films) // columns) + 1, 1)

        # Politely pre-fetch visible covers in background (cached in SQLite so each film is fetched once)
        if missing_covers:
            self._queue_background_enrichment(missing_covers[:24])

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
            self.inspector.set_poster_image(fresh.imdb_id, self._poster_cache[fresh.imdb_id])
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
    ) -> None:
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

    def _on_poster_loaded(self, imdb_id: str, image: QImage) -> None:
        self._poster_inflight.discard(imdb_id)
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
            self.inspector.show_film(film, self.db.get_watchlist_map().get(film.imdb_id))
            if film.imdb_id in self._poster_cache:
                self.inspector.set_poster_image(film.imdb_id, self._poster_cache[film.imdb_id])
        self.refresh_data_stats()

    def _on_watchlist_save(self, film: Film, status: str, rating: int | None, notes: str) -> None:
        self.db.add_to_watchlist(film, status=status, user_rating=rating, notes=notes)
        self._sync_card_watchlist_badges(film.imdb_id, True, status)
        self.inspector.show_film(film, self.db.get_watchlist_map().get(film.imdb_id))
        if film.imdb_id in self._poster_cache:
            self.inspector.set_poster_image(film.imdb_id, self._poster_cache[film.imdb_id])
        self.refresh_data_stats()
        if self.stack.currentIndex() == 2:
            self.refresh_watchlist()

    def _on_watchlist_remove(self, imdb_id: str) -> None:
        self.db.remove_from_watchlist(imdb_id)
        self._sync_card_watchlist_badges(imdb_id, False, "")
        film = self.db.get_film(imdb_id)
        if film and self.inspector.current_film_id() == imdb_id:
            self.inspector.show_film(film, None)
            if imdb_id in self._poster_cache:
                self.inspector.set_poster_image(imdb_id, self._poster_cache[imdb_id])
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

        cleaned: dict[str, list[FilmCard]] = {}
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
