"""BUILD oldal: projektlista, infósáv, leírás, konzol, build indítása."""
from __future__ import annotations

import codecs
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QProcess, QProcessEnvironment, QTimer, Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QComboBox, QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton,
    QSplitter, QTextBrowser, QVBoxLayout, QWidget,
)

from .config import ANSI_RE, GENERIC_BUILDER
from .discovery import (
    Project, Variant, discover_all, newest_deb, read_description, run_git,
)
from .utils import human_size, show_in_file_manager
from .widgets import InfoStrip, console_append, make_console, section_label, title_block

# A git-módú build ugyanaz a shell-logika, mint a build-select.sh-ban.
# Bemenet környezeti változókon át: REPO BRANCH SCRIPT_REL PROJECT GENERIC OUT_DIR
GIT_BUILD_SCRIPT = r"""
set -e
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
git -C "$REPO" archive "$BRANCH" | tar -x -C "$tmp"
export BUILD_COMMIT="$(git -C "$REPO" rev-parse --short "$BRANCH" 2>/dev/null)"
cd "$tmp"
if [ "$SCRIPT_REL" = "__generic__" ]; then
    : > "$tmp/.build-start"
    BUILD_BRANCH="$BRANCH" BUILD_PROJECT_NAME="$PROJECT" bash "$GENERIC" "$tmp"
    SCRIPT_REL=.build-start
else
    chmod +x "$tmp/$SCRIPT_REL"
    BUILD_BRANCH="$BRANCH" "./$SCRIPT_REL"
fi
mkdir -p "$OUT_DIR"
found_deb="$(find "$tmp" -maxdepth 6 -name '*.deb' -newer "$tmp/$SCRIPT_REL" 2>/dev/null | head -1)"
if [ -z "$found_deb" ]; then
    found_deb="$(find "$tmp" -maxdepth 6 -name '*.deb' 2>/dev/null | head -1)"
fi
if [ -z "$found_deb" ]; then
    echo "Hiba: nem található .deb fájl a build után ($tmp alatt)." >&2
    exit 1
fi
dest_deb="$OUT_DIR/$(basename "$found_deb")"
cp "$found_deb" "$dest_deb"
echo "==> Copied: $dest_deb"
"""




