"""Local-only HTTP service for the paper reader (Python 3.9+)."""

from __future__ import annotations

import argparse
import errno
import json
import logging
import mimetypes
import os
import re
import socket
import threading
import webbrowser
from collections.abc import Callable
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import BinaryIO
from urllib.parse import unquote, urlsplit

from catalog import Entry, access_note
from library import (
    ID,
    NOTE_LIMIT,
    SANDBOX_ROOTS,
    Problem,
    directory,
    regular,
)
from sources import STATE, Sources, choose_folder

LOGGER = logging.getLogger(__name__)
BASE = Path(__file__).resolve().parent
DEFAULT_LIBRARY = BASE.parent / "reports" / "deep-reads"


def configured_roots(raw: str | None = None) -> dict[Path, str]:
    """Default library folders from PAPER_READER_ROOTS.

    The value is a colon-separated list. Each item is either a path or
    ``显示名=路径``. Relative paths resolve against the current directory.
    Without the variable the kit's own ``reports/deep-reads`` is used. Once
    sources are changed in the UI, the saved sources.json takes precedence.
    """
    raw = os.environ.get("PAPER_READER_ROOTS", "") if raw is None else raw
    roots: dict[Path, str] = {}
    for item in raw.split(os.pathsep):
        name, sep, value = item.partition("=")
        if not sep or "/" in name:
            name, value = "", item
        value = value.strip()
        if not value:
            continue
        path = Path(os.path.abspath(Path(value).expanduser()))
        roots.setdefault(path, name.strip() or path.name)
    return roots or {DEFAULT_LIBRARY: "reports/deep-reads"}


DEFAULTS = configured_roots()
# The first default folder keeps short legacy IDs (its direct child names).
ROOT = next(iter(DEFAULTS))
LOOPBACK = socket.inet_ntoa(socket.INADDR_LOOPBACK.to_bytes(4, "big"))
DEFAULT_PORT = 18764
START_PAGE = "/"
TYPES = {
    ".mjs": "text/javascript",
    ".js": "text/javascript",
    ".wasm": "application/wasm",
}
CSP = (
    "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; "
    "worker-src 'self' blob:; img-src 'self' data: blob:; font-src 'self' data: blob:; "
    "style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; object-src 'none'; "
    "base-uri 'none'; form-action 'none'"
)


def get_model_options() -> dict:
    try:
        from reader_agent import AgentError, model_options
    except ImportError as exc:
        raise Problem(503, "问答模块尚未就绪。") from exc
    try:
        return model_options()
    except AgentError as exc:
        raise Problem(503, str(exc)) from exc
    except Exception as exc:
        raise Problem(503, "无法加载问答模型，请检查本机问答模块。") from exc


def ask_agent(path: Path, payload: dict) -> str:
    try:
        from reader_agent import AgentError, ask
    except ImportError as exc:
        raise Problem(503, "问答模块尚未就绪。") from exc
    try:
        return ask(path, payload)
    except AgentError as exc:
        raise Problem(502, str(exc) or "问答失败，请重试。") from exc
    except Exception as exc:
        raise Problem(502, "问答失败，请重试。") from exc


def byte_range(value: str, size: int) -> tuple[int, int]:
    match = re.fullmatch(r"bytes=([0-9]{0,20})-([0-9]{0,20})", value.strip())
    if match and any(match.groups()):
        first, last = match.groups()
        start = int(first) if first else max(0, size - int(last))
        end = min(size - 1, int(last)) if last and first else size - 1
        if start <= end:
            return start, end
    raise Problem(416, "请求的字节范围无效。")


class ReaderServer(ThreadingHTTPServer):
    request_queue_size = 32

    def __init__(
        self,
        root: Path = ROOT,
        port: int = 0,
        web: Path = BASE / "web",
        agent: Callable[[Path, dict], str] = ask_agent,
        state: Path | None = None,
        picker: Callable[[], Path | None] = choose_folder,
    ) -> None:
        if root == ROOT:
            defaults = dict(DEFAULTS)
            state = state or STATE
        else:
            defaults = {root: root.name}
        self.sources = Sources(defaults, state, picker)
        self.web = web
        self.agent = agent
        self.slots = threading.BoundedSemaphore(3)
        super().__init__((LOOPBACK, port), Handler)
        self.host = f"{LOOPBACK}:{self.server_port}"
        self.url = f"http://{self.host}{START_PAGE}"


