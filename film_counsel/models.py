"""Core domain models for Film Counsel."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(slots=True)
class Film:
    """Normalized film record stored locally and enriched on demand."""

    imdb_id: str
    title: str
    year: int | None = None
    rating: float | None = None
    votes: int = 0
    runtime_min: int | None = None
    genres: tuple[str, ...] = ()
    original_title: str = ""
    language: str = "English"
    overview: str = ""
    director: str = ""
    poster_url: str = ""
    content_rating: str = ""
    source: str = "catalog"
    counsel_score: float = 0.0
    match_reason: str = ""

    @property
    def imdb_url(self) -> str:
        return f"https://www.imdb.com/title/{self.imdb_id}/"

    @property
    def formatted_runtime(self) -> str:
        if not self.runtime_min or self.runtime_min <= 0:
            return "—"
        hours, minutes = divmod(self.runtime_min, 60)
        if hours and minutes:
            return f"{hours}h {minutes}m"
        if hours:
            return f"{hours}h"
        return f"{minutes}m"

    @property
    def formatted_votes(self) -> str:
        if self.votes >= 1_000_000:
            return f"{self.votes / 1_000_000:.1f}M"
        if self.votes >= 1_000:
            return f"{self.votes / 1_000:.0f}K"
        return str(self.votes) if self.votes > 0 else "—"

    @property
    def formatted_rating(self) -> str:
        return f"{self.rating:.1f}" if self.rating is not None else "N/A"

    @property
    def genre_line(self) -> str:
        return " · ".join(self.genres) if self.genres else "Unclassified"


@dataclass(slots=True)
class WatchlistEntry:
    """User watchlist or watched film record."""

    film: Film
    status: str = "to_watch"  # "to_watch" | "watched"
    user_rating: int | None = None  # 1..5 stars
    notes: str = ""
    added_at: str = ""
    updated_at: str = ""


@dataclass(slots=True)
class HistoryEntry:
    """Record of a past discovery or counsel session."""

    id: int
    created_at: str
    query_summary: str
    genres: tuple[str, ...]
    sort_by: str
    order: str
    result_count: int
    top_titles: tuple[str, ...] = ()


@dataclass(slots=True)
class FilterQuery:
    """Structured query for browsing the local catalog or TMDb provider."""

    search: str = ""
    genres: tuple[str, ...] = ()
    genre_match_all: bool = True
    language: str = ""
    year_min: int | None = None
    year_max: int | None = None
    min_rating: float | None = None
    min_votes: int = 0
    max_runtime: int | None = None
    sort_by: str = "counsel_score"
    order: str = "desc"
    limit: int = 36
    offset: int = 0


@dataclass(slots=True)
class TasteProfile:
    """Explicit user preference profile gathered via the Counsel Taste Calibration flow."""

    completed: bool = False
    favorite_genres: tuple[str, ...] = ()
    era_preference: str = "any"         # "any" | "modern" | "nineties_2010s" | "classics"
    runtime_preference: str = "any"     # "any" | "short" | "standard" | "epic"
    discovery_style: str = "balanced"   # "acclaimed" | "balanced" | "hidden_gems"
    preferred_language: str = ""        # "" (any) | "English" | "Japanese" | ...

    def to_dict(self) -> dict[str, object]:
        return {
            "completed": self.completed,
            "favorite_genres": list(self.favorite_genres),
            "era_preference": self.era_preference,
            "runtime_preference": self.runtime_preference,
            "discovery_style": self.discovery_style,
            "preferred_language": self.preferred_language,
        }

    @classmethod
    def from_dict(cls, data: dict[str, object] | None) -> "TasteProfile":
        if not isinstance(data, dict):
            return cls()
        genres_raw = data.get("favorite_genres")
        genres = (
            tuple(str(g) for g in genres_raw if isinstance(g, str) and g.strip())
            if isinstance(genres_raw, (list, tuple))
            else ()
        )
        return cls(
            completed=bool(data.get("completed", False)),
            favorite_genres=genres,
            era_preference=str(data.get("era_preference") or "any"),
            runtime_preference=str(data.get("runtime_preference") or "any"),
            discovery_style=str(data.get("discovery_style") or "balanced"),
            preferred_language=str(data.get("preferred_language") or ""),
        )


@dataclass(slots=True)
class CounselPreset:
    """Curated recommendation lens for the Counsel view."""

    key: str
    name: str
    tagline: str
    genres: tuple[str, ...] = field(default_factory=tuple)
    year_min: int | None = None
    year_max: int | None = None
    min_rating: float = 7.0
    min_votes: int = 10000
    max_votes: int | None = None
    max_runtime: int | None = None


COUNSEL_PRESETS: tuple[CounselPreset, ...] = (
    CounselPreset(
        key="for_you",
        name="Tailored Counsel",
        tagline="Weighted by your watchlist, ratings, and genre tastes with balanced discovery.",
        min_rating=6.8,
        min_votes=5000,
    ),
    CounselPreset(
        key="acclaimed",
        name="Essential Cinema",
        tagline="Universally acclaimed milestones with enduring critical and audience consensus.",
        min_rating=8.0,
        min_votes=80000,
    ),
    CounselPreset(
        key="hidden_gems",
        name="Hidden Gems",
        tagline="High-rated standouts that live slightly off the mainstream blockbuster radar.",
        min_rating=7.6,
        min_votes=5000,
        max_votes=140000,
    ),
    CounselPreset(
        key="tight_runtime",
        name="Under 100 Minutes",
        tagline="Crisp, focused storytelling you can finish on a weeknight.",
        min_rating=7.2,
        min_votes=10000,
        max_runtime=100,
    ),
    CounselPreset(
        key="classics",
        name="Golden Classics",
        tagline="Timeless cinema from before 1985 that shaped modern filmmaking.",
        year_max=1984,
        min_rating=7.6,
        min_votes=15000,
    ),
    CounselPreset(
        key="modern_standouts",
        name="Modern Standouts",
        tagline="Sharp contemporary films from 2015 onward worth prioritizing.",
        year_min=2015,
        min_rating=7.4,
        min_votes=20000,
    ),
)
