"""Tests for SQLite catalog queries, seed coverage, watchlist, and legacy import/export."""

from __future__ import annotations

from pathlib import Path

from film_counsel.config import ALL_GENRES
from film_counsel.database import FilmDatabase
from film_counsel.exporters import (
    export_films_json,
    export_watchlist_csv,
    export_watchlist_markdown,
    import_legacy_watchlist_txt,
)
from film_counsel.models import FilterQuery
from film_counsel.seed_catalog import ensure_seeded


def test_seed_catalog_covers_all_26_genres(tmp_path: Path):
    db = FilmDatabase(tmp_path / "catalog.db")
    inserted = ensure_seeded(db)
    assert inserted >= 150
    assert ensure_seeded(db) == 0  # idempotent

    for genre in ALL_GENRES:
        matches = db.query_films(FilterQuery(genres=(genre,), limit=5))
        assert len(matches) >= 1, f"Expected starter catalog coverage for genre: {genre}"


def test_multi_genre_and_vs_or_filtering_and_sorting(tmp_path: Path):
    db = FilmDatabase(tmp_path / "catalog.db")
    ensure_seeded(db)

    both = db.query_films(
        FilterQuery(genres=("Sci-Fi", "Action"), genre_match_all=True, sort_by="rating", order="desc")
    )
    assert both
    for film in both:
        assert "Sci-Fi" in film.genres and "Action" in film.genres
    ratings = [f.rating for f in both if f.rating is not None]
    assert ratings == sorted(ratings, reverse=True)

    either = db.query_films(
        FilterQuery(genres=("Film-Noir", "Western"), genre_match_all=False, limit=50)
    )
    assert len(either) > len(
        db.query_films(FilterQuery(genres=("Film-Noir", "Western"), genre_match_all=True))
    )


def test_watchlist_crud_and_exports(tmp_path: Path):
    db = FilmDatabase(tmp_path / "catalog.db")
    ensure_seeded(db)

    assert db.add_to_watchlist("tt0111161", status="to_watch", notes="Must revisit") is True
    assert db.add_to_watchlist("tt0111161", status="watched", user_rating=5, notes="Masterpiece") is False

    watched = db.get_watchlist(status="watched")
    assert len(watched) == 1
    assert watched[0].user_rating == 5
    assert watched[0].notes == "Masterpiece"

    md_path = export_watchlist_markdown(watched, tmp_path / "wl.md")
    csv_path = export_watchlist_csv(watched, tmp_path / "wl.csv")
    json_path = export_films_json([watched[0].film], tmp_path / "films.json")
    assert "The Shawshank Redemption" in md_path.read_text(encoding="utf-8")
    assert "tt0111161" in csv_path.read_text(encoding="utf-8")
    assert "tt0111161" in json_path.read_text(encoding="utf-8")


def test_legacy_watchlist_txt_import(tmp_path: Path):
    db = FilmDatabase(tmp_path / "catalog.db")
    ensure_seeded(db)

    legacy = tmp_path / "watchlist.txt"
    legacy.write_text(
        "The Dark Knight ⭐ 9.0 -> https://www.imdb.com/title/tt0468569/\n"
        "Unknown Classic ⭐ 8.1 -> https://www.imdb.com/title/tt9999999/\n"
        "The Dark Knight ⭐ 9.0 -> https://www.imdb.com/title/tt0468569/\n",
        encoding="utf-8",
    )

    imported, skipped = import_legacy_watchlist_txt(db, legacy)
    assert imported == 2
    assert skipped == 1
    assert db.get_film("tt9999999") is not None


def test_prune_below_votes_preserves_watchlist(tmp_path: Path):
    from film_counsel.models import Film

    db = FilmDatabase(tmp_path / "catalog.db")
    db.upsert_films(
        [
            Film(imdb_id="tt1", title="Low Vote", year=2026, rating=10.0, votes=1000, genres=("Drama",)),
            Film(imdb_id="tt2", title="Saved Low Vote", year=2025, rating=8.5, votes=900, genres=("Drama",)),
            Film(imdb_id="tt3", title="Popular Classic", year=1994, rating=9.3, votes=2500000, genres=("Drama",)),
        ]
    )
    db.add_to_watchlist("tt2", status="to_watch")

    removed = db.prune_below_votes(5000)
    assert removed == 1
    assert db.get_film("tt1") is None
    assert db.get_film("tt2") is not None  # preserved because it's in watchlist
    assert db.get_film("tt3") is not None
