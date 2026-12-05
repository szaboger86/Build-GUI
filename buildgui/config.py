"""Útvonalak és állandók."""
from __future__ import annotations

import os
import re
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent            # Build-GUI/
SETTINGS_ORG, SETTINGS_APP = "helyi", "build-gui"           # QSettings (~/.config/helyi/build-gui.conf)
PROJECTS_ROOT_KEY = "projects/root"                         # Beállítások → Projektek mappája
INSTALLED = str(APP_DIR).startswith("/usr/")


def default_projects_root() -> Path:
    """A projektek mappája, ha a Beállításokban nincs megadva. Forrásból futtatva a Build-GUI
    szülőmappája (akármi a neve); telepítve a ~/Projects (a régi ~/Projects-helyi csak tartalék,
    ha a ~/Projects nincs meg)."""
    if not INSTALLED:
        return APP_DIR.parent
    for name in ("Projects", "Projects-helyi"):
        candidate = Path.home() / name
        if candidate.is_dir():
            return candidate
    return Path.home() / "Projects"


def projects_root() -> Path:
    """A projektek gyökere: HELYI_ROOT (teszteléshez) > Beállítások > alapértelmezett."""
    env = os.environ.get("HELYI_ROOT")
    if env:
        return Path(env).expanduser()
    from PySide6.QtCore import QSettings

    saved = str(QSettings(SETTINGS_ORG, SETTINGS_APP).value(PROJECTS_ROOT_KEY, "") or "")
    if saved and Path(saved).expanduser().is_dir():
        return Path(saved).expanduser()
    return default_projects_root()


GENERIC_BUILDER = APP_DIR / "build-generic-deb.sh"

DEFAULT_BACKUP_DEST = "/media/szaboger/BACKUP"          # a build-select.sh-ban is ez volt
SAVES_ROOT = Path.home() / "Mentések"                   # "Szoftvereink mentés fájljai"
VENV_DIRS = {"venv", ".venv"}                           # ezeket nem másoljuk

ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07]*\x07")

try:
    from version_info import BUILD_CHANNEL
except ImportError:
    BUILD_CHANNEL = "stable"

# A .desktop fájl és az ikon neve (RDNS). Wayland / KDE: az ablak ebből találja meg
# a menübejegyzést és az ikont. A packaging/deb/build_deb.sh-ban ugyanez áll.
APP_ID = "hu.szabogergely.BuildGuiPreview" if BUILD_CHANNEL == "preview" else "hu.szabogergely.BuildGui"
APP_ICON_FILE = APP_DIR / "assets" / "icons" / "build-gui_256.png"
