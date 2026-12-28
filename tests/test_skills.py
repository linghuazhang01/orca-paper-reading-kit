"""Install the skills into throwaway homes and exercise research-wiki's wiki.py.

Run from the repository root:  python3 -B -m unittest discover -s tests -v
Only temporary directories are touched. Python 3.9+, standard library only.
"""

from __future__ import annotations

import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

KIT = Path(__file__).resolve().parent.parent
INSTALL = KIT / "scripts" / "install_skills.py"
NAMES = ("research-wiki", "daily-domain-papers", "paper-deep-reader")


def tiny_pdf() -> bytes:
    """A valid one-page PDF with a correct xref table (pdfinfo can read it)."""
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    for offset in offsets:
        out += b"%010d 00000 n \n" % offset
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


def tiny_png() -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(b"\x00\xff\xff\xff")) + chunk(b"IEND", b"")


class SkillKitTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.codex = self.root / "codex"
        self.claude = self.root / "claude"
        self.backups = self.root / "backups"

    def install(self, *args: str, ok: bool = True) -> subprocess.CompletedProcess:
        cmd = [sys.executable, "-B", str(INSTALL), "--codex-home", str(self.codex),
               "--claude-home", str(self.claude), "--backup-dir", str(self.backups), *args]
        result = subprocess.run(cmd, capture_output=True, text=True)
        self.assertEqual(result.returncode == 0, ok, result.stdout + result.stderr)
        return result

    def test_install_backup_and_check(self) -> None:
        old = self.codex / "skills" / "paper-deep-reader"
        old.mkdir(parents=True)
        (old / "SKILL.md").write_text("old")
        (old / "my-notes.md").write_text("keep")
        self.install("--check", "--target", "all", ok=False)
        self.install("--target", "all")
        self.install("--check", "--target", "all")
        for home in (self.codex, self.claude):
            for name in NAMES:
                for src in (KIT / "skills" / name).rglob("*"):
                    if src.is_file() and "__pycache__" not in src.parts:
                        dst = home / "skills" / src.relative_to(KIT / "skills")
                        self.assertEqual(dst.read_bytes(), src.read_bytes(), dst)
        self.assertEqual((old / "my-notes.md").read_text(), "keep")
        saved = list(self.backups.glob("*/Codex/paper-deep-reader/SKILL.md"))
        self.assertEqual([p.read_text() for p in saved], ["old"])

    def test_orca_bot_target(self) -> None:
        bot = self.root / "bots" / "bot"
        self.install("--target", "orca-bot", "--bot-dir", str(bot), ok=False)
        bot.mkdir(parents=True)
        (bot / "SOUL.md").write_text("# bot\n")
        self.install("--target", "orca-bot", "--bot-dir", str(bot))
        self.assertTrue((bot / "skills" / "research-wiki" / "scripts" / "wiki.py").is_file())
        self.assertEqual(sorted(p.name for p in bot.iterdir()), ["SOUL.md", "skills"])

    def test_no_machine_specific_paths(self) -> None:
        for path in (KIT / "skills").rglob("*"):
            if path.is_file():
                text = path.read_text(encoding="utf-8")
                self.assertNotIn("/Users/", text, path)
                self.assertNotIn("~/Desktop", text, path)

    def test_wiki_publish_audit_reindex(self) -> None:
        self.install()
        wiki_py = self.codex / "skills" / "research-wiki" / "scripts" / "wiki.py"
        skill = (self.codex / "skills" / "research-wiki" / "SKILL.md").read_text()
        meta = json.loads(skill.split("```json")[1].split("```")[0])
        meta["source_pages"] = 1
        stage = self.root / "stage"
        stage.mkdir()
        wiki = self.root / "research-wiki"
        domain = meta["domain"]

        def run(op: str, ok: bool = True) -> str:
            extra = [str(stage), "--domain", domain] if op == "publish" else []
            result = subprocess.run([sys.executable, "-B", str(wiki_py), op, str(wiki), *extra],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode == 0, ok, f"{op}: {result.stdout}{result.stderr}")
            return result.stdout + result.stderr

        def save() -> None:
            (stage / "metadata.json").write_text(json.dumps(meta, ensure_ascii=False))

        save()
        self.assertIn("未完成核验", run("publish", ok=False))
        meta["checks"] = dict.fromkeys(meta["checks"], True)
        meta["domain"] = "other"
        save()
        self.assertIn("用户领域不匹配", run("publish", ok=False))
        meta["domain"] = domain
        save()
        (stage / "report.pdf").write_bytes(tiny_pdf())
        doc = "".join(f"## {k}\n正文\n" for k in ("Positioning", "Motivation", "Method", "Experiment", "Extension", "自主阅读"))
        (stage / "report.md").write_text(doc)
        self.assertIn("逐页译文不完整", run("publish", ok=False))
        (stage / "report.md").write_text(doc + "### 原文第 1 页\n模拟测试。\n![figure](assets/a.png)\n")
        self.assertIn("图片缺失", run("publish", ok=False))
        (stage / "assets").mkdir()
        (stage / "assets" / "a.png").write_bytes(tiny_png())
        self.assertTrue(run("publish").strip().endswith(meta["paper"]))
        self.assertIn("目录已存在", run("publish", ok=False))
        run("audit")
        run("reindex")
        catalog = (wiki / "catalog.md").read_text()
        self.assertIn("research-wiki generated", catalog)
        self.assertIn(meta["title"], catalog)
        meta.update(paper="new", id=meta["id"] + "v2")
        save()
        self.assertIn("已存在", run("publish", ok=False))


@unittest.skipUnless(shutil.which("pdfinfo"), "未安装 poppler 的 pdfinfo")
class TinyPdfTest(unittest.TestCase):
    def test_pdfinfo_reads_tiny_pdf(self) -> None:
        with tempfile.NamedTemporaryFile(suffix=".pdf") as handle:
            handle.write(tiny_pdf())
            handle.flush()
            info = subprocess.check_output(["pdfinfo", handle.name], text=True, env=dict(os.environ, LC_ALL="C"))
        self.assertRegex(info, r"(?m)^Pages:\s+1$")


if __name__ == "__main__":
    unittest.main()
