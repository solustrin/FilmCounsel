"""CounselEngine: personalized, explainable, diversity-aware film recommendation engine.

Upgrades the original random.sample() picker with:
- Bayesian IMDb weighted quality scoring
- Learned taste profile from user's watchlist, watched films, and 1-5 star ratings
- Exclusion of already watched & dismissed films
- Curated mood presets (Tailored Counsel, Essential Cinema, Hidden Gems, Under 100 Min, Classics, Modern)
- Content-based "Find Similar Films" using genre Jaccard similarity + era/director/runtime proximity
"""

from __future__ import annotations

import math
import random
from collections import Counter

from film_counsel.database import FilmDatabase
from film_counsel.models import (
    COUNSEL_PRESETS,
    CounselPreset,
    Film,
    FilterQuery,
    TasteProfile,
    WatchlistEntry,
)

MIN_LIBRARY_FOR_COUNSEL = 3


class CounselEngine:
    """Computes explainable film recommendations purely locally in Python."""

    def __init__(self, db: FilmDatabase) -> None:
        self.db = db

    def calibration_status(self, taste_profile: TasteProfile | None = None) -> dict[str, object]:
        """Determine whether Counsel has enough preference signal to recommend reliably."""
        entries = self.db.get_watchlist()
        library_count = len(entries)
        profile_done = bool(taste_profile and taste_profile.completed and taste_profile.favorite_genres)
        ready = profile_done or library_count >= MIN_LIBRARY_FOR_COUNSEL
        return {
            "ready": ready,
            "library_count": library_count,
            "required_library": MIN_LIBRARY_FOR_COUNSEL,
            "profile_completed": profile_done,
        }

    def recommend(
        self,
        *,
        preset_key: str = "for_you",
        genres: tuple[str, ...] = (),
        language: str = "",
        count: int = 9,
        include_watchlist: bool = False,
        shuffle_variety: bool = False,
        taste_profile: TasteProfile | None = None,
        require_calibration: bool = False,
    ) -> list[Film]:
        """Generate ranked, explained recommendations for a Counsel preset or genre lens."""
        if require_calibration and not self.calibration_status(taste_profile)["ready"]:
            return []

        preset = next((p for p in COUNSEL_PRESETS if p.key == preset_key), COUNSEL_PRESETS[0])
        watchlist_entries = self.db.get_watchlist()
        dismissed_ids = self.db.get_dismissed_ids()

        excluded_ids = set(dismissed_ids)
        for entry in watchlist_entries:
            if entry.status == "watched" or not include_watchlist:
                excluded_ids.add(entry.film.imdb_id)

        effective_language = language or (
            taste_profile.preferred_language if taste_profile else ""
        )
        query = FilterQuery(
            genres=genres or preset.genres,
            genre_match_all=False if len(genres) > 2 else True,
            language=effective_language,
            year_min=preset.year_min,
            year_max=preset.year_max,
            min_rating=preset.min_rating,
            min_votes=preset.min_votes,
            max_runtime=preset.max_runtime,
            sort_by="counsel_score",
            order="desc",
            limit=max(450, count * 6),
        )
        candidates = [
            f
            for f in self.db.query_films(query)
            if f.imdb_id not in excluded_ids
            and (preset.max_votes is None or f.votes <= preset.max_votes)
        ]

        # Graceful fallback if strict preset filter yields too few films
        if len(candidates) < count:
            fallback_query = FilterQuery(
                genres=genres,
                genre_match_all=False,
                language=effective_language,
                year_min=preset.year_min,
                year_max=preset.year_max,
                max_runtime=preset.max_runtime,
                sort_by="counsel_score",
                order="desc",
                limit=max(350, count * 4),
            )
            seen = {f.imdb_id for f in candidates}
            for f in self.db.query_films(fallback_query):
                if f.imdb_id not in excluded_ids and f.imdb_id not in seen:
                    candidates.append(f)
                    seen.add(f.imdb_id)

        if not candidates:
            return []

        genre_weights, era_pref, director_weights = self._build_taste_profile(
            watchlist_entries, taste_profile
        )
        scored: list[tuple[float, Film]] = []

        for film in candidates:
            base_quality = film.counsel_score or FilmDatabase.compute_counsel_score(
                film.rating, film.votes
            )
            affinity = 0.0
            reasons: list[str] = []

            # Genre affinity learned from user library + Taste Calibration
            if genre_weights and film.genres:
                g_score = sum(genre_weights.get(g, 0.0) for g in film.genres) / len(film.genres)
                affinity += g_score * 1.55
                matched = [g for g in film.genres if genre_weights.get(g, 0.0) > 0.25]
                if matched:
                    reasons.append(f"Matches your taste in {', '.join(matched[:2])}")

            # Explicit Taste Profile era, runtime, and discovery style weighting
            if taste_profile and taste_profile.completed:
                if taste_profile.era_preference == "modern" and film.year and film.year >= 2014:
                    affinity += 0.55
                elif taste_profile.era_preference == "nineties_2010s" and film.year and 1990 <= film.year <= 2014:
                    affinity += 0.55
                elif taste_profile.era_preference == "classics" and film.year and film.year < 1990:
                    affinity += 0.60

                if taste_profile.runtime_preference == "short" and film.runtime_min and film.runtime_min <= 105:
                    affinity += 0.45
                elif taste_profile.runtime_preference == "standard" and film.runtime_min and 100 <= film.runtime_min <= 140:
                    affinity += 0.35
                elif taste_profile.runtime_preference == "epic" and film.runtime_min and film.runtime_min >= 140:
                    affinity += 0.45

                if taste_profile.discovery_style == "hidden_gems" and 5000 <= film.votes <= 220000:
                    affinity += 0.55
                elif taste_profile.discovery_style == "acclaimed" and film.votes >= 350000:
                    affinity += 0.35

            # Director affinity
            if film.director and film.director in director_weights:
                affinity += director_weights[film.director] * 1.1
                reasons.append(f"Directed by {film.director}")

            # Era preference
            if era_pref is not None and film.year is not None:
                decade_gap = abs(film.year - era_pref) / 15.0
                affinity += max(0.0, 0.35 - 0.1 * decade_gap)

            # Preset-specific emphasis
            if preset.key == "hidden_gems" and film.rating is not None:
                gem_bonus = max(0.0, (film.rating - 7.3) * 0.85) + (
                    0.45 if 5000 <= film.votes <= 140000 else 0.0
                )
                affinity += gem_bonus
                reasons.append("High acclaim with a smaller mainstream footprint")
            elif preset.key == "tight_runtime" and film.runtime_min:
                reasons.append(f"Crisp {film.formatted_runtime} runtime")
            elif preset.key == "classics" and film.year:
                reasons.append(f"Landmark {film.year} classic")
            elif preset.key == "modern_standouts" and film.year:
                reasons.append(f"Standout {film.year} release")
            elif preset.key == "acclaimed":
                reasons.append(f"Rated {film.formatted_rating} across {film.formatted_votes} votes")

            if not reasons:
                if film.rating and film.rating >= 8.2:
                    reasons.append(f"Top-tier consensus ({film.formatted_rating}/10)")
                elif film.genres:
                    reasons.append(f"Strong {' / '.join(film.genres[:2])} pick")
                else:
                    reasons.append("Balanced Counsel pick")

            jitter = random.uniform(0.0, 0.55) if shuffle_variety else 0.0
            final_score = base_quality + affinity + jitter
            film.match_reason = reasons[0]
            scored.append((final_score, film))

        scored.sort(key=lambda item: item[0], reverse=True)

        # Diversity-aware greedy selection so one genre or director does not monopolize the picks
        picked: list[Film] = []
        primary_genre_counts: Counter[str] = Counter()
        director_counts: Counter[str] = Counter()

        pool = list(scored)
        while pool and len(picked) < count:
            best_idx = 0
            best_adj = -1e9
            for i, (raw_s, cand) in enumerate(pool[:60]):
                penalty = 0.0
                if cand.genres:
                    penalty += primary_genre_counts[cand.genres[0]] * 0.28
                if cand.director:
                    penalty += director_counts[cand.director] * 0.9
                adj = raw_s - penalty
                if adj > best_adj:
                    best_adj = adj
                    best_idx = i
            _, chosen = pool.pop(best_idx)
            picked.append(chosen)
            if chosen.genres:
                primary_genre_counts[chosen.genres[0]] += 1
            if chosen.director:
                director_counts[chosen.director] += 1

        return picked

    def recommend_from_list(self, films: list[Film], count: int = 3) -> list[Film]:
        """Smart weighted picks from an existing browse result set (upgrades random.sample)."""
        if not films:
            return []
        watchlist_entries = self.db.get_watchlist()
        genre_weights, _, _ = self._build_taste_profile(watchlist_entries)

        weighted: list[tuple[float, Film]] = []
        for film in films:
            score = film.counsel_score or FilmDatabase.compute_counsel_score(
                film.rating, film.votes
            )
            if genre_weights and film.genres:
                score += sum(genre_weights.get(g, 0.0) for g in film.genres) / len(film.genres)
            score += random.uniform(0.0, 0.35)
            weighted.append((score, film))

        weighted.sort(key=lambda x: x[0], reverse=True)
        return [f for _, f in weighted[: min(count, len(weighted))]]

    def find_similar(self, seed_film: Film, count: int = 24) -> list[Film]:
        """Content-based similar films using genre Jaccard, director match, era, and runtime."""
        if not seed_film.genres:
            return []
        candidates = self.db.query_films(
            FilterQuery(
                genres=seed_film.genres,
                genre_match_all=False,
                sort_by="counsel_score",
                order="desc",
                limit=max(450, count * 10),
            )
        )
        seed_set = set(seed_film.genres)
        ranked: list[tuple[float, Film]] = []

        for cand in candidates:
            if cand.imdb_id == seed_film.imdb_id:
                continue
            cand_set = set(cand.genres)
            union = seed_set | cand_set
            jaccard = len(seed_set & cand_set) / len(union) if union else 0.0

            score = jaccard * 4.0
            reasons: list[str] = []
            shared = sorted(seed_set & cand_set)
            if shared:
                reasons.append(f"Shares {', '.join(shared[:2])}")

            if seed_film.director and cand.director and seed_film.director == cand.director:
                score += 2.2
                reasons.insert(0, f"Same director ({cand.director})")

            if seed_film.year and cand.year:
                gap = abs(seed_film.year - cand.year)
                score += max(0.0, 0.9 - (gap / 30.0))

            if seed_film.runtime_min and cand.runtime_min:
                rt_gap = abs(seed_film.runtime_min - cand.runtime_min)
                score += max(0.0, 0.4 - (rt_gap / 90.0))

            quality = cand.counsel_score or FilmDatabase.compute_counsel_score(
                cand.rating, cand.votes
            )
            score += (quality / 10.0) * 1.4
            cand.match_reason = reasons[0] if reasons else "Related catalog pick"
            ranked.append((score, cand))

        ranked.sort(key=lambda x: x[0], reverse=True)
        return [f for _, f in ranked[:count]]

    def surprise_genre(self) -> str:
        """Pick an engaging genre that actually has films in the catalog."""
        from film_counsel.config import ALL_GENRES

        shuffled = list(ALL_GENRES)
        random.shuffle(shuffled)
        for genre in shuffled:
            if self.db.query_films(FilterQuery(genres=(genre,), limit=1)):
                return genre
        return "Drama"

    @staticmethod
    def _build_taste_profile(
        entries: list[WatchlistEntry],
        explicit_profile: TasteProfile | None = None,
    ) -> tuple[dict[str, float], float | None, dict[str, float]]:
        """Derive normalized genre weights, preferred era, and director weights from library + quiz."""
        genre_totals: Counter[str] = Counter()
        director_totals: Counter[str] = Counter()
        weighted_years: list[tuple[int, float]] = []

        if explicit_profile and explicit_profile.completed:
            for genre in explicit_profile.favorite_genres:
                genre_totals[genre] += 1.4
            era_anchor = {
                "modern": 2020,
                "nineties_2010s": 2002,
                "classics": 1968,
            }.get(explicit_profile.era_preference)
            if era_anchor:
                weighted_years.append((era_anchor, 1.2))

        for entry in entries:
            if entry.user_rating is not None:
                # 5 stars -> +1.5, 4 -> +0.9, 3 -> +0.25, 2 -> -0.35, 1 -> -0.8
                weight = {5: 1.5, 4: 0.9, 3: 0.25, 2: -0.35, 1: -0.8}.get(entry.user_rating, 0.5)
            elif entry.status == "watched":
                weight = 0.65
            else:
                weight = 0.85  # Explicitly saved to watchlist signals strong interest

            for genre in entry.film.genres:
                genre_totals[genre] += weight
            if entry.film.director:
                director_totals[entry.film.director] += weight
            if entry.film.year and weight > 0:
                weighted_years.append((entry.film.year, weight))

        if not genre_totals and not director_totals and not weighted_years:
            return {}, None, {}

        max_abs = max((abs(v) for v in genre_totals.values()), default=1.0) or 1.0
        norm_genres = {g: round(v / max_abs, 4) for g, v in genre_totals.items()}

        norm_directors = {
            d: round(math.tanh(v / 2.0), 4)
            for d, v in director_totals.items()
            if v > 0
        }

        era_pref: float | None = None
        if weighted_years:
            total_w = sum(w for _, w in weighted_years)
            if total_w > 0:
                era_pref = sum(y * w for y, w in weighted_years) / total_w

        return norm_genres, era_pref, norm_directors
