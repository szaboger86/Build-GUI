"""BACKUP oldal: források, cél, mentés indítása."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QSettings, QTimer, Qt
from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QHBoxLayout, QListWidget, QListWidgetItem, QProgressBar,
    QPushButton, QSizePolicy, QSplitter, QVBoxLayout, QLabel, QWidget,
)

from .workers_backup import BackupWorker, ScanWorker
from .config import DEFAULT_BACKUP_DEST, SAVES_ROOT, projects_root
from .discovery import project_dirs
from .utils import as_list, human_size, show_in_file_manager
from .widgets import (
    ElidedLabel, InfoStrip, console_append, make_console, section_label, title_block,
)

@dataclass
class Source:
    label: str
    path: Path
    kind: str            # "all" | "saves" | "project" | "custom"
    archive_base: str


MAX_REMEMBERED = 12          # ennyi korábbi mentési helyet jegyez meg


class BackupPage(QWidget):
    def __init__(self, settings: QSettings) -> None:
        super().__init__()
        self.settings = settings
        self.sources: list[Source] = []
        self.scan: ScanWorker | None = None
        self.scans: list[ScanWorker] = []
        self.scan_gen = 0
        self.scan_result: dict | None = None
        self.worker: BackupWorker | None = None
        self.result_path: Path | None = None

        # bal oldal – források
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(12, 12, 12, 12)
        self.list = QListWidget()
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setTextElideMode(Qt.ElideRight)
        self.list.currentRowChanged.connect(self.on_source_selected)
        lv.addWidget(section_label("Mit mentsünk?"))
        lv.addWidget(self.list, 1)

        # jobb oldal – felső rész
        tblock, self.title, self.subtitle = title_block()
        self.strip = InfoStrip(["Méret", "Fájlok", "Kizárt venv", "requirements.txt",
                                "venv-készítő fájl"], [3, 3, 4, 5, 5])

        # cél
        self.dest_combo = QComboBox()
        self.dest_combo.setEditable(True)
        self.dest_combo.setInsertPolicy(QComboBox.NoInsert)
        self.dest_combo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.dest_combo.currentTextChanged.connect(self.update_dest_state)
        self.browse_btn = QPushButton("Tallózás…")
        self.browse_btn.clicked.connect(self.browse_dest)
        self.dest_state = QLabel("")
        self.archive_label = ElidedLabel()
        self.archive_label.setObjectName("subtitle")
        dest_row = QHBoxLayout()
        dest_row.addWidget(self.dest_combo, 1)
        dest_row.addWidget(self.browse_btn)

        top = QWidget()
        tv = QVBoxLayout(top)
        tv.setContentsMargins(0, 0, 0, 0)
        tv.addWidget(tblock)
        tv.addWidget(self.strip)
        tv.addSpacing(6)
        tv.addWidget(section_label("Cél"))
        tv.addLayout(dest_row)
        tv.addWidget(self.dest_state)
        tv.addWidget(self.archive_label)
        tv.addStretch(1)

        # alsó rész
        self.console = make_console()
        self.progress = QProgressBar()
        self.progress.setRange(0, 1000)
        self.progress.setTextVisible(True)
        self.progress.setFormat("")
        self.progress.setFixedHeight(10)
        self.progress.hide()
        self.start_btn = QPushButton("▶  Mentés indítása")
        self.start_btn.setObjectName("primary")
        self.start_btn.clicked.connect(self.start_backup)
        self.cancel_btn = QPushButton("■  Megszakítás")
        self.cancel_btn.clicked.connect(self.cancel_backup)
        self.cancel_btn.setEnabled(False)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.status.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.open_dir_btn = QPushButton("Mappa megnyitása")
        self.open_dir_btn.clicked.connect(self.open_folder)
        self.open_dir_btn.hide()

        actions = QHBoxLayout()
        actions.addWidget(self.start_btn)
        actions.addWidget(self.cancel_btn)
        actions.addWidget(self.status, 1)
        actions.addWidget(self.open_dir_btn)

        bottom = QWidget()
        bv = QVBoxLayout(bottom)
        bv.setContentsMargins(0, 0, 0, 0)
        bv.addWidget(section_label("Konzol"))
        bv.addWidget(self.console, 1)
        bv.addWidget(self.progress)
        bv.addLayout(actions)

        vsplit = QSplitter(Qt.Vertical)
        vsplit.addWidget(top)
        vsplit.addWidget(bottom)
        vsplit.setStretchFactor(0, 2)
        vsplit.setStretchFactor(1, 3)
        vsplit.setChildrenCollapsible(False)

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(16, 14, 16, 14)
        rl.addWidget(vsplit)

        hsplit = QSplitter(Qt.Horizontal)
        hsplit.addWidget(left)
        hsplit.addWidget(right)
        hsplit.setStretchFactor(1, 1)
        hsplit.setSizes([260, 920])
        hsplit.setChildrenCollapsible(False)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(hsplit)

        self.load_destinations()
        self.refresh_sources()
        self.dest_timer = QTimer(self, interval=3000)      # pl. pendrive be-/kihúzása
        self.dest_timer.timeout.connect(self.update_dest_state)
        self.dest_timer.start()

    # --- beállítások -----------------------------------------------------
    @property
    def default_dest(self) -> str:
        return str(self.settings.value("backup/default_dest", DEFAULT_BACKUP_DEST))

    def custom_sources(self) -> list[str]:
        return as_list(self.settings.value("backup/custom_sources", []))

    def remembered_dests(self) -> list[str]:
        """A megjegyzett korábbi helyek (az alapértelmezett nélkül)."""
        return [d for d in as_list(self.settings.value("backup/dests", []))
                if d != self.default_dest]

    def known_dests(self) -> list[str]:
        return [self.default_dest, *self.remembered_dests()]

    def load_destinations(self, keep: str | None = None) -> None:
        """Újratölti a célok listáját; `keep` szöveg marad kiválasztva, ha ismert."""
        known = self.known_dests()
        self.dest_combo.blockSignals(True)
        self.dest_combo.clear()
        self.dest_combo.addItems(known)
        self.dest_combo.setCurrentIndex(known.index(keep) if keep in known else 0)
        self.dest_combo.blockSignals(False)
        self.update_dest_state()

    def apply_destination_settings(self, default: str, remembered: list[str]) -> None:
        """A Beállítások ablak eredményének mentése. A régi alapértelmezett hely
        nem vész el: bekerül a megjegyzett helyek közé."""
        old_default = self.default_dest
        current = self.dest_combo.currentText().strip()
        remembered = [d for d in remembered if d != default]
        if old_default != default and old_default not in remembered:
            remembered.insert(0, old_default)
        self.settings.setValue("backup/default_dest", default)
        self.settings.setValue("backup/dests", remembered[:MAX_REMEMBERED])
        self.load_destinations(keep=current)

    def remember_dest(self, path: str) -> None:
        dests = as_list(self.settings.value("backup/dests", []))
        if path != self.default_dest and path not in dests:
            dests.insert(0, path)
            self.settings.setValue("backup/dests", dests[:MAX_REMEMBERED])
        self.load_destinations(keep=path)

    # --- források --------------------------------------------------------
    def refresh_sources(self) -> None:
        cur = self.current_source()
        cur_path = cur.path if cur else None
        root = projects_root()
        self.sources = [
            Source(f"★  Teljes {root.name}", root, "all",
                   re.sub(r"[^\w.-]+", "_", root.name or "projektek") + "_teljes"),
            Source("★  Mentések", SAVES_ROOT, "saves", "Szoftver_Mentesek"),
        ]
        self.sources += [Source(p.name, p, "project", p.name) for p in project_dirs()]
        for c in self.custom_sources():
            path = Path(c)
            self.sources.append(Source(f"📁  {path.name or str(path)}", path, "custom",
                                       re.sub(r"[^\w.-]+", "_", path.name or "mentes")))
        self.list.blockSignals(True)
        self.list.clear()
        for s in self.sources:
            item = QListWidgetItem(s.label)
            item.setToolTip(str(s.path))
            if not s.path.is_dir():
                item.setForeground(self.palette().mid())
                item.setToolTip(f"{s.path}\n(nem található)")
            self.list.addItem(item)
        self.list.blockSignals(False)
        paths = [s.path for s in self.sources]
        row = paths.index(cur_path) if cur_path in paths else 2 if len(paths) > 2 else 0
        self.list.setCurrentRow(row)
        self.on_source_selected(row)

    def current_source(self) -> Source | None:
        row = self.list.currentRow()
        return self.sources[row] if 0 <= row < len(self.sources) else None

    def can_remove_source(self) -> bool:
        s = self.current_source()
        return bool(s and s.kind == "custom") and self.worker is None

    def add_custom_source(self) -> None:
        if self.worker:
            return
        d = QFileDialog.getExistingDirectory(self, "Mentendő mappa kiválasztása", str(Path.home()))
        if not d:
            return
        lst = self.custom_sources()
        if d not in lst:
            lst.append(d)
            self.settings.setValue("backup/custom_sources", lst)
        self.refresh_sources()
        for i, s in enumerate(self.sources):
            if str(s.path) == d:
                self.list.setCurrentRow(i)

    def remove_custom_source(self) -> None:
        s = self.current_source()
        if not s or s.kind != "custom" or self.worker:
            return
        self.settings.setValue("backup/custom_sources",
                               [c for c in self.custom_sources() if c != str(s.path)])
        self.refresh_sources()

    def on_source_selected(self, _row: int) -> None:
        s = self.current_source()
        if not s:
            return
        self.title.setText(re.sub(r"^[★📁]\s*", "", s.label))
        self.subtitle.set_full_text(str(s.path))
        self.hide_result()
        self.strip.clear("…")
        self.scan_result = None
        if self.scan:
            self.scan.requestInterruption()
        if not s.path.is_dir():
            self.strip.clear()
            self.strip.cells["Méret"].set("nem található", str(s.path), warn=True)
            self.update_dest_state()
            return
        self.scan_gen += 1
        scan = ScanWorker(self.scan_gen, s.path)
        scan.done.connect(self.on_scan_done)
        self.scans.append(scan)          # életben tartjuk, amíg le nem fut
        scan.finished.connect(lambda sc=scan: self.scans.remove(sc) if sc in self.scans else None)
        self.scan = scan
        scan.start()
        self.update_dest_state()

    def on_scan_done(self, gen: int, r: dict) -> None:
        if gen != self.scan_gen:
            return                       # elavult eredmény
        self.scan_result = r
        C = self.strip.cells
        C["Méret"].set(human_size(r["size"]), "venv nélkül")
        C["Fájlok"].set(f"{r['files']:,}".replace(",", " "), f"{r['dirs']:,} mappa".replace(",", " "))
        venvs, reqs, scripts = r["venvs"], r["reqs"], r["scripts"]
        if venvs:
            C["Kizárt venv"].set(f"{len(venvs)} mappa", ", ".join(venvs), "\n".join(venvs))
        else:
            C["Kizárt venv"].set("nincs", "nincs mit kihagyni")
        has_venv = bool(venvs)

        def fmt(items: list[str], label: str) -> None:
            if items:
                names = [os.path.basename(i) if len(items) > 1 else i for i in items]
                C[label].set(f"{len(items)} fájl · bekerül" if len(items) > 1 else "bekerül",
                             ", ".join(names), "\n".join(items))
            elif has_venv:
                C[label].set("⚠ nincs", "a venv nem építhető újra", warn=True)
            else:
                C[label].set("nincs")

        fmt(reqs, "requirements.txt")
        fmt(scripts, "venv-készítő fájl")

    # --- cél -------------------------------------------------------------
    def dest_dir(self) -> Path:
        return Path(self.dest_combo.currentText().strip()).expanduser()

    def archive_name(self) -> str:
        s = self.current_source()
        return f"{s.archive_base}_{datetime.now().strftime('%Y-%m-%d')}.tar.gz" if s else ""

    def update_dest_state(self, *_a) -> None:
        d = self.dest_dir()
        text = self.dest_combo.currentText().strip()
        ok = bool(text) and d.is_dir() and os.access(d, os.W_OK)
        is_default = text == self.default_dest
        if not text:
            msg = "⚠ Adj meg célmappát."
        elif not d.is_dir():
            msg = "⚠ A célmappa nem elérhető (nincs csatlakoztatva vagy nem létezik)."
        elif not os.access(d, os.W_OK):
            msg = "⚠ A célmappába nem lehet írni."
        else:
            try:
                free = human_size(os.statvfs(d).f_bavail * os.statvfs(d).f_frsize)
            except OSError:
                free = "?"
            msg = f"✓ Elérhető · szabad hely: {free}"
        if is_default:
            msg += "  ·  alapértelmezett cél"
        self.dest_state.setText(msg)
        self.dest_state.setProperty("warn", not ok)
        self.dest_state.style().unpolish(self.dest_state)
        self.dest_state.style().polish(self.dest_state)
        name = self.archive_name()
        if name and text:
            full = d / name
            self.archive_label.set_full_text(
                f"Archívum: {full}" + ("   (már létezik – felülíródik)" if full.exists() else ""))
        else:
            self.archive_label.set_full_text("")
        src = self.current_source()
        self.start_btn.setEnabled(ok and bool(src and src.path.is_dir()) and self.worker is None)

    def browse_dest(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Célmappa kiválasztása",
                                             str(self.dest_dir()) if self.dest_dir().is_dir()
                                             else str(Path.home()))
        if d:
            self.remember_dest(d)

    # --- mentés ----------------------------------------------------------
    def log(self, text: str) -> None:
        console_append(self.console, text)

    def set_busy(self, busy: bool) -> None:
        for w in (self.list, self.dest_combo, self.browse_btn):
            w.setEnabled(not busy)
        self.cancel_btn.setEnabled(busy)
        self.progress.setVisible(busy)
        if busy:
            self.start_btn.setEnabled(False)
        else:
            self.update_dest_state()

    def start_backup(self) -> None:
        s = self.current_source()
        if not s or self.worker:
            return
        self.update_dest_state()
        if not self.start_btn.isEnabled():
            return
        self.hide_result()
        self.console.clear()
        self.log(f"== Biztonsági mentés: {self.title.text()} ==\n"
                 "(venv / .venv mappák kizárva, bármilyen mélységben;\n"
                 " a requirements*.txt és a venv-készítő fájlok bekerülnek)\n\n")
        self.progress.setValue(0)
        w = BackupWorker(s.path, self.dest_dir(), self.archive_name())
        w.log.connect(self.log)
        w.progress.connect(self.on_progress)
        w.finished_ok.connect(self.on_ok)
        w.failed.connect(self.on_failed)
        w.finished.connect(self.on_thread_finished)
        self.worker = w
        self.set_busy(True)
        self.status.setText("⏳ Mentés folyamatban…")
        w.start()

    def on_progress(self, done: int, total: int, archive: int) -> None:
        # A százalék a feldolgozott forrásadatból számolódik, soha nem megy 100% fölé.
        done = min(done, total) if total else done
        v = int(done * 1000 / total) if total else 1000
        self.progress.setValue(v)
        self.status.setText(f"⏳ Mentés folyamatban… {v / 10:.0f}%  ·  "
                            f"archívum: {archive / 1048576:.1f} MB  ·  "
                            f"feldolgozva: {done / 1048576:.1f} / {total / 1048576:.1f} MB")

    def on_ok(self, path: str, size: int) -> None:
        self.result_path = Path(path)
        self.log(f"\nKész: {path}\nArchívum mérete: {size / 1048576:.1f} MB\n")
        self.status.setText(f"✓ Kész: {path}  ({size / 1048576:.1f} MB)")
        self.open_dir_btn.show()
        self.remember_dest(str(self.dest_dir()))

    def on_failed(self, msg: str) -> None:
        self.log(f"\n{msg}\n")
        self.status.setText(f"✗ {msg}")

    def on_thread_finished(self) -> None:
        self.worker = None
        self.set_busy(False)

    def cancel_backup(self) -> None:
        if self.worker:
            self.log("\n[megszakítás kérve…]\n")
            self.worker.requestInterruption()

    # --- eredmény --------------------------------------------------------
    def hide_result(self) -> None:
        if self.worker is None:
            self.status.setText("")
        self.result_path = None
        self.open_dir_btn.hide()

    def open_folder(self) -> None:
        if self.result_path:
            show_in_file_manager(self.result_path)

    def shutdown(self) -> None:
        for t in [self.worker, *self.scans]:
            if t and t.isRunning():
                t.requestInterruption()
                t.wait(3000)


