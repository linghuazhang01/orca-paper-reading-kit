"""Phone and tablet viewports with Playwright + Chrome (touch emulation, mock answers).

Run: python3 -B -m unittest discover -s tests -p mobile_smoke.py -v
Uses a synthetic library under paper-reader/temp/ and a fake model; nothing is sent anywhere.
"""

from __future__ import annotations

import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import Page, expect, sync_playwright
from server import BASE, ReaderServer
from test_reader_agent import _pdf
from ui_smoke import MODELS

PAPER = "2601.00001"
DEVICES = ("iPhone 13", "iPad Mini", "iPad Mini landscape")
SELECT_FIRST_LINE = """() => {
  const span = document.querySelector('.pv-text span');
  const range = document.createRange();
  range.selectNodeContents(span);
  getSelection().removeAllRanges();
  getSelection().addRange(range);
}"""


class MobileBrowser(unittest.TestCase):
    def setUp(self) -> None:
        temp = BASE / "temp"
        temp.mkdir(exist_ok=True)
        sample = tempfile.TemporaryDirectory(dir=temp)
        self.addCleanup(sample.cleanup)
        self.root = Path(sample.name).resolve() / "library"
        for name, files in ((PAPER, ("source.pdf", "report.pdf")), ("2601.00002", ("source.pdf",))):
            (self.root / name).mkdir(parents=True)
            for file in files:
                (self.root / name / file).write_bytes(_pdf())
        (self.root / PAPER / "metadata.json").write_text('{"title": "Mobile layout sample with a long title"}')
        self.questions: list[dict] = []
        self.server = ReaderServer(root=self.root, agent=self.answer)
        self.addCleanup(self.server.server_close)
        thread = threading.Thread(target=self.server.serve_forever, args=(0.01,))
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.server.shutdown)

    def answer(self, paper: Path, payload: dict) -> str:
        self.questions.append(payload)
        return "模拟回答"

    def no_horizontal_overflow(self, page: Page) -> None:
        width, scroll = page.evaluate("[innerWidth, document.documentElement.scrollWidth]")
        self.assertLessEqual(scroll, width)

    def test_touch_devices(self) -> None:
        with patch("server.get_model_options", return_value=MODELS), sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome", headless=True)
            for number, name in enumerate(DEVICES):
                with self.subTest(device=name):
                    device = {k: v for k, v in pw.devices[name].items() if k != "default_browser_type"}
                    context = browser.new_context(**device)
                    page = context.new_page()
                    errors: list[str] = []
                    page.on("pageerror", lambda error: errors.append(str(error)))
                    page.goto(f"{self.server.url}?paper={PAPER}&file=source.pdf")
                    get = page.locator
                    expect(get(".pv-text").first).to_contain_text("Lark")
                    self.assertTrue(page.evaluate("matchMedia('(pointer: coarse)').matches"))
                    self.no_horizontal_overflow(page)
                    page_box = get(".pv-page").first.bounding_box()
                    self.assertLessEqual(page_box["x"] + page_box["width"], device["viewport"]["width"])
                    for button in get(".pv-bar button").all():
                        self.assertGreaterEqual(button.bounding_box()["height"], 40)

                    # The library opens as an overlay on narrow screens; picking a paper returns to it.
                    get("#toggle-library").tap()
                    expect(get("#library")).to_be_visible()
                    get("#papers button", has_text="2601.00002").tap()
                    expect(page).to_have_title("2601.00002 · 论文书房")
                    expect(get("#library")).to_be_hidden()
                    get("#toggle-library").tap()
                    get("#papers button", has_text="Mobile layout").tap()
                    expect(get(".pv-text").first).to_contain_text("Lark")

                    # A text selection in the PDF becomes the question context.
                    page.evaluate(SELECT_FIRST_LINE)
                    get("#toggle-desk").tap()
                    expect(get("#desk")).to_be_visible()
                    get("#editor").tap()
                    page.keyboard.type(f"手机笔记 {number}")
                    get("#save").tap()
                    expect(get("#status")).to_have_text("已保存")
                    get("#tab-chat").tap()
                    expect(get("#context")).to_contain_text("选区「The synthetic Lark trial")
                    get("#question").tap()
                    page.keyboard.type("这页讲了什么？")
                    get("#send").tap()
                    expect(get("#messages")).to_contain_text("模拟回答")
                    self.assertIn("Lark trial tested 12 blue kites", self.questions[-1]["selection"])
                    self.no_horizontal_overflow(page)
                    self.assertFalse(errors, errors)
                    context.close()
            browser.close()
        note = (self.root / PAPER / "note.md").read_text()
        self.assertEqual(note, "".join(f"手机笔记 {n}" for n in range(len(DEVICES))))

    def test_mouse_layout_unchanged(self) -> None:
        with patch("server.get_model_options", return_value=MODELS), sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome", headless=True)
            page = browser.new_page(viewport={"width": 1280, "height": 800})
            page.goto(f"{self.server.url}?paper={PAPER}&file=source.pdf")
            expect(page.locator(".pv-text").first).to_contain_text("Lark")
            self.assertFalse(page.evaluate("matchMedia('(pointer: coarse)').matches"))
            heights = {round(b.bounding_box()["height"]) for b in page.locator(".pv-bar button").all()}
            self.assertEqual(heights, {29})
            browser.close()


if __name__ == "__main__":
    unittest.main()