class BuildPage(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.projects: list[Project] = []
        self.proc: QProcess | None = None
        self.decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        self.result_deb: Path | None = None
        self.out_dir_for_run: Path | None = None
        self.run_started = 0.0
        self.copied_line = ""
        self.pending_rescan = False

        # bal oldal
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(12, 12, 12, 12)
        self.list = QListWidget()
        self.list.currentRowChanged.connect(self.on_project_selected)
        self.rescan_btn = QPushButton("↻  Újrakeresés")
        self.rescan_btn.clicked.connect(self.rescan)
        lv.addWidget(section_label("Projektek"))
        lv.addWidget(self.list, 1)
        lv.addWidget(self.rescan_btn)

        # jobb oldal – felső rész
        tblock, self.title, self.subtitle = title_block()
        self.variant_box = QComboBox()
        # a teljes ágnév (pl. "[preview] (automatikus csomagolás)") férjen ki
        self.variant_box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.variant_box.setMinimumWidth(280)
        self.variant_box.currentIndexChanged.connect(self.on_variant_changed)
        self.strip = InfoStrip(["Típus", "Ág / commit", "Csomagoló", "Kimeneti mappa",
                                "Legutóbbi .deb"], [3, 5, 4, 5, 5])
        self.desc = QTextBrowser()
        self.desc.setFrameShape(QFrame.NoFrame)
        self.desc.setStyleSheet("background: transparent; font-size: 13px;")

        top = QWidget()
        tv = QVBoxLayout(top)
        tv.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        row.addWidget(tblock, 1)
        row.addWidget(QLabel("Változat:"))
        row.addWidget(self.variant_box)
        tv.addLayout(row)
        tv.addWidget(self.strip)
        tv.addWidget(section_label("Leírás"))
        tv.addWidget(self.desc, 1)

        # jobb oldal – alsó rész
        self.console = make_console()
        self.build_btn = QPushButton("▶  Build indítása")
        self.build_btn.setObjectName("primary")
        self.build_btn.clicked.connect(self.start_build)
        self.stop_btn = QPushButton("■  Leállítás")
        self.stop_btn.clicked.connect(self.stop_build)
        self.stop_btn.setEnabled(False)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.status.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.open_dir_btn = QPushButton("Mappa megnyitása")
        self.open_dir_btn.clicked.connect(self.open_folder)
        self.open_file_btn = QPushButton("Fájl megnyitása")
        self.open_file_btn.clicked.connect(self.open_file)
        self.open_dir_btn.hide()
        self.open_file_btn.hide()

        actions = QHBoxLayout()
        actions.addWidget(self.build_btn)
        actions.addWidget(self.stop_btn)
        actions.addWidget(self.status, 1)
        actions.addWidget(self.open_dir_btn)
        actions.addWidget(self.open_file_btn)

        bottom = QWidget()
        bv = QVBoxLayout(bottom)
        bv.setContentsMargins(0, 0, 0, 0)
        bv.addWidget(section_label("Konzol"))
        bv.addWidget(self.console, 1)
        bv.addLayout(actions)

        vsplit = QSplitter(Qt.Vertical)
        vsplit.addWidget(top)
        vsplit.addWidget(bottom)
        vsplit.setStretchFactor(0, 3)
        vsplit.setStretchFactor(1, 2)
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

    # --- projektlista ----------------------------------------------------
    def rescan(self) -> None:
        if self.proc is not None:          # build közben nem bolygatjuk a listát
            self.pending_rescan = True
            return
        self.pending_rescan = False
        cur = self.current_project()
        current = cur.name if cur else None
        known = {p.name for p in self.projects}
        self.projects = discover_all()
        new_names = {p.name for p in self.projects} - known if known else set()

        self.list.blockSignals(True)
        self.list.clear()
        for p in self.projects:
            item = QListWidgetItem(p.name)
            if not p.variants:
                item.setForeground(self.palette().mid())
                item.setToolTip("Nem építhető: nincs packaging/deb/build_deb.sh és belépési pont sem")
            elif p.name in new_names:
                item.setText(f"{p.name}   ● új")
            self.list.addItem(item)
        self.list.blockSignals(False)

        names = [p.name for p in self.projects]
        if current in names:
            row = names.index(current)
        else:
            row = next((i for i, p in enumerate(self.projects) if p.variants), 0)
        if self.projects:
            self.list.setCurrentRow(row)
            self.on_project_selected(row)
        if new_names:
            self.log(f"[új projekt: {', '.join(sorted(new_names))}]\n")

    def current_project(self) -> Project | None:
        row = self.list.currentRow()
        return self.projects[row] if 0 <= row < len(self.projects) else None

    def current_variant(self) -> Variant | None:
        p = self.current_project()
        i = self.variant_box.currentIndex()
        return p.variants[i] if p and 0 <= i < len(p.variants) else None

    def on_project_selected(self, _row: int) -> None:
        p = self.current_project()
        if not p:
            return
        self.title.setText(p.name)
        self.subtitle.set_full_text(str(p.path))
        self.variant_box.blockSignals(True)
        self.variant_box.clear()
        for v in p.variants:
            self.variant_box.addItem(v.label)
        # a lenyíló lista is legyen legalább a leghosszabb elem szélességű
        fm = self.variant_box.fontMetrics()
        widest = max((fm.horizontalAdvance(v.label) for v in p.variants), default=0)
        self.variant_box.view().setMinimumWidth(widest + 48)
        self.variant_box.blockSignals(False)
        self.variant_box.setEnabled(len(p.variants) > 1 and self.proc is None)
        desc = read_description(p)
        self.desc.setPlainText(desc or "Nincs README – ehhez a projekthez nincs leírás.")
        self.hide_result()
        self.on_variant_changed()

    def on_variant_changed(self, _i: int = 0) -> None:
        p, v = self.current_project(), self.current_variant()
        self.build_btn.setEnabled(v is not None and self.proc is None)
        C = self.strip.cells
        if not p or not v:
            self.strip.clear()
            C["Típus"].set("Nem építhető", "nincs packaging/deb/build_deb.sh és belépési pont")
            return
        self.hide_result()
        if v.kind == "git":
            C["Típus"].set("Git-projekt", "commitból épít")
            info = run_git(p.path, "log", "-1", "--format=%h|%cd|%s",
                           "--date=format:%Y-%m-%d %H:%M", v.branch).strip()
            h, _, rest = info.partition("|")
            d, _, subj = rest.partition("|")
            C["Ág / commit"].set(f"{v.branch} · {h}" if h else v.branch,
                                 f"{d} · {subj}" if d else "",
                                 f"{v.branch} {h}\n{d}\n{subj}")
        else:
            C["Típus"].set("Mappa-módú projekt", "a változat mappájából épít")
            C["Ág / commit"].set("–")
        if v.is_generic:
            C["Csomagoló"].set("Automatikus", "build-generic-deb.sh")
        else:
            C["Csomagoló"].set("Saját csomagolás",
                               "build_deb.sh",
                               str(v.script) if v.script else v.script_rel)
        C["Kimeneti mappa"].set(str(v.out_dir))
        deb = newest_deb(v.out_dir)
        if deb:
            st = deb.stat()
            when = datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M")
            C["Legutóbbi .deb"].set(deb.name, f"{human_size(st.st_size)} · {when}", str(deb))
        else:
            C["Legutóbbi .deb"].set("még nincs")

    # --- build -----------------------------------------------------------
    def log(self, text: str) -> None:
        console_append(self.console, text)

    def set_busy(self, busy: bool) -> None:
        self.list.setEnabled(not busy)
        self.rescan_btn.setEnabled(not busy)
        p = self.current_project()
        self.variant_box.setEnabled(not busy and p is not None and len(p.variants) > 1)
        self.build_btn.setEnabled(not busy and self.current_variant() is not None)
        self.stop_btn.setEnabled(busy)

    def start_build(self) -> None:
        p, v = self.current_project(), self.current_variant()
        if not p or not v or self.proc:
            return
        self.hide_result()
        self.console.clear()
        self.log(f"== Build indul: {p.name} {v.label} ==\n\n")
        env = QProcessEnvironment.systemEnvironment()
        env.insert("TERM", "dumb")

        proc = QProcess(self)
        proc.setProcessChannelMode(QProcess.MergedChannels)
        proc.setWorkingDirectory(str(p.path))
        self.decoder.reset()
        self.copied_line = ""
        self.out_dir_for_run = v.out_dir
        self.run_started = datetime.now().timestamp()

        if v.kind == "git":
            self.log(f"Git-mód: 'git archive {v.branch}' -> ideiglenes mappa -> build\n"
                     "(a nyitott munkamásolatot nem érinti; a COMMITOLT állapotból épít)\n\n")
            for k, val in dict(REPO=str(p.path), BRANCH=v.branch, SCRIPT_REL=v.script_rel,
                               PROJECT=p.name, GENERIC=str(GENERIC_BUILDER),
                               OUT_DIR=str(v.out_dir)).items():
                env.insert(k, val)
            prog, args = "bash", ["-c", GIT_BUILD_SCRIPT]
        elif v.kind == "generic":
            env.insert("BUILD_PROJECT_NAME", p.name)
            prog, args = "bash", [str(GENERIC_BUILDER), str(p.path)]
        else:
            assert v.script
            try:
                v.script.chmod(v.script.stat().st_mode | 0o111)
            except OSError:
                pass
            prog, args = str(v.script), []

        proc.setProcessEnvironment(env)
        proc.readyRead.connect(self.on_output)
        proc.finished.connect(self.on_finished)
        proc.errorOccurred.connect(self.on_error)
        self.proc = proc
        self.set_busy(True)
        self.status.setText(f"⏳ Build fut: {p.name} {v.label}…")
        proc.start(prog, args)
        proc.closeWriteChannel()          # a build ne várjon beviteli adatra

    def on_output(self) -> None:
        if not self.proc:
            return
        text = self.decoder.decode(bytes(self.proc.readAll()))
        text = ANSI_RE.sub("", text).replace("\r\n", "\n").replace("\r", "\n")
        for line in text.splitlines():
            if line.startswith("==> Copied:"):
                self.copied_line = line[len("==> Copied:"):].strip()
            elif line.startswith("==> Built:"):
                self.copied_line = line[len("==> Built:"):].strip()
        self.log(text)

    def on_error(self, err: QProcess.ProcessError) -> None:
        if err == QProcess.FailedToStart and self.proc:
            self.log(f"\nHiba: a folyamat nem indítható ({self.proc.errorString()}).\n")

    def on_finished(self, code: int, status: QProcess.ExitStatus) -> None:
        self.on_output()
        self.proc = None
        self.set_busy(False)
        if self.pending_rescan:
            self.rescan()
        if status == QProcess.CrashExit or code != 0:
            self.log(f"\nA build hibával lépett ki (kilépési kód: {code}).\n")
            self.on_variant_changed()
            self.status.setText(f"✗ Hiba (kilépési kód: {code}) – részletek a konzolban.")
            return

        deb: Path | None = Path(self.copied_line) if self.copied_line else None
        if not (deb and deb.is_file()) and self.out_dir_for_run:
            cand = newest_deb(self.out_dir_for_run)
            if cand and cand.stat().st_mtime >= self.run_started - 2:
                deb = cand
        self.on_variant_changed()          # frissíti a "Legutóbbi .deb" cellát
        if deb and deb.is_file():
            self.result_deb = deb
            self.log(f"\nKész. A .deb ide került: {deb}\n")
            self.status.setText(f"✓ Kész: {deb}")
            self.open_dir_btn.show()
            self.open_file_btn.show()
        else:
            self.log(f"\nKész, de a .deb útvonalát nem találtam. Keresd itt: "
                     f"{self.out_dir_for_run}/\n")
            self.status.setText(f"✓ Kész – keresd itt: {self.out_dir_for_run}/")
            self.result_deb = None
            self.open_dir_btn.show()

    def stop_build(self) -> None:
        if self.proc:
            self.log("\n[leállítás kérve…]\n")
            self.proc.terminate()
            QTimer.singleShot(3000, lambda: self.proc and self.proc.kill())

    # --- eredmény --------------------------------------------------------
    def hide_result(self) -> None:
        if self.proc is None:
            self.status.setText("")
        self.result_deb = None
        self.open_dir_btn.hide()
        self.open_file_btn.hide()

    def open_folder(self) -> None:
        target = self.result_deb or self.out_dir_for_run
        if target:
            show_in_file_manager(Path(target))

    def open_file(self) -> None:
        if self.result_deb:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.result_deb)))

    def shutdown(self) -> None:
        if self.proc:
            self.proc.kill()
            self.proc.waitForFinished(1500)


