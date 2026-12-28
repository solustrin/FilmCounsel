"""Dynamic 60 FPS frameless splash screen with a rotating, mechanically assembling Film Counsel logo."""

from __future__ import annotations

import math
import time

from PySide6.QtCore import QEasingCurve, QPointF, QPropertyAnimation, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QConicalGradient,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QRadialGradient,
)
from PySide6.QtWidgets import QWidget

from film_counsel import __version__
from film_counsel.config import get_assets_dir
from film_counsel.ui.fonts import DISPLAY_FONT, UI_FONT


def _clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def _ease_out_cubic(t: float) -> float:
    t = _clamp01(t)
    return 1.0 - (1.0 - t) ** 3


def _ease_out_back(t: float, overshoot: float = 1.35) -> float:
    t = _clamp01(t)
    c3 = overshoot + 1.0
    return 1.0 + c3 * ((t - 1.0) ** 3) + overshoot * ((t - 1.0) ** 2)


class FilmCounselSplash(QWidget):
    """Crisp frameless 16:9 splash screen with a live 60 FPS rotating/assembling logo animation."""

    WIDTH = 760
    HEIGHT = 428
    ANIM_DURATION_SEC = 1.85

    animation_finished = Signal()

    def __init__(self) -> None:
        super().__init__(
            None,
            Qt.WindowType.SplashScreen
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint,
        )
        self.setFixedSize(self.WIDTH, self.HEIGHT)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
        self.setCursor(Qt.CursorShape.ArrowCursor)

        assets = get_assets_dir()
        self._bg_pixmap = QPixmap(str(assets / "splash.png"))

        self._status_text = "Initializing Film Counsel..."
        self._target_progress = 0.0
        self._display_progress = 0.0
        self._start_time = 0.0
        self._elapsed = 0.0
        self._completed_emitted = False

        self._timer = QTimer(self)
        self._timer.setInterval(16)  # ~60 FPS
        self._timer.timeout.connect(self._on_tick)

        self._fade_anim = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade_anim.setDuration(240)
        self._fade_anim.setStartValue(0.0)
        self._fade_anim.setEndValue(1.0)
        self._fade_anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        self._fade_out_anim = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade_out_anim.setDuration(220)
        self._fade_out_anim.setStartValue(1.0)
        self._fade_out_anim.setEndValue(0.0)
        self._fade_out_anim.setEasingCurve(QEasingCurve.Type.InCubic)
        self._fade_out_anim.finished.connect(self.close)

    def show_animated(self) -> None:
        self._start_time = time.monotonic()
        self._elapsed = 0.0
        self._completed_emitted = False
        self.setWindowOpacity(0.0)
        self.show()
        self._fade_anim.start()
        self._timer.start()

    def fade_out_and_close(self) -> None:
        self._timer.stop()
        self._fade_out_anim.start()

    def set_progress(self, fraction: float, status: str) -> None:
        self._target_progress = _clamp01(fraction)
        self._status_text = status
        self.update()

    def set_elapsed_for_preview(self, seconds: float) -> None:
        """Deterministic hook for previewing/testing any frame of the logo assembly animation."""
        self._elapsed = max(0.0, seconds)
        self._display_progress = max(self._display_progress, self._target_progress)
        self.update()

    def _on_tick(self) -> None:
        self._elapsed = time.monotonic() - self._start_time
        # Smooth progress glide toward target while tying minimum pace to assembly curve
        time_floor = _clamp01(self._elapsed / self.ANIM_DURATION_SEC)
        desired = max(self._target_progress, time_floor * 0.94)
        if self._target_progress >= 1.0 and self._elapsed >= self.ANIM_DURATION_SEC:
            desired = 1.0
        self._display_progress += (desired - self._display_progress) * 0.22
        if abs(desired - self._display_progress) < 0.004:
            self._display_progress = desired

        self.update()

        if (
            not self._completed_emitted
            and self._target_progress >= 1.0
            and self._elapsed >= self.ANIM_DURATION_SEC
        ):
            self._completed_emitted = True
            self._timer.stop()
            self.animation_finished.emit()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        # Clicking the splash allows skipping directly once initialization is complete
        if self._target_progress >= 1.0 and not self._completed_emitted:
            self._completed_emitted = True
            self._timer.stop()
            self.animation_finished.emit()
        super().mousePressEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        super().closeEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        # 1. Background key art
        if not self._bg_pixmap.isNull():
            scaled = self._bg_pixmap.scaled(
                self.size(),
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            p.drawPixmap(0, 0, scaled)
        else:
            p.fillRect(self.rect(), QColor("#111216"))

        # Subtle outer hairline gold frame
        p.setPen(QPen(QColor(212, 163, 89, 100), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(0, 0, self.WIDTH - 1, self.HEIGHT - 1)

        # 2. Animated rotating & mechanically assembling Film Counsel emblem
        left_x = 46
        title_y = 250
        logo_size = 86.0
        logo_cx = left_x + logo_size * 0.5
        logo_cy = title_y + 20.0
        self._paint_assembling_logo(p, logo_cx, logo_cy, logo_size, self._elapsed)

        # 3. Animated typography reveal synced with assembly
        text_x = left_x + int(logo_size) + 20
        title_t = _ease_out_cubic((self._elapsed - 0.32) / 0.55)
        sub_t = _ease_out_cubic((self._elapsed - 0.52) / 0.55)

        p.save()
        p.setOpacity(title_t)
        title_font = QFont(DISPLAY_FONT, 31)
        title_font.setWeight(QFont.Weight.Bold)
        p.setFont(title_font)
        p.setPen(QColor("#F2EFE8"))
        p.drawText(text_x, int(title_y + 24 + (1.0 - title_t) * 10), "Film Counsel")
        p.restore()

        p.save()
        p.setOpacity(sub_t)
        sub_font = QFont(UI_FONT, 9)
        sub_font.setWeight(QFont.Weight.DemiBold)
        sub_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 2.0)
        p.setFont(sub_font)
        p.setPen(QColor("#D8AA62"))
        p.drawText(
            text_x + 2,
            int(title_y + 49 + (1.0 - sub_t) * 8),
            "CURATED CINEMA  ·  MOVIE RECOMMENDATIONS",
        )
        p.restore()

        # Version stamp top-right
        ver_font = QFont(UI_FONT, 9)
        ver_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.0)
        p.setFont(ver_font)
        p.setPen(QColor(241, 238, 232, 145))
        p.drawText(
            QRectF(self.WIDTH - 160, 22, 124, 24),
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            f"v{__version__}",
        )

        # 4. Sleek bottom progress rail
        bar_x = left_x
        bar_y = self.HEIGHT - 54
        bar_w = self.WIDTH - (left_x * 2)
        bar_h = 4

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 32))
        p.drawRoundedRect(QRectF(bar_x, bar_y, bar_w, bar_h), 2, 2)

        fill_w = max(8.0, bar_w * self._display_progress)
        bar_grad = QLinearGradient(bar_x, bar_y, bar_x + fill_w, bar_y)
        bar_grad.setColorAt(0.0, QColor("#C44536"))
        bar_grad.setColorAt(1.0, QColor("#E7BC72"))
        p.setBrush(QBrush(bar_grad))
        p.drawRoundedRect(QRectF(bar_x, bar_y, fill_w, bar_h), 2, 2)

        # Live status caption
        status_font = QFont(UI_FONT, 10)
        p.setFont(status_font)
        p.setPen(QColor("#B6BBC6"))
        p.drawText(bar_x, bar_y + 22, self._status_text)

        p.end()

    @staticmethod
    def _paint_assembling_logo(
        p: QPainter,
        cx: float,
        cy: float,
        size: float,
        t: float,
    ) -> None:
        """Render the mechanical 6-blade Film Counsel emblem rotating and assembling in real time."""
        # Normalized coordinate system centered at (0, 0) in [-100, +100]
        scale_unit = size / 200.0

        badge_t = _ease_out_cubic(t / 0.38)
        dial_t = _ease_out_cubic((t - 0.08) / 0.58)
        bezel_t = _ease_out_cubic((t - 0.62) / 0.42)
        center_t = _ease_out_back((t - 0.72) / 0.44, overshoot=1.2)
        prism_t = _ease_out_back((t - 0.84) / 0.44, overshoot=1.15)
        glint_t = _clamp01((t - 1.05) / 0.48)

        # Subtle continuous ambient dial drift after assembly settles
        idle_drift = max(0.0, t - 1.15) * 14.0

        p.save()
        p.translate(cx, cy)
        p.scale(scale_unit, scale_unit)

        # --- Stage 1: Rounded Obsidian Squircle Badge ---
        badge_scale = 0.80 + 0.20 * badge_t
        p.save()
        p.scale(badge_scale, badge_scale)
        p.setOpacity(badge_t)

        badge_rect = QRectF(-90, -90, 180, 180)
        badge_path = QPainterPath()
        badge_path.addRoundedRect(badge_rect, 40, 40)

        bg_grad = QRadialGradient(-24, -30, 155)
        bg_grad.setColorAt(0.0, QColor("#252932"))
        bg_grad.setColorAt(0.55, QColor("#15171C"))
        bg_grad.setColorAt(1.0, QColor("#0B0C0F"))
        p.fillPath(badge_path, QBrush(bg_grad))

        rim_grad = QLinearGradient(-85, -85, 85, 85)
        rim_grad.setColorAt(0.0, QColor("#EBC98C"))
        rim_grad.setColorAt(0.45, QColor("#685334"))
        rim_grad.setColorAt(1.0, QColor("#C6934B"))
        p.setPen(QPen(QBrush(rim_grad), 2.4))
        p.drawPath(badge_path)
        p.restore()

        # --- Stage 2: Rotating Precision Cinema Focus Dial Ring + Ticks ---
        if dial_t > 0.0:
            p.save()
            dial_rot = -115.0 * (1.0 - dial_t) + idle_drift * 0.45
            p.rotate(dial_rot)
            p.setOpacity(dial_t)

            outer_r = 68.0
            p.setPen(QPen(QColor(212, 163, 89, 90), 1.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(0, 0), outer_r, outer_r)

            visible_ticks = int(36 * dial_t)
            p.setPen(QPen(QColor(212, 163, 89, 155), 1.3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            for i in range(visible_ticks):
                ang = math.radians(i * 10)
                r1 = outer_r - (4.2 if i % 3 == 0 else 2.2)
                p.drawLine(
                    QPointF(math.cos(ang) * r1, math.sin(ang) * r1),
                    QPointF(math.cos(ang) * outer_r, math.sin(ang) * outer_r),
                )
            p.restore()

        # --- Stage 3: 6 Mechanical Aperture Iris Blades Spiraling & Snapping In ---
        iris_outer = 57.5
        iris_inner = 24.5

        clip_circle = QPainterPath()
        clip_circle.addEllipse(QPointF(0, 0), iris_outer + 1.5, iris_outer + 1.5)
        p.save()
        p.setClipPath(clip_circle)

        # Dark gunmetal shutter base
        if badge_t > 0.15:
            p.setOpacity(badge_t)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#101216"))
            p.drawEllipse(QPointF(0, 0), iris_outer, iris_outer)

        for idx in range(6):
            # Staggered blade entry for authentic mechanical iris assembly feel
            b_t = _ease_out_cubic((t - (0.16 + idx * 0.045)) / 0.62)
            if b_t <= 0.0:
                continue

            # Blades spin smoothly from +95° into place while sliding radially inward from open shutter
            blade_rot = 95.0 * (1.0 - b_t) - idle_drift * 0.18
            radial_offset = 44.0 * (1.0 - b_t)

            p.save()
            p.setOpacity(min(1.0, b_t * 1.35))
            p.rotate(blade_rot)

            a0 = math.radians(idx * 60.0 - 30.0)
            a1 = math.radians((idx + 1) * 60.0 - 30.0)
            mid_ang = (a0 + a1) * 0.5
            p.translate(math.cos(mid_ang) * radial_offset, math.sin(mid_ang) * radial_offset)

            tang0 = a0 + math.pi / 2.0 - 0.14
            tang1 = a1 + math.pi / 2.0 - 0.14

            p_in0 = QPointF(math.cos(a0) * iris_inner, math.sin(a0) * iris_inner)
            p_in1 = QPointF(math.cos(a1) * iris_inner, math.sin(a1) * iris_inner)
            p_ext0 = QPointF(p_in0.x() + math.cos(tang0) * 110, p_in0.y() + math.sin(tang0) * 110)
            p_ext1 = QPointF(p_in1.x() + math.cos(tang1) * 110, p_in1.y() + math.sin(tang1) * 110)
            mid_ray = (tang0 + tang1) * 0.5
            p_far = QPointF(math.cos(mid_ray) * 130, math.sin(mid_ray) * 130)

            blade_path = QPainterPath()
            blade_path.moveTo(p_in0)
            blade_path.lineTo(p_ext0)
            blade_path.lineTo(p_far)
            blade_path.lineTo(p_ext1)
            blade_path.lineTo(p_in1)
            blade_path.closeSubpath()

            b_grad = QLinearGradient(
                math.cos(a0) * 34, math.sin(a0) * 34,
                math.cos(a1 + 0.5) * 60, math.sin(a1 + 0.5) * 60,
            )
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
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor("#0F1115"), 2.8))
            p.drawPath(blade_path)
            p.restore()

        p.restore()

        # --- Stage 4: Conical Gold Aperture Bezel Ring Locking In ---
        if bezel_t > 0.0:
            p.save()
            p.setOpacity(bezel_t)
            ring_scale = 1.12 - 0.12 * bezel_t
            p.scale(ring_scale, ring_scale)
            ring_grad = QConicalGradient(0, 0, 45 + idle_drift)
            ring_grad.setColorAt(0.0, QColor("#F6DCA4"))
            ring_grad.setColorAt(0.3, QColor("#B9863D"))
            ring_grad.setColorAt(0.55, QColor("#F2D28E"))
            ring_grad.setColorAt(0.8, QColor("#8D6227"))
            ring_grad.setColorAt(1.0, QColor("#F6DCA4"))
            p.setPen(QPen(QBrush(ring_grad), 2.4))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(0, 0), iris_outer, iris_outer)
            p.restore()

        # --- Stage 5: Center Optical Lens Well + Rotating Prism Play Emblem ---
        if t > 0.70:
            c_scale = max(0.01, center_t)
            p.save()
            p.setOpacity(_clamp01((t - 0.70) / 0.25))
            p.scale(c_scale, c_scale)
            p.setBrush(QColor("#0F1115"))
            p.setPen(QPen(QColor("#E7C383"), 1.5))
            p.drawEllipse(QPointF(0, 0), iris_inner - 1.0, iris_inner - 1.0)
            p.restore()

        if t > 0.82:
            p_alpha = _clamp01((t - 0.82) / 0.25)
            p_scale = max(0.01, prism_t)
            p_rot = -150.0 * (1.0 - _clamp01((t - 0.82) / 0.40))
            p.save()
            p.setOpacity(p_alpha)
            p.rotate(p_rot)
            p.scale(p_scale, p_scale)

            tri = QPolygonF(
                [
                    QPointF(-6.8, -9.8),
                    QPointF(11.6, 0.0),
                    QPointF(-6.8, 9.8),
                    QPointF(-3.0, 0.0),
                ]
            )
            center_grad = QLinearGradient(-7, -10, 12, 10)
            center_grad.setColorAt(0.0, QColor("#FFF0C8"))
            center_grad.setColorAt(0.5, QColor("#D8A85E"))
            center_grad.setColorAt(1.0, QColor("#C84B3B"))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(center_grad))
            p.drawPolygon(tri)
            p.restore()

        # --- Stage 6: Specular Optical Lens Glint Sweep on Lock-in ---
        if glint_t > 0.0:
            flash = math.sin(glint_t * math.pi)
            glint = QRadialGradient(-9.5, -11.0, 14.0)
            glint.setColorAt(0.0, QColor(255, 246, 224, int(130 * flash + 55)))
            glint.setColorAt(1.0, QColor(255, 246, 224, 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(glint))
            p.drawEllipse(QPointF(-9.5, -11.0), 14.0, 14.0)

        p.restore()
