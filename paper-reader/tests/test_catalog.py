"""Exercise directory authorization and stable note ownership on private samples."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from catalog import scan
from library import ID, Problem, directory, read_note, regular, save_note


class CatalogTest(unittest.TestCase):
    def setUp(self) -> None:
        temp = Path(__file__).resolve().parents[1] / "temp"
        temp.mkdir(exist_ok=True)
        sample = tempfile.TemporaryDirectory(dir=temp)
        self.addCleanup(sample.cleanup)
        self.base = Path(sample.name)
        self.legacy = self.base / "original"
        self.second = self.base / "secondary"
        self.roots = {"original": self.legacy, "second": self.second}
        for root in self.roots.values():
            (root / "1234.56789").mkdir(parents=True)
            self.pdf(root / "1234.56789" / "source.pdf")

    def pdf(self, path: Path) -> None:
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(b"%PDF-1.7\n")

    def test_overlaps_and_duplicate_paper_ids(self) -> None:
        paper = self.second / "1234.56789"
        (paper / "metadata.json").write_text('{"title": "Secondary paper"}')
        self.pdf(paper / "report.pdf")
        roots = {**self.roots, "overlap": self.base, "paper": paper}
        first = scan(roots, self.legacy)
        self.assertEqual(len(first), 2)
        self.assertEqual(first["1234.56789"].source, "original")
        other = next(entry for entry in first.values() if entry.source == "second")
        self.assertEqual(other.files, ["report.pdf", "source.pdf"])
        self.assertEqual(other.note, "note.md")
        self.assertEqual(other.public()["title"], "Secondary paper")
        self.assertNotIn("path", other.public())
        self.assertTrue(ID.fullmatch(other.id))
        self.assertEqual(scan({"overlap": self.base}, self.legacy).keys(), first.keys())
        rediscovered = scan({"paper": paper}, self.legacy)
        self.assertEqual(rediscovered[other.id].note, other.note)
        self.assertEqual(rediscovered[other.id].source, "paper")

    def test_sidecar_isolation(self) -> None:
        name = "中文 #+?&.PDF"
        self.pdf(self.legacy / name)
        self.pdf(self.legacy / "another.pdf")
        self.pdf(self.second / name)
        self.pdf(self.second / "nested" / "folder" / name)
        paper = self.legacy / "1234.56789"
        (paper / "note.md").write_text("old notes")
        self.pdf(paper / name)
        items = scan(self.roots, self.legacy)
        self.assertEqual(len(items), 7)
        for item in items.values():
            with directory(item.path) as folder:
                note = read_note(folder, item.note)
                expected = "old notes" if item.id == "1234.56789" else ""
                self.assertEqual(note["text"], expected)
                payload = {**note, "text": item.id}
                save_note(folder, payload, item.note)
                with self.assertRaises(Problem) as exc:
                    save_note(folder, payload, item.note)
                self.assertEqual(exc.exception.status, 409)
        refreshed = scan(self.roots, self.legacy)
        self.assertEqual(items, refreshed)
        for item in refreshed.values():
            self.assertEqual((item.path / item.note).read_text(), item.id)

    def test_skip_internal_outputs_and_links(self) -> None:
        for folder in ("_work", "_search", ".hidden", "Cache", "tmp", "assets"):
            self.pdf(self.legacy / folder / "nested.pdf")
        self.pdf(self.legacy / ".hidden.pdf")
        (self.legacy / "fake.pdf").write_bytes(b"invalid")
        other = self.base / "outside"
        self.pdf(other / "private.pdf")
        (self.legacy / "link").symlink_to(other)
        (self.legacy / "linked.pdf").symlink_to(other / "private.pdf")
        os.link(other / "private.pdf", self.legacy / "hard.pdf")
        entries = scan({"root": self.legacy}, self.legacy)
        self.assertEqual(list(entries), ["1234.56789"])
        self.assertFalse(scan({"symlink": self.legacy / "link"}, self.legacy))
        with directory(self.legacy) as folder:
            for name in ["linked.pdf", "hard.pdf", "../outside/private.pdf"]:
                with self.assertRaises(OSError):
                    regular(folder, name)
            for name in ["../escape.note.md", "metadata.json", "/etc/hosts"]:
                with self.assertRaises(OSError):
                    save_note(folder, {"text": "x", "version": "missing"}, name)

    def test_sidecar_cannot_follow_link(self) -> None:
        self.pdf(self.second / "book.pdf")
        books = scan(self.roots, self.legacy)
        entry = next(item for item in books.values() if item.title == "book")
        original = self.base / "private.md"
        original.write_text("preserve")
        (entry.path / entry.note).symlink_to(original)
        with directory(entry.path) as folder:
            with self.assertRaises(Problem):
                read_note(folder, entry.note)
            with self.assertRaises(Problem):
                save_note(folder, {"text": "new", "version": "missing"}, entry.note)
        self.assertEqual(original.read_text(), "preserve")
