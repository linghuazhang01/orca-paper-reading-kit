"""Run python3 -B -m unittest discover -s tests -p ui_smoke.py with Playwright + Chrome."""

import unittest
from copy import deepcopy
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import Route, expect, sync_playwright

WEB = Path(__file__).resolve().parents[1] / "web"
A, B = "2612.30014", "2612.00001"
PAPERS = [
    {"id": B, "title": "Second paper", "files": ["source.pdf"]},
    {"id": A, "title": "First paper", "files": ["source.pdf", "report.pdf"]},
]
MODELS = {
    "defaults": {"model": "gpt-6.3-astra", "effort": "high", "fast": True},
    "models": [
        {
            "id": "gpt-6.3-astra",
            "label": "GPT-6.3 Astra",
            "provider": "OpenAI",
            "efforts": ["low", "medium", "high", "xhigh"],
            "fast": True,
            "available": True,
            "reason": "",
        },
        {
            "id": "small",
            "label": "Small",
            "provider": "OpenAI",
            "efforts": ["low", "medium"],
            "fast": False,
            "available": True,
            "reason": "",
        },
        {
            "id": "alternate",
            "label": "Alternate",
            "provider": "Other",
            "efforts": [],
            "fast": False,
            "available": True,
            "reason": "",
        },
        {
            "id": "missing",
            "label": "Offline",
            "provider": "Other",
            "efforts": [],
            "fast": False,
            "available": False,
            "reason": "缺少配置",
        },
    ],
}
VIEWER = """
export function createViewer(node, hooks) {
  let page = 1, selection = '';
  return {
    async open(url, opts) {
      node.dataset.url = url;
      window.jump = n => {
        node.textContent = String(page = n);
        hooks.onPageChange(page, 12);
      };
      window.selectText = text => hooks.onSelection(selection = text);
      window.jump(opts.page);
    },
    async getContext() { return {page, selection, pageText: 'page ' + page}; },
    destroy() {}
  };
}
"""