class Handler(BaseHTTPRequestHandler):
    server: ReaderServer
    timeout = 30

    def log_message(self, format: str, *args: object) -> None:
        LOGGER.debug("%r", format % args)

    def end_headers(self) -> None:
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        super().end_headers()

    def respond(self, data: dict, status: int = 200) -> None:
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def request_json(self) -> dict:
        if (
            self.headers.get_all("X-Reader") != ["1"]
            or self.headers.get_content_type() != "application/json"
        ):
            raise Problem(403, "需要阅读器发送 JSON 请求。")
        lengths = self.headers.get_all("Content-Length", [])
        if (
            len(lengths) != 1
            or not lengths[0].isdigit()
            or "Transfer-Encoding" in self.headers
        ):
            raise Problem(400, "请求长度无效。")
        limit = NOTE_LIMIT * 6 + 1024 if self.command == "PUT" else 1024 * 1024
        if len(lengths[0]) > 9 or int(lengths[0]) > limit:
            raise Problem(413, "请求过大。")
        payload = json.loads(self.rfile.read(int(lengths[0])).decode("utf-8"))
        if not isinstance(payload, dict):
            raise Problem(400, "需要 JSON 对象。")
        return payload

    def handle_request(self) -> None:
        try:
            self.route()
        except Problem as exc:
            self.respond({"error": str(exc)}, exc.status)
        except (ValueError, RecursionError):
            self.respond({"error": "无效的请求内容。"}, 400)
        except (ConnectionError, TimeoutError):
            return
        except OSError as exc:
            if exc.errno in (errno.ENOENT, errno.ENOTDIR, errno.ELOOP) or isinstance(
                exc, FileNotFoundError
            ):
                self.respond({"error": "文件或论文不存在。"}, 404)
            else:
                self.respond({"error": "无法访问文件，请检查权限和可用空间。"}, 500)

    do_GET = do_HEAD = do_PUT = do_POST = do_OPTIONS = do_DELETE = handle_request

    def route(self) -> None:
        host = self.server.host
        if (
            self.headers.get_all("Host") != [host]
            or self.headers.get_all("Origin", []) not in ([], ["http://" + host])
            or (
                self.headers.get("Sec-Fetch-Site", "none")
                not in ("none", "same-origin")
                and not (
                    self.command == "GET"
                    and self.path.partition("?")[0] == "/"
                    and self.headers.get("Sec-Fetch-Mode") == "navigate"
                )
            )
        ):
            raise Problem(403, "只允许本机同源访问。")
        uri = urlsplit(self.path)
        path = unquote(uri.path, errors="strict")
        if (
            uri.netloc
            or uri.scheme
            or not path.startswith("/")
            or "\x00" in path
            or "\\" in path
        ):
            raise Problem(400, "无效路径。")
        parts = path[1:].split("/") if path != "/" else ["index.html"]
        if any(not p or p.startswith(".") for p in parts):
            raise FileNotFoundError
        read = self.command in ("GET", "HEAD")
        if parts[0] != "api":
            if not read:
                raise Problem(405, "仅允许读取。")
            with directory(self.server.web.joinpath(*parts[:-1])) as folder:
                self.stream(folder, parts[-1])
            return
        if parts == ["api", "papers"] and read:
            self.respond(self.server.sources.listing())
            return
        if len(parts) == 3 and parts[1] == "sources":
            self.source_route(parts[2])
            return
        if parts == ["api", "models"]:
            if not read:
                raise Problem(405, "仅允许读取。")
            self.respond(get_model_options())
            return
        if len(parts) < 4 or parts[1] != "papers" or not ID.fullmatch(parts[2]):
            raise FileNotFoundError
        tail = parts[3:]
        payload = self.request_json() if self.command in ("PUT", "POST") else {}
        with self.server.sources.authorized(parts[2]) as (entry, roots):
            if tail == ["note"] and (read or self.command == "PUT"):
                result = access_note(entry, None if read else payload)
            elif tail == ["ask"] and self.command == "POST":
                if payload.get("filename") not in entry.files:
                    raise Problem(404, "所选 PDF 不存在。")
            elif (
                len(tail) == 2 and tail[0] == "pdf" and read and tail[1] in entry.files
            ):
                pass
            elif tail in (["note"], ["ask"]):
                raise Problem(405, "不支持该请求方法。")
            else:
                raise FileNotFoundError
        # Do not hold the configuration lock during network or CLI waits.
        if tail == ["note"]:
            self.respond(result)
        elif tail == ["ask"]:
            token = SANDBOX_ROOTS.set(roots)
            try:
                self.question(entry, payload)
            finally:
                SANDBOX_ROOTS.reset(token)
        else:
            with directory(entry.path) as folder:
                self.stream(folder, tail[1], pdf=True)

    def source_route(self, action: str) -> None:
        if action not in ("add", "refresh", "remove"):
            raise FileNotFoundError
        if self.command != "POST":
            raise Problem(405, "仅允许 POST。")
        if self.headers.get_all("Origin") != ["http://" + self.server.host]:
            raise Problem(403, "仅允许本机阅读器管理来源。")
        payload = self.request_json()
        if action == "remove":
            if set(payload) != {"id"} or not isinstance(payload["id"], str):
                raise Problem(400, "需要来源编号。")
        elif payload:
            raise Problem(400, "只能通过系统窗口选择文件夹。")
        self.respond(self.server.sources.listing(action, payload.get("id", "")))

    def question(self, entry: Entry, payload: dict) -> None:
        if (
            not isinstance(payload.get("question"), str)
            or not payload["question"].strip()
        ):
            raise Problem(400, "请输入问题。")
        # Leave defaults and model-specific capabilities to the agent.
        for key, kind in (("model", str), ("effort", str), ("fast", bool)):
            if key in payload and not isinstance(payload[key], kind):
                raise Problem(400, f"问答参数 {key} 类型无效。")
        if not self.server.slots.acquire(blocking=False):
            raise Problem(429, "问答繁忙，请稍后再试。")
        try:
            answer = self.server.agent(entry.path, payload)
        finally:
            self.server.slots.release()
        self.respond({"answer": answer})

    def stream(self, folder: int, name: str, pdf: bool = False) -> None:
        with regular(folder, name) as source:
            if pdf and b"%PDF-" not in source.read(1024):
                raise FileNotFoundError
            size = os.fstat(source.fileno()).st_size
            start, end = 0, size - 1
            partial = "Range" in self.headers and "If-Range" not in self.headers
            if partial:
                try:
                    start, end = byte_range(self.headers["Range"], size)
                except Problem:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
            mime = TYPES.get(Path(name).suffix) or mimetypes.guess_type(name)[0]
            self.send_response(206 if partial else 200)
            self.send_header("Content-Type", mime or "application/octet-stream")
            self.send_header("Content-Length", str(end - start + 1))
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Cache-Control", "no-cache")
            if partial:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.end_headers()
            if self.command != "HEAD":
                self.copy_range(source, start, end)

    def copy_range(self, source: BinaryIO, start: int, end: int) -> None:
        source.seek(start)
        remaining = end - start + 1
        while remaining:
            block = source.read(min(remaining, 256 * 1024))
            if not block:
                break
            self.wfile.write(block)
            remaining -= len(block)


