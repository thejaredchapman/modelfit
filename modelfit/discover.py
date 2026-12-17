"""Walk a repository, find call sites and every model ID mentioned."""

import os
from dataclasses import dataclass, field
from pathlib import Path

from . import js_scan, python_scan
from .callsite import CallSite
from .catalog import MODEL_ID_RE

SKIP_DIRS = {
    "node_modules", "dist", "build", "out", "coverage", "venv", "env", "__pycache__",
    "site-packages", "vendor", "target",
}  # fmt: skip
PYTHON = {".py"}
JAVASCRIPT = {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"}
TEXT = PYTHON | JAVASCRIPT | {".json", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".sh", ".tf"}
LOCKFILES = {"package-lock.json", "pnpm-lock.yaml"}
MAX_BYTES = 1_000_000
PROJECT_MARKERS = ("pyproject.toml", "package.json", "requirements.txt", "setup.py")


@dataclass
class Scan:
    sites: list[CallSite] = field(default_factory=list)
    references: dict[str, list[tuple[str, int]]] = field(default_factory=dict)
    files_read: int = 0
    skipped: list[str] = field(default_factory=list)


def is_secret(name: str) -> bool:
    """Env files hold keys. They are never opened."""
    return name.startswith(".env") or name.endswith(".env")


def _files(root: Path):
    for folder, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith("."))
        for name in sorted(names):
            path = Path(folder, name)
            if is_secret(name) or name in LOCKFILES or path.is_symlink():
                continue
            if path.suffix in TEXT:
                yield path


def _project(path: Path, root: Path) -> Path:
    """Nearest folder that looks like its own project, so monorepo names don't collide."""
    for folder in path.parents:
        if folder == root or any((folder / m).is_file() for m in PROJECT_MARKERS):
            return folder
    return root


def scan_repo(root: Path) -> Scan:
    result = Scan()
    python, javascript = [], []
    projects: dict[Path, dict[str, set[str]]] = {}

    for path in _files(root):
        relative = path.relative_to(root).as_posix()
        try:
            if path.stat().st_size > MAX_BYTES:
                result.skipped.append(f"{relative} (over 1 MB)")
                continue
            source = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            result.skipped.append(f"{relative} (unreadable)")
            continue
        result.files_read += 1

        for number, line in enumerate(source.splitlines(), 1):
            for found in MODEL_ID_RE.finditer(line):
                result.references.setdefault(found.group(0), []).append((relative, number))

        found_names = {}
        if path.suffix in PYTHON:
            tree = python_scan.parse(source)
            if tree is None:
                result.skipped.append(f"{relative} (Python syntax this interpreter can't parse)")
                continue
            found_names = python_scan.collect_model_names(tree)
            python.append((tree, source, relative, found_names, _project(path, root)))
        elif path.suffix in JAVASCRIPT:
            found_names = js_scan.collect_model_names(source)
            javascript.append((source, relative, found_names, _project(path, root)))
        names = projects.setdefault(_project(path, root), {})
        for key, values in found_names.items():
            names.setdefault(key, set()).update(values)

    # A file's own definitions win over same-named ones elsewhere in the repo.
    for tree, source, relative, local, project in python:
        result.sites += python_scan.scan(tree, source, relative, {**projects[project], **local})
    for source, relative, local, project in javascript:
        result.sites += js_scan.scan(source, relative, {**projects[project], **local})
    result.sites.sort(key=lambda s: (s.path, s.line))
    return result
