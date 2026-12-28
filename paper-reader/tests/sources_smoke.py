"""Browser test for folder management with a synthetic PDF and native-picker stub."""

from __future__ import annotations

import unittest
from unittest.mock import patch

import test_sources
from playwright.sync_api import expect, sync_playwright
from test_reader_agent import _pdf
from ui_smoke import MODELS


class FolderBrowser(unittest.TestCase):
    def test_folders(self) -> None:
        sample = test_sources.SourceTest()
        self.addCleanup(sample.doCleanups)
        sample.setUp()
        with (
            patch("server.get_model_options", return_value=MODELS),
            sync_playwright() as pw,
        ):
            browser = pw.chromium.launch(channel="chrome", headless=True)
            page = browser.new_page(viewport={"width": 1520, "height": 960})
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("dialog", lambda dialog: dialog.accept())
            page.goto(sample.server.url)
            get = page.locator
            expect(get("#papers button")).to_have_count(2)
            get("#manage-sources").click()
            get("#add-source").click()
            expect(get("#source-list button")).to_have_count(2)
            (sample.second / "another.pdf").write_bytes(_pdf())
            get("#refresh-sources").click()
            expect(get("#source-status")).to_contain_text("5 篇")
            get("#close-sources").click()
            get("#source-filter").select_option(index=2)
            expect(get("#papers button")).to_have_count(3)
            get("#query").fill("示例")
            expect(get("#papers button")).to_have_count(1)
            get("#papers button").click()
            expect(get(".pv-text").first).to_contain_text("Lark")
            get("#editor").fill("second")
            get("#editor").press("Meta+s")
            expect(get("#status")).to_have_text("已保存")
            get("#tab-chat").click()
            get("#question").fill("Which paper?")
            get("#send").click()
            expect(get("#messages")).to_contain_text("two/" + sample.filename)
            get("#tab-note").click()
            get(".pv-bar [data-action=next]").click()
            expect(page.get_by_label("页码", exact=True)).to_have_value("2")
            with page.expect_popup() as popup:
                get("#papers a").click()
            other = popup.value
            expect(other.locator("#editor")).to_have_value("second")
            expect(other.get_by_label("页码", exact=True)).to_have_value("2")
            other.close()
            get("#source-filter").select_option(index=1)
            get("#papers button").click()
            expect(get("#editor")).to_have_value("")
            get("#editor").fill("first")
            get("#editor").press("Meta+s")
            expect(get("#status")).to_have_text("已保存")
            get("#manage-sources").click()
            get("#source-list button").last.click()
            expect(get("#source-list button")).to_have_count(1)
            get("#close-sources").click()
            page.reload()
            expect(get("#editor")).to_have_value("first")
            expect(get("#source-filter option")).to_have_count(2)
            self.assertEqual(
                next(sample.second.glob("*.note.md")).read_text(), "second"
            )
            self.assertFalse(errors, errors)
            browser.close()
