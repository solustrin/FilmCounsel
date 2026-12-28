"""Smooth, lightweight Qt6 UI animation helpers for Film Counsel."""

from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, Qt
from PySide6.QtWidgets import QFrame, QGraphicsOpacityEffect, QStackedWidget, QWidget


def fade_in_widget(
    widget: QWidget,
    *,
    duration_ms: int = 180,
    start_opacity: float = 0.0,
) -> QPropertyAnimation:
    """Smoothly fade a widget in and detach the graphics effect cleanly when done."""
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

    anim.finished.connect(_cleanup)
    # Keep reference alive on widget until finished
    widget._active_fade_anim = anim  # type: ignore[attr-defined]
    anim.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)
    return anim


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
