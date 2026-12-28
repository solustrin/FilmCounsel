"""Generate Film Counsel brand logo, multi-size app icon, and dynamic 16:9 splash art.

Pure Python artwork pipeline using PySide6 (Qt6 anti-aliased vector/gradient rendering),
NumPy (procedural lighting glow & subtle 35mm film grain), and Pillow (Lanczos supersampling
and multi-resolution ICO export).
"""

from __future__ import annotations

import math
import os
import random
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
from PIL import Image, ImageFilter
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QConicalGradient,
    QGuiApplication,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
    QRadialGradient,
)

ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"


def _qimage_to_pil(img: QImage) -> Image.Image:
    converted = img.convertToFormat(QImage.Format.Format_RGBA8888)
    ptr = converted.constBits()
    raw = bytes(ptr)
    return Image.frombytes("RGBA", (converted.width(), converted.height()), raw)


def _add_film_grain(pil_img: Image.Image, strength: float = 5.5, seed: int = 42) -> Image.Image:
    rng = np.random.default_rng(seed)
    arr = np.asarray(pil_img, dtype=np.float32)
    h, w, _ = arr.shape
    noise = rng.normal(0.0, strength, size=(h, w, 1)).astype(np.float32)
    arr[:, :, :3] = np.clip(arr[:, :, :3] + noise, 0, 255)
    return Image.fromarray(arr.astype(np.uint8), mode="RGBA")


