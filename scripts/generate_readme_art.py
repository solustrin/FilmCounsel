"""Generate rich README hero banner and live app preview screenshots into docs/images/."""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image, ImageDraw, ImageFilter
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PySide6.QtWidgets import QApplication

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from film_counsel.config import AppSettings, get_app_data_dir, get_assets_dir
from film_counsel.database import FilmDatabase
from film_counsel.net import SafeHttpClient
from film_counsel.seed_catalog import ensure_seeded
from film_counsel.ui.fonts import UI_FONT, load_custom_fonts
from film_counsel.ui.main_window import FilmCounselWindow
from film_counsel.ui.theme import build_stylesheet

OUT_DIR = ROOT / "docs" / "images"


def _pump_events(app: QApplication, duration_sec: float) -> None:
    deadline = time.monotonic() + duration_sec
    while time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.02)


def _round_corners_rgba(img: Image.Image, radius: int) -> Image.Image:
    rgba = img.convert("RGBA")
    mask = Image.new("L", rgba.size, 0)
    draw = ImageDraw.Draw(mask)
    draw.rounded_rectangle([(0, 0), (rgba.width - 1, rgba.height - 1)], radius=radius, fill=255)
    rgba.putalpha(mask)
    return rgba


def _add_drop_shadow(
    canvas: Image.Image,
    card: Image.Image,
    pos: tuple[int, int],
    *,
    radius: int = 18,
    shadow_blur: int = 26,
    shadow_offset: tuple[int, int] = (0, 16),
    shadow_alpha: int = 175,
    rim_color: tuple[int, int, int, int] = (212, 163, 89, 85),
) -> None:
    rounded = _round_corners_rgba(card, radius)
    x, y = pos

    pad = shadow_blur * 2 + 24
    sh = Image.new("RGBA", (rounded.width + pad * 2, rounded.height + pad * 2), (0, 0, 0, 0))
    sh_draw = ImageDraw.Draw(sh)
    sh_draw.rounded_rectangle(
        [(pad, pad), (pad + rounded.width - 1, pad + rounded.height - 1)],
        radius=radius,
        fill=(0, 0, 0, shadow_alpha),
    )
    sh = sh.filter(ImageFilter.GaussianBlur(shadow_blur))
    canvas.alpha_composite(sh, (x - pad + shadow_offset[0], y - pad + shadow_offset[1]))
    canvas.alpha_composite(rounded, (x, y))

    # Crisp 1px warm metallic rim around card
    overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    od.rounded_rectangle(
        [(x, y), (x + rounded.width - 1, y + rounded.height - 1)],
        radius=radius,
        outline=rim_color,
        width=2,
    )
    canvas.alpha_composite(overlay)


def capture_live_screenshots(app: QApplication) -> tuple[Path, Path, Path]:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    live_data = get_app_data_dir()

    with tempfile.TemporaryDirectory(prefix="fc_readme_shots_") as tmp:
        tmp_dir = Path(tmp)
        for fname in ("catalog.db", "http_cache.db"):
            src = live_data / fname
            if src.exists():
                shutil.copy2(src, tmp_dir / fname)

        settings = AppSettings(
            accent_theme="gold",
            poster_size="standard",
            view_mode="grid",
            min_votes_sync=5000,
            auto_sync_on_startup=False,
            enable_online_enrichment=False,
            enable_animations=False,
            show_splash=False,
        )
        settings.save(tmp_dir)

        app.setStyleSheet(build_stylesheet(settings.accent_theme))
        db = FilmDatabase(tmp_dir / "catalog.db")
        ensure_seeded(db)
        http = SafeHttpClient(tmp_dir / "http_cache.db", default_ttl_seconds=168 * 3600)

        window = FilmCounselWindow(db=db, http=http, settings=settings, data_dir=tmp_dir)
        window.resize(1360, 820)
        window.show()
        _pump_events(app, 0.35)

        # Synchronously hydrate cached posters onto visible tiles for guaranteed crispness
        for film in window._last_discover_films[:20]:
            if film.poster_url:
                raw = http.get_bytes(film.poster_url)
                if raw:
                    img = QImage.fromData(raw)
                    if not img.isNull():
                        window._on_poster_loaded(film.imdb_id, img)
        _pump_events(app, 0.4)

        discover_path = OUT_DIR / "discover.png"
        window.grab().save(str(discover_path), "PNG")

        # Open slide-over detail sheet on a richly populated film (Dark Knight / Interstellar / Shawshank)
        target = next(
            (f for f in window._last_discover_films if f.title in ("The Dark Knight", "Interstellar", "Inception")),
            window._last_discover_films[0],
        )
        window._open_film_detail(target)
        _pump_events(app, 0.5)
        if target.poster_url:
            raw = http.get_bytes(target.poster_url)
            if raw:
                img = QImage.fromData(raw)
                if not img.isNull():
                    window._on_poster_loaded(target.imdb_id, img)
        _pump_events(app, 0.2)
        detail_path = OUT_DIR / "detail.png"
        window.grab().save(str(detail_path), "PNG")

        # Close detail sheet & capture Settings view with realistic checked toggles & stats
        window.detail_sheet.hide()
        for film in window._last_discover_films[:5]:
            db.add_to_watchlist(film.imdb_id, status="to_watch")
        for film in window._last_discover_films[5:9]:
            db.add_to_watchlist(film.imdb_id, status="watched", user_rating=5)
        window.cfg_splash_chk.blockSignals(True)
        window.cfg_anim_chk.blockSignals(True)
        window.auto_sync_chk.blockSignals(True)
        window.enrichment_chk.blockSignals(True)
        window.cfg_splash_chk.setChecked(True)
        window.cfg_anim_chk.setChecked(True)
        window.auto_sync_chk.setChecked(True)
        window.enrichment_chk.setChecked(True)
        window.cfg_splash_chk.blockSignals(False)
        window.cfg_anim_chk.blockSignals(False)
        window.auto_sync_chk.blockSignals(False)
        window.enrichment_chk.blockSignals(False)
        window._switch_page(3)
        window.refresh_data_stats()
        _pump_events(app, 0.35)
        settings_path = OUT_DIR / "settings.png"
        window.grab().save(str(settings_path), "PNG")

        window.close()
        _pump_events(app, 0.1)

    return discover_path, detail_path, settings_path


