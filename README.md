<p align="center">
  <img src="docs/images/hero.png" alt="Film Counsel" width="100%" />
</p>

# Film Counsel

A desktop movie discovery and recommendation app. Built as a full rewrite of my old [movie-suggestion-system](https://github.com/solustrin/movie-suggestion-system), with a local catalog, proper desktop UI, and recommendations that adapt to what you watch.

## Download

Grab `FilmCounsel.exe` from the [latest release](https://github.com/solustrin/FilmCounsel/releases/latest) and run it directly (no installer required).

## What it does

- Browse and search thousands of movies across 26 genres, with filters for language, rating, runtime, and a **Surprise** button when you can't decide.
- **For You** gives personalized picks once you've added a few movies to your library or answered a quick taste setup.
- Click any movie to read the synopsis, leave a star rating or notes, and pull up similar titles.
- Keep a **Watchlist** (To Watch / Watched), revisit recent sessions, import an old `watchlist.txt`, or export to Markdown / CSV.

<p align="center">
  <img src="docs/images/detail.png" alt="Film Counsel movie details view" width="100%" />
</p>

## Running from source

```bash
git clone https://github.com/solustrin/FilmCounsel.git
cd FilmCounsel
pip install -r requirements.txt
python app.py
```

There's also a terminal mode (`python app.py --cli`) and a `--no-splash` flag if you want to skip the startup screen.
