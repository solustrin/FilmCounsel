"""Dynamic frameless splash screen showcasing Film Counsel art, emblem, and live boot status."""

from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QLinearGradient, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QWidget

from film_counsel import __version__
from film_counsel.config import get_assets_dir


class FilmCounselSplash(QWidget):
    """Crisp frameless 16:9 splash screen with live status text and progress track."""

    WIDTH = 760
    HEIGHT = 428

    def __init__(self) -> None:
        super().__init__(
            None,
            Qt.WindowType.SplashScreen
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint,
        )
        self.setFixedSize(self.WIDTH, self.HEIGHT)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)

        assets = get_assets_dir()
        self._bg_pixmap = QPixmap(str(assets / "splash.png"))
        self._logo_pixmap = QPixmap(str(assets / "logo.png"))

        self._status_text = "Initializing Film Counsel..."
        self._progress = 0.0

        self._fade_anim = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade_anim.setDuration(260)
        self._fade_anim.setStartValue(0.0)
        self._fade_anim.setEndValue(1.0)
        self._fade_anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def show_animated(self) -> None:
        self.setWindowOpacity(0.0)
        self.show()
        self._fade_anim.start()

    def set_progress(self, fraction: float, status: str) -> None:
        self._progress = max(0.0, min(1.0, fraction))
        self._status_text = status
        self.repaint()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        # Background key art
        if not self._bg_pixmap.isNull():
            scaled = self._bg_pixmap.scaled(
                self.size(),
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            p.drawPixmap(0, 0, scaled)
        else:
            p.fillRect(self.rect(), QColor("#111216"))

        # Subtle outer border frame
        p.setPen(QPen(QColor(212, 163, 89, 100), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(0, 0, self.WIDTH - 1, self.HEIGHT - 1)

        # Emblem in lower-left brand lockup
        left_x = 46
        title_y = 248
        if not self._logo_pixmap.isNull():
            icon_pix = self._logo_pixmap.scaled(
                64,
                64,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            p.drawPixmap(left_x, title_y - 10, icon_pix)
            text_x = left_x + 80
        else:
            text_x = left_x

        # Editorial wordmark
        title_font = QFont("Georgia", 30)
        title_font.setWeight(QFont.Weight.Bold)
        p.setFont(title_font)
        p.setPen(QColor("#F4F0E8"))
        p.drawText(text_x, title_y + 28, "Film Counsel")

        # Subtitle
        sub_font = QFont("Segoe UI", 9)
        sub_font.setWeight(QFont.Weight.DemiBold)
        sub_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 2.0)
        p.setFont(sub_font)
        p.setPen(QColor("#D4A359"))
        p.drawText(text_x + 2, title_y + 52, "CURATED CINEMA  ·  BAN-SAFE LOCAL ENGINE")

        # Version stamp top-right
        ver_font = QFont("Segoe UI", 9)
        ver_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.0)
        p.setFont(ver_font)
        p.setPen(QColor(241, 238, 232, 145))
        p.drawText(
            QRectF(self.WIDTH - 160, 22, 124, 24),
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            f"v{__version__}",
        )

        # Sleek bottom progress rail
        bar_x = left_x
        bar_y = self.HEIGHT - 54
        bar_w = self.WIDTH - (left_x * 2)
        bar_h = 4

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 32))
        p.drawRoundedRect(QRectF(bar_x, bar_y, bar_w, bar_h), 2, 2)

        fill_w = max(8.0, bar_w * self._progress)
        bar_grad = QLinearGradient(bar_x, bar_y, bar_x + fill_w, bar_y)
        bar_grad.setColorAt(0.0, QColor("#C44536"))
        bar_grad.setColorAt(1.0, QColor("#E7BC72"))
        p.setBrush(QBrush(bar_grad))
        p.drawRoundedRect(QRectF(bar_x, bar_y, fill_w, bar_h), 2, 2)

        # Live status caption
        status_font = QFont("Segoe UI", 10)
        p.setFont(status_font)
        p.setPen(QColor("#B6BBC6"))
        p.drawText(bar_x, bar_y + 22, self._status_text)

        p.end()
