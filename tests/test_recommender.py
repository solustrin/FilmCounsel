"""Tests for CounselEngine recommendations, taste learning, exclusions, and similarity."""

from __future__ import annotations

from pathlib import Path

from film_counsel.database import FilmDatabase
from film_counsel.models import TasteProfile
from film_counsel.recommender import CounselEngine
from film_counsel.seed_catalog import ensure_seeded


def test_counsel_requires_calibration_or_library(tmp_path: Path):
    db = FilmDatabase(tmp_path / "catalog.db")
    ensure_seeded(db)
    engine = CounselEngine(db)

    # Fresh user: neither 3 saved films nor completed Taste Profile
    assert engine.calibration_status()["ready"] is False
    assert engine.recommend(preset_key="for_you", require_calibration=True) == []

    # Completing Taste Profile immediately unlocks tailored recommendations
    profile = TasteProfile(
        completed=True,
        favorite_genres=("Sci-Fi", "Mystery"),
        era_preference="modern",
        runtime_preference="standard",
        discovery_style="balanced",
    )
    assert engine.calibration_status(profile)["ready"] is True
    picks = engine.recommend(
        preset_key="for_you", count=6, taste_profile=profile, require_calibration=True
    )
    assert len(picks) == 6
    assert any("Sci-Fi" in f.genres or "Mystery" in f.genres for f in picks)


def test_counsel_unlocks_automatically_after_three_saved_films(tmp_path: Path):
    db = FilmDatabase(tmp_path / "catalog.db")
    ensure_seeded(db)
    engine = CounselEngine(db)

    db.add_to_watchlist("tt0111161")
    db.add_to_watchlist("tt0068646")
    assert engine.calibration_status()["ready"] is False

    db.add_to_watchlist("tt0468569")
    assert engine.calibration_status()["ready"] is True
    assert len(engine.recommend(preset_key="for_you", count=5, require_calibration=True)) == 5


def test_counsel_presets_and_exclusions(tmp_path: Path):
    db = FilmDatabase(tmp_path / "catalog.db")
    ensure_seeded(db)
    engine = CounselEngine(db)

    short_picks = engine.recommend(preset_key="tight_runtime", count=6)
    assert len(short_picks) == 6
    assert all(f.runtime_min is not None and f.runtime_min <= 100 for f in short_picks)

    first_id = short_picks[0].imdb_id
    db.dismiss_film(first_id)
    after_dismiss = engine.recommend(preset_key="tight_runtime", count=6)
    assert first_id not in {f.imdb_id for f in after_dismiss}


def test_taste_profile_influences_tailored_counsel(tmp_path: Path):
    db = FilmDatabase(tmp_path / "catalog.db")
    ensure_seeded(db)
    engine = CounselEngine(db)

    # User loves Sci-Fi & Christopher Nolan
    db.add_to_watchlist("tt1375666", status="watched", user_rating=5)  # Inception
    db.add_to_watchlist("tt0816692", status="watched", user_rating=5)  # Interstellar
    db.add_to_watchlist("tt0133093", status="watched", user_rating=5)  # The Matrix

    picks = engine.recommend(preset_key="for_you", count=8)
    assert picks
    # Already-watched films must be excluded
    picked_ids = {f.imdb_id for f in picks}
    assert "tt1375666" not in picked_ids
    assert "tt0816692" not in picked_ids
    # At least several picks should carry Sci-Fi or Nolan affinity
    sci_fi_or_nolan = [
        f for f in picks if "Sci-Fi" in f.genres or f.director == "Christopher Nolan"
    ]
    assert len(sci_fi_or_nolan) >= 2


def test_find_similar_films(tmp_path: Path):
    db = FilmDatabase(tmp_path / "catalog.db")
    ensure_seeded(db)
    engine = CounselEngine(db)

    seed = db.get_film("tt0111161")  # The Shawshank Redemption
    assert seed is not None
    similar = engine.find_similar(seed, count=24)
    assert len(similar) == 24
    assert all(f.imdb_id != seed.imdb_id for f in similar)
    assert all(f.match_reason for f in similar)

    deep_picks = engine.recommend(preset_key="for_you", count=36)
    assert len(deep_picks) == 36
    assert len({f.imdb_id for f in deep_picks}) == 36
