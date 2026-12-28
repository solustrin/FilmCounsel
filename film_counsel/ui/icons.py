"""Crisp Lucide-style SVG vector icon loader for Film Counsel (zero ASCII or emoji icons)."""

from __future__ import annotations

from functools import lru_cache
import sys
from pathlib import Path

from PySide6.QtCore import QByteArray, QRectF, QSize, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from film_counsel.config import get_app_data_dir, get_assets_dir

# Minimalist 24x24 geometric vector paths (stroke-based, rounded joins/caps)
_SVG_PATHS: dict[str, str] = {
    "compass": (
        '<circle cx="12" cy="12" r="9.5"/>'
        '<polygon points="16.24 7.76 14.12 14.12 7.76 16.24 9.88 9.88 16.24 7.76"/>'
    ),
    "sparkles": (
        '<path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9L12 3z"/>'
        '<path d="M19 3v3M20.5 4.5h-3M5 17v3M6.5 18.5h-3"/>'
    ),
    "film": (
        '<rect x="2.5" y="4" width="19" height="16" rx="2.2"/>'
        '<line x1="7" y1="4" x2="7" y2="20"/>'
        '<line x1="17" y1="4" x2="17" y2="20"/>'
        '<line x1="2.5" y1="9" x2="7" y2="9"/>'
        '<line x1="2.5" y1="15" x2="7" y2="15"/>'
        '<line x1="17" y1="9" x2="21.5" y2="9"/>'
        '<line x1="17" y1="15" x2="21.5" y2="15"/>'
    ),
    "bookmark": '<path d="M19 21l-7-5-7 5V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2z"/>',
    "bookmark-filled": '<path fill="{color}" d="M19 21l-7-5-7 5V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2z"/>',
    "clock": (
        '<circle cx="12" cy="12" r="9.5"/>'
        '<polyline points="12 7 12 12 15.5 14"/>'
    ),
    "database": (
        '<ellipse cx="12" cy="5.5" rx="8" ry="3"/>'
        '<path d="M4 5.5v13c0 1.66 3.58 3 8 3s8-1.34 8-3v-13"/>'
        '<path d="M4 12c0 1.66 3.58 3 8 3s8-1.34 8-3"/>'
    ),
    "search": (
        '<circle cx="11" cy="11" r="7.5"/>'
        '<line x1="20.5" y1="20.5" x2="16.4" y2="16.4"/>'
    ),
    "shuffle": (
        '<polyline points="16 3 21 3 21 8"/>'
        '<line x1="4" y1="20" x2="21" y2="3"/>'
        '<polyline points="21 16 21 21 16 21"/>'
        '<line x1="15" y1="15" x2="21" y2="21"/>'
        '<line x1="4" y1="4" x2="9" y2="9"/>'
    ),
    "sliders": (
        '<line x1="4" y1="6" x2="20" y2="6"/>'
        '<line x1="4" y1="12" x2="20" y2="12"/>'
        '<line x1="4" y1="18" x2="20" y2="18"/>'
        '<circle cx="9" cy="6" r="2.2" fill="#15181F"/>'
        '<circle cx="16" cy="12" r="2.2" fill="#15181F"/>'
        '<circle cx="11" cy="18" r="2.2" fill="#15181F"/>'
    ),
    "rotate-ccw": (
        '<polyline points="3 4 3 10 9 10"/>'
        '<path d="M3.5 15a8.5 8.5 0 1 0 2.1-9.2L3 10"/>'
    ),
    "download": (
        '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>'
        '<polyline points="7 10 12 15 17 10"/>'
        '<line x1="12" y1="15" x2="12" y2="3"/>'
    ),
    "upload": (
        '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>'
        '<polyline points="17 8 12 3 7 8"/>'
        '<line x1="12" y1="3" x2="12" y2="15"/>'
    ),
    "star": (
        '<polygon points="12 2.5 14.95 8.48 21.55 9.44 16.78 14.09 '
        '17.9 20.66 12 17.56 6.1 20.66 7.22 14.09 2.45 9.44 9.05 8.48 12 2.5"/>'
    ),
    "star-filled": (
        '<polygon fill="{color}" points="12 2.5 14.95 8.48 21.55 9.44 16.78 14.09 '
        '17.9 20.66 12 17.56 6.1 20.66 7.22 14.09 2.45 9.44 9.05 8.48 12 2.5"/>'
    ),
    "check": '<polyline points="4.5 12.5 9.5 17.5 19.5 6.5"/>',
    "check-circle": (
        '<circle cx="12" cy="12" r="9.5"/>'
        '<polyline points="8.5 12.5 11 15 16 9.5"/>'
    ),
    "plus": '<line x1="12" y1="5" x2="12" y2="19"/><line x1="5" y1="12" x2="19" y2="12"/>',
    "x": '<line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/>',
    "trash": (
        '<polyline points="3 6 5 6 21 6"/>'
        '<path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/>'
        '<path d="M10 11v6M14 11v6M9 6V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2"/>'
    ),
    "external-link": (
        '<path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/>'
        '<polyline points="15 3 21 3 21 9"/>'
        '<line x1="10" y1="14" x2="21" y2="3"/>'
    ),
    "eye-off": (
        '<path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94"/>'
        '<path d="M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19"/>'
        '<line x1="1" y1="1" x2="23" y2="23"/>'
    ),
    "layers": (
        '<polygon points="12 2 2 7 12 12 22 7 12 2"/>'
        '<polyline points="2 12 12 17 22 12"/>'
        '<polyline points="2 17 12 22 22 17"/>'
    ),
    "grid": (
        '<rect x="3" y="3" width="7.5" height="7.5" rx="1.2"/>'
        '<rect x="13.5" y="3" width="7.5" height="7.5" rx="1.2"/>'
        '<rect x="3" y="13.5" width="7.5" height="7.5" rx="1.2"/>'
        '<rect x="13.5" y="13.5" width="7.5" height="7.5" rx="1.2"/>'
    ),
    "list": (
        '<line x1="8" y1="6" x2="21" y2="6"/>'
        '<line x1="8" y1="12" x2="21" y2="12"/>'
        '<line x1="8" y1="18" x2="21" y2="18"/>'
        '<circle cx="4" cy="6" r="1" fill="{color}"/>'
        '<circle cx="4" cy="12" r="1" fill="{color}"/>'
        '<circle cx="4" cy="18" r="1" fill="{color}"/>'
    ),
    "chevron-down": '<polyline points="6 9 12 15 18 9"/>',
    "chevron-up": '<polyline points="18 15 12 9 6 15"/>',
    "arrow-left": '<line x1="19" y1="12" x2="5" y2="12"/><polyline points="12 19 5 12 12 5"/>',
    "refresh": (
        '<polyline points="23 4 23 10 17 10"/>'
        '<polyline points="1 20 1 14 7 14"/>'
        '<path d="M3.51 9a9 9 0 0 1 14.85-3.36L23 10M1 14l4.64 4.36A9 9 0 0 0 20.49 15"/>'
    ),
    "lock": (
        '<rect x="4" y="11" width="16" height="10" rx="2"/>'
        '<path d="M8 11V7a4 4 0 0 1 8 0v4"/>'
    ),
    "save": (
        '<path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z"/>'
        '<polyline points="17 21 17 13 7 13 7 21"/>'
        '<polyline points="7 3 7 8 15 8"/>'
    ),
    "shield-check": (
        '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>'
        '<polyline points="9 12 11 14 15 10"/>'
    ),
    "user-check": (
        '<path d="M16 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/>'
        '<circle cx="8.5" cy="7" r="4"/>'
        '<polyline points="17 11 19 13 23 9"/>'
    ),
    "folder": (
        '<path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/>'
    ),
    "palette": (
        '<circle cx="13.5" cy="6.5" r="0.8" fill="{color}"/>'
        '<circle cx="17.5" cy="10.5" r="0.8" fill="{color}"/>'
        '<circle cx="8.5" cy="7.5" r="0.8" fill="{color}"/>'
        '<circle cx="6.5" cy="12.5" r="0.8" fill="{color}"/>'
        '<path d="M12 2C6.5 2 2 6.5 2 12s4.5 10 10 10c.9 0 1.6-.7 1.6-1.6 0-.4-.2-.8-.4-1.1-.3-.3-.4-.7-.4-1.1 0-.9.7-1.6 1.6-1.6H16c3.3 0 6-2.7 6-6 0-4.9-4.5-8.6-10-8.6z"/>'
    ),
    "keyboard": (
        '<rect x="2" y="5" width="20" height="14" rx="2.5"/>'
        '<line x1="6" y1="9" x2="6.01" y2="9"/>'
        '<line x1="10" y1="9" x2="10.01" y2="9"/>'
        '<line x1="14" y1="9" x2="14.01" y2="9"/>'
        '<line x1="18" y1="9" x2="18.01" y2="9"/>'
        '<line x1="8" y1="15" x2="16" y2="15"/>'
    ),
}


