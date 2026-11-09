#!/usr/bin/env python3
"""Az alkalmazásikon (kék lekerekített négyzet + csomag-kocka) legenerálása PNG-be.

Futtatás:  QT_QPA_PLATFORM=offscreen python3 tools/make_icons.py
Kimenet:   assets/icons/build-gui_<méret>.png
"""
from pathlib import Path

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QBrush, QColor, QGuiApplication, QImage, QLinearGradient, QPainter, QPen, QPolygonF

SIZES = (16, 24, 32, 48, 64, 128, 256)
OUT = Path(__file__).resolve().parent.parent / "assets" / "icons"


def draw(size: int) -> QImage:
    img = QImage(size, size, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(size / 256, size / 256)

    # háttér: lekerekített négyzet, KDE-kék átmenet
    g = QLinearGradient(0, 16, 0, 240)
    g.setColorAt(0, QColor("#4fb9ef"))
    g.setColorAt(1, QColor("#1a5f96"))
    p.setPen(Qt.NoPen)
    p.setBrush(QBrush(g))
    p.drawRoundedRect(16, 16, 224, 224, 48, 48)

    # izometrikus kocka (csomag): felső, bal és jobb lap
    def face(points, alpha):
        p.setBrush(QColor(255, 255, 255, alpha))
        p.setPen(QPen(QColor(255, 255, 255, 0), 0))
        p.drawPolygon(QPolygonF([QPointF(x, y) for x, y in points]))

    face([(128, 50), (198, 88), (128, 126), (58, 88)], 245)      # teteje
    face([(58, 88), (128, 126), (128, 206), (58, 168)], 190)      # bal
    face([(198, 88), (128, 126), (128, 206), (198, 168)], 135)    # jobb

    # ragasztószalag a tetőn
    p.setBrush(QColor(26, 95, 150, 70))
    p.drawPolygon(QPolygonF([QPointF(x, y) for x, y in
                             [(128, 50), (146, 60), (76, 98), (58, 88)]]))
    p.end()
    return img


def main() -> None:
    QGuiApplication([])
    OUT.mkdir(parents=True, exist_ok=True)
    for s in SIZES:
        draw(s).save(str(OUT / f"build-gui_{s}.png"))
        print("írva:", OUT / f"build-gui_{s}.png")


if __name__ == "__main__":
    main()
