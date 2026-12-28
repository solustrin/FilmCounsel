<p align="center">
  <img src="assets/logo.png" alt="Film Counsel" width="116" />
</p>

<h1 align="center">Film Counsel</h1>

<p align="center">
  A movie recommendation and discovery program.
</p>

<p align="center">
  <img src="assets/splash.png" alt="Film Counsel" width="820" />
</p>

---

## Features

- **Discover** — Browse and search thousands of movies across 26 genres with poster grid or list views, language filters, rating and runtime filters, and Surprise picks.
- **For You** — Tailored recommendations built around your watchlist, star ratings, and a quick taste setup.
- **Similar Movies** — Click any movie to inspect its synopsis, rate it, take notes, and find closely related titles.
- **Watchlist & History** — Keep track of movies to watch or mark as watched, review recent sessions, import legacy `watchlist.txt` files, and export to Markdown or CSV.
- **Customizable Interface** — Choose your accent theme, poster size, default language, catalog vote threshold, and optional terminal mode.

---

## Download

Download the latest Windows executable from the **[Releases](https://github.com/solustrin/FilmCounsel/releases/latest)** page and run `FilmCounsel.exe` — no installation required.

---

## Running from Source

```bash
git clone https://github.com/solustrin/FilmCounsel.git
cd FilmCounsel
pip install -r requirements.txt
python app.py
```

### Launch Options

```bash
python app.py              # Desktop app
python app.py --cli        # Terminal mode
python app.py --no-splash  # Skip startup splash
```
