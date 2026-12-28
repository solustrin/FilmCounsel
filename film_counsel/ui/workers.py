"""Background Qt workers keeping all network and dataset sync operations off the UI thread."""

from __future__ import annotations

from PySide6.QtCore import QObject, QRunnable, Signal
from PySide6.QtGui import QImage

from film_counsel.database import FilmDatabase
from film_counsel.models import Film
from film_counsel.net import SafeHttpClient
from film_counsel.providers.enrichment import FilmEnricher
from film_counsel.providers.imdb_datasets import SyncResult, sync_official_imdb_datasets


class _EnrichSignals(QObject):
    finished = Signal(object)  # Film


class EnrichFilmWorker(QRunnable):
    """Enriches a film's synopsis, director, and poster URL on demand or in background."""

    def __init__(
        self,
        enricher: FilmEnricher,
        film: Film,
        *,
        allow_network: bool = True,
        cover_only: bool = False,
    ) -> None:
        super().__init__()
        self.enricher = enricher
        self.film = film
        self.allow_network = allow_network
        self.cover_only = cover_only
        self.signals = _EnrichSignals()

    def run(self) -> None:
        try:
            updated = self.enricher.enrich_film(
                self.film,
                allow_network=self.allow_network,
                cover_only=self.cover_only,
            )
        except Exception:
            updated = self.film
        self.signals.finished.emit(updated)


class _PosterSignals(QObject):
    loaded = Signal(str, QImage)  # imdb_id, image


class PosterWorker(QRunnable):
    """Fetches and decodes a cached movie poster image off the UI thread."""

    def __init__(self, enricher: FilmEnricher, imdb_id: str, poster_url: str) -> None:
        super().__init__()
        self.enricher = enricher
        self.imdb_id = imdb_id
        self.poster_url = poster_url
        self.signals = _PosterSignals()

    def run(self) -> None:
        raw = self.enricher.fetch_poster_bytes(self.poster_url)
        if not raw:
            return
        img = QImage.fromData(raw)
        if not img.isNull():
            self.signals.loaded.emit(self.imdb_id, img)


class _SyncSignals(QObject):
    progress = Signal(str, int, int)
    finished = Signal(object)  # SyncResult
    failed = Signal(str)


class ImdbSyncWorker(QRunnable):
    """Streams and indexes official IMDb non-commercial TSV.gz datasets in the background."""

    def __init__(
        self,
        db: FilmDatabase,
        http: SafeHttpClient,
        *,
        min_votes: int = 5000,
        include_tv_movies: bool = False,
    ) -> None:
        super().__init__()
        self.db = db
        self.http = http
        self.min_votes = min_votes
        self.include_tv_movies = include_tv_movies
        self.signals = _SyncSignals()

    def run(self) -> None:
        try:
            result: SyncResult = sync_official_imdb_datasets(
                self.db,
                self.http,
                min_votes=self.min_votes,
                include_tv_movies=self.include_tv_movies,
                progress=lambda stage, cur, tot: self.signals.progress.emit(stage, cur, tot),
            )
            self.signals.finished.emit(result)
        except Exception as exc:
            self.signals.failed.emit(str(exc))
