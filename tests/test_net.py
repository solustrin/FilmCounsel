"""Tests for SafeHttpClient caching, retries, and circuit breaker protection."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest
import requests

from film_counsel.net import CircuitOpenError, SafeHttpClient


def _mock_response(status: int, content: bytes = b'{"ok": true}', headers: dict | None = None):
    resp = MagicMock(spec=requests.Response)
    resp.status_code = status
    resp.content = content
    resp.headers = headers or {"Content-Type": "application/json"}
    if status >= 400:
        resp.raise_for_status.side_effect = requests.HTTPError(f"HTTP {status}", response=resp)
    return resp


def test_http_cache_prevents_duplicate_network_calls(tmp_path: Path):
    session = MagicMock(spec=requests.Session)
    session.headers = {}
    session.get.return_value = _mock_response(200, b'{"title": "Inception"}')

    client = SafeHttpClient(tmp_path / "cache.db", session=session, max_retries=0)
    first = client.get_json("https://itunes.apple.com/search", params={"term": "Inception"})
    second = client.get_json("https://itunes.apple.com/search", params={"term": "Inception"})

    assert first == {"title": "Inception"}
    assert second == {"title": "Inception"}
    assert session.get.call_count == 1

    count, total_bytes = client.cache_stats()
    assert count == 1
    assert total_bytes > 0
    assert client.clear_cache() == 1


def test_retries_on_429_and_succeeds(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("film_counsel.net.time.sleep", lambda _s: None)
    session = MagicMock(spec=requests.Session)
    session.headers = {}
    session.get.side_effect = [
        _mock_response(429, b"slow down", headers={"Retry-After": "1"}),
        _mock_response(200, b'{"recovered": true}'),
    ]

    client = SafeHttpClient(tmp_path / "cache.db", session=session, max_retries=2)
    data = client.get_json("https://api.themoviedb.org/3/movie/1")
    assert data == {"recovered": True}
    assert session.get.call_count == 2


def test_circuit_breaker_opens_after_repeated_failures(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("film_counsel.net.time.sleep", lambda _s: None)
    session = MagicMock(spec=requests.Session)
    session.headers = {}
    session.get.return_value = _mock_response(403, b"forbidden")

    client = SafeHttpClient(
        tmp_path / "cache.db",
        session=session,
        max_retries=0,
        circuit_failure_threshold=2,
        circuit_cooldown_seconds=60.0,
    )

    with pytest.raises(requests.HTTPError):
        client.get_bytes("https://example.org/test", use_cache=False)

    with pytest.raises(CircuitOpenError):
        client.get_bytes("https://example.org/test", use_cache=False)
