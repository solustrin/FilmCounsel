<p align="center">
  <img src="assets/logo.png" alt="Film Counsel Logo" width="128" />
</p>

<h1 align="center">Film Counsel</h1>

<p align="center">
  <strong>Ban-safe, local-first Python film discovery and recommendation system.</strong><br/>
  Upgraded evolution of <a href="https://github.com/solustrin/movie-suggestion-system">movie-suggestion-system</a> — 100% Python, zero HTML scraping, handcrafted editorial desktop UI.
</p>

<p align="center">
  <img src="assets/splash.png" alt="Film Counsel Splash Art" width="840" />
</p>

---

## Why Film Counsel?

The original `movie-suggestion-system` scraped live IMDb HTML search pages with BeautifulSoup, which breaks whenever markup changes and exposes users to AWS WAF challenges or IP blocks.

**Film Counsel** replaces scraping completely with a stable, zero-ban architecture written 100% in Python:

| Capability | Original (`movie-suggestion-system`) | Film Counsel v2.0 |
| --- | --- | --- |
| **Data Source** | Live IMDb HTML scraping (`requests` + `BeautifulSoup`) | **Zero scraping** — bundled curated starter catalog + 1-click streaming sync from official **IMDb Non-Commercial Datasets** (`datasets.imdbws.com`) |
| **Ban / Rate-Limit Protection** | None (raw unthrottled requests) | Per-host **token-bucket rate limiter**, persistent **SQLite TTL cache**, exponential backoff with `Retry-After`, and **circuit breaker** |
| **Recommendations** | Uniform `random.sample()` | **CounselEngine** — IMDb Bayesian weighted score + taste profile learned from your watchlist & 1–5★ ratings + 6 mood presets + **Find Similar Films** |
| **Metadata & Posters** | Title, URL, rating only | Official zero-key **Apple iTunes Search API** & **Wikipedia REST API** + optional **TMDb API v3** key, with typographic poster fallbacks offline |
| **Interface** | Terminal prompts only | Native **PySide6 (Qt6)** editorial desktop app with custom splash screen **+ full `--cli` terminal mode** |
| **Library & History** | Flat `watchlist.txt` & `history/*.txt` files | Indexed **SQLite** database (`To Watch` / `Watched`, ratings, notes, history) + **legacy `watchlist.txt` importer** + Markdown / CSV / JSON export |

---

## Quick Start

### 1. Install Dependencies

Requires **Python 3.11+**.

```bash
pip install -r requirements.txt
```

### 2. Launch Film Counsel

```bash
# Launch the desktop application (with dynamic splash screen)
python app.py

# Or run as a Python module
python -m film_counsel

# Launch interactive terminal mode
python app.py --cli

# Skip the splash screen
python app.py --no-splash
```

---

## Zero-Scraping Data Architecture

1. **Instant Offline Starter Catalog** (`film_counsel/seed_catalog.py`)
   Ships with a curated catalog covering all 26 classic genres so you can browse, filter, and receive recommendations immediately on first launch—even with no internet connection.
2. **Official IMDb Non-Commercial Datasets** (`film_counsel/providers/imdb_datasets.py`)
   Open **Data & Sync → Sync Official IMDb Dataset** to stream `title.ratings.tsv.gz` and `title.basics.tsv.gz` directly from `https://datasets.imdbws.com/` into your local SQLite index. Once synced, querying 25,000+ feature films happens in milliseconds locally with zero requests to `imdb.com`.
3. **Polite Official Enrichment** (`film_counsel/providers/enrichment.py`)
   Clicking a film optionally fetches high-resolution posters, directors, content ratings, and synopses from official public JSON endpoints (Apple iTunes Search API, Wikipedia REST API, and optionally TMDb API v3 when you supply a free key). Every response is cached locally in SQLite and guarded by `SafeHttpClient`.

---

## Project Structure

```text
FilmCounsel/
├── app.py                          # Main desktop & CLI launcher
├── assets/
│   ├── logo.png                    # Film Counsel brand mark
│   ├── logo.ico                    # Multi-resolution desktop icon
│   └── splash.png                  # Dynamic 16:9 splash screen key art
├── scripts/
│   └── generate_art.py             # Pure-Python Qt6 + Pillow artwork generator
├── film_counsel/
│   ├── config.py                   # Persistent JSON settings & platform data paths
│   ├── models.py                   # Domain models & Counsel presets
│   ├── net.py                      # SafeHttpClient (cache, rate limit, retries, circuit breaker)
│   ├── database.py                 # Local SQLite catalog, watchlist, and session history
│   ├── seed_catalog.py             # Offline starter catalog across all 26 genres
│   ├── recommender.py              # CounselEngine (Bayesian score, taste profile, similar films)
│   ├── exporters.py                # Markdown/CSV/JSON export + legacy watchlist.txt import
│   ├── cli.py                      # Interactive terminal mode
│   ├── providers/
│   │   ├── imdb_datasets.py        # Official datasets.imdbws.com streaming importer
│   │   ├── tmdb_provider.py        # Optional official TMDb API v3 provider
│   │   └── enrichment.py           # Zero-key Apple iTunes + Wikipedia REST enricher
│   └── ui/
│       ├── theme.py                # Editorial cinema QSS theme & typographic poster painter
│       ├── splash.py               # Dynamic frameless startup splash screen
│       ├── workers.py              # Background QThreadPool workers
│       ├── widgets.py              # GenrePillBar, FilmCard, StarRatingBar, DetailInspector
│       └── main_window.py          # Discover, Counsel Picks, Watchlist, History, Data & Sync
└── tests/                          # Automated pytest suite
```

---

## Running Tests

```bash
pip install pytest
pytest
```

## Regenerating Branding Artwork

The logo, app icon, and 16:9 splash screen art are generated programmatically in pure Python (PySide6 QPainter + NumPy + Pillow):

```bash
python scripts/generate_art.py
```