def build_svg_markup(name: str, color: str = "#EAE6DF", stroke_width: float = 1.9) -> str:
    body = _SVG_PATHS[name].replace("{color}", color)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" '
        f'fill="none" stroke="{color}" stroke-width="{stroke_width}" '
        f'stroke-linecap="round" stroke-linejoin="round">{body}</svg>'
    )


@lru_cache(maxsize=256)
def svg_pixmap(name: str, color: str = "#EAE6DF", size: int = 18, stroke_width: float = 1.9) -> QPixmap:
    """Render an SVG vector icon at 2x HiDPI resolution into a crisp QPixmap."""
    scale = 2
    px = size * scale
    pix = QPixmap(px, px)
    pix.fill(Qt.GlobalColor.transparent)
    svg_bytes = QByteArray(build_svg_markup(name, color=color, stroke_width=stroke_width).encode("utf-8"))
    renderer = QSvgRenderer(svg_bytes)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    renderer.render(painter, QRectF(0, 0, px, px))
    painter.end()
    pix.setDevicePixelRatio(scale)
    return pix


def svg_icon(name: str, color: str = "#EAE6DF", size: int = 16, stroke_width: float = 1.9) -> QIcon:
    return QIcon(svg_pixmap(name, color=color, size=size, stroke_width=stroke_width))


