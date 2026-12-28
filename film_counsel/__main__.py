"""Entry point for `python -m film_counsel` (launches GUI by default, or `--cli`)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from film_counsel import __app_name__, __version__
from film_counsel.config import AppSettings, get_app_data_dir


def launch_gui(data_dir: Path | None = None, *, no_splash: bool = False) -> int:
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    from film_counsel.database import FilmDatabase
    from film_counsel.net import SafeHttpClient
    from film_counsel.seed_catalog import ensure_seeded
    from film_counsel.ui.main_window import FilmCounselWindow
    from film_counsel.ui.splash import FilmCounselSplash
    from film_counsel.ui.theme import build_stylesheet

    app = QApplication(sys.argv)
    app.setApplicationName(__app_name__)
    app.setApplicationVersion(__version__)
    app.setStyle("Fusion")
    app.setStyleSheet(build_stylesheet())

    root = data_dir or get_app_data_dir()

    if no_splash:
        settings = AppSettings.load(root)
        db = FilmDatabase(root / "catalog.db")
        ensure_seeded(db)
        http = SafeHttpClient(
            root / "http_cache.db",
            default_ttl_seconds=settings.cache_ttl_hours * 3600,
        )
        window = FilmCounselWindow(db=db, http=http, settings=settings, data_dir=root)
        window.show()
        return app.exec()

    # Run staged startup inside the live Qt event loop so the 60 FPS assembling logo plays smoothly
    splash = FilmCounselSplash()
    splash.show_animated()
    splash.set_progress(0.12, "Loading preferences & local catalog...")

    boot_state: dict[str, object] = {}

    def step_load_db() -> None:
        settings = AppSettings.load(root)
        db = FilmDatabase(root / "catalog.db")
        ensure_seeded(db)
        boot_state["settings"] = settings
        boot_state["db"] = db
        splash.set_progress(0.45, "Initializing ban-safe HTTP cache & rate limiter...")
        QTimer.singleShot(120, step_build_window)

    def step_build_window() -> None:
        settings: AppSettings = boot_state["settings"]  # type: ignore[assignment]
        db: FilmDatabase = boot_state["db"]  # type: ignore[assignment]
        http = SafeHttpClient(
            root / "http_cache.db",
            default_ttl_seconds=settings.cache_ttl_hours * 3600,
        )
        splash.set_progress(0.76, "Assembling Counsel recommendation engine...")
        window = FilmCounselWindow(db=db, http=http, settings=settings, data_dir=root)
        boot_state["window"] = window
        splash.set_progress(1.0, "Ready.")

    def on_splash_done() -> None:
        window = boot_state.get("window")
        if isinstance(window, FilmCounselWindow):
            window.show()
        splash.close()

    splash.animation_finished.connect(on_splash_done)
    QTimer.singleShot(90, step_load_db)

    return app.exec()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="film-counsel",
        description="Film Counsel — Ban-safe, local-first Python film recommendation system.",
    )
    parser.add_argument("--cli", action="store_true", help="Launch interactive terminal mode.")
    parser.add_argument("--no-splash", action="store_true", help="Skip the startup splash screen.")
    parser.add_argument("--data-dir", type=Path, default=None, help="Override local data directory.")
    parser.add_argument("--version", action="version", version=f"{__app_name__} {__version__}")
    args = parser.parse_args(argv)

    if args.cli:
        from film_counsel.cli import run_cli

        return run_cli(data_dir=args.data_dir)
    return launch_gui(data_dir=args.data_dir, no_splash=args.no_splash)


if __name__ == "__main__":
    raise SystemExit(main())