def running_reader(port: int) -> bool:
    connection = HTTPConnection(LOOPBACK, port, timeout=5)
    try:
        connection.request("GET", "/")
        page = connection.getresponse()
        expected = (BASE / "web" / "index.html").read_bytes()
        if page.status != 200 or page.read(len(expected) + 1) != expected:
            return False
        connection.request("GET", "/api/papers")
        response = connection.getresponse()
        if response.status != 200:
            return False
        data = json.loads(response.read(8 * 1024 * 1024))
        return isinstance(data, dict) and isinstance(data.get("sources"), list)
    except (OSError, HTTPException, ValueError):
        return False
    finally:
        connection.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="本机论文阅读器")
    parser.add_argument("--port", type=int, default=None)
    parser.add_argument("--open", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    port = DEFAULT_PORT if args.port is None else args.port
    try:
        instance = ReaderServer(port=port)
    except OSError as exc:
        if exc.errno != errno.EADDRINUSE:
            raise
        if running_reader(port):
            url = f"http://{LOOPBACK}:{port}{START_PAGE}"
            LOGGER.info("复用已运行的论文阅读器 %s", url)
            if args.open:
                webbrowser.open(url)
            return
        if args.port is not None:
            parser.error(f"端口 {port} 已占用，无法确认新版阅读器。")
        LOGGER.warning("默认端口已占用，使用临时端口。旧地址下的浏览器草稿不会迁移。")
        instance = ReaderServer()
    with instance as server:
        LOGGER.info("本机阅读器 %s\n保留此窗口，按 Ctrl+C 停止。", server.url)
        if args.open:
            threading.Timer(0.25, webbrowser.open, args=(server.url,)).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
