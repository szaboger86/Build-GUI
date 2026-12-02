"""Beállítások ablak: a projektek mappája, az alapértelmezett mentési hely és a megjegyzett
korábbi helyek."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QPushButton, QVBoxLayout, QWidget,
)

from .config import DEFAULT_BACKUP_DEST, default_projects_root
from .widgets import section_label


class SettingsDialog(QDialog):
    def __init__(self, default_dest: str, remembered: list[str], projects_root: Path,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Beállítások")
        self.setMinimumWidth(560)

        # --- projektek mappája ---
        self.root_edit = QLineEdit(str(projects_root))
        self.root_edit.textChanged.connect(self._check_root)
        root_browse = QPushButton("Tallózás…")
        root_browse.clicked.connect(self.browse_root)
        root_reset = QPushButton("Alapértelmezett")
        root_reset.setToolTip(str(default_projects_root()))
        root_reset.clicked.connect(lambda: self.root_edit.setText(str(default_projects_root())))
        root_row = QHBoxLayout()
        root_row.addWidget(self.root_edit, 1)
        root_row.addWidget(root_browse)
        root_row.addWidget(root_reset)
        self.root_hint = QLabel()
        self.root_hint.setObjectName("subtitle")
        self.root_hint.setWordWrap(True)

        # --- alapértelmezett mentési hely ---
        self.default_edit = QLineEdit(default_dest)
        browse = QPushButton("Tallózás…")
        browse.clicked.connect(self.browse_default)
        reset = QPushButton("Gyári érték")
        reset.setToolTip(DEFAULT_BACKUP_DEST)
        reset.clicked.connect(lambda: self.default_edit.setText(DEFAULT_BACKUP_DEST))
        row = QHBoxLayout()
        row.addWidget(self.default_edit, 1)
        row.addWidget(browse)
        row.addWidget(reset)
        hint = QLabel("Ez lesz kiválasztva a Backup oldalon. A korábbi alapértelmezett hely "
                      "átkerül a megjegyzett helyek közé.")
        hint.setObjectName("subtitle")
        hint.setWordWrap(True)

        # --- megjegyzett helyek ---
        self.list = QListWidget()
        self.list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.list.addItems(remembered)
        self.list.setTextElideMode(Qt.ElideMiddle)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        for i in range(self.list.count()):
            self.list.item(i).setToolTip(self.list.item(i).text())
        self.list.itemSelectionChanged.connect(self._update_buttons)
        self.del_btn = QPushButton("Kijelölt törlése")
        self.del_btn.clicked.connect(self.delete_selected)
        self.clear_btn = QPushButton("Összes törlése")
        self.clear_btn.clicked.connect(self.list.clear)
        self.clear_btn.clicked.connect(self._update_buttons)
        lrow = QHBoxLayout()
        lrow.addWidget(self.del_btn)
        lrow.addWidget(self.clear_btn)
        lrow.addStretch(1)
        lhint = QLabel("A program a sikeres mentések és a Tallózással megadott célokat jegyzi meg. "
                       "A törlés csak a listából veszi ki a helyet, a mappához nem nyúl.")
        lhint.setObjectName("subtitle")
        lhint.setWordWrap(True)

        ok = QPushButton("Mentés")
        ok.setObjectName("primary")
        ok.setDefault(True)
        ok.clicked.connect(self.accept)
        self.ok_button = ok
        cancel = QPushButton("Mégse")
        cancel.clicked.connect(self.reject)
        brow = QHBoxLayout()
        brow.addStretch(1)
        brow.addWidget(cancel)
        brow.addWidget(ok)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(8)
        lay.addWidget(section_label("Projektek mappája"))
        lay.addLayout(root_row)
        lay.addWidget(self.root_hint)
        lay.addSpacing(10)
        lay.addWidget(section_label("Alapértelmezett mentési hely"))
        lay.addLayout(row)
        lay.addWidget(hint)
        lay.addSpacing(10)
        lay.addWidget(section_label("Korábbi mentési helyek"))
        lay.addWidget(self.list, 1)
        lay.addLayout(lrow)
        lay.addWidget(lhint)
        lay.addSpacing(6)
        lay.addLayout(brow)
        self._update_buttons()
        self._check_root()

    def _check_root(self, *_args) -> None:
        path = self.projects_root()
        if path.is_dir():
            count = sum(1 for p in path.iterdir() if p.is_dir() and not p.name.startswith("."))
            self.root_hint.setText(f"Ebből a mappából listázza a Build a projekteket ({count} almappa), "
                                   "és ez a „★ Teljes …” mentés forrása a Backupon.")
            self.root_hint.setStyleSheet("")
            self.ok_button.setEnabled(True)
        else:
            self.root_hint.setText("Nincs ilyen mappa – válassz létezőt (Tallózás…).")
            self.root_hint.setStyleSheet("color: #DA4453;")
            self.ok_button.setEnabled(False)

    def browse_root(self) -> None:
        cur = self.projects_root()
        d = QFileDialog.getExistingDirectory(self, "Projektek mappája",
                                             str(cur) if cur.is_dir() else str(Path.home()))
        if d:
            self.root_edit.setText(d)

    def projects_root(self) -> Path:
        return Path(self.root_edit.text().strip() or str(default_projects_root())).expanduser()

    def _update_buttons(self) -> None:
        self.del_btn.setEnabled(bool(self.list.selectedItems()))
        self.clear_btn.setEnabled(self.list.count() > 0)

    def browse_default(self) -> None:
        cur = Path(self.default_edit.text().strip() or "/").expanduser()
        d = QFileDialog.getExistingDirectory(self, "Alapértelmezett mentési hely",
                                             str(cur) if cur.is_dir() else str(Path.home()))
        if d:
            self.default_edit.setText(d)

    def delete_selected(self) -> None:
        for it in self.list.selectedItems():
            self.list.takeItem(self.list.row(it))
        self._update_buttons()

    def keyPressEvent(self, ev) -> None:
        if ev.key() == Qt.Key_Delete and self.list.hasFocus():
            self.delete_selected()
            return
        super().keyPressEvent(ev)

    def values(self) -> tuple[str, list[str]]:
        default = self.default_edit.text().strip() or DEFAULT_BACKUP_DEST
        remembered = [self.list.item(i).text() for i in range(self.list.count())]
        return default, remembered
