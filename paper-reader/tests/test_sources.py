"""End-to-end HTTP checks on isolated folders with a simulated native picker."""

from __future__ import annotations

import json
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from pathlib import Path
from urllib.parse import quote

from test_reader_agent import _pdf

from server import BASE, LOOPBACK, ReaderServer


class SourceTest(unittest.TestCase):
    def setUp(self) -> None:
        temp = BASE / "temp"
        temp.mkdir(exist_ok=True)
        private = tempfile.TemporaryDirectory(dir=temp)
        self.addCleanup(private.cleanup)
        base = Path(private.name)
        self.first, self.second, self.state = (
            base / "one",
            base / "two",
            base / "settings",
        )
        self.filename = "示例 +?#.PDF"
        for root in (self.first, self.second):
            (root / "shared").mkdir(parents=True)
            (root / "shared" / "source.pdf").write_bytes(_pdf())
            (root / self.filename).write_bytes(_pdf())
        (self.second / "shared" / "report.pdf").write_bytes(_pdf())
        self.picked: Path | None = self.second
        self.server = self.launch()

    def launch(self) -> ReaderServer:
        service = ReaderServer(
            root=self.first,
            state=self.state,
            picker=lambda: self.picked,
            agent=lambda path, data: path.name + "/" + data["filename"],
        )
        self.addCleanup(service.server_close)
        thread = threading.Thread(target=service.serve_forever, args=(0.01,))
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(service.shutdown)
        return service

    def request(
        self,
        url: str,
        data: dict | None = None,
        status: int = 200,
        origin: str | None = None,
    ) -> dict:
        connection = HTTPConnection(LOOPBACK, self.server.server_port, timeout=3)
        headers = {
            "Origin": origin if origin is not None else "http://" + self.server.host,
            "Content-Type": "application/json",
            "X-Reader": "1",
        }
        method = "GET" if data is None else "PUT" if url.endswith("/note") else "POST"
        try:
            connection.request(
                method, url, json.dumps(data) if data is not None else None, headers
            )
            response = connection.getresponse()
            body = response.read()
            self.assertEqual(response.status, status, body[:200])
            if body.startswith(b"%PDF-"):
                return {"pdf": True}
            return json.loads(body)
        finally:
            connection.close()

    def test_manage_and_restart(self) -> None:
        data = self.request("/api/sources/add", {})
        self.assertEqual([s["count"] for s in data["sources"]], [2, 2])
        source = data["sources"][1]["id"]
        for item in data["papers"]:
            url = "/api/papers/" + item["id"]
            name = item["files"][0]
            self.assertTrue(self.request(url + "/pdf/" + quote(name))["pdf"])
            answer = self.request(url + "/ask", {"question": "what", "filename": name})
            self.assertTrue(answer["answer"].endswith("/" + name))
            self.request(url + "/note", {"text": item["id"], "version": "missing"})
            if item["source"] == source and name == self.filename:
                removed = url
                sidecar = self.second / item["note"]
        self.server.shutdown()
        self.server.server_close()
        self.server = self.launch()
        self.assertEqual(data, self.request("/api/papers"))
        for item in data["papers"]:
            note = self.request("/api/papers/" + item["id"] + "/note")
            self.assertEqual(note["text"], item["id"])
        (self.second / "extra.pdf").write_bytes(_pdf())
        self.assertEqual(len(self.request("/api/sources/refresh", {})["papers"]), 5)
        other = self.launch()
        self.request("/api/sources/remove", {"id": source})
        self.server = other
        self.request(removed + "/note", status=404)
        self.request(removed + "/note", {"version": "missing", "text": ""}, 404)
        self.assertTrue(sidecar.exists())
        self.assertTrue((self.second / self.filename).exists())
        self.assertEqual(len(self.request("/api/papers")["papers"]), 2)

    def test_no_arbitrary_paths(self) -> None:
        self.request("/api/sources/add", {"path": str(self.second)}, 400)
        for origin in ("", "null", "https://example.com"):
            self.request("/api/sources/add", {}, 403, origin)
        self.request("/api/sources/remove", {"id": str(self.second)}, 404)
        self.picked = None
        self.assertTrue(self.request("/api/sources/add", {})["cancelled"])
        self.picked = Path.home()
        self.request("/api/sources/add", {}, 400)
        self.picked = self.first / "other"
        self.picked.symlink_to(self.second)
        self.request("/api/sources/add", {}, 400)
        self.picked = self.second
        data = self.request("/api/sources/add", {})
        item = next(row for row in data["papers"] if row["id"] == "shared")
        url = "/api/papers/" + item["id"]
        self.request(url + "/pdf/" + quote(self.filename), status=404)
        self.request(url + "/ask", {"filename": "../source.pdf", "question": "Q"}, 404)
        (self.first / "shared").rename(self.first / "moved")
        (self.first / "shared").symlink_to(self.second / "shared")
        self.request(url + "/pdf/source.pdf", status=404)
        self.request(url + "/note", {"version": "missing", "text": "blocked"}, 404)
        self.assertFalse((self.second / "shared" / "note.md").exists())

    def test_revoke_before_body_and_verify_target(self) -> None:
        data = self.request("/api/sources/add", {})
        source = data["sources"][1]["id"]
        item = next(row for row in data["papers"] if len(row["files"]) == 2)
        url = "/api/papers/" + item["id"]
        (self.second / "shared" / "report.pdf").write_bytes(b"no pdf")
        self.request(url + "/pdf/report.pdf", status=404)
        conn = HTTPConnection(LOOPBACK, self.server.server_port, timeout=3)
        self.addCleanup(conn.close)
        body = json.dumps({"version": "missing", "text": "late"}).encode()
        conn.putrequest("PUT", url + "/note")
        conn.putheader("Content-Type", "application/json")
        conn.putheader("X-Reader", "1")
        conn.putheader("Content-Length", str(len(body)))
        conn.endheaders()
        self.request("/api/sources/remove", {"id": source})
        conn.send(body)
        self.assertEqual(conn.getresponse().status, 404)
        self.assertFalse((self.second / "shared" / "note.md").exists())
