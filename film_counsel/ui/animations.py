"""Smooth, lightweight Qt6 UI animation helpers for Film Counsel."""

from __future__ import annotations

import random
import time

from PySide6.QtCore import (
    QEasingCurve,
    QParallelAnimationGroup,
    QPropertyAnimation,
    QRectF,
    Qt,
    QTimer,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import QBrush, QColor, QIcon, QLinearGradient, QPainter, QPainterPath, QPixmap, QTransform
from PySide6.QtWidgets import QFrame, QGraphicsOpacityEffect, QPushButton, QStackedWidget, QWidget


def fade_in_widget(
    widget: QWidget,
    *,
    duration_ms: int = 180,
    start_opacity: float = 0.0,
) -> QPropertyAnimation:
    """Smoothly fade a widget in and detach the graphics effect cleanly when done."""
    prev = getattr(widget, "_active_fade_anim", None)
    if prev is not None:
        try:
            prev.stop()
        except RuntimeError:
            pass

    effect = QGraphicsOpacityEffect(widget)
    effect.setOpacity(start_opacity)
    widget.setGraphicsEffect(effect)

    anim = QPropertyAnimation(effect, b"opacity", widget)
    anim.setDuration(duration_ms)
    anim.setStartValue(start_opacity)
    anim.setEndValue(1.0)
    anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def _cleanup() -> None:
        if widget.graphicsEffect() is effect:
            widget.setGraphicsEffect(None)
        if getattr(widget, "_active_fade_anim", None) is anim:
            widget._active_fade_anim = None  # type: ignore[attr-defined]

    anim.finished.connect(_cleanup)
    widget._active_fade_anim = anim  # type: ignore[attr-defined]
    anim.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)
    return anim


def animate_grid_refresh(
    host: QWidget,
    *,
    duration_ms: int = 210,
    rise_px: int = 12,
) -> None:
    """Smoothly fade and glide a movie grid container upward when filters/categories change."""
    prev_group = getattr(host, "_active_refresh_anim", None)
    if prev_group is not None:
        try:
            prev_group.stop()
        except RuntimeError:
            pass
        host._active_refresh_anim = None  # type: ignore[attr-defined]

    layout = host.layout()
    if not hasattr(host, "_base_refresh_margins") and layout is not None:
        m = layout.contentsMargins()
        host._base_refresh_margins = (m.left(), m.top(), m.right(), m.bottom())  # type: ignore[attr-defined]

    base_margins = getattr(host, "_base_refresh_margins", None)
    if layout is not None and base_margins is not None:
        layout.setContentsMargins(*base_margins)

    effect = QGraphicsOpacityEffect(host)
    effect.setOpacity(0.14)
    host.setGraphicsEffect(effect)

    group = QParallelAnimationGroup(host)

    fade = QPropertyAnimation(effect, b"opacity", group)
    fade.setDuration(duration_ms)
    fade.setStartValue(0.14)
    fade.setEndValue(1.0)
    fade.setEasingCurve(QEasingCurve.Type.OutCubic)
    group.addAnimation(fade)

    if layout is not None and base_margins is not None and rise_px > 0:
        left, top, right, bottom = base_margins
        rise = QVariantAnimation(group)
        rise.setDuration(duration_ms)
        rise.setStartValue(top + rise_px)
        rise.setEndValue(top)
        rise.setEasingCurve(QEasingCurve.Type.OutCubic)

        def _apply_top(val: object) -> None:
            try:
                layout.setContentsMargins(left, int(val), right, bottom)
            except (RuntimeError, TypeError, ValueError):
                pass

        rise.valueChanged.connect(_apply_top)
        group.addAnimation(rise)

    def _cleanup() -> None:
        if host.graphicsEffect() is effect:
            host.setGraphicsEffect(None)
        if layout is not None and base_margins is not None:
            try:
                layout.setContentsMargins(*base_margins)
            except RuntimeError:
                pass
        if getattr(host, "_active_refresh_anim", None) is group:
            host._active_refresh_anim = None  # type: ignore[attr-defined]

    group.finished.connect(_cleanup)
    host._active_refresh_anim = group  # type: ignore[attr-defined]
    group.start(QParallelAnimationGroup.DeletionPolicy.DeleteWhenStopped)


