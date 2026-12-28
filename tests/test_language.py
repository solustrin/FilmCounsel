"""Tests for movie language inference and database language filtering."""

from __future__ import annotations

from pathlib import Path

from film_counsel.database import FilmDatabase
from film_counsel.language import infer_language
from film_counsel.models import Film, FilterQuery


def test_infer_language_covers_scripts_and_foreign_titles():
    assert infer_language("The Godfather", "The Godfather") == "English"
    assert infer_language("The Chaos Class", "Hababam Sınıfı") == "Turkish"
    assert infer_language("Parasite", "Gisaengchung") == "Korean"
    assert infer_language("Spirited Away", "Sen to Chihiro no kamikakushi") == "Japanese"
    assert infer_language("Hera Pheri", "Hera Pheri") == "Hindi"
    assert infer_language("Gangs of Wasseypur", "Gangs of Wasseypur") == "Hindi"
    assert infer_language("Amelie", "Le Fabuleux Destin d'Amélie Poulain") == "French"
    assert infer_language("Das Boot", "Das Boot", "A 1981 German submarine war film.") == "German"


def test_database_language_filter(tmp_path: Path):
    db = FilmDatabase(tmp_path / "catalog.db")
    db.upsert_films(
        [
            Film(imdb_id="tt1", title="Inception", year=2010, rating=8.8, votes=100000, genres=("Sci-Fi",), language="English"),
            Film(imdb_id="tt2", title="Parasite", year=2019, rating=8.5, votes=90000, genres=("Drama",), language="Korean"),
            Film(imdb_id="tt3", title="Hera Pheri", year=2000, rating=8.2, votes=70000, genres=("Comedy",), language="Hindi"),
        ]
    )
    en = db.query_films(FilterQuery(language="English"))
    assert [f.imdb_id for f in en] == ["tt1"]
    ko = db.query_films(FilterQuery(language="Korean"))
    assert [f.imdb_id for f in ko] == ["tt2"]
    hi = db.query_films(FilterQuery(language="Hindi"))
    assert [f.imdb_id for f in hi] == ["tt3"]