def generate_logo(out_png: Path, out_ico: Path) -> None:
    """Render a crisp 2x supersampled 1024x1024 geometric cinema emblem for Film Counsel."""
    size = 2048
    img = QImage(size, size, QImage.Format.Format_RGBA8888)
    img.fill(Qt.GlobalColor.transparent)

    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

    cx = cy = size / 2.0

    # 1. Rounded obsidian squircle badge with subtle architectural depth
    badge_rect = QRectF(110, 110, size - 220, size - 220)
    badge_path = QPainterPath()
    badge_path.addRoundedRect(badge_rect, 410, 410)

    bg_grad = QRadialGradient(cx - 260, cy - 320, size * 0.78)
    bg_grad.setColorAt(0.0, QColor("#22252D"))
    bg_grad.setColorAt(0.48, QColor("#15171C"))
    bg_grad.setColorAt(1.0, QColor("#0C0D10"))
    p.fillPath(badge_path, QBrush(bg_grad))

    # Subtle ambient crimson + amber internal edge glow inside badge
    p.save()
    p.setClipPath(badge_path)
    warm_glow = QRadialGradient(cx + 360, cy - 340, 780)
    warm_glow.setColorAt(0.0, QColor(212, 163, 89, 44))
    warm_glow.setColorAt(0.6, QColor(212, 163, 89, 10))
    warm_glow.setColorAt(1.0, QColor(212, 163, 89, 0))
    p.fillRect(badge_rect, QBrush(warm_glow))

    crimson_glow = QRadialGradient(cx - 420, cy + 430, 740)
    crimson_glow.setColorAt(0.0, QColor(196, 69, 54, 48))
    crimson_glow.setColorAt(0.6, QColor(196, 69, 54, 10))
    crimson_glow.setColorAt(1.0, QColor(196, 69, 54, 0))
    p.fillRect(badge_rect, QBrush(crimson_glow))
    p.restore()

    # Metallic outer rim highlight
    rim_grad = QLinearGradient(150, 150, size - 150, size - 150)
    rim_grad.setColorAt(0.0, QColor("#E8C587"))
    rim_grad.setColorAt(0.35, QColor("#6E5938"))
    rim_grad.setColorAt(0.7, QColor("#2B2F39"))
    rim_grad.setColorAt(1.0, QColor("#B98944"))
    p.setPen(QPen(QBrush(rim_grad), 14))
    p.drawPath(badge_path)

    # 2. Outer precision cinema dial ring + sprocket ticks
    outer_r = 650.0
    p.setPen(QPen(QColor(212, 163, 89, 75), 5))
    p.drawEllipse(QPointF(cx, cy), outer_r, outer_r)

    p.setPen(QPen(QColor(212, 163, 89, 130), 6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    for i in range(36):
        ang = math.radians(i * 10)
        r1 = outer_r - (34 if i % 3 == 0 else 16)
        r2 = outer_r - 2
        p.drawLine(
            QPointF(cx + math.cos(ang) * r1, cy + math.sin(ang) * r1),
            QPointF(cx + math.cos(ang) * r2, cy + math.sin(ang) * r2),
        )

    # 3. Dynamic 6-blade mechanical cinema aperture iris (true tangent optical geometry)
    iris_outer = 550.0
    iris_inner = 232.0
    blades = 6

    clip_circle = QPainterPath()
    clip_circle.addEllipse(QPointF(cx, cy), iris_outer, iris_outer)
    p.save()
    p.setClipPath(clip_circle)

    # Dark gunmetal base beneath blades
    p.fillRect(QRectF(cx - iris_outer, cy - iris_outer, iris_outer * 2, iris_outer * 2), QColor("#111317"))

    for idx in range(blades):
        a0 = math.radians(idx * (360 / blades) - 30)
        a1 = math.radians((idx + 1) * (360 / blades) - 30)
        # Tangent ray from inner circle vertex extending cleanly past outer rim
        tang0 = a0 + math.pi / 2.0 - 0.14
        tang1 = a1 + math.pi / 2.0 - 0.14

        p_in0 = QPointF(cx + math.cos(a0) * iris_inner, cy + math.sin(a0) * iris_inner)
        p_in1 = QPointF(cx + math.cos(a1) * iris_inner, cy + math.sin(a1) * iris_inner)
        p_ext0 = QPointF(p_in0.x() + math.cos(tang0) * 900, p_in0.y() + math.sin(tang0) * 900)
        p_ext1 = QPointF(p_in1.x() + math.cos(tang1) * 900, p_in1.y() + math.sin(tang1) * 900)

        # Far outer arc anchor between the two rays so blade fills cleanly to outer circle
        mid_ray = (tang0 + tang1) * 0.5
        p_far = QPointF(cx + math.cos(mid_ray) * 1100, cy + math.sin(mid_ray) * 1100)

        blade_path = QPainterPath()
        blade_path.moveTo(p_in0)
        blade_path.lineTo(p_ext0)
        blade_path.lineTo(p_far)
        blade_path.lineTo(p_ext1)
        blade_path.lineTo(p_in1)
        blade_path.closeSubpath()

        # Per-blade directional metallic sheen for true dimensional precision
        gx0 = cx + math.cos(a0) * 320
        gy0 = cy + math.sin(a0) * 320
        gx1 = cx + math.cos(a1 + 0.5) * 560
        gy1 = cy + math.sin(a1 + 0.5) * 560
        b_grad = QLinearGradient(gx0, gy0, gx1, gy1)
        if idx == 4:
            b_grad.setColorAt(0.0, QColor("#E46350"))
            b_grad.setColorAt(0.55, QColor("#B93B2E"))
            b_grad.setColorAt(1.0, QColor("#7E231B"))
        elif idx % 2 == 0:
            b_grad.setColorAt(0.0, QColor("#F8DFAA"))
            b_grad.setColorAt(0.5, QColor("#D5A45A"))
            b_grad.setColorAt(1.0, QColor("#9C7030"))
        else:
            b_grad.setColorAt(0.0, QColor("#E7C07B"))
            b_grad.setColorAt(0.5, QColor("#BE8E45"))
            b_grad.setColorAt(1.0, QColor("#845B24"))

        p.fillPath(blade_path, QBrush(b_grad))
        p.setPen(QPen(QColor("#0F1115"), 26, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap, Qt.PenJoinStyle.MiterJoin))
        p.drawPath(blade_path)

    p.restore()

    # Crisp gold ring framing the aperture
    ring_grad = QConicalGradient(cx, cy, 45)
    ring_grad.setColorAt(0.0, QColor("#F6DCA4"))
    ring_grad.setColorAt(0.3, QColor("#B9863D"))
    ring_grad.setColorAt(0.55, QColor("#F2D28E"))
    ring_grad.setColorAt(0.8, QColor("#8D6227"))
    ring_grad.setColorAt(1.0, QColor("#F6DCA4"))
    p.setPen(QPen(QBrush(ring_grad), 18))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(QPointF(cx, cy), iris_outer, iris_outer)

    # 4. Central optical lens dark well + dynamic play/prism beam emblem
    p.setBrush(QColor("#0F1115"))
    p.setPen(QPen(QColor("#E7C383"), 10))
    p.drawEllipse(QPointF(cx, cy), iris_inner - 10, iris_inner - 10)

    # Sharp cinema-play / counsel diamond emblem inside center lens
    tri = QPolygonF(
        [
            QPointF(cx - 64, cy - 92),
            QPointF(cx + 108, cy),
            QPointF(cx - 64, cy + 92),
            QPointF(cx - 28, cy),
        ]
    )
    center_grad = QLinearGradient(cx - 70, cy - 90, cx + 110, cy + 90)
    center_grad.setColorAt(0.0, QColor("#FFF0C8"))
    center_grad.setColorAt(0.5, QColor("#D8A85E"))
    center_grad.setColorAt(1.0, QColor("#C84B3B"))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(center_grad))
    p.drawPolygon(tri)

    # Tiny specular lens glint
    glint = QRadialGradient(cx - 88, cy - 105, 80)
    glint.setColorAt(0.0, QColor(255, 245, 222, 95))
    glint.setColorAt(1.0, QColor(255, 245, 222, 0))
    p.setBrush(QBrush(glint))
    p.drawEllipse(QPointF(cx - 88, cy - 105), 80, 80)

    p.end()

    pil_hi = _qimage_to_pil(img)
    pil_final = pil_hi.resize((1024, 1024), Image.Resampling.LANCZOS)
    pil_final.save(out_png, format="PNG")

    # Save crisp multi-size ICO for Windows taskbar & window titlebar
    pil_final.save(
        out_ico,
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )


def _draw_film_ribbon(
    p: QPainter,
    *,
    y_base: float,
    amplitude: float,
    phase: float,
    strip_h: float,
    x_start: float,
    x_end: float,
    tilt: float,
    tint_color: QColor,
    highlight_color: QColor,
    alpha_scale: float = 1.0,
) -> None:
    """Draw a dynamic sweeping 35mm celluloid ribbon with glowing sprocket perforations."""
    steps = 120
    top_pts: list[QPointF] = []
    bot_pts: list[QPointF] = []

    def curve_point(t: float) -> tuple[float, float, float]:
        x = x_start + (x_end - x_start) * t
        # Perspective growth from left projector source toward right foreground
        scale = 0.42 + 0.92 * (t**1.15)
        y = y_base + tilt * (t - 0.5) + math.sin(t * math.pi * 1.45 + phase) * amplitude * scale
        return x, y, strip_h * scale

    for i in range(steps + 1):
        t = i / steps
        x, y, h = curve_point(t)
        top_pts.append(QPointF(x, y - h * 0.5))
        bot_pts.append(QPointF(x, y + h * 0.5))

    ribbon = QPainterPath()
    ribbon.moveTo(top_pts[0])
    for pt in top_pts[1:]:
        ribbon.lineTo(pt)
    for pt in reversed(bot_pts):
        ribbon.lineTo(pt)
    ribbon.closeSubpath()

    grad = QLinearGradient(x_start, y_base - 150, x_end, y_base + 150)
    c0 = QColor(tint_color)
    c0.setAlpha(int(25 * alpha_scale))
    c1 = QColor(tint_color)
    c1.setAlpha(int(165 * alpha_scale))
    c2 = QColor(highlight_color)
    c2.setAlpha(int(120 * alpha_scale))
    c3 = QColor(tint_color)
    c3.setAlpha(int(35 * alpha_scale))
    grad.setColorAt(0.0, c0)
    grad.setColorAt(0.35, c1)
    grad.setColorAt(0.72, c2)
    grad.setColorAt(1.0, c3)

    p.fillPath(ribbon, QBrush(grad))

    edge_c = QColor(highlight_color)
    edge_c.setAlpha(int(175 * alpha_scale))
    p.setPen(QPen(edge_c, 3.0))
    p.drawPath(ribbon)

    # Frame dividers and translucent cinema frames along the strip
    frame_count = 13
    for f in range(1, frame_count):
        t0 = f / frame_count
        t1 = min(0.99, (f + 0.82) / frame_count)
        x0, y0, h0 = curve_point(t0)
        x1, y1, h1 = curve_point(t1)

        # Inner luminous frame window
        win = QPolygonF(
            [
                QPointF(x0, y0 - h0 * 0.30),
                QPointF(x1, y1 - h1 * 0.30),
                QPointF(x1, y1 + h1 * 0.30),
                QPointF(x0, y0 + h0 * 0.30),
            ]
        )
        frame_grad = QLinearGradient(x0, y0 - h0 * 0.3, x1, y1 + h1 * 0.3)
        fc1 = QColor(highlight_color if f % 3 != 0 else QColor("#C84B3B"))
        fc1.setAlpha(int((55 + (f % 4) * 18) * alpha_scale))
        fc2 = QColor("#0B0C10")
        fc2.setAlpha(int(170 * alpha_scale))
        frame_grad.setColorAt(0.0, fc1)
        frame_grad.setColorAt(1.0, fc2)
        p.setPen(QPen(QColor(240, 206, 138, int(90 * alpha_scale)), 2.0))
        p.setBrush(QBrush(frame_grad))
        p.drawPolygon(win)

    # Sprocket holes along top and bottom tracks
    sprocket_count = 46
    for s in range(2, sprocket_count - 1):
        t = s / sprocket_count
        x, y, h = curve_point(t)
        sw = max(4.0, h * 0.085)
        sh = max(3.0, h * 0.065)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(250, 224, 168, int((85 + 115 * t) * alpha_scale)))
        p.drawRoundedRect(QRectF(x - sw * 0.5, y - h * 0.44 - sh * 0.5, sw, sh), 2.5, 2.5)
        p.drawRoundedRect(QRectF(x - sw * 0.5, y + h * 0.44 - sh * 0.5, sw, sh), 2.5, 2.5)


