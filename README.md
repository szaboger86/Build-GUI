# Build & Backup

A projektek mappájához (alapból `~/Projects-helyi` vagy `~/Projects`; **Fájl → Beállítások → Projektek mappája**, tallózható) grafikus felület: `.deb` csomagot készít bármelyik projektből (a git-ágak commitolt állapotából), és biztonsági mentést készít (tar.gz, a `venv` / `.venv` mappák nélkül; a `requirements.txt` és a venv-et létrehozó fájlok bekerülnek). A `build-select.sh` grafikus változata.

Futtatás: `python3 main.py` (PySide6 kell hozzá).

Verzió: `version_info.py`. Ágak: `main` (stabil), `preview`, `dev`.
