"""Főablak: ribbon (Build / Backup) + oldalak."""
from __future__ import annotations

import sys

from PySide6.QtCore import QFileSystemWatcher, QSettings, QTimer, Qt
from PySide6.QtGui import QAction, QIcon, QKeySequence
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QHBoxLayout, QMainWindow, QMessageBox, QPushButton,
    QStackedWidget, QVBoxLayout, QWidget,
)

from .page_backup import BackupPage
from .page_build import BuildPage
from .config import APP_ICON_FILE, APP_ID, PROJECTS_ROOT_KEY, projects_root
from .dialog_settings import SettingsDialog

try:
    from version_info import APP_VERSION, BUILD_CHANNEL
except ImportError:                      # pl. ha a csomagot máshonnan importálják
    APP_VERSION, BUILD_CHANNEL = "?", ""

# ----------------------------------------------------------------------------
# Főablak
# ----------------------------------------------------------------------------
STYLE = """
QMainWindow, QStackedWidget > QWidget { background: palette(window); }
QListWidget { border: none; font-size: 14px; outline: 0; }
QListWidget::item { padding: 8px 12px; }
QListWidget::item:selected { background: palette(highlight); color: palette(highlighted-text); }
QLabel#h { font-size: 11px; font-weight: 600; color: palette(mid); }
QLabel#title { font-size: 20px; font-weight: 600; }
QLabel#subtitle { color: palette(mid); font-size: 12px; }
QLabel#cellMain { font-size: 13px; font-weight: 600; }
QLabel#cellMain[warn="true"] { color: #d97706; }
QLabel#cellSub { color: palette(mid); font-size: 12px; }
QLabel[warn="true"] { color: #d97706; }
QFrame#card { border: 1px solid palette(midlight); border-radius: 8px; background: palette(base); }
QFrame#card QLabel { border: none; background: transparent; }
QFrame#vsep { background: palette(midlight); border: none; }
QPlainTextEdit#console { background: #1e1f22; color: #d7dae0; border: none;
                         border-radius: 8px; padding: 6px; }
QPushButton { padding: 7px 16px; }
QPushButton#primary { background: palette(highlight); color: palette(highlighted-text);
                      border: none; border-radius: 6px; font-weight: 600; }
QPushButton#primary:disabled { background: palette(midlight); color: palette(mid); }
QProgressBar { border: none; border-radius: 5px; background: palette(midlight); }
QProgressBar::chunk { border-radius: 5px; background: palette(highlight); }

QWidget#ribbon { background: palette(button); border-bottom: 1px solid palette(midlight); }
QPushButton#ribbonBtn { padding: 9px 34px; font-size: 14px; font-weight: 600;
                        border: 1px solid transparent; border-radius: 7px; background: transparent; }
QPushButton#ribbonBtn:hover { background: palette(midlight); }
QPushButton#ribbonBtn:checked { background: palette(dark); color: palette(bright-text);
                                border: 1px solid palette(shadow); }
"""


