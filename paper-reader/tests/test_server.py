"""HTTP integration tests using a new private library for each test."""

from __future__ import annotations

import json
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch

from reader_agent import AgentError
from server import BASE, LOOPBACK, ReaderServer, ask_agent

PAPER = "/api/papers/2612.30014/"
NOTE = PAPER + "note"
PDF = PAPER + "pdf/report.pdf"
WRITE = {"Content-Type": "application/json", "X-Reader": "1"}
DRAFT = {"text": "测试 🚀\n", "version": "missing"}


class ServiceTest(unittest.TestCase):
    def setUp(self) -> None:
        temp = BASE / "temp"
        temp.mkdir(exist_ok=True)
        sample = tempfile.TemporaryDirectory(dir=temp)
        self.addCleanup(sample.cleanup)
        self.base = Path(sample.name)
        self.root = self.base / "library"
        self.paper = self.root / "2612.30014"
        self.paper.mkdir(parents=True)
        self.note = self.paper / "note.md"
        (self.paper / "report.pdf").write_bytes(b"%PDF-abcd")
        (self.paper / "metadata.json").write_text('{"title": "Sample"}')
        web = self.base / "web"
        web.mkdir()
        (web / "index.html").write_text("Hello")
        (web / "worker.mjs").write_text("export {}")
        self.started = threading.Event()
        self.release = threading.Event()
        self.server = ReaderServer(root=self.root, web=web, agent=self.agent)
        self.addCleanup(self.server.server_close)
        thread = threading.Thread(target=self.server.serve_forever, args=(0.01,))
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.server.shutdown)
        self.addCleanup(self.release.set)

    def agent(self, paper: Path, payload: dict) -> str:
        self.assertEqual(paper, self.paper)
        self.started.set()
        self.release.wait(5)
        return payload["question"]

    def request(
        self,
        path: str,
        method: str = "GET",
        data: dict | None = None,
        headers: dict | None = None,
    ) -> tuple[int, dict, bytes]:
        conn = HTTPConnection(LOOPBACK, self.server.server_port, timeout=3)
        try:
            body = json.dumps(data) if data else None
            conn.request(method, path, body, headers if headers is not None else WRITE)
            res = conn.getresponse()
            return res.status, dict(res.getheaders()), res.read()
        finally:
            conn.close()

    def test_list_and_missing(self) -> None:
        (self.root / "empty").mkdir()
        other = self.root / "abcd"
        other.mkdir()
        (other / "source.pdf").write_bytes(b"%PDF-x")
        (other / "metadata.json").write_text("{")
        items = json.loads(self.request("/api/papers")[2])["papers"]
        self.assertEqual(
            [{k: item[k] for k in ("id", "title", "files")} for item in items],
            [
                {"id": "abcd", "title": "abcd", "files": ["source.pdf"]},
                {"id": "2612.30014", "title": "Sample", "files": ["report.pdf"]},
            ],
        )
        self.assertEqual(self.request(PAPER + "pdf/source.pdf")[0], 404)
        self.assertEqual(self.request("/api/papers/empty/note", "PUT", DRAFT)[0], 404)
        self.assertEqual(self.request("/?paper=a")[2], b"Hello")
        self.assertEqual(
            self.request("/worker.mjs")[1]["Content-Type"], "text/javascript"
        )

    def test_model_options(self) -> None:
        options = {
            "models": [
                {
                    "id": "sample",
                    "label": "Example",
                    "provider": "test",
                    "efforts": ["medium", "high"],
                    "fast": True,
                    "available": True,
                    "reason": "",
                }
            ],
            "defaults": {"model": "sample", "effort": "medium", "fast": False},
        }
        path = "/api/models"
        with patch("reader_agent.model_options", return_value=options) as get:
            self.assertEqual(self.request(path, "POST")[0], 405)
            self.assertEqual(self.request(path, headers={"Origin": "null"})[0], 403)
            get.assert_not_called()
            status, headers, data = self.request(path)
            self.assertEqual(status, 200)
            self.assertEqual(headers["Cache-Control"], "no-store")
            self.assertEqual(json.loads(data), options)
            self.assertEqual(self.request(path, "HEAD")[2], b"")
            get.side_effect = AgentError("模型状态检查繁忙。")
            status, _, data = self.request(path)
            self.assertEqual(status, 503)
            self.assertEqual(json.loads(data), {"error": "模型状态检查繁忙。"})
            get.side_effect = RuntimeError("private diagnostic")
            status, _, data = self.request(path)
            self.assertEqual(status, 503)
            self.assertNotIn(b"private", data)
            self.assertEqual(self.request(NOTE)[0], 200)

    def test_ask_options_and_legacy_payload(self) -> None:
        self.server.agent = ask_agent
        original = "保留我的笔记\n"
        self.note.write_text(original)
        base = {"question": "What?", "filename": "report.pdf", "page": 1}
        with patch("reader_agent.ask", return_value="ok") as ask:
            for settings in [
                {},
                {"model": "sample", "effort": "xhigh", "fast": True},
                {"model": "basic", "effort": "", "fast": False},
            ]:
                payload = {**base, **settings}
                status, _, data = self.request(PAPER + "ask", "POST", payload)
                self.assertEqual(status, 200)
                self.assertEqual(json.loads(data), {"answer": "ok"})
                ask.assert_called_once_with(self.paper, payload)
                ask.reset_mock()
            for settings in [
                {"model": []},
                {"effort": None},
                {"fast": "false"},
                {"fast": 1},
            ]:
                status, _, _ = self.request(PAPER + "ask", "POST", {**base, **settings})
                self.assertEqual(status, 400)
            ask.assert_not_called()
        self.assertEqual(self.note.read_text(), original)

    def test_ask_error_messages(self) -> None:
        self.server.agent = ask_agent
        payload = {"question": "What?", "filename": "report.pdf"}
        with patch("reader_agent.ask") as ask:
            ask.side_effect = AgentError("所选模型不支持 Fast。")
            status, _, data = self.request(PAPER + "ask", "POST", payload)
            self.assertEqual(status, 502)
            self.assertEqual(json.loads(data), {"error": "所选模型不支持 Fast。"})
            ask.side_effect = RuntimeError("private diagnostic")
            status, _, data = self.request(PAPER + "ask", "POST", payload)
            self.assertEqual(status, 502)
            self.assertNotIn(b"private", data)

    def test_ranges(self) -> None:
        self.assertEqual(self.request(PDF, "HEAD")[1]["Content-Length"], "9")
        for value, expected in [
            ("0-3", b"%PDF"),
            ("-2", b"cd"),
            ("4-", b"-abcd"),
            ("8-20", b"d"),
        ]:
            status, headers, body = self.request(
                PDF, headers={"Range": "bytes=" + value}
            )
            self.assertEqual((status, body), (206, expected))
            self.assertEqual(int(headers["Content-Length"]), len(expected))
            self.assertTrue(headers["Content-Range"].endswith("/9"))
        status, headers, _ = self.request(PDF, headers={"Range": "bytes=10-"})
        self.assertEqual((status, headers["Content-Range"]), (416, "bytes */9"))

    def test_reject_cross_site(self) -> None:
        for headers in [
            {},
            {**WRITE, "Host": "example.org"},
            {**WRITE, "Origin": "https://example.org"},
            {**WRITE, "Sec-Fetch-Site": "cross-site"},
            {**WRITE, "Content-Type": "text/plain"},
        ]:
            self.assertEqual(self.request(NOTE, "PUT", DRAFT, headers)[0], 403)
        self.assertFalse(self.note.exists())
        self.assertEqual(self.request(NOTE, "PUT", {"text": "x"})[0], 400)

    def test_path_confinement(self) -> None:
        (self.server.web / "escape").symlink_to(self.root)
        (self.root / "link").symlink_to(self.paper)
        (self.paper / "source.pdf").symlink_to(self.paper / "report.pdf")
        self.note.symlink_to(self.paper / "report.pdf")
        for path in [
            "/%2e%2e/library/2612.30014/report.pdf",
            "/escape/2612.30014/report.pdf",
            "/api/papers/link/note",
            PAPER + "pdf/source.pdf",
            PAPER + "pdf/metadata.json",
            "/api/papers/..%2F2612.30014/note",
        ]:
            self.assertEqual(self.request(path)[0], 404, path)
        self.assertEqual(self.request(NOTE, "PUT", DRAFT)[0], 403)
        self.assertTrue(self.note.is_symlink())
        self.assertEqual(self.request(PDF)[2], b"%PDF-abcd")

    def test_save_conflicts(self) -> None:
        self.assertEqual(
            json.loads(self.request(NOTE)[2]), {"text": "", "version": "missing"}
        )
        self.assertFalse(self.note.exists())
        status, _, raw = self.request(NOTE, "PUT", DRAFT)
        self.assertEqual(status, 200)
        saved = json.loads(raw)
        self.assertEqual(saved["text"], self.note.read_text())
        updated = {**saved, "text": "updated"}
        self.assertEqual(self.request(NOTE, "PUT", updated)[0], 200)
        self.assertEqual(self.note.read_text(), "updated")
        self.note.write_text("external")
        self.assertEqual(self.request(NOTE, "PUT", saved)[0], 409)
        self.assertEqual(self.note.read_text(), "external")

    def test_failed_replace_preserves_original(self) -> None:
        self.note.write_text("original")
        draft = json.loads(self.request(NOTE)[2])
        draft["text"] = "edited"
        with patch("library.os.replace", side_effect=PermissionError):
            self.assertEqual(self.request(NOTE, "PUT", draft)[0], 500)
        self.assertEqual(self.note.read_text(), "original")
        self.assertEqual(list(self.paper.glob(".note-*")), [])

    def test_simultaneous_edits(self) -> None:
        self.note.write_text("initial")
        draft = json.loads(self.request(NOTE)[2])
        with ThreadPoolExecutor(max_workers=6) as pool:
            pending = [
                pool.submit(self.request, NOTE, "PUT", {**draft, "text": str(i)})
                for i in range(6)
            ]
            statuses = sorted(f.result()[0] for f in pending)
        self.assertEqual(statuses, [200] + [409] * 5)

    def test_ask_does_not_block_save(self) -> None:
        payload = {
            "question": "What?",
            "filename": "report.pdf",
            "page": 1,
            "selection": "",
            "pageText": "",
            "history": [],
        }
        with ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(self.request, PAPER + "ask", "POST", payload)
            self.assertTrue(self.started.wait(2))
            self.assertEqual(self.request(NOTE, "PUT", DRAFT)[0], 200)
            self.assertFalse(pending.done())
            self.release.set()
            self.assertEqual(json.loads(pending.result()[2]), {"answer": "What?"})
