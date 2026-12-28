"""Confine access to ordinary files beneath the configured directories."""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import secrets
import stat
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import BinaryIO

SANDBOX_ROOTS: ContextVar[tuple[Path, ...]] = ContextVar("sandbox_roots", default=())
PDF_NAMES = ("report.pdf", "source.pdf")
NOTE = "note.md"
NOTE_LIMIT = 2 * 1024 * 1024
LEGACY_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")
ID = re.compile(rf"(?:{LEGACY_ID.pattern}|p~[a-f0-9]{{32}})")
DIR_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY


class Problem(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


@contextmanager
def directory(path: Path) -> Iterator[int]:
    """Walk components without following symlinks, including the data root."""
    fd = os.open(path.anchor or ".", DIR_FLAGS)
    try:
        for component in path.parts[bool(path.anchor) :]:
            if component == "..":
                raise FileNotFoundError
            child = os.open(component, DIR_FLAGS, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def _safe_name(name: str) -> bool:
    return (
        bool(name)
        and not name.startswith(".")
        and "/" not in name
        and "\\" not in name
        and not re.search(r"[\x00-\x1f\x7f\ud800-\udfff]", name)
    )


def is_pdf_name(name: object) -> bool:
    return isinstance(name, str) and _safe_name(name) and name.lower().endswith(".pdf")


def regular(folder: int, name: str) -> BinaryIO:
    if not _safe_name(name):
        raise FileNotFoundError
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder)
    info = os.fstat(fd)
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        os.close(fd)
        raise FileNotFoundError
    return os.fdopen(fd, "rb", buffering=0)


def title(folder: int, fallback: str) -> str:
    try:
        with regular(folder, "metadata.json") as source:
            data = json.loads(source.read(1024 * 1024))
        value = data.get("title") if isinstance(data, dict) else None
        if isinstance(value, str) and value.strip():
            return " ".join(value.split())
    except (OSError, ValueError, RecursionError):
        pass
    return fallback


def version(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_note(folder: int, note: str = NOTE) -> dict[str, str]:
    if not _safe_name(note) or (note != NOTE and not note.endswith(".note.md")):
        raise FileNotFoundError
    try:
        info = os.stat(note, dir_fd=folder, follow_symlinks=False)
    except FileNotFoundError:
        return {"text": "", "version": "missing"}
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise Problem(403, "笔记必须是普通文件，不能是链接。")
    with regular(folder, note) as source:
        data = source.read(NOTE_LIMIT + 1)
    if len(data) > NOTE_LIMIT:
        raise Problem(413, "笔记超过 2 MiB，已停止读写。")
    try:
        return {"text": data.decode("utf-8"), "version": version(data)}
    except UnicodeDecodeError as exc:
        raise Problem(422, "笔记不是 UTF-8，已停止读写。") from exc


def check_version(folder: int, expected: str, note: str = NOTE) -> None:
    if read_note(folder, note)["version"] != expected:
        raise Problem(409, "笔记已在别处修改，请保留草稿并重新加载。")


def save_note(folder: int, payload: dict, note: str = NOTE) -> dict[str, str]:
    text, expected = payload.get("text"), payload.get("version")
    if not isinstance(text, str) or not isinstance(expected, str) or not expected:
        raise Problem(400, "需要笔记文本和版本。")
    data = text.encode("utf-8")
    if len(data) > NOTE_LIMIT:
        raise Problem(413, "笔记超过 2 MiB。")
    fcntl.flock(folder, fcntl.LOCK_EX)
    try:
        check_version(folder, expected, note)
        write_atomic(folder, data, expected, note)
    finally:
        fcntl.flock(folder, fcntl.LOCK_UN)
    return {"text": text, "version": version(data)}


def write_atomic(folder: int, data: bytes, expected: str, note: str = NOTE) -> None:
    tmp = ".note-" + secrets.token_hex(16)
    fd = os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600, dir_fd=folder)
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        check_version(folder, expected, note)
        if expected == "missing":
            # Publish without clobbering even a concurrently created file.
            os.link(tmp, note, src_dir_fd=folder, dst_dir_fd=folder)
        else:
            os.replace(tmp, note, src_dir_fd=folder, dst_dir_fd=folder)
            tmp = ""
    except FileExistsError as exc:
        raise Problem(409, "笔记已在别处创建，请重新加载。") from exc
    finally:
        if tmp:
            os.unlink(tmp, dir_fd=folder)
