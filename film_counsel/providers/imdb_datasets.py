"""Official IMDb Non-Commercial Dataset importer (https://datasets.imdbws.com/).

IMDb publishes daily gzipped TSV snapshots explicitly for personal/non-commercial
local indexing so users never need to scrape imdb.com or risk IP blocks.
Streams gzipped files in chunks to keep memory usage low.
"""

from __future__ import annotations

import gzip
import io
from dataclasses import dataclass
from typing import Callable

from film_counsel.database import FilmDatabase
from film_counsel.language import infer_language
from film_counsel.models import Film
from film_counsel.net import SafeHttpClient

IMDB_RATINGS_URL = "https://datasets.imdbws.com/title.ratings.tsv.gz"
IMDB_BASICS_URL = "https://datasets.imdbws.com/title.basics.tsv.gz"
CATALOG_SYNC_SCHEMA_VERSION = "3"

# Genres in IMDb's taxonomy that primarily live under TV/special titleTypes
BROADCAST_GENRES: frozenset[str] = frozenset({"Talk-Show", "Game-Show", "Reality-TV", "News"})
BROADCAST_TITLE_TYPES: frozenset[str] = frozenset({"tvSeries", "tvMiniSeries", "tvSpecial", "tvMovie"})

ProgressCallback = Callable[[str, int, int], None]


@dataclass(slots=True)
class SyncResult:
    """Summary returned after syncing official IMDb datasets."""

    ratings_loaded: int
    films_indexed: int
    min_votes_threshold: int


def parse_ratings_stream(
    gzip_stream: io.BufferedIOBase,
    *,
    min_votes: int = 5000,
    on_progress: Callable[[int], None] | None = None,
) -> dict[str, tuple[float, int]]:
    """Stream-parse title.ratings.tsv.gz and keep titles meeting min_votes."""
    ratings: dict[str, tuple[float, int]] = {}
    with gzip.GzipFile(fileobj=gzip_stream, mode="rb") as gz:
        text_stream = io.TextIOWrapper(gz, encoding="utf-8", errors="replace")
        header = text_stream.readline()
        if not header:
            return ratings
        for idx, line in enumerate(text_stream, 1):
            parts = line.rstrip("\n").split("\t")
            if len(parts) < 3:
                continue
            try:
                votes = int(parts[2])
                if votes < min_votes:
                    continue
                avg = float(parts[1])
            except ValueError:
                continue
            ratings[parts[0]] = (avg, votes)
            if on_progress and idx % 100_000 == 0:
                on_progress(idx)
    return ratings


def parse_basics_stream(
    gzip_stream: io.BufferedIOBase,
    ratings: dict[str, tuple[float, int]],
    *,
    include_tv_movies: bool = True,
    on_batch: Callable[[list[Film]], None] | None = None,
    batch_size: int = 2000,
    on_progress: Callable[[int, int], None] | None = None,
) -> int:
    """Stream-parse title.basics.tsv.gz, joining against filtered ratings in O(1).

    Includes all feature films (and optional TV movies), plus TV/special titles
    belonging to broadcast genres (Talk-Show, Game-Show, Reality-TV, News) so
    no genre category is left empty after a full catalog update.
    """
    allowed_movie_types = {"movie", "tvMovie"} if include_tv_movies else {"movie"}
    indexed = 0
    batch: list[Film] = []

    with gzip.GzipFile(fileobj=gzip_stream, mode="rb") as gz:
        text_stream = io.TextIOWrapper(gz, encoding="utf-8", errors="replace")
        header = text_stream.readline()
        if not header:
            return 0
        for idx, line in enumerate(text_stream, 1):
            parts = line.rstrip("\n").split("\t")
            if len(parts) < 9:
                continue
            tconst = parts[0]
            rating_info = ratings.get(tconst)
            if rating_info is None:
                continue
            if parts[4] == "1":  # Skip adult titles
                continue

            title_type = parts[1]
            genres_raw = parts[8]
            genres = (
                tuple(g.strip() for g in genres_raw.split(",") if g.strip() and g != "\\N")
                if genres_raw and genres_raw != "\\N"
                else ()
            )

            is_allowed_movie = title_type in allowed_movie_types
            is_broadcast_genre_title = (
                title_type in BROADCAST_TITLE_TYPES
                and any(g in BROADCAST_GENRES for g in genres)
            )
            if not is_allowed_movie and not is_broadcast_genre_title:
                continue

            primary_title = parts[2].strip()
            if not primary_title or primary_title == "\\N":
                continue
            original_title = parts[3].strip()
            if original_title == "\\N":
                original_title = ""

            year = _safe_int(parts[5])
            runtime = _safe_int(parts[7])
            rating_val, votes_val = rating_info
            batch.append(
                Film(
                    imdb_id=tconst,
                    title=primary_title,
                    year=year,
                    rating=rating_val,
                    votes=votes_val,
                    runtime_min=runtime,
                    genres=genres,
                    original_title=original_title,
                    language=infer_language(primary_title, original_title),
                    source="imdb_dataset",
                    counsel_score=FilmDatabase.compute_counsel_score(rating_val, votes_val),
                )
            )
            indexed += 1

            if len(batch) >= batch_size:
                if on_batch:
                    on_batch(batch)
                batch = []
            if on_progress and idx % 200_000 == 0:
                on_progress(idx, indexed)

    if batch and on_batch:
        on_batch(batch)
    return indexed


def sync_official_imdb_datasets(
    db: FilmDatabase,
    http: SafeHttpClient,
    *,
    min_votes: int = 1500,
    include_tv_movies: bool = True,
    progress: ProgressCallback | None = None,
) -> SyncResult:
    """Download and index the full IMDb title catalog into local SQLite."""
    def emit(stage: str, current: int, total: int) -> None:
        if progress:
            progress(stage, current, total)

    emit("Downloading movie ratings...", 5, 100)
    with http.stream_get(IMDB_RATINGS_URL, timeout=45.0) as resp:
        resp.raw.decode_content = False
        ratings = parse_ratings_stream(
            resp.raw,
            min_votes=min_votes,
            on_progress=lambda rows: emit(
                f"Reading ratings ({rows:,} scanned)...", 15, 100
            ),
        )

    emit(
        f"Loaded {len(ratings):,} ratings. Downloading full catalog...",
        25,
        100,
    )

    def write_batch(films_batch: list[Film]) -> None:
        db.upsert_films(films_batch, preserve_enrichment=True)

    with http.stream_get(IMDB_BASICS_URL, timeout=90.0) as resp:
        resp.raw.decode_content = False
        total_indexed = parse_basics_stream(
            resp.raw,
            ratings,
            include_tv_movies=include_tv_movies,
            on_batch=write_batch,
            batch_size=2500,
            on_progress=lambda scanned, found: emit(
                f"Indexing catalog ({found:,} titles added)...",
                min(95, 25 + int((scanned / 11_000_000) * 68)),
                100,
            ),
        )

    # Remove older catalog rows that no longer meet the chosen vote floor (keeps watchlist safe)
    db.prune_below_votes(min_votes)

    from datetime import datetime, timezone

    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    db.set_meta("last_imdb_sync", f"{stamp} ({total_indexed:,} titles, >= {min_votes:,} votes)")
    db.set_meta("catalog_sync_schema", CATALOG_SYNC_SCHEMA_VERSION)
    emit("Ready", 100, 100)
    return SyncResult(
        ratings_loaded=len(ratings),
        films_indexed=total_indexed,
        min_votes_threshold=min_votes,
    )


def _safe_int(value: str) -> int | None:
    if not value or value == "\\N":
        return None
    try:
        return int(value)
    except ValueError:
        return None
