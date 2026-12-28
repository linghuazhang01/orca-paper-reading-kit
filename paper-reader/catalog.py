"""Build a read-only index from explicitly authorized paper directories."""

from __future__ import annotations

import fcntl
import hashlib
import os
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from library import (
    LEGACY_ID,
    NOTE,
    PDF_NAMES,
    directory,
    is_pdf_name,
    read_note,
    regular,
    save_note,
    title,
)

EXCLUDED = frozenset(
    {
        "__pycache__",
        "_work",
        "_search",
        "_cache",
        "_tmp",
        "_temp",
        "cache",
        "caches",
        "tmp",
        "temp",
        "scratch",
        "intermediate",
        "node_modules",
        "venv",
        "build",
        "dist",
        "assets",
        "thumbnails",
        "pages",
        "parts",
        "previews",
    }
)


@dataclass(frozen=True)
class Entry:
    id: str
    source: str
    path: Path
    label: str
    title: str
    files: list[str]
    note: str

    def public(self) -> dict:
        return {
            "id": self.id,
            "source": self.source,
            "label": self.label,
            "title": self.title,
            "files": list(self.files),
            "note": self.note,
        }


def _digest(value: str) -> str:
    return hashlib.sha256(os.fsencode(value)).hexdigest()


def _paper_id(path: Path, legacy_root: Path) -> str:
    if path.parent == legacy_root and LEGACY_ID.fullmatch(path.name):
        return path.name
    return "p~" + _digest("directory:" + str(path))[:32]


def _sidecar(name: str) -> str:
    # Keep the full name (including extension case) in the digest, even when
    # truncating the readable prefix to fit the filesystem component limit.
    prefix = name[:-4].encode()[:180].decode(errors="ignore")
    return f"{prefix}.{_digest(name)[:16]}.note.md"


def _is_pdf(folder: int, name: str) -> bool:
    if not is_pdf_name(name) or name.startswith("~"):
        return False
    try:
        with regular(folder, name) as file:
            return b"%PDF-" in file.read(1024)
    except OSError:
        return False


def _children(folder: int) -> tuple[list[str], list[str]]:
    folders, files = [], []
    with os.scandir(folder) as children:
        for item in children:
            name = item.name
            if name.startswith(".") or name.casefold() in EXCLUDED:
                continue
            try:
                if item.is_dir(follow_symlinks=False):
                    folders.append(name)
                elif item.is_file(follow_symlinks=False) and _is_pdf(folder, name):
                    files.append(name)
            except OSError:
                continue
    return sorted(folders), sorted(files)


def _entries(
    source: str,
    root: Path,
    path: Path,
    folder: int,
    files: list[str],
    legacy_root: Path,
) -> Iterator[Entry]:
    relative = path.relative_to(root)
    pair = [name for name in PDF_NAMES if name in files]
    if pair:
        yield Entry(
            _paper_id(path, legacy_root),
            source,
            path,
            str(relative) if path != root else path.name,
            title(folder, path.name),
            pair,
            NOTE,
        )
    for name in files:
        if name in pair:
            continue
        yield Entry(
            "p~" + _digest("file:" + str(path / name))[:32],
            source,
            path,
            str(relative / name),
            name[:-4],
            [name],
            _sidecar(name),
        )


def _walk(
    source: str, root: Path, legacy_root: Path, seen: set[tuple[int, int]]
) -> Iterator[Entry]:
    pending = [root]
    while pending:
        path = pending.pop()
        try:
            with directory(path) as folder:
                info = os.fstat(folder)
                key = info.st_dev, info.st_ino
                if key in seen:
                    continue
                children, files = _children(folder)
                seen.add(key)
                pending.extend(path / child for child in children)
                yield from _entries(source, root, path, folder, files, legacy_root)
        except OSError:
            continue


def scan(roots: dict[str, Path], legacy_root: Path) -> dict[str, Entry]:
    """First registered root owns overlaps. IDs are independent of that owner."""
    seen: set[tuple[int, int]] = set()
    return {
        entry.id: entry
        for source, root in roots.items()
        for entry in _walk(source, root, legacy_root, seen)
    }


def access_note(entry: Entry, payload: dict | None) -> dict[str, str]:
    """Recheck the indexed paper on the same directory descriptor used for I/O."""
    with directory(entry.path) as folder:
        if not any(_is_pdf(folder, name) for name in entry.files):
            raise FileNotFoundError
        if payload is not None:
            return save_note(folder, payload, entry.note)
        fcntl.flock(folder, fcntl.LOCK_SH)
        return read_note(folder, entry.note)
