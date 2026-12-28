"""Export watchlists and results (Markdown, CSV, JSON, TXT) and import legacy watchlist.txt."""

from __future__ import annotations

import csv
import json
import re
from pathlib import Path

from film_counsel.database import FilmDatabase
from film_counsel.models import Film, WatchlistEntry

_IMDB_ID_RE = re.compile(r"(tt\d{6,10})")


def export_watchlist_markdown(entries: list[WatchlistEntry], out_path: Path) -> Path:
    lines = ["# Film Counsel — Watchlist", ""]
    if not entries:
        lines.append("_Your watchlist is currently empty._")
    else:
        lines.append("| Status | Title | Year | IMDb | Your Rating | Genres | Link |")
        lines.append("| --- | --- | --- | --- | --- | --- | --- |")
        for entry in entries:
            f = entry.film
            status = "Watched" if entry.status == "watched" else "To Watch"
            my_rating = f"{entry.user_rating}/5" if entry.user_rating else "—"
            lines.append(
                f"| {status} | {f.title} | {f.year or '—'} | {f.formatted_rating} | "
                f"{my_rating} | {f.genre_line} | [IMDb]({f.imdb_url}) |"
            )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_path


def export_watchlist_csv(entries: list[WatchlistEntry], out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            ["imdb_id", "title", "year", "rating", "votes", "runtime_min", "genres", "status", "user_rating", "notes", "imdb_url"]
        )
        for entry in entries:
            f = entry.film
            writer.writerow(
                [
                    f.imdb_id,
                    f.title,
                    f.year or "",
                    f.rating if f.rating is not None else "",
                    f.votes,
                    f.runtime_min or "",
                    ", ".join(f.genres),
                    entry.status,
                    entry.user_rating or "",
                    entry.notes,
                    f.imdb_url,
                ]
            )
    return out_path


def export_films_json(films: list[Film], out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    payload = [
        {
            "imdb_id": f.imdb_id,
            "title": f.title,
            "year": f.year,
            "rating": f.rating,
            "votes": f.votes,
            "runtime_min": f.runtime_min,
            "genres": list(f.genres),
            "director": f.director,
            "overview": f.overview,
            "imdb_url": f.imdb_url,
        }
        for f in films
    ]
    out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return out_path


def import_legacy_watchlist_txt(db: FilmDatabase, txt_path: Path) -> tuple[int, int]:
    """Import entries from the original movie-suggestion-system watchlist.txt format.

    Returns (imported_count, skipped_count).
    Expected legacy line example:
        The Shawshank Redemption ⭐ 9.3 -> https://www.imdb.com/title/tt0111161/
    """
    if not txt_path.exists():
        return 0, 0
    imported = 0
    skipped = 0
    for raw_line in txt_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        match = _IMDB_ID_RE.search(line)
        if not match:
            skipped += 1
            continue
        imdb_id = match.group(1)
        existing = db.get_film(imdb_id)
        if existing is None:
            title_part = line.split("->", 1)[0].split("⭐", 1)[0].strip() or imdb_id
            rating_val: float | None = None
            rating_match = re.search(r"(\d\.\d)", line)
            if rating_match:
                try:
                    rating_val = float(rating_match.group(1))
                except ValueError:
                    rating_val = None
            film = Film(
                imdb_id=imdb_id,
                title=title_part,
                rating=rating_val,
                source="legacy_import",
            )
            db.upsert_films([film])
        added = db.add_to_watchlist(imdb_id, status="to_watch")
        if added:
            imported += 1
        else:
            skipped += 1
    return imported, skipped
