"""Közös UI-elemek: elidált címke, infósáv, konzol."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QTextCursor
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QPlainTextEdit, QSizePolicy, QVBoxLayout, QWidget,
)

class ElidedLabel(QLabel):
    """Egysoros címke, ami a szélességhez igazítva rövidít (a teljes szöveg a tooltipben)."""

    def __init__(self, text: str = "", mode: Qt.TextElideMode = Qt.ElideMiddle) -> None:
        super().__init__()
        self._full = text
        self._mode = mode
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self._refresh()

    def set_full_text(self, text: str, tip: str | None = None) -> None:
        self._full = text
        self.setToolTip(tip if tip is not None else text)
        self._refresh()

    def resizeEvent(self, ev) -> None:
        super().resizeEvent(ev)
        self._refresh()

    def _refresh(self) -> None:
        super().setText(self.fontMetrics().elidedText(self._full, self._mode,
                                                      max(self.width() - 2, 10)))


class InfoCell(QWidget):
    """Címke fölül, érték alatta (két sor: fő + másodlagos)."""

    def __init__(self, title: str) -> None:
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(2)
        head = QLabel(title.upper())
        head.setObjectName("h")
        self.main = ElidedLabel()
        self.main.setObjectName("cellMain")
        self.sub = ElidedLabel(mode=Qt.ElideRight)
        self.sub.setObjectName("cellSub")
        lay.addWidget(head)
        lay.addWidget(self.main)
        lay.addWidget(self.sub)

    def set(self, main: str, sub: str = "", tip: str | None = None, warn: bool = False) -> None:
        self.main.set_full_text(main, tip)
        self.sub.set_full_text(sub, tip if tip is not None else (sub or main))
        self.main.setProperty("warn", warn)
        self.main.style().unpolish(self.main)
        self.main.style().polish(self.main)


class InfoStrip(QFrame):
    """Vízszintes technikai infósáv: egymás mellett álló cellák, függőleges elválasztóval."""

    def __init__(self, titles: list[str], stretches: list[int] | None = None) -> None:
        super().__init__()
        self.setObjectName("card")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.cells: dict[str, InfoCell] = {}
        for i, t in enumerate(titles):
            if i:
                sep = QFrame()
                sep.setObjectName("vsep")
                sep.setFixedWidth(1)
                lay.addWidget(sep)
            cell = InfoCell(t)
            self.cells[t] = cell
            lay.addWidget(cell, stretches[i] if stretches else 1)

    def clear(self, text: str = "–") -> None:
        for c in self.cells.values():
            c.set(text)


def make_console() -> QPlainTextEdit:
    c = QPlainTextEdit()
    c.setObjectName("console")
    c.setReadOnly(True)
    c.setMaximumBlockCount(20000)
    mono = QFont("monospace")
    mono.setStyleHint(QFont.Monospace)
    mono.setPointSize(10)
    c.setFont(mono)
    return c


def console_append(console: QPlainTextEdit, text: str) -> None:
    console.moveCursor(QTextCursor.End)
    console.insertPlainText(text)
    console.moveCursor(QTextCursor.End)


def section_label(text: str) -> QLabel:
    lab = QLabel(text.upper())
    lab.setObjectName("h")
    return lab


def title_block() -> tuple[QWidget, QLabel, ElidedLabel]:
    box = QWidget()
    v = QVBoxLayout(box)
    v.setContentsMargins(0, 0, 0, 0)
    v.setSpacing(0)
    title = QLabel("")
    title.setObjectName("title")
    sub = ElidedLabel()
    sub.setObjectName("subtitle")
    v.addWidget(title)
    v.addWidget(sub)
    return box, title, sub