class AnimatedStackedWidget(QStackedWidget):
    """QStackedWidget that smoothly cross-fades when switching pages."""

    def __init__(self, parent: QWidget | None = None, *, duration_ms: int = 170) -> None:
        super().__init__(parent)
        self._duration_ms = duration_ms

    def setCurrentIndexAnimated(self, index: int) -> None:
        if index == self.currentIndex():
            return
        super().setCurrentIndex(index)
        current = self.currentWidget()
        if current is not None:
            fade_in_widget(current, duration_ms=self._duration_ms, start_opacity=0.15)


class CollapsiblePanel(QFrame):
    """Smoothly expanding and collapsing height-animated drawer panel."""

    def __init__(self, parent: QWidget | None = None, *, duration_ms: int = 210) -> None:
        super().__init__(parent)
        self.setObjectName("PanelBox")
        self._duration_ms = duration_ms
        self._expanded = False
        self._anim: QPropertyAnimation | None = None
        self.setMaximumHeight(0)
        self.setVisible(False)

    def is_expanded(self) -> bool:
        return self._expanded

    def set_expanded(self, expanded: bool, *, animate: bool = True) -> None:
        if expanded == self._expanded and (self.isVisible() == expanded):
            return
        self._expanded = expanded

        if self._anim is not None:
            self._anim.stop()
            self._anim = None

        if not animate:
            self.setVisible(expanded)
            self.setMaximumHeight(16777215 if expanded else 0)
            return

        if expanded:
            self.setVisible(True)
            self.setMaximumHeight(16777215)
            self.adjustSize()
            target_h = max(120, self.sizeHint().height())
            self.setMaximumHeight(0)

            anim = QPropertyAnimation(self, b"maximumHeight", self)
            anim.setDuration(self._duration_ms)
            anim.setStartValue(0)
            anim.setEndValue(target_h)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            anim.finished.connect(lambda: self.setMaximumHeight(16777215))
            self._anim = anim
            anim.start()
            fade_in_widget(self, duration_ms=self._duration_ms, start_opacity=0.25)
        else:
            start_h = self.height() or self.sizeHint().height()
            self.setMaximumHeight(start_h)
            anim = QPropertyAnimation(self, b"maximumHeight", self)
            anim.setDuration(int(self._duration_ms * 0.85))
            anim.setStartValue(start_h)
            anim.setEndValue(0)
            anim.setEasingCurve(QEasingCurve.Type.InOutCubic)

            def _hide_when_done() -> None:
                if not self._expanded:
                    self.setVisible(False)

            anim.finished.connect(_hide_when_done)
            self._anim = anim
            anim.start()


