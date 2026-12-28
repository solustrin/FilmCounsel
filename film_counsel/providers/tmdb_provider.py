"""Optional official TMDb API v3 provider for rich posters, synopses, and live discovery.

Requires a free user-supplied API key from https://www.themoviedb.org/settings/api.
Completely optional — Film Counsel works fully offline and online without it.
"""

from __future__ import annotations

from film_counsel.database import FilmDatabase
from film_counsel.models import Film
from film_counsel.net import SafeHttpClient

TMDB_API_BASE = "https://api.themoviedb.org/3"
TMDB_POSTER_BASE = "https://image.tmdb.org/t/p/w500"

TMDB_GENRE_IDS: dict[str, int] = {
    "Action": 28,
    "Adventure": 12,
    "Animation": 16,
    "Comedy": 35,
    "Crime": 80,
    "Documentary": 99,
    "Drama": 18,
    "Family": 10751,
    "Fantasy": 14,
    "History": 36,
    "Horror": 27,
    "Music": 10402,
    "Mystery": 9648,
    "Romance": 10749,
    "Sci-Fi": 878,
    "Thriller": 53,
    "War": 10752,
    "Western": 37,
}
TMDB_ID_TO_GENRE: dict[int, str] = {v: k for k, v in TMDB_GENRE_IDS.items()}


class TmdbProvider:
    """Polite, cached client for official TMDb API v3."""

    def __init__(self, api_key: str, http: SafeHttpClient) -> None:
        self.api_key = api_key.strip()
        self.http = http

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key)

    def enrich_by_imdb_id(self, imdb_id: str) -> dict[str, str]:
        """Look up poster, overview, and metadata for an IMDb ID via TMDb /find."""
        if not self.is_configured or not imdb_id:
            return {}
        data = self.http.get_json(
            f"{TMDB_API_BASE}/find/{imdb_id}",
            params={"api_key": self.api_key, "external_source": "imdb_id"},
            ttl_seconds=14 * 24 * 3600,
        )
        results = data.get("movie_results") or []
        if not results:
            return {}
        movie = results[0]
        poster_path = movie.get("poster_path") or ""
        return {
            "overview": (movie.get("overview") or "").strip(),
            "poster_url": f"{TMDB_POSTER_BASE}{poster_path}" if poster_path else "",
        }

    def discover_movies(
        self,
        *,
        genres: tuple[str, ...] = (),
        sort_by: str = "vote_average.desc",
        min_votes: int = 300,
        page: int = 1,
    ) -> list[Film]:
        """Query official TMDb /discover/movie endpoint and normalize into Film records."""
        if not self.is_configured:
            return []
        params: dict[str, object] = {
            "api_key": self.api_key,
            "include_adult": "false",
            "include_video": "false",
            "language": "en-US",
            "sort_by": sort_by,
            "vote_count.gte": min_votes,
            "page": page,
        }
        genre_ids = [str(TMDB_GENRE_IDS[g]) for g in genres if g in TMDB_GENRE_IDS]
        if genre_ids:
            params["with_genres"] = ",".join(genre_ids)

        data = self.http.get_json(
            f"{TMDB_API_BASE}/discover/movie",
            params=params,
            ttl_seconds=6 * 3600,
        )
        films: list[Film] = []
        for item in data.get("results", []):
            tmdb_id = item.get("id")
            title = (item.get("title") or "").strip()
            if not tmdb_id or not title:
                continue
            release = (item.get("release_date") or "")[:4]
            year = int(release) if release.isdigit() else None
            rating = float(item["vote_average"]) if item.get("vote_average") else None
            votes = int(item.get("vote_count") or 0)
            poster_path = item.get("poster_path") or ""
            gnames = tuple(
                TMDB_ID_TO_GENRE[gid]
                for gid in item.get("genre_ids", [])
                if gid in TMDB_ID_TO_GENRE
            )
            films.append(
                Film(
                    imdb_id=f"tmdb:{tmdb_id}",
                    title=title,
                    year=year,
                    rating=round(rating, 1) if rating is not None else None,
                    votes=votes,
                    genres=gnames,
                    overview=(item.get("overview") or "").strip(),
                    poster_url=f"{TMDB_POSTER_BASE}{poster_path}" if poster_path else "",
                    source="tmdb",
                    counsel_score=FilmDatabase.compute_counsel_score(rating, votes),
                )
            )
        return films
