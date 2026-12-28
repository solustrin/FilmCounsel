<p align="center">
  <img src="docs/images/banner.png" alt="Film Counsel — Movie recommendation and discovery program" width="100%" />
</p>

<p align="center">
  <a href="https://github.com/solustrin/FilmCounsel/releases/latest">
    <img src="https://img.shields.io/github/v/release/solustrin/FilmCounsel?label=Download&color=D4A359&style=for-the-badge" alt="Latest Release" />
  </a>
  <a href="https://github.com/solustrin/FilmCounsel/releases/latest">
    <img src="https://img.shields.io/badge/Windows-FilmCounsel.exe-232732?style=for-the-badge&logo=windows" alt="Windows Executable" />
  </a>
</p>

<p align="center">
  <strong>Film Counsel</strong> is a movie recommendation and discovery program built for browsing, tracking, and finding great films without clutter.
</p>

---

## Highlights

- **Discover** — Explore thousands of movies across all 26 genres with poster grid or list views, instant search, language filtering, minimum rating and runtime filters, and an animated **Surprise** picker.
- **For You** — Personal recommendations tailored around your watchlist, star ratings, and a quick taste setup across moods like *Critics' Choice*, *Hidden Gems*, *Quick Watch*, and *Late-Night Thrills*.
- **Movie Details & Similar Picks** — Click any poster to slide open its full card with poster art, language, runtime, synopsis, 5-star personal rating, auto-saved notes, and one-click **Similar Movies**.
- **Watchlist & History** — Save movies to *To Watch* or *Watched*, revisit recent discovery sessions, import legacy `watchlist.txt` files, and export your library to Markdown or CSV.
- **Customizable Workspace** — Switch between four accent themes (*Gold*, *Crimson*, *Emerald*, *Blue*), adjust poster sizes, pick your default language, and tune your catalog vote threshold.

---

## Screenshots

<table>
  <tr>
    <td width="50%">
      <img src="docs/images/detail.png" alt="Movie Detail Sheet" width="100%" />
      <p align="center"><sub><b>Movie Details & Similar Picks</b> — Slide-over synopsis, ratings, notes, and related titles</sub></p>
    </td>
    <td width="50%">
      <img src="docs/images/settings.png" alt="Settings & Customization" width="100%" />
      <p align="center"><sub><b>Settings & Preferences</b> — Accent themes, poster sizing, catalog controls, and backups</sub></p>
    </td>
  </tr>
</table>

---

## Download

1. Open the **[Releases](https://github.com/solustrin/FilmCounsel/releases/latest)** page.
2. Download **`FilmCounsel.exe`**.
3. Double-click to launch — no installation required.

---

## Keyboard Shortcuts

| Shortcut | Action |
| :--- | :--- |
| `Ctrl + F` | Focus the search bar |
| `Esc` | Close the movie detail sheet, filter drawer, or search |
| `Click Outside` | Dismiss the slide-over movie sheet |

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
