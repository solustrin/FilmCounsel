"""Zero-key official metadata & poster enrichment via Apple iTunes Search API,
Wikipedia REST API, and optional TMDb API.

Strictly uses official public JSON APIs with aggressive SQLite caching and rate limits.
"""

from __future__ import annotations

import re
from urllib.parse import quote

from film_counsel.database import FilmDatabase
from film_counsel.language import infer_language
from film_counsel.models import Film
from film_counsel.net import SafeHttpClient
from film_counsel.providers.tmdb_provider import TmdbProvider

IMDB_SUGGESTION_URL = "https://v3.sg.media-imdb.com/suggestion/x/{imdb_id}.json"
ITUNES_SEARCH_URL = "https://itunes.apple.com/search"
TVMAZE_SEARCH_URL = "https://api.tvmaze.com/singlesearch/shows"
WIKIPEDIA_SUMMARY_URL = "https://en.wikipedia.org/api/rest_v1/page/summary/"
_BROADCAST_GENRES = frozenset({"Talk-Show", "Game-Show", "Reality-TV", "News"})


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

        # 1. Exact IMDb ID suggestion CDN (fast, exact match for all movies & TV/talk shows)
        if not poster_url and film.imdb_id.startswith("tt"):
            try:
                sg_info = self._lookup_imdb_suggestion(film.imdb_id)
                poster_url = poster_url or sg_info.get("poster_url", "")
            except Exception:
                pass

        # 2. Official TMDb API (when user configured a free key)
        if self.tmdb.is_configured and film.imdb_id.startswith("tt") and (not poster_url or not cover_only):
            try:
                tmdb_info = self.tmdb.enrich_by_imdb_id(film.imdb_id)
                overview = overview or tmdb_info.get("overview", "")
                poster_url = poster_url or tmdb_info.get("poster_url", "")
            except Exception:
                pass

        # 3. TVMaze free JSON API for broadcast/TV-genre shows missing poster or overview
        is_broadcast = any(g in _BROADCAST_GENRES for g in film.genres)
        if is_broadcast and (not poster_url or (not cover_only and not overview)):
            try:
                tv_info = self._lookup_tvmaze(film.title)
                overview = overview or tv_info.get("overview", "")
                poster_url = poster_url or tv_info.get("poster_url", "")
            except Exception:
                pass

        # 4. Official Apple iTunes Search API (reliable posters, directors & synopses)
        if not poster_url or (not cover_only and (not overview or not director or not content_rating)):
            try:
                itunes_info = self._lookup_itunes(film.title, film.year, is_tv=is_broadcast)
                overview = overview or itunes_info.get("overview", "")
                director = director or itunes_info.get("director", "")
                poster_url = poster_url or itunes_info.get("poster_url", "")
                content_rating = content_rating or itunes_info.get("content_rating", "")
            except Exception:
                pass

        # 5. Official Wikipedia REST summary API fallback for overview/thumbnail
        if not poster_url or (not cover_only and not overview):
            try:
                wiki_info = self._lookup_wikipedia(film.title, film.year)
                overview = overview or wiki_info.get("overview", "")
                poster_url = poster_url or wiki_info.get("poster_url", "")
            except Exception:
                pass

        refined_lang = film.language
        if overview:
            detected = infer_language(film.title, film.original_title, overview)
            if detected and detected != "English":
                refined_lang = detected

        if (
            overview != film.overview
            or director != film.director
            or poster_url != film.poster_url
            or content_rating != film.content_rating
            or refined_lang != film.language
        ):
            self.db.update_enrichment(
                film.imdb_id,
                overview=overview,
                director=director,
                poster_url=poster_url,
                content_rating=content_rating,
                language=refined_lang,
            )
            film.overview = overview
            film.director = director
            film.poster_url = poster_url
            film.content_rating = content_rating
            film.language = refined_lang
        return film

    def fetch_poster_bytes(self, poster_url: str) -> bytes | None:
        """Fetch and persistently cache poster image bytes."""
        if not poster_url:
            return None
        try:
            return self.http.get_bytes(poster_url, ttl_seconds=30 * 24 * 3600)
        except Exception:
            return None

    def _lookup_imdb_suggestion(self, imdb_id: str) -> dict[str, str]:
        data = self.http.get_json(
            IMDB_SUGGESTION_URL.format(imdb_id=imdb_id),
            ttl_seconds=30 * 24 * 3600,
        )
        items = data.get("d") or []
        for item in items:
            if item.get("id") != imdb_id:
                continue
            img_info = item.get("i")
            if isinstance(img_info, dict) and img_info.get("imageUrl"):
                raw_url = str(img_info["imageUrl"])
                # Request crisp 420px-wide poster so images load fast and stay light in cache
                sized_url = re.sub(r"\._V1_\.(jpg|jpeg|png)$", r"._V1_UX420_.\1", raw_url)
                return {"poster_url": sized_url}
        return {}

    def _lookup_tvmaze(self, title: str) -> dict[str, str]:
        data = self.http.get_json(
            TVMAZE_SEARCH_URL,
            params={"q": title},
            ttl_seconds=14 * 24 * 3600,
        )
        if not isinstance(data, dict):
            return {}
        img = data.get("image") or {}
        poster = str(img.get("medium") or img.get("original") or "")
        summary_html = str(data.get("summary") or "")
        overview = re.sub(r"<[^>]+>", "", summary_html).strip()
        return {"poster_url": poster, "overview": overview}

    def _lookup_itunes(self, title: str, year: int | None, *, is_tv: bool = False) -> dict[str, str]:
        query = f"{title} {year}" if (year and not is_tv) else title
        params: dict[str, object] = {
            "term": query,
            "media": "tvShow" if is_tv else "movie",
            "limit": 6,
            "country": "US",
        }
        if not is_tv:
            params["entity"] = "movie"
        data = self.http.get_json(
            ITUNES_SEARCH_URL,
            params=params,
            ttl_seconds=14 * 24 * 3600,
        )
        results = data.get("results") or []
        if not results:
            return {}

        target_norm = _normalize_title(title)
        best = None
        best_score = -1
        for item in results:
            track = str(item.get("trackName") or item.get("collectionName") or "")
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