def compose_hero_banner(discover_path: Path, detail_path: Path, out_path: Path) -> None:
    """Compose a 1600x760 editorial showcase banner combining backdrop, branding, and live UI."""
    W, H = 1600, 760
    assets = get_assets_dir()

    # 1. Start from the cinematic film-strip splash artwork, darkened on the left for crisp typography
    bg = Image.open(assets / "splash.png").convert("RGBA").resize((W, H), Image.Resampling.LANCZOS)

    # Render smooth editorial lighting + typography layer with Qt6 QPainter (using bundled Nunito!)
    qt_layer = QImage(W, H, QImage.Format.Format_RGBA8888)
    qt_layer.fill(Qt.GlobalColor.transparent)

    p = QPainter(qt_layer)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

    # Left dark cinema scrim so headline pops effortlessly
    scrim = QLinearGradient(0, 0, W * 0.72, 0)
    scrim.setColorAt(0.0, QColor(11, 12, 16, 232))
    scrim.setColorAt(0.42, QColor(12, 13, 18, 206))
    scrim.setColorAt(0.75, QColor(12, 13, 18, 120))
    scrim.setColorAt(1.0, QColor(12, 13, 18, 60))
    p.fillRect(0, 0, W, H, QBrush(scrim))

    # Warm ambient spotlight behind the app showcase on the right
    glow = QRadialGradient(W * 0.72, H * 0.50, 560)
    glow.setColorAt(0.0, QColor(212, 163, 89, 52))
    glow.setColorAt(0.55, QColor(196, 69, 54, 22))
    glow.setColorAt(1.0, QColor(0, 0, 0, 0))
    p.fillRect(0, 0, W, H, QBrush(glow))

    # Subtle glowing halo behind logo on left
    logo_cx, logo_cy = 132, 178
    logo_halo = QRadialGradient(logo_cx, logo_cy, 120)
    logo_halo.setColorAt(0.0, QColor(212, 163, 89, 85))
    logo_halo.setColorAt(0.5, QColor(212, 163, 89, 20))
    logo_halo.setColorAt(1.0, QColor(0, 0, 0, 0))
    p.fillRect(logo_cx - 120, logo_cy - 120, 240, 240, QBrush(logo_halo))

    # Draw logo emblem
    logo_pix = QPixmap(str(assets / "logo.png"))
    if not logo_pix.isNull():
        p.drawPixmap(QRectF(78, 124, 108, 108), logo_pix, QRectF(logo_pix.rect()))

    # Version pill beside logo
    badge_rect = QRectF(204, 162, 106, 32)
    badge_path = QPainterPath()
    badge_path.addRoundedRect(badge_rect, 16, 16)
    p.fillPath(badge_path, QBrush(QColor(212, 163, 89, 34)))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor(212, 163, 89, 130), 1.4))
    p.drawPath(badge_path)
    p.setFont(QFont(UI_FONT, 12, QFont.Weight.Bold))
    p.setPen(QColor("#E6BE78"))
    p.drawText(badge_rect, Qt.AlignmentFlag.AlignCenter, "v1.0.0")

    # Main Title: Film Counsel
    title_font = QFont(UI_FONT, 50, QFont.Weight.ExtraBold)
    title_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, -0.6)
    p.setFont(title_font)
    p.setPen(QColor("#F7F3EC"))
    p.drawText(QRectF(78, 250, 580, 76), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, "Film Counsel")

    # Gold accent bar under title
    bar_grad = QLinearGradient(78, 0, 228, 0)
    bar_grad.setColorAt(0.0, QColor("#E6BE78"))
    bar_grad.setColorAt(1.0, QColor("#C44536"))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(bar_grad))
    p.drawRoundedRect(QRectF(80, 336, 136, 4.5), 2.25, 2.25)

    # Editorial Subtitle
    sub_font = QFont(UI_FONT, 18, QFont.Weight.DemiBold)
    p.setFont(sub_font)
    p.setPen(QColor("#DFDBD2"))
    p.drawText(
        QRectF(78, 360, 520, 44),
        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
        "Discover your next favorite movie.",
    )

    body_font = QFont(UI_FONT, 13.5, QFont.Weight.Medium)
    p.setFont(body_font)
    p.setPen(QColor("#9BA1B0"))
    p.drawText(
        QRectF(78, 410, 510, 82),
        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap,
        "Browse thousands of titles across 26 genres, filter by language or runtime, and get personal picks shaped by your taste.",
    )

    # Rounded Glass Feature Pills (2 rows of 2)
    pills = (
        ("26 Genres & Filters", 78, 524, 214),
        ("Personal Picks", 304, 524, 178),
        ("Watchlist & Notes", 78, 574, 206),
        ("Surprise Picker", 296, 574, 186),
    )
    pill_font = QFont(UI_FONT, 12, QFont.Weight.Bold)
    p.setFont(pill_font)
    for label, px, py, pw in pills:
        r = QRectF(px, py, pw, 38)
        pp = QPainterPath()
        pp.addRoundedRect(r, 19, 19)
        p.fillPath(pp, QBrush(QColor(24, 27, 36, 224)))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(212, 163, 89, 85), 1.25))
        p.drawPath(pp)
        # Small warm gold dot
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#E2B56B"))
        p.drawEllipse(QPointF(px + 20, py + 19), 3.6, 3.6)
        p.setPen(QColor("#EAE6DF"))
        p.drawText(QRectF(px + 33, py, pw - 42, 38), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, label)

    # Outer frame border
    p.setPen(QPen(QColor(212, 163, 89, 55), 2))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(QRectF(12, 12, W - 24, H - 24), 22, 22)
    p.end()

    # Composite Qt layer onto splash backdrop
    qt_rgba = qt_layer.convertToFormat(QImage.Format.Format_RGBA8888)
    layer_pil = Image.frombytes("RGBA", (W, H), bytes(qt_rgba.constBits()))
    canvas = Image.alpha_composite(bg, layer_pil)

    # 2. Add framed live Discover UI screenshot on the right
    disc_img = Image.open(discover_path).convert("RGBA")
    disc_w = 880
    disc_h = int(disc_img.height * (disc_w / disc_img.width))
    disc_scaled = disc_img.resize((disc_w, disc_h), Image.Resampling.LANCZOS)
    _add_drop_shadow(
        canvas,
        disc_scaled,
        (658, 66),
        radius=16,
        shadow_blur=28,
        shadow_offset=(0, 18),
        shadow_alpha=185,
        rim_color=(212, 163, 89, 95),
    )

    # 3. Add overlapping mini Movie Detail Sheet floating cleanly on bottom-right
    det_img = Image.open(detail_path).convert("RGBA")
    # Crop full width of the slide-over detail sheet (456px wide) so left margins & genre header stay intact
    sheet_crop = det_img.crop((det_img.width - 456, 8, det_img.width, det_img.height - 62))
    sheet_w = 294
    sheet_h = int(sheet_crop.height * (sheet_w / sheet_crop.width))
    sheet_scaled = sheet_crop.resize((sheet_w, sheet_h), Image.Resampling.LANCZOS)
    _add_drop_shadow(
        canvas,
        sheet_scaled,
        (1254, 224),
        radius=15,
        shadow_blur=26,
        shadow_offset=(-8, 16),
        shadow_alpha=210,
        rim_color=(230, 190, 120, 135),
    )

    # Round final banner corners cleanly for GitHub dark/light themes
    final = _round_corners_rgba(canvas, 22)
    final.save(out_path, "PNG", optimize=True)
    print(f"Saved hero banner -> {out_path} ({final.width}x{final.height})")


def main() -> int:
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    load_custom_fonts(app)

    discover_path, detail_path, settings_path = capture_live_screenshots(app)
    print(f"Captured live previews: {discover_path.name}, {detail_path.name}, {settings_path.name}")
    compose_hero_banner(discover_path, detail_path, OUT_DIR / "banner.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