def app_icon() -> QIcon:
    """Telepítve a téma ikonja (APP_ID néven); forrásból futtatva a fájl."""
    return QIcon.fromTheme(APP_ID, QIcon(str(APP_ICON_FILE)))


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.root = projects_root()
        self.setWindowTitle(f"Build & Backup – {self.root.name}")
        self.setWindowIcon(app_icon())          # címsor / X11 tálca
        self.resize(1180, 780)
        self.setStyleSheet(STYLE)
        self.settings = QSettings("helyi", "build-gui")

        self.build_page = BuildPage()
        self.backup_page = BackupPage(self.settings)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.build_page)
        self.stack.addWidget(self.backup_page)

        self._build_menu()

        # ribbon
        ribbon = QWidget()
        ribbon.setObjectName("ribbon")
        rl = QHBoxLayout(ribbon)
        rl.setContentsMargins(12, 8, 12, 8)
        rl.setSpacing(6)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        for i, name in enumerate(("Build", "Backup")):
            b = QPushButton(name)
            b.setObjectName("ribbonBtn")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            self.group.addButton(b, i)
            rl.addWidget(b)
        rl.addStretch(1)
        self.group.idClicked.connect(self.switch_page)

        central = QWidget()
        cl = QVBoxLayout(central)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)
        cl.addWidget(ribbon)
        cl.addWidget(self.stack, 1)
        self.setCentralWidget(central)

        self.watcher = QFileSystemWatcher([str(self.root)] if self.root.is_dir() else [], self)
        self.debounce = QTimer(self, singleShot=True, interval=600)
        self.debounce.timeout.connect(self.on_root_changed)
        self.watcher.directoryChanged.connect(lambda _p: self.debounce.start())

        self.build_page.rescan()
        try:
            start = int(self.settings.value("ui/page", 0))
        except (TypeError, ValueError):
            start = 0
        self.group.button(start if start in (0, 1) else 0).setChecked(True)
        self.stack.setCurrentIndex(start if start in (0, 1) else 0)

    # --- menüsáv ---------------------------------------------------------
    def _build_menu(self) -> None:
        bar = self.menuBar()

        file_menu = self.file_menu = bar.addMenu("&Fájl")
        self.act_add = QAction("Hely hozzáadása a Backuphoz…", self)
        self.act_add.triggered.connect(self.add_backup_place)
        self.act_remove = QAction("Kijelölt hely eltávolítása a listából", self)
        self.act_remove.triggered.connect(self.backup_page.remove_custom_source)
        self.act_settings = QAction("Beállítások…", self)
        self.act_settings.setShortcut(QKeySequence.Preferences)
        self.act_settings.triggered.connect(self.open_settings)
        act_quit = QAction("Kilépés", self)
        act_quit.setShortcut(QKeySequence.Quit)
        act_quit.triggered.connect(self.close)
        file_menu.addAction(self.act_add)
        file_menu.addAction(self.act_remove)
        file_menu.addSeparator()
        file_menu.addAction(self.act_settings)
        file_menu.addSeparator()
        file_menu.addAction(act_quit)
        file_menu.aboutToShow.connect(self._update_menu_state)

        help_menu = self.help_menu = bar.addMenu("&Súgó")
        act_about = QAction("Névjegy", self)
        act_about.triggered.connect(self.show_about)
        help_menu.addAction(act_about)

    def _update_menu_state(self) -> None:
        self.act_add.setEnabled(self.backup_page.worker is None)
        self.act_remove.setEnabled(self.backup_page.can_remove_source())
        self.act_settings.setEnabled(self.backup_page.worker is None)

    def open_settings(self) -> None:
        if self.backup_page.worker is not None:      # mentés közben nem módosítjuk a célokat
            return
        dlg = SettingsDialog(self.backup_page.default_dest,
                             self.backup_page.remembered_dests(), self.root, self)
        if dlg.exec() == SettingsDialog.Accepted:
            self.backup_page.apply_destination_settings(*dlg.values())
            self.set_projects_root(dlg.projects_root())

    def set_projects_root(self, root) -> None:
        """Beállítások → Projektek mappája: mentés, és minden azonnal az új mappát használja."""
        if root.resolve() == self.root.resolve():
            return
        self.settings.setValue(PROJECTS_ROOT_KEY, str(root))
        self.settings.sync()
        self.root = projects_root()
        self.setWindowTitle(f"Build & Backup – {self.root.name}")
        if self.watcher.directories():
            self.watcher.removePaths(self.watcher.directories())
        if self.root.is_dir():
            self.watcher.addPath(str(self.root))
        self.build_page.rescan()
        self.backup_page.refresh_sources()

    def add_backup_place(self) -> None:
        self.group.button(1).click()          # a Backup fülre váltunk
        self.backup_page.add_custom_source()

    def show_about(self) -> None:
        channel = {"stable": "", "preview": " (előzetes)", "dev": " (fejlesztői)"}.get(
            BUILD_CHANNEL, f" ({BUILD_CHANNEL})" if BUILD_CHANNEL else "")
        QMessageBox.about(
            self, "Névjegy",
            "<b>Build &amp; Backup</b><br>"
            f"Verzió: {APP_VERSION}{channel}<br><br>"
            f"A projektek mappájának ({self.root}) projektjeiből .deb csomagot készít, "
            "és biztonsági mentést (tar.gz, venv nélkül) készít róluk.<br><br>"
            "A build-select.sh grafikus változata.")

    def switch_page(self, idx: int) -> None:
        self.stack.setCurrentIndex(idx)
        self.settings.setValue("ui/page", idx)

    def on_root_changed(self) -> None:
        self.build_page.rescan()
        if self.backup_page.worker is None:
            self.backup_page.refresh_sources()

    def closeEvent(self, ev) -> None:
        self.build_page.shutdown()
        self.backup_page.shutdown()
        super().closeEvent(ev)


def run() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Build GUI")
    # Wayland / KDE: az ablakot ehhez a .desktop fájlhoz (és ikonhoz) rendeli
    app.setDesktopFileName(APP_ID)
    app.setWindowIcon(app_icon())
    win = MainWindow()
    win.show()
    return app.exec()

