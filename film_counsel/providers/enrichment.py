"""Zero-key official metadata & poster enrichment via Apple iTunes Search API,
Wikipedia REST API, and optional TMDb API.

Strictly uses official public JSON APIs with aggressive SQLite caching and rate limits.
"""

from __future__ import annotations

import re
from urllib.parse import quote

from film_counsel.database import FilmDatabase
from film_counsel.models import Film
from film_counsel.net import SafeHttpClient
from film_counsel.providers.tmdb_provider import TmdbProvider

ITUNES_SEARCH_URL = "https://itunes.apple.com/search"
WIKIPEDIA_SUMMARY_URL = "https://en.wikipedia.org/api/rest_v1/page/summary/"


def _normalize_title(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", text.lower())


class FilmEnricher:
    """Enriches local films on demand with posters, synopses, directors, and content ratings."""

    def __init__(
        self,
        db: FilmDatabase,
        http: SafeHttpClient,
        tmdb_api_key: str = "",
    ) -> None:
        self.db = db
        self.http = http
        self.tmdb = TmdbProvider(tmdb_api_key, http)

    def set_tmdb_key(self, api_key: str) -> None:
        self.tmdb = TmdbProvider(api_key, self.http)

    def enrich_film(
        self,
        film: Film,
        *,
        allow_network: bool = True,
        cover_only: bool = False,
    ) -> Film:
        """Populate missing overview, director, content_rating, and poster_url safely."""
        if not allow_network:
            return film
        if cover_only and film.poster_url:
            return film
        if film.overview and film.poster_url and film.director:
            return film

        overview = film.overview
        director = film.director
        poster_url = film.poster_url
        content_rating = film.content_rating

        # 1. Official TMDb API (when user configured a free key)
        if self.tmdb.is_configured and film.imdb_id.startswith("tt"):
            try:
                tmdb_info = self.tmdb.enrich_by_imdb_id(film.imdb_id)
                overview = overview or tmdb_info.get("overview", "")
                poster_url = poster_url or tmdb_info.get("poster_url", "")
            except Exception:
                pass

        # 2. Official Apple iTunes Search API (free, no key, reliable high-res movie posters & synopses)
        if not poster_url or (not cover_only and (not overview or not director or not content_rating)):
            try:
                itunes_info = self._lookup_itunes(film.title, film.year)
                overview = overview or itunes_info.get("overview", "")
                director = director or itunes_info.get("director", "")
                poster_url = poster_url or itunes_info.get("poster_url", "")
                content_rating = content_rating or itunes_info.get("content_rating", "")
            except Exception:
                pass

        # 3. Official Wikipedia REST summary API fallback for overview/thumbnail
        if not poster_url or (not cover_only and not overview):
            try:
                wiki_info = self._lookup_wikipedia(film.title, film.year)
                overview = overview or wiki_info.get("overview", "")
                poster_url = poster_url or wiki_info.get("poster_url", "")
            except Exception:
                pass

        if (
            overview != film.overview
            or director != film.director
            or poster_url != film.poster_url
            or content_rating != film.content_rating
        ):
            self.db.update_enrichment(
                film.imdb_id,
                overview=overview,
                director=director,
                poster_url=poster_url,
                content_rating=content_rating,
            )
            film.overview = overview
            film.director = director
            film.poster_url = poster_url
            film.content_rating = content_rating
        return film

    def fetch_poster_bytes(self, poster_url: str) -> bytes | None:
        """Fetch and persistently cache poster image bytes."""
        if not poster_url:
            return None
        try:
            return self.http.get_bytes(poster_url, ttl_seconds=30 * 24 * 3600)
        except Exception:
            return None

    def _lookup_itunes(self, title: str, year: int | None) -> dict[str, str]:
        query = f"{title} {year}" if year else title
        data = self.http.get_json(
            ITUNES_SEARCH_URL,
            params={
                "term": query,
                "media": "movie",
                "entity": "movie",
                "limit": 6,
                "country": "US",
            },
            ttl_seconds=14 * 24 * 3600,
        )
        results = data.get("results") or []
        if not results:
            return {}

        target_norm = _normalize_title(title)
        best = None
        best_score = -1
        for item in results:
            track = str(item.get("trackName") or "")
            track_norm = _normalize_title(track)
            score = 0
            if track_norm == target_norm:
                score += 6
            elif target_norm and (target_norm in track_norm or track_norm in target_norm):
                score += 3
            rel_year = str(item.get("releaseDate") or "")[:4]
            if year and rel_year.isdigit():
                diff = abs(int(rel_year) - year)
                if diff == 0:
                    score += 5
                elif diff <= 1:
                    score += 3
                elif diff <= 3:
                    score += 1
            if score > best_score:
                best_score = score
                best = item

        if not best or best_score < 3:
            return {}

        artwork = str(best.get("artworkUrl100") or "")
        if artwork:
            artwork = re.sub(r"100x100bb\.(jpg|png)$", r"600x900bb.\1", artwork)
        return {
            "overview": str(best.get("longDescription") or best.get("shortDescription") or "").strip(),
            "director": str(best.get("artistName") or "").strip(),
            "poster_url": artwork,
            "content_rating": str(best.get("contentAdvisoryRating") or "").strip(),
        }

    def _lookup_wikipedia(self, title: str, year: int | None) -> dict[str, str]:
        candidates = [f"{title} ({year} film)"] if year else []
        candidates.extend([f"{title} (film)", title])
        for page_title in candidates:
            encoded = quote(page_title.replace(" ", "_"), safe="()")
            try:
                data = self.http.get_json(
                    f"{WIKIPEDIA_SUMMARY_URL}{encoded}",
                    ttl_seconds=14 * 24 * 3600,
                )
            except Exception:
                continue
            extract = str(data.get("extract") or "").strip()
            if not extract:
                continue
            low = extract.lower()
            if "film" not in low and "movie" not in low and "directed" not in low and page_title == title:
                continue
            thumb = ""
            if isinstance(data.get("thumbnail"), dict):
                thumb = str(data["thumbnail"].get("source") or "")
            return {"overview": extract, "poster_url": thumb}
        return {}
