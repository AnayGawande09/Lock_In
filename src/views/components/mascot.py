"""
Simple Static Mascot Widget for LockIn.
Draws a cute, modern focus owl mascot with headphones using QPainter.
"""

from PySide6.QtWidgets import QWidget
from PySide6.QtCore import Qt, QRectF
from PySide6.QtGui import QPainter, QColor, QBrush, QPen, QPainterPath


class StaticMascotWidget(QWidget):
    """
    Minimal static mascot illustration widget.
    Renders a cute focus mascot with headphones and eyes closed in calm focus.
    """
    def __init__(self, size=140, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        w = self.width()
        h = self.height()
        scale = min(w, h) / 140.0

        painter.translate(w / 2.0, h / 2.0)
        painter.scale(scale, scale)

        is_dark = self.is_dark()

        # Soft Background Circle Glow
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#CBA6F7" if is_dark else "#EAEFF7"))
        painter.drawEllipse(QRectF(-60, -60, 120, 120))

        # Mascot Body (Soft Violet / Indigo Rounded Shell)
        body_color = QColor("#89B4FA" if is_dark else "#6C5CE7")
        painter.setBrush(body_color)
        painter.drawRoundedRect(QRectF(-38, -35, 76, 80), 38, 38)

        # Mascot Belly (Soft pastel face plate)
        belly_color = QColor("#CDD6F4" if is_dark else "#FFFFFF")
        painter.setBrush(belly_color)
        painter.drawRoundedRect(QRectF(-28, -20, 56, 58), 28, 28)

        # Closed Calm Eyes (Focused state - downward arcs)
        pen_eye = QPen(QColor("#11111B" if is_dark else "#2D3748"), 3, Qt.SolidLine, Qt.RoundCap)
        painter.setPen(pen_eye)

        # Left Eye Arc
        path_left = QPainterPath()
        path_left.moveTo(-16, -4)
        path_left.quadTo(-10, 3, -4, -4)
        painter.drawPath(path_left)

        # Right Eye Arc
        path_right = QPainterPath()
        path_right.moveTo(4, -4)
        path_right.quadTo(10, 3, 16, -4)
        painter.drawPath(path_right)

        # Cute Little Beak / Nose (Soft Orange)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#FAB387" if is_dark else "#F6AD55"))
        path_beak = QPainterPath()
        path_beak.moveTo(-5, 1)
        path_beak.lineTo(5, 1)
        path_beak.lineTo(0, 8)
        path_beak.closeSubpath()
        painter.drawPath(path_beak)

        # Headphones Band
        pen_hp = QPen(QColor("#F5E0DC" if is_dark else "#2B6CB0"), 4, Qt.SolidLine, Qt.RoundCap)
        painter.setPen(pen_hp)
        painter.setBrush(Qt.NoBrush)
        painter.drawArc(QRectF(-42, -48, 84, 70), 20 * 16, 140 * 16)

        # Headphone Ear Cups
        painter.setPen(Qt.NoPen)
        hp_cup_color = QColor("#F5E0DC" if is_dark else "#2B6CB0")
        painter.setBrush(hp_cup_color)
        painter.drawRoundedRect(QRectF(-46, -22, 10, 24), 5, 5)
        painter.drawRoundedRect(QRectF(36, -22, 10, 24), 5, 5)

        # Small Lock Badge on Chest
        lock_color = QColor("#A6E3A1" if is_dark else "#48BB78")
        painter.setBrush(lock_color)
        painter.drawRoundedRect(QRectF(-8, 15, 16, 14), 4, 4)

        pen_shackle = QPen(lock_color, 2)
        painter.setPen(pen_shackle)
        painter.setBrush(Qt.NoBrush)
        painter.drawArc(QRectF(-5, 9, 10, 10), 0, 180 * 16)

        painter.end()

    def is_dark(self) -> bool:
        from src.styles.theme_manager import ThemeManager
        return ThemeManager.instance().current_theme == "dark"

    @classmethod
    def get_avatar_pixmap(cls, size: int = 32, is_dark: bool = True):
        from PySide6.QtGui import QPixmap
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.transparent)
        widget = cls(size=size)
        widget.render(pixmap)
        return pixmap
