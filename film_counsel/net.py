"""Ban-safe HTTP client with persistent SQLite caching, per-host rate limiting,
exponential backoff with jitter, and circuit breaking.

Designed exclusively for official public APIs and open datasets — never HTML scraping.
"""

from __future__ import annotations

import hashlib
import json
import random
import sqlite3
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import urlparse

import requests

from film_counsel import __user_agent__


class CircuitOpenError(RuntimeError):
    """Raised when a host circuit breaker is temporarily open due to failures or throttling."""


class _TokenBucket:
    """Thread-safe token bucket limiter for polite per-host request pacing."""

    def __init__(self, rate_per_sec: float, capacity: float) -> None:
        self.rate = max(rate_per_sec, 0.1)
        self.capacity = max(capacity, 1.0)
        self._tokens = self.capacity
        self._last = time.monotonic()
        self._lock = threading.Lock()

    def acquire(self) -> None:
        while True:
            with self._lock:
                now = time.monotonic()
                elapsed = now - self._last
                self._last = now
                self._tokens = min(self.capacity, self._tokens + elapsed * self.rate)
                if self._tokens >= 1.0:
                    self._tokens -= 1.0
                    return
                wait_for = (1.0 - self._tokens) / self.rate
            time.sleep(min(wait_for, 1.0))


@dataclass
class _CircuitState:
    consecutive_failures: int = 0
    open_until: float = 0.0


