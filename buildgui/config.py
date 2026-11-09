"""Útvonalak és állandók."""
from __future__ import annotations

import os
import re
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent            # Build-GUI/
# A projektek gyökere. Forrásból futtatva ez a Build-GUI szülőmappája; telepítve
# (/usr/share/...) a saját home-beli mappa. HELYI_ROOT felülírja (teszteléshez).
_home_root = Path.home() / "Projects-helyi"
PROJECTS_HOME = APP_DIR.parent if APP_DIR.parent.name == "Projects-helyi" else _home_root
ROOT = Path(os.environ.get("HELYI_ROOT", PROJECTS_HOME))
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
