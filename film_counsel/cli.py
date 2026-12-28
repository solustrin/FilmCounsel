"""Interactive CLI mode for Film Counsel (upgraded, ban-safe terminal experience)."""

from __future__ import annotations

from pathlib import Path

from film_counsel import __app_name__, __version__
from film_counsel.config import ALL_GENRES, SORT_OPTIONS, AppSettings, get_app_data_dir
from film_counsel.database import FilmDatabase
from film_counsel.exporters import export_watchlist_markdown, import_legacy_watchlist_txt
from film_counsel.models import COUNSEL_PRESETS, FilterQuery
from film_counsel.net import SafeHttpClient
from film_counsel.providers.imdb_datasets import sync_official_imdb_datasets
from film_counsel.recommender import CounselEngine
from film_counsel.seed_catalog import ensure_seeded


def _print_films(films) -> None:
    for idx, f in enumerate(films, 1):
        reason = f"  [{f.match_reason}]" if f.match_reason else ""
        print(
            f"  {idx:>2}. {f.title} ({f.year or '—'})  |  IMDb {f.formatted_rating} "
            f"({f.formatted_votes})  |  {f.formatted_runtime}  |  {f.genre_line}{reason}"
        )
        print(f"      {f.imdb_url}")


def run_cli(data_dir: Path | None = None) -> int:
    root = data_dir or get_app_data_dir()
    settings = AppSettings.load(root)
    db = FilmDatabase(root / "catalog.db")
    ensure_seeded(db)
    http = SafeHttpClient(root / "http_cache.db")
    engine = CounselEngine(db)

    print(f"\n=== {__app_name__} v{__version__} (Terminal Edition — Zero-Scraping Local Engine) ===")
    stats = db.catalog_stats()
    print(f"Catalog ready: {stats['total_films']:,} films indexed offline.\n")

    while True:
        print("\nMain Menu")
        print("  1. Browse by Genre")
        print("  2. Counsel Picks (Smart Recommendations)")
        print("  3. View / Manage Watchlist")
        print("  4. Sync Official IMDb Non-Commercial Dataset")
        print("  5. Import Legacy watchlist.txt")
        print("  6. Exit")

        choice = input("\nSelect an option (1-6): ").strip()
        if choice == "1":
            _cli_browse(db, engine)
        elif choice == "2":
            _cli_counsel(db, engine)
        elif choice == "3":
            _cli_watchlist(db)
        elif choice == "4":
            _cli_sync(db, http, settings)
        elif choice == "5":
            raw_path = input("Path to legacy watchlist.txt: ").strip().strip('"')
            if raw_path:
                imp, skip = import_legacy_watchlist_txt(db, Path(raw_path))
                print(f"Imported {imp} film(s) ({skip} skipped/duplicates).")
        elif choice == "6":
            print("Goodbye from Film Counsel.")
            return 0
        else:
            print("Invalid selection. Enter a number from 1 to 6.")


def _cli_browse(db: FilmDatabase, engine: CounselEngine) -> None:
    print("\nGenres:")
    for i, genre in enumerate(ALL_GENRES, 1):
        print(f"  {i:>2}. {genre:<14}", end="\n" if i % 4 == 0 else "")
    print(f"\n  {len(ALL_GENRES) + 1:>2}. Surprise Me")

    raw = input("\nGenre numbers (comma-separated, e.g. 1,5 or 27): ").strip()
    selected: list[str] = []
    for token in raw.split(","):
        token = token.strip()
        if not token.isdigit():
            continue
        num = int(token)
        if 1 <= num <= len(ALL_GENRES):
            selected.append(ALL_GENRES[num - 1])
        elif num == len(ALL_GENRES) + 1:
            selected = [engine.surprise_genre()]
            print(f"Surprise selection: {selected[0]}")
            break

    limit_raw = input("How many results? (default 15, max 100): ").strip()
    limit = int(limit_raw) if limit_raw.isdigit() and 1 <= int(limit_raw) <= 100 else 15

    print("\nSort by:")
    for i, (_key, label) in enumerate(SORT_OPTIONS, 1):
        print(f"  {i}. {label}")
    sort_raw = input("Sort choice (default 1): ").strip()
    sort_idx = int(sort_raw) - 1 if sort_raw.isdigit() and 1 <= int(sort_raw) <= len(SORT_OPTIONS) else 0
    sort_key = SORT_OPTIONS[sort_idx][0]

    order_raw = input("Order — (d)escending or (a)scending? [d]: ").strip().lower()
    order = "asc" if order_raw == "a" else "desc"

    films = db.query_films(
        FilterQuery(genres=tuple(selected), sort_by=sort_key, order=order, limit=limit)
    )
    if not films:
        print("No films matched that combination.")
        return

    print(f"\nTop {len(films)} Films ({', '.join(selected) or 'All Genres'}):")
    _print_films(films)

    picks = engine.recommend_from_list(films, count=3)
    if picks:
        print("\nCounsel Highlights from this list:")
        _print_films(picks)

    db.log_history(
        query_summary=", ".join(selected) or "All Genres",
        genres=selected,
        sort_by=sort_key,
        order=order,
        films=films,
    )

    add_raw = input("\nEnter result numbers to add to Watchlist (comma-separated, or Enter to skip): ").strip()
    for tok in add_raw.split(","):
        tok = tok.strip()
        if tok.isdigit() and 1 <= int(tok) <= len(films):
            film = films[int(tok) - 1]
            added = db.add_to_watchlist(film)
            print(f"  {'Added' if added else 'Updated'}: {film.title}")


def _cli_counsel(db: FilmDatabase, engine: CounselEngine) -> None:
    print("\nCounsel Modes:")
    for i, preset in enumerate(COUNSEL_PRESETS, 1):
        print(f"  {i}. {preset.name} — {preset.tagline}")
    raw = input("Select mode (default 1): ").strip()
    idx = int(raw) - 1 if raw.isdigit() and 1 <= int(raw) <= len(COUNSEL_PRESETS) else 0
    preset = COUNSEL_PRESETS[idx]
    picks = engine.recommend(preset_key=preset.key, count=8, shuffle_variety=True)
    print(f"\n{preset.name}:")
    _print_films(picks)


def _cli_watchlist(db: FilmDatabase) -> None:
    entries = db.get_watchlist()
    if not entries:
        print("\nYour watchlist is empty.")
        return
    print(f"\nWatchlist ({len(entries)} films):")
    for idx, entry in enumerate(entries, 1):
        f = entry.film
        tag = "WATCHED" if entry.status == "watched" else "TO WATCH"
        ur = f" | Yours: {entry.user_rating}/5" if entry.user_rating else ""
        print(f"  {idx:>2}. [{tag}] {f.title} ({f.year or '—'}) — IMDb {f.formatted_rating}{ur}")

    export_raw = input("\nExport to Markdown file? (enter filename or press Enter to return): ").strip()
    if export_raw:
        out = export_watchlist_markdown(entries, Path(export_raw))
        print(f"Saved watchlist to {out}")


def _cli_sync(db: FilmDatabase, http: SafeHttpClient, settings: AppSettings) -> None:
    print(
        f"\nSyncing official IMDb non-commercial datasets (min_votes={settings.min_votes_sync:,})..."
    )
    result = sync_official_imdb_datasets(
        db,
        http,
        min_votes=settings.min_votes_sync,
        include_tv_movies=settings.include_tv_movies,
        progress=lambda msg, cur, tot: print(f"  [{cur:>3}%] {msg}"),
    )
    print(f"\nDone! Indexed {result.films_indexed:,} feature films locally.")
