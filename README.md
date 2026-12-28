<p align="center">
  <img src="assets/logo.png" alt="Film Counsel" width="116" />
</p>

<h1 align="center">Film Counsel</h1>

<p align="center">
  A clean Python movie recommendation and discovery app.
</p>

<p align="center">
  <img src="assets/splash.png" alt="Film Counsel" width="820" />
</p>

---

## Features

- **Discover Movies** — Browse and search across 26 genres with poster grid or list views, rating and runtime filters, and flexible sorting.
- **Personalized Counsel Picks** — Learns from your watchlist, star ratings, or a quick 4-question taste setup before recommending films tailored to you.
- **Similar Films** — Pick any movie to find closely related titles by genre, era, and direction.
- **Watchlist & History** — Track movies to watch or mark as watched, add 1–5 star ratings and notes, import legacy `watchlist.txt` files, and export to Markdown, CSV, or JSON.
- **Expandable Catalog** — Ships ready to use out of the box, with one-click full catalog updates directly inside the app.
- **Desktop & Terminal Modes** — Includes both the PySide6 desktop app and an interactive CLI.

---

## Getting Started

Requires **Python 3.11+**.

```bash
git clone https://github.com/solustrin/FilmCounsel.git
cd FilmCounsel
pip install -r requirements.txt
```

### Run

```bash
# Desktop app
python app.py

# Terminal mode
python app.py --cli

# Skip startup splash
python app.py --no-splash
```

---

## Tests

```bash
pip install pytest
pytest
```
