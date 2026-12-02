"""BACKUP háttérszálak: felmérés és tar.gz készítés (venv nélkül)."""
from __future__ import annotations

import os
import tarfile
import time
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from .config import VENV_DIRS
from .utils import human_size

def walk_for_backup(root: Path):
    """Bejárja a forrást; a venv / .venv mappákat (bármilyen mélységben) kihagyja.

    Yield: ("dir"|"file"|"skip", abs_path, rel_path, size)
    A requirements*.txt, build_venv.sh stb. NEM kerül kizárásra – csak maguk a venv mappák.
    """
    for dp, dn, fn in os.walk(root):
        kept = []
        for d in sorted(dn):
            if d in VENV_DIRS:
                yield "skip", os.path.join(dp, d), os.path.relpath(os.path.join(dp, d), root), 0
            else:
                kept.append(d)
        dn[:] = [d for d in kept if not os.path.islink(os.path.join(dp, d))]
        for d in kept:
            p = os.path.join(dp, d)
            yield "dir", p, os.path.relpath(p, root), 0   # symlinkelt mappa is bejegyzés (link)
        for f in sorted(fn):
            p = os.path.join(dp, f)
            try:
                size = os.lstat(p).st_size
            except OSError:
                size = 0
            yield "file", p, os.path.relpath(p, root), size


class ScanWorker(QThread):
    """Méret, fájlszám, kizárt venv-ek, requirements és venv-készítő fájlok felmérése."""
    done = Signal(int, dict)

    def __init__(self, gen: int, root: Path) -> None:
        super().__init__()
        self.gen = gen
        self.root = root

    def run(self) -> None:
        r = dict(size=0, files=0, dirs=0, venvs=[], reqs=[], scripts=[])
        try:
            for kind, _abs, rel, size in walk_for_backup(self.root):
                if self.isInterruptionRequested():
                    return
                if kind == "skip":
                    r["venvs"].append(rel)
                elif kind == "dir":
                    r["dirs"] += 1
                else:
                    r["files"] += 1
                    r["size"] += size
                    low = os.path.basename(rel).lower()
                    if low.startswith("requirements") and low.endswith(".txt"):
                        r["reqs"].append(rel)
                    elif "venv" in low:
                        r["scripts"].append(rel)
        except OSError as e:
            r["error"] = str(e)
        self.done.emit(self.gen, r)


class _CountingReader:
    def __init__(self, f, on_bytes) -> None:
        self.f = f
        self.on_bytes = on_bytes

    def read(self, n: int = -1) -> bytes:
        data = self.f.read(n)
        self.on_bytes(len(data))
        return data


class BackupWorker(QThread):
    log = Signal(str)
    progress = Signal(object, object, object)       # feldolgozott bájt, összes forrásbájt, archívum eddigi mérete
    finished_ok = Signal(str, object)         # archívum útvonala, mérete
    failed = Signal(str)

    def __init__(self, source: Path, dest_dir: Path, archive_name: str) -> None:
        super().__init__()
        self.source = source
        self.dest_dir = dest_dir
        self.archive_name = archive_name

    class _Cancelled(Exception):
        pass

    def run(self) -> None:
        final = self.dest_dir / self.archive_name
        part = self.dest_dir / (self.archive_name + ".part")
        try:
            self.log.emit(f"Forrás: {self.source}\nCél:    {final}\n\n")
            self.log.emit("Fájlok felmérése…\n")
            entries, skipped, total = [], [], 0
            for kind, p, rel, size in walk_for_backup(self.source):
                if self.isInterruptionRequested():
                    raise self._Cancelled()
                if kind == "skip":
                    skipped.append(rel)
                else:
                    if kind == "file" and os.path.islink(p):
                        size = 0                 # symlinket nem olvassuk be, nem számít bele
                    entries.append((kind, p, rel, size))
                    total += size
            for s in skipped:
                self.log.emit(f"  kihagyva (venv): {s}\n")
            self.log.emit(f"{len(entries)} elem, {human_size(total)} (tömörítés előtt)\n\n"
                          "Tömörítés…\n")

            base = self.source.name
            done = 0
            last_emit = 0.0
            next_pct = 10
            import time

            def on_bytes(n: int) -> None:
                nonlocal done, last_emit, next_pct
                done += n
                if self.isInterruptionRequested():
                    raise self._Cancelled()
                now = time.monotonic()
                if now - last_emit > 0.1:
                    last_emit = now
                    self.progress.emit(done, total, self._part_size(part))
                if total and min(done, total) * 100 // total >= next_pct:
                    self.log.emit(f"  {next_pct}%  (archívum: {self._part_size(part) / 1048576:.1f} MB)\n")
                    next_pct += 10

            with tarfile.open(part, "w:gz", compresslevel=6) as tar:
                tar.add(self.source, arcname=base, recursive=False)
                for kind, p, rel, _size in entries:
                    arc = f"{base}/{rel}"
                    try:
                        ti = tar.gettarinfo(p, arcname=arc)
                        if ti is None:
                            continue
                        if ti.isreg():
                            with open(p, "rb") as f:
                                tar.addfile(ti, _CountingReader(f, on_bytes))
                        else:
                            tar.addfile(ti)
                    except PermissionError:
                        self.log.emit(f"  figyelem: nem olvasható, kihagyva: {rel}\n")
                    except FileNotFoundError:
                        self.log.emit(f"  figyelem: közben eltűnt, kihagyva: {rel}\n")
            self.progress.emit(total, total, self._part_size(part))
            os.replace(part, final)
            self.finished_ok.emit(str(final), final.stat().st_size)
        except self._Cancelled:
            self._cleanup(part)
            self.failed.emit("Megszakítva.")
        except Exception as e:           # noqa: BLE001 – az UI-nak jelezni kell, bármi is volt
            self._cleanup(part)
            self.failed.emit(f"{type(e).__name__}: {e}")

    @staticmethod
    def _part_size(part: Path) -> int:
        try:
            return part.stat().st_size
        except OSError:
            return 0

    @staticmethod
    def _cleanup(part: Path) -> None:
        try:
            part.unlink(missing_ok=True)
        except OSError:
            pass


