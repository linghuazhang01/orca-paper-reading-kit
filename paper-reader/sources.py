"""User-authorized local folders. The HTTP client never supplies a path."""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import secrets
import stat
import subprocess
import threading
from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

from catalog import Entry, scan
from library import Problem, directory, regular

# Where the source list (sources.json) is kept. PAPER_READER_STATE overrides
# it, e.g. to keep a separate library list per checkout.
STATE = Path(
    os.path.abspath(
        Path(
            os.environ.get("PAPER_READER_STATE")
            or Path.home() / "Library" / "Application Support" / "HarnessPaperReader"
        ).expanduser()
    )
)
CONFIG = "sources.json"
PICKER = """try
    set picked to choose folder with prompt "允许论文书房读取此目录及子目录的 PDF，并在旁边保存笔记"
    return POSIX path of picked
on error number -128
    return ""
end try"""


def choose_folder() -> Path | None:
    try:
        result = subprocess.run(
            ["/usr/bin/osascript", "-e", PICKER],
            check=True,
            timeout=180,
            capture_output=True,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise Problem(503, "无法打开 macOS 文件夹选择器或选择超时。") from exc
    path = result.stdout.decode().removesuffix("\n")
    return Path(path) if path else None


def validate(path: Path) -> Path:
    home = Path.home()
    if (
        not path.is_absolute()
        or path.anchor != "/"
        or ".." in path.parts
        or path == home
        or path in home.parents
        or path == home / "Library"
        or path == STATE
        or STATE in path.parents
        or path in STATE.parents
        or any(ord(char) < 32 for char in str(path))
    ):
        raise Problem(400, "请选择具体的论文文件夹。")
    return path


def selected(path: Path) -> Path:
    try:
        with directory(validate(path)) as folder:
            canonical = validate(Path(os.path.realpath(path)))
            if not os.path.samestat(os.fstat(folder), canonical.stat()):
                raise FileNotFoundError
            if canonical.samefile(Path.home()):
                raise Problem(400, "不能添加整个主目录。")
            return canonical
    except OSError as exc:
        raise Problem(400, "文件夹不可用，请选择实际目录，不能使用符号链接。") from exc


def identifier(path: Path) -> str:
    return hashlib.sha256(os.fsencode(path)).hexdigest()[:24]


def available(path: Path) -> bool:
    try:
        with directory(path) as fd:
            os.listdir(fd)
        return True
    except OSError:
        return False


def load(fd: int, defaults: list[Path]) -> list[Path]:
    try:
        os.stat(CONFIG, dir_fd=fd, follow_symlinks=False)
    except FileNotFoundError:
        return defaults
    try:
        with regular(fd, CONFIG) as stream:
            paths = json.loads(stream.read(1024 * 1024))
        if not isinstance(paths, list) or not all(isinstance(p, str) for p in paths):
            raise ValueError
        return [validate(Path(p)) for p in paths]
    except (ValueError, OSError, RecursionError) as exc:
        raise Problem(500, "来源配置无效，已停止加载。") from exc


def persist(fd: int, paths: list[Path]) -> None:
    data = json.dumps([str(p) for p in paths], ensure_ascii=False).encode()
    if len(data) > 1024 * 1024:
        raise Problem(413, "来源列表过大。")
    tmp = ".sources-" + secrets.token_hex(16)
    out = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=fd)
    try:
        with os.fdopen(out, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, CONFIG, src_dir_fd=fd, dst_dir_fd=fd)
    except OSError:
        os.unlink(tmp, dir_fd=fd)
        raise


class Sources:
    def __init__(
        self,
        defaults: dict[Path, str],
        state: Path | None,
        picker: Callable[[], Path | None] = choose_folder,
    ) -> None:
        self.defaults = defaults
        self.state = state
        self.picker = picker
        self.lock = threading.Lock()
        self.dialog = threading.Lock()
        self.paths: list[Path] | None = None
        self.entries: dict[str, Entry] = {}
        self.rows: list[dict] = []

    @contextmanager
    def _config(self, edit: bool) -> Iterator[tuple[int | None, list[Path]]]:
        with self.lock:
            if self.state is None:
                paths = self.paths if self.paths is not None else list(self.defaults)
                yield None, paths
                return
            self.state.parent.mkdir(parents=True, exist_ok=True)
            self.state.mkdir(mode=0o700, exist_ok=True)
            with directory(self.state) as fd:
                info = os.fstat(fd)
                if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) & 0o077:
                    raise Problem(403, "来源配置目录必须仅由当前用户访问。")
                fcntl.flock(fd, fcntl.LOCK_EX if edit else fcntl.LOCK_SH)
                yield fd, load(fd, list(self.defaults))

    def _index(self, paths: list[Path]) -> None:
        roots = {identifier(p): p for p in paths}
        entries = scan(roots, next(iter(self.defaults)))
        counts = Counter(entry.source for entry in entries.values())
        rows = [
            {
                "id": key,
                "name": self.defaults.get(path, path.name),
                "path": str(path),
                "count": counts[key],
                "available": available(path),
            }
            for key, path in roots.items()
        ]
        self.paths, self.entries, self.rows = paths, entries, rows

    @contextmanager
    def authorized(self, key: str) -> Iterator[tuple[Entry, tuple[Path, ...]]]:
        with self._config(False) as (_, paths):
            if paths != self.paths:
                self._index(paths)
            if key not in self.entries:
                raise FileNotFoundError
            yield self.entries[key], tuple(paths)

    def listing(self, action: str = "list", source: str = "") -> dict:
        chosen = None
        if action == "add":
            if not self.dialog.acquire(blocking=False):
                raise Problem(409, "已有文件夹选择窗口。")
            try:
                path = self.picker()
                if path is not None:
                    chosen = selected(path)
            finally:
                self.dialog.release()
        with self._config(action in {"add", "remove"}) as (fd, paths):
            updated = list(paths)
            if action == "remove":
                updated = [path for path in paths if identifier(path) != source]
                if updated == paths:
                    raise Problem(404, "找不到此来源。")
            if chosen is not None and chosen not in paths:
                updated.append(chosen)
            if updated != paths and fd is not None:
                persist(fd, updated)
            self._index(updated)
            return {
                "papers": [entry.public() for entry in self.entries.values()],
                "sources": self.rows,
                "cancelled": action == "add" and chosen is None,
            }
