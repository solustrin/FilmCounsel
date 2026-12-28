"""Local SQLite catalog, full-text search, watchlist, and session history storage."""

from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Iterator

from film_counsel.language import infer_language
from film_counsel.models import Film, FilterQuery, HistoryEntry, WatchlistEntry


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


class FilmDatabase:
    """Thread-safe SQLite store powering instant offline film discovery and user library."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA temp_store=MEMORY")
        conn.execute("PRAGMA cache_size=-16000")
        conn.execute("PRAGMA foreign_keys=ON")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS films (
                    imdb_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    year INTEGER,
                    rating REAL,
                    votes INTEGER NOT NULL DEFAULT 0,
                    runtime_min INTEGER,
                    genres_csv TEXT NOT NULL DEFAULT '',
                    original_title TEXT NOT NULL DEFAULT '',
                    language TEXT NOT NULL DEFAULT 'English',
                    overview TEXT NOT NULL DEFAULT '',
                    director TEXT NOT NULL DEFAULT '',
                    poster_url TEXT NOT NULL DEFAULT '',
                    content_rating TEXT NOT NULL DEFAULT '',
                    source TEXT NOT NULL DEFAULT 'seed',
                    counsel_score REAL NOT NULL DEFAULT 0.0,
                    updated_at TEXT NOT NULL DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS film_genres (
                    imdb_id TEXT NOT NULL,
                    genre TEXT NOT NULL,
                    PRIMARY KEY (imdb_id, genre),
                    FOREIGN KEY (imdb_id) REFERENCES films(imdb_id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_film_genres_genre ON film_genres(genre, imdb_id);
                CREATE INDEX IF NOT EXISTS idx_films_rating ON films(rating DESC);
                CREATE INDEX IF NOT EXISTS idx_films_votes ON films(votes DESC);
                CREATE INDEX IF NOT EXISTS idx_films_year ON films(year DESC);
                CREATE INDEX IF NOT EXISTS idx_films_score ON films(counsel_score DESC, votes DESC);
                CREATE INDEX IF NOT EXISTS idx_films_runtime ON films(runtime_min);
                CREATE INDEX IF NOT EXISTS idx_films_title ON films(title COLLATE NOCASE);

                CREATE TABLE IF NOT EXISTS watchlist (
                    imdb_id TEXT PRIMARY KEY,
                    status TEXT NOT NULL DEFAULT 'to_watch',
                    user_rating INTEGER,
                    notes TEXT NOT NULL DEFAULT '',
                    added_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (imdb_id) REFERENCES films(imdb_id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS dismissed_films (
                    imdb_id TEXT PRIMARY KEY,
                    dismissed_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    query_summary TEXT NOT NULL,
                    genres_json TEXT NOT NULL,
                    sort_by TEXT NOT NULL,
                    sort_order TEXT NOT NULL,
                    result_count INTEGER NOT NULL,
                    top_titles_json TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                """
            )
            # Safe schema migration for existing catalog.db files
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(films)").fetchall()}
            if "original_title" not in cols:
                conn.execute("ALTER TABLE films ADD COLUMN original_title TEXT NOT NULL DEFAULT ''")
            if "language" not in cols:
                conn.execute("ALTER TABLE films ADD COLUMN language TEXT NOT NULL DEFAULT 'English'")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_films_language ON films(language)")

    # ------------------------------------------------------------------
    # Metadata & Catalog Stats
    # ------------------------------------------------------------------
    def get_meta(self, key: str, default: str = "") -> str:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
            return str(row["value"]) if row else default

    def set_meta(self, key: str, value: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
                (key, value),
            )

    def film_count(self) -> int:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS c FROM films").fetchone()
            return int(row["c"]) if row else 0

    def catalog_stats(self) -> dict[str, object]:
        with self._lock, self._connect() as conn:
            total = conn.execute("SELECT COUNT(*) FROM films").fetchone()[0]
            enriched = conn.execute(
                "SELECT COUNT(*) FROM films WHERE overview != '' OR poster_url != ''"
            ).fetchone()[0]
            watchlist_total = conn.execute("SELECT COUNT(*) FROM watchlist").fetchone()[0]
            watched_total = conn.execute(
                "SELECT COUNT(*) FROM watchlist WHERE status = 'watched'"
            ).fetchone()[0]
            avg_rating_row = conn.execute(
                "SELECT AVG(rating) FROM films WHERE rating IS NOT NULL"
            ).fetchone()
            avg_rating = float(avg_rating_row[0]) if avg_rating_row and avg_rating_row[0] else 7.0
        return {
            "total_films": int(total),
            "enriched_films": int(enriched),
            "watchlist_count": int(watchlist_total),
            "watched_count": int(watched_total),
            "avg_rating": round(avg_rating, 2),
            "last_imdb_sync": self.get_meta("last_imdb_sync", "Not synced yet (using starter catalog)"),
        }

    # ------------------------------------------------------------------
    # Bulk Upsert & Enrichment
    # ------------------------------------------------------------------
    @staticmethod
    def compute_counsel_score(
        rating: float | None,
        votes: int,
        global_mean: float = 6.9,
        min_votes_weight: float = 25000.0,
    ) -> float:
        """IMDb-style Bayesian weighted rating for stable quality ranking."""
        if rating is None:
            return 0.0
        v = max(0, votes)
        m = max(1.0, min_votes_weight)
        score = (v / (v + m)) * rating + (m / (v + m)) * global_mean
        return round(score, 4)

    def upsert_films(self, films: Iterable[Film], preserve_enrichment: bool = True) -> int:
        """Bulk insert or update films efficiently using executemany in one transaction."""
        now = _utc_now()
        batch = list(films)
        if not batch:
            return 0

        film_rows: list[tuple[object, ...]] = []
        ids_with_genres: list[tuple[str]] = []
        genre_rows: list[tuple[str, str]] = []

        for film in batch:
            genres_tuple = tuple(g.strip() for g in film.genres if g.strip())
            genres_csv = ",".join(genres_tuple)
            score = (
                film.counsel_score
                if film.counsel_score > 0
                else self.compute_counsel_score(film.rating, film.votes)
            )
            lang = film.language or infer_language(film.title, film.original_title, film.overview)
            film_rows.append(
                (
                    film.imdb_id,
                    film.title,
                    film.year,
                    film.rating,
                    film.votes,
                    film.runtime_min,
                    genres_csv,
                    film.original_title,
                    lang,
                    film.overview,
                    film.director,
                    film.poster_url,
                    film.content_rating,
                    film.source,
                    score,
                    now,
                )
            )
            if genres_tuple:
                ids_with_genres.append((film.imdb_id,))
                for genre in genres_tuple:
                    genre_rows.append((film.imdb_id, genre))

        insert_sql = (
            """
            INSERT INTO films (
                imdb_id, title, year, rating, votes, runtime_min, genres_csv,
                original_title, language, overview, director, poster_url, content_rating,
                source, counsel_score, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(imdb_id) DO UPDATE SET
                title = excluded.title,
                year = COALESCE(excluded.year, films.year),
                rating = COALESCE(excluded.rating, films.rating),
                votes = CASE WHEN excluded.votes > 0 THEN excluded.votes ELSE films.votes END,
                runtime_min = COALESCE(excluded.runtime_min, films.runtime_min),
                genres_csv = CASE WHEN excluded.genres_csv != '' THEN excluded.genres_csv ELSE films.genres_csv END,
                original_title = CASE WHEN excluded.original_title != '' THEN excluded.original_title ELSE films.original_title END,
                language = CASE WHEN excluded.language != '' THEN excluded.language ELSE films.language END,
                overview = CASE WHEN excluded.overview != '' THEN excluded.overview ELSE films.overview END,
                director = CASE WHEN excluded.director != '' THEN excluded.director ELSE films.director END,
                poster_url = CASE WHEN excluded.poster_url != '' THEN excluded.poster_url ELSE films.poster_url END,
                content_rating = CASE WHEN excluded.content_rating != '' THEN excluded.content_rating ELSE films.content_rating END,
                source = excluded.source,
                counsel_score = excluded.counsel_score,
                updated_at = excluded.updated_at
            """
            if preserve_enrichment
            else """
            INSERT OR REPLACE INTO films (
                imdb_id, title, year, rating, votes, runtime_min, genres_csv,
                original_title, language, overview, director, poster_url, content_rating,
                source, counsel_score, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """
        )

        with self._lock, self._connect() as conn:
            conn.executemany(insert_sql, film_rows)
            if ids_with_genres:
                conn.executemany("DELETE FROM film_genres WHERE imdb_id = ?", ids_with_genres)
                conn.executemany(
                    "INSERT OR IGNORE INTO film_genres (imdb_id, genre) VALUES (?, ?)",
                    genre_rows,
                )
        return len(batch)

    def update_enrichment(
        self,
        imdb_id: str,
        *,
        overview: str | None = None,
        director: str | None = None,
        poster_url: str | None = None,
        content_rating: str | None = None,
        language: str | None = None,
    ) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                UPDATE films
                SET
                    overview = CASE WHEN ? IS NOT NULL AND ? != '' THEN ? ELSE overview END,
                    director = CASE WHEN ? IS NOT NULL AND ? != '' THEN ? ELSE director END,
                    poster_url = CASE WHEN ? IS NOT NULL AND ? != '' THEN ? ELSE poster_url END,
                    content_rating = CASE WHEN ? IS NOT NULL AND ? != '' THEN ? ELSE content_rating END,
                    language = CASE WHEN ? IS NOT NULL AND ? != '' THEN ? ELSE language END,
                    updated_at = ?
                WHERE imdb_id = ?
                """,
                (
                    overview, overview, overview,
                    director, director, director,
                    poster_url, poster_url, poster_url,
                    content_rating, content_rating, content_rating,
                    language, language, language,
                    _utc_now(),
                    imdb_id,
                ),
            )

    def prune_below_votes(self, min_votes: int) -> int:
        """Remove catalog entries below min_votes while preserving anything in the user's watchlist."""
        if min_votes <= 0:
            return 0
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                DELETE FROM films
                WHERE votes < ?
                  AND imdb_id NOT IN (SELECT imdb_id FROM watchlist)
                """,
                (min_votes,),
            )
            return cur.rowcount

    def get_film(self, imdb_id: str) -> Film | None:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM films WHERE imdb_id = ?", (imdb_id,)).fetchone()
            return self._row_to_film(row) if row else None

    def query_films(self, q: FilterQuery) -> list[Film]:
        """Run a fast indexed multi-genre, rating, year, runtime, and keyword query."""
        clauses: list[str] = []
        params: list[object] = []

        if q.search.strip():
            term = f"%{q.search.strip()}%"
            clauses.append("(f.title LIKE ? OR f.director LIKE ? OR f.overview LIKE ?)")
            params.extend([term, term, term])

        selected_genres = [g.strip() for g in q.genres if g.strip()]
        if selected_genres:
            placeholders = ",".join("?" for _ in selected_genres)
            if q.genre_match_all:
                clauses.append(
                    f"""
                    f.imdb_id IN (
                        SELECT imdb_id FROM film_genres
                        WHERE genre IN ({placeholders})
                        GROUP BY imdb_id
                        HAVING COUNT(DISTINCT genre) = ?
                    )
                    """
                )
                params.extend(selected_genres)
                params.append(len(set(selected_genres)))
            else:
                clauses.append(
                    f"""
                    f.imdb_id IN (
                        SELECT DISTINCT imdb_id FROM film_genres
                        WHERE genre IN ({placeholders})
                    )
                    """
                )
                params.extend(selected_genres)

        if q.language and q.language.strip():
            clauses.append("f.language = ?")
            params.append(q.language.strip())
        if q.year_min is not None:
            clauses.append("f.year >= ?")
            params.append(q.year_min)
        if q.year_max is not None:
            clauses.append("f.year <= ?")
            params.append(q.year_max)
        if q.min_rating is not None:
            clauses.append("f.rating >= ?")
            params.append(q.min_rating)
        if q.min_votes > 0:
            clauses.append("f.votes >= ?")
            params.append(q.min_votes)
        if q.max_runtime is not None and q.max_runtime > 0:
            clauses.append("f.runtime_min IS NOT NULL AND f.runtime_min <= ?")
            params.append(q.max_runtime)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""

        sort_map = {
            "counsel_score": "f.counsel_score",
            "rating": "COALESCE(f.rating, 0)",
            "votes": "f.votes",
            "year": "COALESCE(f.year, 0)",
            "runtime": "COALESCE(f.runtime_min, 9999)",
            "title": "f.title COLLATE NOCASE",
            # Legacy compatibility aliases
            "user_rating": "COALESCE(f.rating, 0)",
            "num_votes": "f.votes",
            "alpha": "f.title COLLATE NOCASE",
            "popularity": "f.votes",
            "release_date": "COALESCE(f.year, 0)",
        }
        order_col = sort_map.get(q.sort_by, "f.counsel_score")
        direction = "ASC" if q.order.lower() == "asc" else "DESC"
        tie_breaker = ", f.votes DESC, f.title COLLATE NOCASE ASC"

        sql = f"""
            SELECT f.*
            FROM films f
            {where_sql}
            ORDER BY {order_col} {direction}{tie_breaker}
            LIMIT ? OFFSET ?
        """
        params.extend([max(1, min(q.limit, 500)), max(0, q.offset)])

        with self._lock, self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
            return [self._row_to_film(r) for r in rows]

    def all_films(self, limit: int = 5000) -> list[Film]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM films ORDER BY counsel_score DESC, votes DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [self._row_to_film(r) for r in rows]

    # ------------------------------------------------------------------
    # Watchlist & Dismissals
    # ------------------------------------------------------------------
    def add_to_watchlist(
        self,
        film_or_id: Film | str,
        *,
        status: str = "to_watch",
        user_rating: int | None = None,
        notes: str = "",
    ) -> bool:
        """Add or update a film in the watchlist. Returns True if newly added."""
        if isinstance(film_or_id, Film):
            imdb_id = film_or_id.imdb_id
            if self.get_film(imdb_id) is None:
                self.upsert_films([film_or_id])
        else:
            imdb_id = film_or_id

        now = _utc_now()
        with self._lock, self._connect() as conn:
            existing = conn.execute(
                "SELECT imdb_id FROM watchlist WHERE imdb_id = ?", (imdb_id,)
            ).fetchone()
            if existing:
                conn.execute(
                    """
                    UPDATE watchlist
                    SET status = ?, user_rating = ?, notes = ?, updated_at = ?
                    WHERE imdb_id = ?
                    """,
                    (status, user_rating, notes, now, imdb_id),
                )
                return False
            conn.execute(
                """
                INSERT INTO watchlist (imdb_id, status, user_rating, notes, added_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (imdb_id, status, user_rating, notes, now, now),
            )
            return True

    def remove_from_watchlist(self, imdb_id: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM watchlist WHERE imdb_id = ?", (imdb_id,))

    def get_watchlist(self, status: str | None = None) -> list[WatchlistEntry]:
        with self._lock, self._connect() as conn:
            if status:
                rows = conn.execute(
                    """
                    SELECT w.status, w.user_rating, w.notes, w.added_at, w.updated_at, f.*
                    FROM watchlist w
                    JOIN films f ON f.imdb_id = w.imdb_id
                    WHERE w.status = ?
                    ORDER BY w.updated_at DESC
                    """,
                    (status,),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT w.status, w.user_rating, w.notes, w.added_at, w.updated_at, f.*
                    FROM watchlist w
                    JOIN films f ON f.imdb_id = w.imdb_id
                    ORDER BY w.updated_at DESC
                    """
                ).fetchall()

        return [
            WatchlistEntry(
                film=self._row_to_film(r),
                status=r["status"],
                user_rating=r["user_rating"],
                notes=r["notes"],
                added_at=r["added_at"],
                updated_at=r["updated_at"],
            )
            for r in rows
        ]

    def get_watchlist_map(self) -> dict[str, WatchlistEntry]:
        return {entry.film.imdb_id: entry for entry in self.get_watchlist()}

    def dismiss_film(self, imdb_id: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO dismissed_films (imdb_id, dismissed_at) VALUES (?, ?)",
                (imdb_id, _utc_now()),
            )

    def get_dismissed_ids(self) -> set[str]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT imdb_id FROM dismissed_films").fetchall()
            return {str(r["imdb_id"]) for r in rows}

    def clear_dismissed(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM dismissed_films")

    # ------------------------------------------------------------------
    # Session History
    # ------------------------------------------------------------------
    def log_history(
        self,
        *,
        query_summary: str,
        genres: Iterable[str],
        sort_by: str,
        order: str,
        films: list[Film],
    ) -> int:
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO history (
                    created_at, query_summary, genres_json, sort_by, sort_order,
                    result_count, top_titles_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    _utc_now(),
                    query_summary,
                    json.dumps(list(genres)),
                    sort_by,
                    order,
                    len(films),
                    json.dumps([f.title for f in films[:5]]),
                ),
            )
            return int(cur.lastrowid)

    def get_history(self, limit: int = 50) -> list[HistoryEntry]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM history ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        entries: list[HistoryEntry] = []
        for r in rows:
            entries.append(
                HistoryEntry(
                    id=int(r["id"]),
                    created_at=str(r["created_at"]),
                    query_summary=str(r["query_summary"]),
                    genres=tuple(json.loads(r["genres_json"])),
                    sort_by=str(r["sort_by"]),
                    order=str(r["sort_order"]),
                    result_count=int(r["result_count"]),
                    top_titles=tuple(json.loads(r["top_titles_json"])),
                )
            )
        return entries

    def clear_history(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM history")

    @staticmethod
    def _row_to_film(row: sqlite3.Row) -> Film:
        genres_csv = row["genres_csv"] or ""
        genres = tuple(g.strip() for g in genres_csv.split(",") if g.strip())
        keys = row.keys()
        return Film(
            imdb_id=str(row["imdb_id"]),
            title=str(row["title"]),
            year=int(row["year"]) if row["year"] is not None else None,
            rating=float(row["rating"]) if row["rating"] is not None else None,
            votes=int(row["votes"] or 0),
            runtime_min=int(row["runtime_min"]) if row["runtime_min"] is not None else None,
            genres=genres,
            original_title=str(row["original_title"] or "") if "original_title" in keys else "",
            language=str(row["language"] or "English") if "language" in keys else "English",
            overview=str(row["overview"] or ""),
            director=str(row["director"] or ""),
            poster_url=str(row["poster_url"] or ""),
            content_rating=str(row["content_rating"] or ""),
            source=str(row["source"] or "catalog"),
            counsel_score=float(row["counsel_score"] or 0.0),
        )