def generate_splash(out_png: Path) -> None:
    """Render a cool, dynamic 16:9 widescreen splash screen artwork (1600x900)."""
    w, h = 3200, 1800  # 2x supersampled
    img = QImage(w, h, QImage.Format.Format_RGBA8888)
    img.fill(QColor("#0B0C0F"))

    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    # 1. Deep architectural nocturnal cinema backdrop
    bg = QLinearGradient(0, 0, w, h)
    bg.setColorAt(0.0, QColor("#12141A"))
    bg.setColorAt(0.45, QColor("#0D0F14"))
    bg.setColorAt(1.0, QColor("#191412"))
    p.fillRect(0, 0, w, h, QBrush(bg))

    # Subtle architectural vertical fluted screening-room ribs in shadow
    for x in range(0, w, 64):
        rib = QLinearGradient(x, 0, x + 64, 0)
        rib.setColorAt(0.0, QColor(255, 255, 255, 0))
        rib.setColorAt(0.5, QColor(255, 232, 188, 6))
        rib.setColorAt(1.0, QColor(0, 0, 0, 18))
        p.fillRect(x, 0, 64, h, QBrush(rib))

    # 2. Dramatic volumetric golden projector light shafts from top-left optics
    origin_x, origin_y = 260.0, -90.0
    beam_configs = [
        ((3300, 420), (3300, 1380), QColor(228, 178, 96, 88), QColor(228, 178, 96, 0)),
        ((3300, 140), (3300, 920), QColor(246, 212, 138, 66), QColor(246, 212, 138, 0)),
        ((2900, 880), (3300, 1780), QColor(198, 72, 54, 52), QColor(198, 72, 54, 0)),
    ]
    for pt_a, pt_b, c_start, c_end in beam_configs:
        beam = QPolygonF([QPointF(origin_x, origin_y), QPointF(*pt_a), QPointF(*pt_b)])
        bgrad = QLinearGradient(origin_x, origin_y, w * 0.92, h * 0.65)
        bgrad.setColorAt(0.0, c_start)
        mid_c = QColor(c_start)
        mid_c.setAlpha(int(c_start.alpha() * 0.42))
        bgrad.setColorAt(0.45, mid_c)
        bgrad.setColorAt(1.0, c_end)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(bgrad))
        p.drawPolygon(beam)

    # Radiant projector lens bloom near top-left
    lens_bloom = QRadialGradient(340, 130, 880)
    lens_bloom.setColorAt(0.0, QColor(255, 236, 186, 120))
    lens_bloom.setColorAt(0.28, QColor(218, 166, 86, 48))
    lens_bloom.setColorAt(1.0, QColor(218, 166, 86, 0))
    p.fillRect(0, 0, w, h, QBrush(lens_bloom))

    # 3. Large subtle geometric aperture telemetry arcs on the right side
    arc_cx, arc_cy = 2360.0, 760.0
    for radius, width, alpha, dash in [
        (680, 4.0, 52, False),
        (560, 2.5, 42, True),
        (430, 6.0, 65, False),
        (290, 2.5, 48, True),
    ]:
        pen = QPen(QColor(222, 178, 102, alpha), width)
        if dash:
            pen.setStyle(Qt.PenStyle.DashLine)
            pen.setDashPattern([12, 14])
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(QPointF(arc_cx, arc_cy), radius, radius)

    # Subtle radial shutter accent blades in background right
    p.save()
    p.translate(arc_cx, arc_cy)
    for k in range(6):
        p.rotate(60)
        p.setPen(QPen(QColor(212, 163, 89, 34), 3.0))
        p.drawLine(QPointF(210, 0), QPointF(680, -165))
    p.restore()

    # 4. Dynamic sweeping 35mm film ribbons cutting cleanly edge-to-edge across the frame
    _draw_film_ribbon(
        p,
        y_base=1180,
        amplitude=210,
        phase=1.05,
        strip_h=240,
        x_start=-220,
        x_end=3420,
        tilt=-760,
        tint_color=QColor("#5C231D"),
        highlight_color=QColor("#DF5A47"),
        alpha_scale=0.78,
    )
    _draw_film_ribbon(
        p,
        y_base=690,
        amplitude=250,
        phase=-0.42,
        strip_h=305,
        x_start=-240,
        x_end=3420,
        tilt=380,
        tint_color=QColor("#30261A"),
        highlight_color=QColor("#F0C77B"),
        alpha_scale=1.0,
    )

    # 5. Subtle floating projector dust motes & cinema bokeh
    rng = random.Random(2026)
    for _ in range(110):
        mx = rng.uniform(220, w - 80)
        my = rng.uniform(60, h - 180)
        # Bias motes toward the diagonal light shaft
        beam_y = 0.32 * mx + 80
        dist = abs(my - beam_y)
        if dist > 620 and rng.random() < 0.72:
            continue
        r = rng.uniform(3.0, 22.0)
        alpha = int(max(18, min(145, (1.0 - dist / 950.0) * rng.uniform(45, 165))))
        color = QColor(250, 222, 164, alpha) if rng.random() > 0.16 else QColor(216, 94, 76, alpha)
        mote = QRadialGradient(mx, my, r)
        mote.setColorAt(0.0, color)
        c_out = QColor(color)
        c_out.setAlpha(0)
        mote.setColorAt(1.0, c_out)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(mote))
        p.drawEllipse(QPointF(mx, my), r, r)

    # 6. Editorial dark vignette on lower-left and bottom so splash typography reads with razor clarity
    left_scrim = QLinearGradient(0, h * 0.42, w * 0.56, h * 0.42)
    left_scrim.setColorAt(0.0, QColor(11, 12, 15, 225))
    left_scrim.setColorAt(0.62, QColor(11, 12, 15, 130))
    left_scrim.setColorAt(1.0, QColor(11, 12, 15, 0))
    p.fillRect(0, 0, w, h, QBrush(left_scrim))

    bottom_scrim = QLinearGradient(0, h * 0.58, 0, h)
    bottom_scrim.setColorAt(0.0, QColor(11, 12, 15, 0))
    bottom_scrim.setColorAt(0.65, QColor(11, 12, 15, 175))
    bottom_scrim.setColorAt(1.0, QColor(10, 11, 14, 240))
    p.fillRect(0, 0, w, h, QBrush(bottom_scrim))

    # Crisp hairline gold framing rule inset
    p.setPen(QPen(QColor(212, 163, 89, 55), 2.5))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRect(QRectF(42, 42, w - 84, h - 84))

    p.end()

    # Soft optical bloom pass + Lanczos downsample + analog 35mm grain
    pil_hi = _qimage_to_pil(img)
    bloom = pil_hi.filter(ImageFilter.GaussianBlur(radius=10))
    blended = Image.blend(pil_hi, bloom, alpha=0.14)
    down = blended.resize((1600, 900), Image.Resampling.LANCZOS)
    final = _add_film_grain(down, strength=4.2, seed=2026).convert("RGB")
    final.save(out_png, format="PNG", optimize=True)


def main() -> None:
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    app = QGuiApplication(sys.argv)
    _ = app  # keep alive during painting
    logo_png = ASSETS_DIR / "logo.png"
    logo_ico = ASSETS_DIR / "logo.ico"
    splash_png = ASSETS_DIR / "splash.png"
    generate_logo(logo_png, logo_ico)
    generate_splash(splash_png)
    print(f"Generated:\n  {logo_png}\n  {logo_ico}\n  {splash_png}")


if __name__ == "__main__":
    main()
