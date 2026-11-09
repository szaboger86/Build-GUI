#!/usr/bin/env python3
"""Build & Backup GUI – indító.

Futtatás:  python3 Build-GUI/main.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from buildgui.main_window import run  # noqa: E402

if __name__ == "__main__":
    sys.exit(run())
