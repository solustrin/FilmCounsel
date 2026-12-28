"""Configuration management and application data paths."""

from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

from film_counsel import __app_name__
from film_counsel.models import TasteProfile


def get_app_data_dir() -> Path:
    """Return a clean platform-appropriate directory for local SQLite DB, cache, and config."""
    override = os.environ.get("FILM_COUNSEL_DATA_DIR")
    if override:
        path = Path(override)
    elif os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        path = base / "FilmCounsel"
    elif os.name == "posix" and os.uname().sysname == "Darwin":
        path = Path.home() / "Library" / "Application Support" / "FilmCounsel"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
        path = base / "film-counsel"
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_assets_dir() -> Path:
    """Locate bundled visual assets directory (works both from source and PyInstaller .exe)."""
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            bundled = Path(meipass) / "assets"
            if bundled.exists():
                return bundled
        exe_assets = Path(sys.executable).resolve().parent / "assets"
        if exe_assets.exists():
            return exe_assets
    package_root = Path(__file__).resolve().parent.parent
    return package_root / "assets"


@dataclass
class AppSettings:
    """Persistent user preferences for Film Counsel."""

    tmdb_api_key: str = ""
    min_votes_sync: int = 1500
    include_tv_movies: bool = True
    enable_online_enrichment: bool = True
    cache_ttl_hours: int = 168  # 7 days
    default_result_limit: int = 36
    default_sort: str = "counsel_score"
    default_order: str = "desc"
    default_language: str = ""
    view_mode: str = "grid"         # "grid" | "list"
    poster_size: str = "standard"   # "compact" | "standard" | "large"
    accent_theme: str = "gold"      # "gold" | "crimson" | "emerald" | "slate"
    show_splash: bool = True
    enable_animations: bool = True
    auto_sync_on_startup: bool = True
    taste_profile: dict[str, object] = field(default_factory=lambda: TasteProfile().to_dict())

    def get_taste_profile(self) -> TasteProfile:
        return TasteProfile.from_dict(self.taste_profile)

    def set_taste_profile(self, profile: TasteProfile) -> None:
        self.taste_profile = profile.to_dict()

    @classmethod
    def config_path(cls, data_dir: Path | None = None) -> Path:
        root = data_dir or get_app_data_dir()
        return root / "settings.json"

    @classmethod
    def load(cls, data_dir: Path | None = None) -> "AppSettings":
        path = cls.config_path(data_dir)
        settings = cls()
        if path.exists():
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                valid = {k: v for k, v in raw.items() if k in asdict(settings)}
                settings = cls(**valid)
            except (OSError, json.JSONDecodeError, TypeError):
                pass
        env_tmdb = os.environ.get("TMDB_API_KEY", "").strip()
        if env_tmdb and not settings.tmdb_api_key:
            settings.tmdb_api_key = env_tmdb
        return settings

    def save(self, data_dir: Path | None = None) -> Path:
        path = self.config_path(data_dir)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
        return path


ALL_GENRES: tuple[str, ...] = (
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
    "Game-Show",
    "History",
    "Horror",
    "Music",
    "Musical",
    "Mystery",
    "News",
    "Reality-TV",
    "Romance",
    "Sci-Fi",
    "Sport",
    "Talk-Show",
    "Thriller",
    "War",
    "Western",
)

SORT_OPTIONS: tuple[tuple[str, str], ...] = (
    ("counsel_score", "Counsel Score"),
    ("rating", "IMDb Rating"),
    ("votes", "Popularity (Votes)"),
    ("year", "Release Year"),
    ("runtime", "Runtime"),
    ("title", "Title (A-Z)"),
)

APP_DISPLAY_NAME = __app_name__
