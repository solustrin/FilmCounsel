"""Tests for official IMDb non-commercial gzipped TSV stream parsers."""

from __future__ import annotations

import gzip
import io

from film_counsel.providers.imdb_datasets import parse_basics_stream, parse_ratings_stream


def _gz_bytes(text: str) -> io.BytesIO:
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb") as gz:
        gz.write(text.encode("utf-8"))
    buf.seek(0)
    return buf


def test_parse_ratings_and_basics_streams():
    ratings_tsv = (
        "tconst\taverageRating\tnumVotes\n"
        "tt0000001\t8.4\t50000\n"
        "tt0000002\t9.1\t200\n"       # below min_votes
        "tt0000003\t7.8\t12000\n"     # tvEpisode -> ignored
        "tt0000004\t8.0\t15000\n"     # adult -> ignored
        "tt0000005\t7.5\t9000\n"      # tvMovie -> optional
    )
    ratings = parse_ratings_stream(_gz_bytes(ratings_tsv), min_votes=5000)
    assert set(ratings.keys()) == {"tt0000001", "tt0000003", "tt0000004", "tt0000005"}

    basics_tsv = (
        "tconst\ttitleType\tprimaryTitle\toriginalTitle\tisAdult\tstartYear\tendYear\truntimeMinutes\tgenres\n"
        "tt0000001\tmovie\tSolaris\tSolaris\t0\t1972\t\\N\t167\tDrama,Mystery,Sci-Fi\n"
        "tt0000003\ttvEpisode\tPilot\tPilot\t0\t2010\t\\N\t45\tDrama\n"
        "tt0000004\tmovie\tAdultFilm\tAdultFilm\t1\t2005\t\\N\t90\tDrama\n"
        "tt0000005\ttvMovie\tSmall Screen Gem\tSmall Screen Gem\t0\t2019\t\\N\t94\tComedy,Drama\n"
    )

    collected = []
    count = parse_basics_stream(
        _gz_bytes(basics_tsv),
        ratings,
        include_tv_movies=False,
        on_batch=collected.extend,
    )
    assert count == 1
    assert collected[0].imdb_id == "tt0000001"
    assert collected[0].title == "Solaris"
    assert collected[0].genres == ("Drama", "Mystery", "Sci-Fi")
    assert collected[0].runtime_min == 167

    collected_tv = []
    count_tv = parse_basics_stream(
        _gz_bytes(basics_tsv),
        ratings,
        include_tv_movies=True,
        on_batch=collected_tv.extend,
    )
    assert count_tv == 2