class ToastBanner(QFrame):
    """Non-intrusive floating toast notification that gently fades in and out."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QHBoxLayout, QLabel

        self.setObjectName("ToastBanner")
        self.setStyleSheet(
            "QFrame#ToastBanner {"
            "  background-color: #1D2230;"
            "  border: 1px solid #D4A359;"
            "  border-radius: 18px;"
            "}"
        )
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 8, 16, 8)
        self._label = QLabel("")
        self._label.setStyleSheet(
            "color: #F2EFE9; font-size: 12.5px; font-weight: 600; background: transparent;"
        )
        layout.addWidget(self._label)
        self.hide()

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self._fade_out)
        self._fade_anim: QPropertyAnimation | None = None

    def show_message(self, text: str, duration_ms: int = 2200) -> None:
        self._hide_timer.stop()
        if self._fade_anim is not None:
            self._fade_anim.stop()
        self._label.setText(text)
        self.adjustSize()
        self._reposition()
        self.show()
        self.raise_()
        fade_in_widget(self, duration_ms=150, start_opacity=0.0)
        self._hide_timer.start(duration_ms)

    def _reposition(self) -> None:
        p = self.parentWidget()
        if p is None:
            return
        x = max(16, (p.width() - self.width()) // 2)
        y = max(16, p.height() - self.height() - 28)
        self.move(x, y)

    def _fade_out(self) -> None:
        effect = QGraphicsOpacityEffect(self)
        effect.setOpacity(1.0)
        self.setGraphicsEffect(effect)
        anim = QPropertyAnimation(effect, b"opacity", self)
        anim.setDuration(200)
        anim.setStartValue(1.0)
        anim.setEndValue(0.0)
        anim.setEasingCurve(QEasingCurve.Type.InCubic)

        def _done() -> None:
            self.hide()
            if self.graphicsEffect() is effect:
                self.setGraphicsEffect(None)

        anim.finished.connect(_done)
        self._fade_anim = anim
        anim.start()


class SurpriseButton(QPushButton):
    """Animated Surprise button with 60 FPS spinning shuffle icon, shimmer sweep, and genre slot-roll."""

    roll_finished = Signal(str)  # final chosen genre

    def __init__(self, label: str = "Surprise", parent: QWidget | None = None) -> None:
        super().__init__(label, parent)
        from film_counsel.ui.icons import svg_icon, svg_pixmap

        self._base_label = label
        self._base_pixmap = svg_pixmap("shuffle", "#121418", 14)
        self._svg_icon_fn = svg_icon
        self.setObjectName("PrimaryButton")
        self.setIcon(QIcon(self._base_pixmap))
        self.setMinimumWidth(116)

        self._spinning = False
        self._start_time = 0.0
        self._duration = 0.52
        self._shimmer_t = -1.0
        self._roll_pool: list[str] = []
        self._target_genre = ""
        self._last_slot_idx = -1

        self._timer = QTimer(self)
        self._timer.setInterval(16)  # 60 FPS
        self._timer.timeout.connect(self._on_tick)

        self._restore_timer = QTimer(self)
        self._restore_timer.setSingleShot(True)
        self._restore_timer.setInterval(700)
        self._restore_timer.timeout.connect(self._restore_label)

    def start_roll(self, target_genre: str, preview_genres: tuple[str, ...]) -> None:
        """Spin icon 360°, sweep shimmer, slot-roll preview genres, then emit roll_finished."""
        self._restore_timer.stop()
        self._target_genre = target_genre
        others = [g for g in preview_genres if g != target_genre]
        random.shuffle(others)
        self._roll_pool = others[:4] + [target_genre]
        self._last_slot_idx = -1
        self._start_time = time.monotonic()
        self._spinning = True
        self._shimmer_t = 0.0
        self._timer.start()

    def _on_tick(self) -> None:
        elapsed = time.monotonic() - self._start_time
        t = min(1.0, elapsed / self._duration)
        eased = 1.0 - (1.0 - t) ** 3

        # Rotate shuffle icon smoothly through 360°
        angle = 360.0 * eased
        self.setIcon(self._rotated_icon(angle))

        # Diagonal champagne shimmer progress
        self._shimmer_t = t

        # Rapid genre slot-roll stepping toward the target genre
        slot_idx = min(len(self._roll_pool) - 1, int(eased * len(self._roll_pool)))
        if slot_idx != self._last_slot_idx:
            self._last_slot_idx = slot_idx
            self.setText(self._roll_pool[slot_idx])

        self.update()

        if t >= 1.0:
            self._timer.stop()
            self._spinning = False
            self._shimmer_t = -1.0
            self.setIcon(QIcon(self._base_pixmap))
            self.setText(self._target_genre)
            self.update()
            self._restore_timer.start()
            self.roll_finished.emit(self._target_genre)

    def _restore_label(self) -> None:
        if not self._spinning:
            self.setText(self._base_label)

    def _rotated_icon(self, angle: float) -> QIcon:
        src = self._base_pixmap
        size = src.size()
        dpr = src.devicePixelRatio()
        canvas = QPixmap(size)
        canvas.setDevicePixelRatio(dpr)
        canvas.fill(Qt.GlobalColor.transparent)

        logical_w = size.width() / dpr
        logical_h = size.height() / dpr

        p = QPainter(canvas)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        p.translate(logical_w / 2.0, logical_h / 2.0)
        p.rotate(angle)
        p.translate(-logical_w / 2.0, -logical_h / 2.0)
        p.drawPixmap(0, 0, src)
        p.end()
        return QIcon(canvas)

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        if 0.0 <= self._shimmer_t <= 1.0:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            clip = QPainterPath()
            clip.addRoundedRect(QRectF(self.rect()), 9, 9)
            p.setClipPath(clip)

            w = float(self.width())
            h = float(self.height())
            sweep_x = -w * 0.4 + (w * 1.8) * self._shimmer_t
            grad = QLinearGradient(sweep_x - 36, 0, sweep_x + 36, h)
            grad.setColorAt(0.0, QColor(255, 250, 232, 0))
            grad.setColorAt(0.5, QColor(255, 250, 232, 115))
            grad.setColorAt(1.0, QColor(255, 250, 232, 0))
            p.fillRect(self.rect(), QBrush(grad))
            p.end()