class SafeHttpClient:
    """Polite, resilient HTTP client for official APIs and open datasets."""

    # Conservative per-host rates (requests/sec, burst) to respect official endpoints.
    DEFAULT_HOST_LIMITS: dict[str, tuple[float, float]] = {
        "v3.sg.media-imdb.com": (4.0, 8.0),
        "m.media-amazon.com": (6.0, 12.0),
        "api.themoviedb.org": (4.0, 8.0),
        "api.tvmaze.com": (2.0, 4.0),
        "itunes.apple.com": (1.5, 3.0),
        "en.wikipedia.org": (2.0, 4.0),
        "datasets.imdbws.com": (1.0, 2.0),
        "image.tmdb.org": (5.0, 10.0),
    }

    def __init__(
        self,
        cache_db_path: Path,
        default_ttl_seconds: int = 7 * 24 * 3600,
        timeout: float = 12.0,
        max_retries: int = 3,
        circuit_failure_threshold: int = 4,
        circuit_cooldown_seconds: float = 120.0,
        session: requests.Session | None = None,
    ) -> None:
        self.cache_db_path = Path(cache_db_path)
        self.cache_db_path.parent.mkdir(parents=True, exist_ok=True)
        self.default_ttl_seconds = default_ttl_seconds
        self.timeout = timeout
        self.max_retries = max_retries
        self.circuit_failure_threshold = circuit_failure_threshold
        self.circuit_cooldown_seconds = circuit_cooldown_seconds

        self._session = session or requests.Session()
        self._session.headers.update(
            {
                "User-Agent": __user_agent__,
                "Accept": "application/json, */*;q=0.8",
                "Accept-Language": "en-US,en;q=0.9",
            }
        )
        self._buckets: dict[str, _TokenBucket] = {}
        self._circuits: dict[str, _CircuitState] = {}
        self._state_lock = threading.Lock()
        self._db_lock = threading.Lock()
        self._init_cache_db()

    @contextmanager
    def _cache_conn(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.cache_db_path)
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_cache_db(self) -> None:
        with self._db_lock, self._cache_conn() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS http_cache (
                    cache_key TEXT PRIMARY KEY,
                    url TEXT NOT NULL,
                    content_type TEXT,
                    body BLOB NOT NULL,
                    fetched_at REAL NOT NULL,
                    expires_at REAL NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_http_cache_expires ON http_cache(expires_at)"
            )

    def _get_bucket(self, host: str) -> _TokenBucket:
        with self._state_lock:
            bucket = self._buckets.get(host)
            if bucket is None:
                rate, burst = self.DEFAULT_HOST_LIMITS.get(host, (2.0, 4.0))
                bucket = _TokenBucket(rate_per_sec=rate, capacity=burst)
                self._buckets[host] = bucket
            return bucket

    def _check_circuit(self, host: str) -> None:
        with self._state_lock:
            state = self._circuits.get(host)
            if state and state.open_until > time.monotonic():
                remaining = int(state.open_until - time.monotonic())
                raise CircuitOpenError(
                    f"Temporarily pausing requests to {host} ({remaining}s cooldown) to protect stability."
                )

    def _record_success(self, host: str) -> None:
        with self._state_lock:
            self._circuits[host] = _CircuitState()

    def _record_failure(self, host: str, severe: bool = False) -> None:
        with self._state_lock:
            state = self._circuits.setdefault(host, _CircuitState())
            state.consecutive_failures += 2 if severe else 1
            if state.consecutive_failures >= self.circuit_failure_threshold:
                state.open_until = time.monotonic() + self.circuit_cooldown_seconds

    @staticmethod
    def _make_cache_key(url: str, params: dict[str, Any] | None) -> str:
        # Exclude sensitive API keys from stored cache key material by hashing normalized items.
        normalized_params = sorted((str(k), str(v)) for k, v in (params or {}).items())
        payload = json.dumps([url, normalized_params], separators=(",", ":"))
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def _cache_get(self, key: str) -> bytes | None:
        now = time.time()
        with self._db_lock, self._cache_conn() as conn:
            row = conn.execute(
                "SELECT body, expires_at FROM http_cache WHERE cache_key = ?",
                (key,),
            ).fetchone()
            if not row:
                return None
            body, expires_at = row
            if expires_at < now:
                conn.execute("DELETE FROM http_cache WHERE cache_key = ?", (key,))
                return None
            return bytes(body)

    def _cache_put(self, key: str, url: str, content_type: str, body: bytes, ttl: int) -> None:
        now = time.time()
        with self._db_lock, self._cache_conn() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO http_cache
                    (cache_key, url, content_type, body, fetched_at, expires_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (key, url, content_type, sqlite3.Binary(body), now, now + ttl),
            )

    def get_bytes(
        self,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        ttl_seconds: int | None = None,
        use_cache: bool = True,
    ) -> bytes:
        """Fetch bytes via cache-first, rate-limited, retry-hardened GET."""
        cache_key = self._make_cache_key(url, params)
        if use_cache:
            cached = self._cache_get(cache_key)
            if cached is not None:
                return cached

        host = urlparse(url).netloc.lower()
        self._check_circuit(host)
        bucket = self._get_bucket(host)

        last_exc: Exception | None = None
        for attempt in range(self.max_retries + 1):
            bucket.acquire()
            try:
                resp = self._session.get(
                    url,
                    params=params,
                    headers=headers,
                    timeout=self.timeout,
                )
            except requests.RequestException as exc:
                last_exc = exc
                self._record_failure(host)
                if attempt >= self.max_retries:
                    break
                time.sleep(self._backoff_delay(attempt))
                continue

            if resp.status_code == 200:
                self._record_success(host)
                data = resp.content
                if use_cache:
                    ttl = self.default_ttl_seconds if ttl_seconds is None else ttl_seconds
                    safe_url = url.split("?", 1)[0]
                    self._cache_put(
                        cache_key,
                        safe_url,
                        resp.headers.get("Content-Type", ""),
                        data,
                        ttl,
                    )
                return data

            # Respect rate limits & temporary server errors politely
            if resp.status_code in (429, 500, 502, 503, 504):
                severe = resp.status_code == 429
                self._record_failure(host, severe=severe)
                last_exc = requests.HTTPError(
                    f"HTTP {resp.status_code} from {host}", response=resp
                )
                if attempt >= self.max_retries:
                    break
                retry_after = self._parse_retry_after(resp.headers.get("Retry-After"))
                delay = retry_after if retry_after is not None else self._backoff_delay(attempt)
                time.sleep(min(delay, 15.0))
                continue

            # Hard 4xx client errors (401, 403, 404) should not be retried aggressively
            if resp.status_code == 403:
                self._record_failure(host, severe=True)
            resp.raise_for_status()

        if last_exc:
            raise last_exc
        raise RuntimeError(f"Failed to fetch {url}")

    def get_json(
        self,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        ttl_seconds: int | None = None,
        use_cache: bool = True,
    ) -> Any:
        raw = self.get_bytes(
            url,
            params=params,
            headers=headers,
            ttl_seconds=ttl_seconds,
            use_cache=use_cache,
        )
        return json.loads(raw.decode("utf-8"))

    def stream_get(self, url: str, timeout: float = 30.0) -> requests.Response:
        """Open a polite streaming response for large official dataset files."""
        host = urlparse(url).netloc.lower()
        self._check_circuit(host)
        self._get_bucket(host).acquire()
        resp = self._session.get(url, stream=True, timeout=timeout)
        if resp.status_code != 200:
            self._record_failure(host, severe=resp.status_code in (403, 429))
            resp.raise_for_status()
        self._record_success(host)
        return resp

    def cache_stats(self) -> tuple[int, int]:
        """Return (entry_count, total_bytes) currently stored in the HTTP cache."""
        with self._db_lock, self._cache_conn() as conn:
            row = conn.execute(
                "SELECT COUNT(*), COALESCE(SUM(LENGTH(body)), 0) FROM http_cache"
            ).fetchone()
            return (int(row[0]), int(row[1])) if row else (0, 0)

    def clear_cache(self) -> int:
        """Delete all cached HTTP entries and return number of rows removed."""
        with self._db_lock:
            conn = sqlite3.connect(self.cache_db_path, isolation_level=None)
            try:
                cur = conn.execute("DELETE FROM http_cache")
                removed = cur.rowcount
                conn.execute("VACUUM")
                return removed
            finally:
                conn.close()

    @staticmethod
    def _backoff_delay(attempt: int) -> float:
        base = 0.6 * (2**attempt)
        return base + random.uniform(0.0, 0.35)

    @staticmethod
    def _parse_retry_after(header_value: str | None) -> float | None:
        if not header_value:
            return None
        try:
            return max(0.5, float(header_value.strip()))
        except ValueError:
            return None