def ensure_qss_control_svgs() -> dict[str, str]:
    """Ensure crisp SVG files exist on disk for QSS `url(...)` rules (dropdowns & checkboxes)."""
    if getattr(sys, "frozen", False):
        icons_dir = get_app_data_dir() / "icons"
    else:
        icons_dir = get_assets_dir() / "icons"
    try:
        icons_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        icons_dir = get_app_data_dir() / "icons"
        icons_dir.mkdir(parents=True, exist_ok=True)

    specs = {
        "chevron_down": ("chevron-down", "#A8AEBC", 2.2),
        "chevron_down_gold": ("chevron-down", "#D4A359", 2.2),
        "chevron_up": ("chevron-up", "#A8AEBC", 2.2),
        "check_dark": ("check", "#111216", 2.8),
        "search_muted": ("search", "#787E8C", 2.0),
    }
    paths: dict[str, str] = {}
    for key, (svg_name, color, sw) in specs.items():
        file_path = icons_dir / f"{key}.svg"
        content = build_svg_markup(svg_name, color=color, stroke_width=sw)
        try:
            if not file_path.exists() or file_path.read_text(encoding="utf-8") != content:
                file_path.write_text(content, encoding="utf-8")
        except OSError:
            fallback = get_assets_dir() / "icons" / f"{key}.svg"
            if fallback.exists():
                file_path = fallback
        paths[key] = file_path.as_posix()
    return paths
