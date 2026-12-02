"""Build-elhető projektek felismerése (mappa-mód, git-mód, generikus)."""
from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from .config import projects_root

@dataclass
class Variant:
    label: str
    kind: str                     # "folder" | "git" | "generic"
    out_dir: Path
    script: Path | None = None    # folder: a build_deb.sh útja
    branch: str = ""              # git
    script_rel: str = ""          # git: script a repo-ban, vagy "__generic__"

    @property
    def is_generic(self) -> bool:
        return self.kind == "generic" or self.script_rel == "__generic__"


@dataclass
class Project:
    name: str
    path: Path
    variants: list[Variant] = field(default_factory=list)

    @property
    def is_git(self) -> bool:
        return (self.path / ".git").is_dir()

    @property
    def slug(self) -> str:
        return re.sub(r"[_ ]", "-", self.name.lower())


def run_git(repo: Path, *args: str) -> str:
    try:
        r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True,
                           text=True, timeout=15)
        return r.stdout if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def has_generic_entry(names: list[str], slug: str) -> bool:
    py = [n for n in names if n.endswith(".py")]
    if any(n in ("main.py", "app.py", "__main__.py") for n in names):
        return True
    if len(py) == 1:
        return True
    return len(py) > 1 and f"{slug}.py" in names


def discover_project(path: Path) -> Project:
    proj = Project(name=path.name, path=path)

    if proj.is_git:
        for branch in run_git(path, "for-each-ref", "--format=%(refname:short)",
                              "refs/heads/").split():
            if branch in ("dev", "DEV", "HEAD"):
                continue
            files = run_git(path, "ls-tree", "-r", "--name-only", branch).splitlines()
            script_rel = next((f for f in files
                               if re.fullmatch(r"packaging/deb/build_deb[^/]*\.sh", f)), "")
            label = f"[{branch}]"
            if not script_rel:
                top = run_git(path, "ls-tree", "--name-only", branch).splitlines()
                if not has_generic_entry(top, proj.slug):
                    continue
                script_rel = "__generic__"
                label = f"[{branch}] (automatikus csomagolás)"
            proj.variants.append(Variant(label, "git", path / "build",
                                         branch=branch, script_rel=script_rel))
        return proj

    # MAPPA-MÓD
    for script in sorted(path.rglob("packaging/deb/build_deb.sh")):
        rel = script.relative_to(path)
        parts = rel.parts[:-3]            # a packaging/deb/build_deb.sh előtti rész
        branch = parts[0] if parts else ""
        if branch in ("dev", "DEV"):
            continue
        if not parts:
            label = "(alap)"
        elif len(parts) >= 2:
            label = f"{parts[1]} [{branch}]"
        else:
            label = f"[{branch}]"
        out_dir = script.parents[2] / "build"   # ugyanaz, mint a build-select.sh: 3 szinttel feljebb
        proj.variants.append(Variant(label, "folder", out_dir, script=script))
    if not proj.variants:
        try:
            names = [p.name for p in path.iterdir()]
        except OSError:
            names = []
        if has_generic_entry(names, proj.slug):
            proj.variants.append(Variant("(automatikus csomagolás)", "generic", path / "build"))
    return proj


def project_dirs() -> list[Path]:
    try:
        return sorted((p for p in projects_root().iterdir() if p.is_dir() and not p.name.startswith(".")),
                      key=lambda p: p.name.lower())
    except OSError:
        return []


def discover_all() -> list[Project]:
    return [discover_project(d) for d in project_dirs()]


def read_description(proj: Project) -> str:
    """README első értelmes bekezdése(i), rövidítve."""
    for name in ("README.md", "readme.md", "README", "README.txt"):
        f = proj.path / name
        if not f.is_file():
            continue
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        paras, cur = [], []
        for line in text.splitlines():
            s = line.strip()
            if not s or s.startswith(("#", "```", "|", "![", "[!", "---", "===")):
                if cur:
                    paras.append(" ".join(cur))
                    cur = []
                continue
            cur.append(re.sub(r"[*_`]", "", s))
        if cur:
            paras.append(" ".join(cur))
        out = "\n\n".join(paras[:2])
        return out if len(out) <= 700 else out[:700].rsplit(" ", 1)[0] + " …"
    return ""


def newest_deb(out_dir: Path) -> Path | None:
    debs = [p for p in out_dir.glob("*.deb") if p.is_file()]
    return max(debs, key=lambda p: p.stat().st_mtime) if debs else None


