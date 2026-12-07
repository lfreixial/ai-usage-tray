"""Tray icon: a ring gauge with the most-used limit's percentage."""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QApplication

RED, AMBER, GREEN = "#e5484d", "#f5a524", "#30a46c"


def color_for(used: float) -> QColor:
    return QColor(RED if used >= 90 else AMBER if used >= 70 else GREEN)


def make_icon(used: float | None) -> QIcon:
    size = 64
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    rect = QRectF(6, 6, size - 12, size - 12)
    p.setPen(QPen(QColor(128, 128, 128, 140), 9))
    p.drawEllipse(rect)
    if used is not None:
        pen = QPen(color_for(used), 9)
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        p.drawArc(rect, 90 * 16, -int(360 * 16 * min(used, 100) / 100))
        dark = QApplication.palette().window().color().lightness() < 128
        p.setPen(QColor("#ffffff" if dark else "#222222"))
        f = QFont()
        f.setPixelSize(22)
        f.setBold(True)
        p.setFont(f)
        p.drawText(pm.rect(), Qt.AlignCenter, f"{int(round(used))}")
    p.end()
    return QIcon(pm)