class BrowserTests(unittest.TestCase):
    def setUp(self) -> None:
        pw = sync_playwright().start()
        self.addCleanup(pw.stop)
        browser = pw.chromium.launch(channel="chrome")
        self.addCleanup(browser.close)
        self.page = browser.new_page(viewport={"width": 1340, "height": 800})
        self.page.set_default_timeout(3500)
        self.errors: list[str] = []
        self.page.on("pageerror", lambda err: self.errors.append(str(err)))
        self.notes = {ident: {"text": ident, "version": "1"} for ident in (A, B)}
        self.requests: list[dict] = []
        self.writes: list[dict] = []
        self.hold = ""
        self.held: list[Route] = []
        self.failure = False
        self.models = deepcopy(MODELS)
        self.model_status = 200
        self.page.route("**/*", self.route)
        self.page.goto("http://localhost/")
        self.editor = self.page.locator("#editor")
        expect(self.editor).to_have_value(A)

    def tearDown(self) -> None:
        self.assertFalse(self.errors)

    def route(self, route: Route) -> None:
        request = route.request
        path = urlsplit(request.url).path
        if path == "/viewer.js":
            route.fulfill(body=VIEWER, content_type="text/javascript")
        elif path == "/api/papers":
            route.fulfill(json={"papers": PAPERS})
        elif path == "/api/models":
            route.fulfill(status=self.model_status, json=self.models)
        elif not path.startswith("/api/"):
            route.fulfill(path=WEB / (path[1:] or "index.html"))
        elif request.method == self.hold:
            self.held.append(route)
        else:
            self.respond(route)

    def respond(self, route: Route) -> None:
        request = route.request
        paper = request.url.split("/")[-2]
        if request.method == "GET":
            route.fulfill(json=self.notes[paper])
            return
        self.assertEqual(request.headers.get("x-reader"), "1")
        body = request.post_data_json
        if request.method == "POST":
            self.requests.append(body)
            if self.failure:
                route.fulfill(status=502, json={"error": "ask error"})
            else:
                route.fulfill(json={"answer": "**结果** <img src=x onerror=alert(1)>"})
            return
        self.writes.append(body)
        if self.failure:
            route.fulfill(status=500, json={"error": "disk error"})
        elif body["version"] != self.notes[paper]["version"]:
            route.fulfill(status=409, json={"error": "conflict"})
        else:
            self.notes[paper] = {
                "text": body["text"],
                "version": str(int(body["version"]) + 1),
            }
            route.fulfill(json=self.notes[paper])

    def switch(self, ident: str) -> None:
        self.page.click(f'#papers [data-id="{ident}"]')

    def release(self) -> None:
        self.hold = ""
        self.assertEqual(len(self.held), 1)
        self.respond(self.held.pop())

    def ask(self, question: str) -> dict:
        self.page.fill("#question", question)
        self.page.click("#send")
        expect(self.page.locator("#messages .thinking")).to_have_count(0)
        self.assertEqual(self.requests[-1]["question"], question)
        return self.requests[-1]

    def test_model_controls_and_history(self) -> None:
        p = self.page
        p.click("#tab-chat")
        expect(p.locator("#model")).to_have_value("gpt-6.3-astra")
        expect(p.locator("#effort")).to_have_value("high")
        expect(p.locator("#fast")).to_be_checked()
        expect(p.locator("#model option[value=missing]")).to_be_disabled()
        expect(p.locator("#model option[value=missing]")).to_contain_text("缺少配置")
        expect(p.locator("#destination")).to_contain_text("OpenAI")
        first = self.ask("first")
        self.assertEqual({k: first[k] for k in MODELS["defaults"]}, MODELS["defaults"])
        p.select_option("#model", "small")
        expect(p.locator("#fast")).to_be_disabled()
        expect(p.locator("#effort option")).to_have_text(["low", "medium"])
        p.select_option("#effort", "medium")
        second = self.ask("follow up")
        self.assertEqual(second["history"][0]["content"], "first")
        self.assertEqual(second["effort"], "medium")
        self.assertFalse(second["fast"])
        p.select_option("#model", "alternate")
        expect(p.locator("#destination")).to_have_text("发往 Other · 不附历史")
        expect(p.locator("#effort")).to_be_disabled()
        expect(p.locator("#fast")).not_to_be_checked()
        other = self.ask("other")
        self.assertEqual(other["history"], [])
        self.assertEqual(other["model"], "alternate")
        self.assertEqual(other["effort"], "")
        self.assertFalse(other["fast"])
        p.select_option("#model", "gpt-6.3-astra")
        self.assertEqual(self.ask("back")["history"], [])

    def test_model_storage_and_capability_change(self) -> None:
        p = self.page
        p.click("#tab-chat")
        p.select_option("#model", "alternate")
        self.switch(B)
        expect(p.locator("#model")).to_have_value("alternate")
        p.reload()
        p.click("#tab-chat")
        expect(p.locator("#model")).to_have_value("alternate")
        p.select_option("#model", "gpt-6.3-astra")
        p.select_option("#effort", "xhigh")
        p.uncheck("#fast")
        p.reload()
        p.click("#tab-chat")
        expect(p.locator("#effort")).to_have_value("xhigh")
        expect(p.locator("#fast")).not_to_be_checked()
        self.models["models"][0].update(available=False, reason="模型暂时离线")
        p.reload()
        p.click("#tab-chat")
        p.fill("#question", "test")
        expect(p.locator("#model-status")).to_contain_text("模型暂时离线")
        expect(p.locator("#send")).to_be_disabled()
        p.select_option("#model", "small")
        expect(p.locator("#send")).to_be_enabled()
        p.set_viewport_size({"width": 320, "height": 568})
        p.click("#toggle-desk")
        expect(p.locator("#send")).to_be_in_viewport()
        self.assertTrue(
            p.locator("#ask").evaluate("el => el.scrollWidth <= el.clientWidth")
        )
        self.assertFalse(self.requests or self.writes)

    def test_legacy_service(self) -> None:
        self.model_status = 404
        p = self.page
        p.reload()
        p.click("#tab-chat")
        expect(p.locator("#model-status")).to_contain_text("新版服务")
        expect(p.locator("#model-controls")).to_be_hidden()
        self.assertFalse(self.ask("legacy").keys() & MODELS["defaults"].keys())
        self.assertEqual(len(self.ask("follow up")["history"]), 2)

    def test_model_error_and_pending_switch(self) -> None:
        self.model_status = 503
        p = self.page
        p.reload()
        p.click("#tab-chat")
        p.fill("#question", "pending")
        expect(p.locator("#model-status")).to_contain_text("无法读取模型列表")
        expect(p.locator("#send")).to_be_disabled()
        self.model_status = 200
        p.locator("#model-status button").click()
        self.hold = "POST"
        with p.expect_request("**/ask"):
            p.click("#send")
        p.select_option("#model", "alternate")
        expect(p.locator("#messages")).to_contain_text("OpenAI")
        expect(p.locator("#destination")).to_contain_text("Other")
        self.release()
        expect(p.locator("#messages strong")).to_have_text("结果")
        self.assertEqual(self.requests[0]["model"], "gpt-6.3-astra")
        self.assertEqual(self.ask("new provider")["history"], [])

    def test_library_and_position(self) -> None:
        p = self.page
        viewer = p.locator("#viewer")
        expect(viewer).to_have_attribute("data-url", f"/api/papers/{A}/pdf/report.pdf")
        p.evaluate("jump(4)")
        p.click('[data-file="source.pdf"]')
        expect(viewer).to_have_text("1")
        p.evaluate("jump(7)")
        p.click('[data-file="report.pdf"]')
        expect(viewer).to_have_text("4")
        p.reload()
        expect(viewer).to_have_text("4")
        p.click('[data-file="source.pdf"]')
        expect(viewer).to_have_text("7")
        p.click("#toggle-library")
        expect(p.locator("#library")).to_be_hidden()
        p.set_viewport_size({"width": 375, "height": 650})
        p.click("#toggle-library")
        p.fill("#query", "second")
        expect(p.locator("#papers button")).to_have_count(1)
        self.switch(B)
        expect(p.locator("#library")).to_be_hidden()
        expect(p.locator('[data-file="report.pdf"]')).to_be_disabled()
        p.click("#toggle-desk")
        expect(self.editor).to_be_visible()
        self.assertTrue(p.evaluate("document.body.scrollWidth <= innerWidth"))
        self.assertFalse(self.requests or self.writes)

    def test_serialized_writes_late_load(self) -> None:
        self.hold = "PUT"
        self.editor.fill("first")
        with self.page.expect_request(lambda req: req.method == "PUT"):
            self.editor.press("Meta+s")
        self.editor.fill("second")
        self.switch(B)
        expect(self.editor).to_have_value(B)
        with self.page.expect_response(
            lambda r: (
                r.request.method == "PUT"
                and r.request.post_data_json["text"] == "second"
            )
        ):
            self.release()
        expect(self.editor).to_have_value(B)
        self.assertEqual([item["version"] for item in self.writes], ["1", "2"])
        self.assertEqual(self.notes[A]["text"], "second")
        self.hold = "GET"
        with self.page.expect_request(f"**/{A}/note"):
            self.switch(A)
        self.hold = ""
        self.switch(B)
        expect(self.editor).to_be_enabled()
        self.release()
        expect(self.editor).to_have_value(B)

    def test_conflict_and_draft(self) -> None:
        p = self.page
        self.notes[A] = {"text": "external", "version": "8"}
        self.editor.fill("# draft")
        p.click("#save")
        expect(p.locator("#problem")).to_contain_text("external")
        expect(self.editor).to_have_value("# draft")
        p.on("dialog", lambda dialog: dialog.accept())
        p.get_by_text("保存编辑区版本").click()
        expect(p.locator("#status")).to_have_text("已保存")
        self.assertEqual(self.writes[-1]["version"], "8")
        self.failure = True
        self.editor.fill("unsaved")
        expect(p.locator("#status")).to_have_text("保存失败")
        self.switch(B)
        expect(self.editor).to_have_value(B)
        p.click("#unsaved")
        expect(self.editor).to_have_value("unsaved")
        p.reload()
        p.get_by_text("对照草稿").click()
        expect(self.editor).to_have_value("unsaved")
        self.assertEqual(self.notes[A]["text"], "# draft")

        self.failure = False
        p.get_by_text("保存编辑区版本").click()
        expect(p.locator("#status")).to_have_text("已保存")
        expect(p.locator("#problem")).to_be_hidden()
        self.assertEqual(self.notes[A]["text"], "unsaved")

    def test_background_error_and_retry(self) -> None:
        self.hold = "PUT"
        self.failure = True
        self.editor.fill("pending")
        with self.page.expect_request(lambda req: req.method == "PUT"):
            self.switch(B)
        self.release()
        expect(self.editor).to_have_value(B)
        self.page.click("#unsaved")
        expect(self.editor).to_have_value("pending")
        self.failure = False
        self.page.get_by_text("重试保存").click()
        expect(self.page.locator("#status")).to_have_text("已保存")
        self.assertEqual(self.notes[B]["text"], B)
        self.assertEqual(self.notes[A]["text"], "pending")

    def test_question_context_retry_and_insert(self) -> None:
        p = self.page
        p.evaluate("jump(6); selectText('selected')")
        p.click("#tab-chat")
        expect(p.locator("#context")).to_contain_text("selected")
        self.assertFalse(self.requests)
        self.failure = True
        p.fill("#question", "why?")
        p.click("#send")
        expect(p.locator("#messages")).to_contain_text("ask error")
        self.failure = False
        p.select_option("#model", "alternate")
        expect(p.get_by_text("按原上下文重试")).to_be_hidden()
        p.select_option("#model", "gpt-6.3-astra")
        p.evaluate("jump(7)")
        p.get_by_text("按原上下文重试").click()
        expect(p.locator("#messages strong")).to_have_text("结果")
        self.assertEqual(self.requests[0], self.requests[1])
        self.assertEqual(self.requests[0]["pageText"], "page 6")
        self.assertEqual(self.requests[0]["selection"], "selected")
        p.fill("#question", "more")
        self.hold = "POST"
        with p.expect_request("**/ask"):
            p.click("#send")
        self.switch(B)
        self.release()
        expect(p.locator("#messages")).not_to_contain_text("结果")
        self.switch(A)
        expect(p.locator("#messages strong")).to_have_count(2)
        self.assertEqual(len(self.requests[-1]["history"]), 2)
        p.get_by_text("插入笔记").last.click()
        p.click("#preview")
        expect(p.locator("#render strong")).to_have_text("结果")
        expect(p.locator("img")).to_have_count(0)
        expect(p.locator("#status")).to_have_text("已保存")
        self.assertEqual(self.notes[B]["text"], B)
