"""Run with python3 tests/viewer_smoke.py [--duet] using PyMuPDF, Playwright and Chrome."""

import argparse
import mimetypes
from pathlib import Path
from urllib.parse import urlsplit

import fitz
from playwright.sync_api import Page, Route, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
ORIGIN = "http://localhost"
HTML = """
<!doctype html><meta charset="utf-8">
<style>body {margin:0} #host {width:750px;height:750px}</style>
<div id="host"></div><textarea></textarea>
<script type="module">
import { createViewer } from "./viewer.js";
window.events = [];
window.errors = [];
window.pdf = createViewer(document.querySelector("#host"), {
  onError: message => errors.push(message),
  onPageChange: (page, total) => events.push([page, total]),
  onSelection: text => window.selected = text,
});
</script>
"""


def sample() -> bytes:
    with fitz.open() as pdf:
        for index in range(15):
            page = pdf.new_page()
            page.insert_text((36, 72), f"Sample page {index + 1} sample")
            page.insert_text((36, 110), "论文阅读测试", fontname="china-s")
        return pdf.tobytes()


def serve(route: Route, documents: dict[str, bytes]) -> None:
    url = urlsplit(route.request.url)
    assert url.netloc == "localhost", route.request.url
    if url.path == "/":
        route.fulfill(body=HTML, content_type="text/html")
    elif url.path in documents:
        route.fulfill(body=documents[url.path], content_type="application/pdf")
    else:
        path = (WEB / url.path.lstrip("/")).resolve()
        assert path.is_relative_to(WEB) and path.is_file(), path
        mime = mimetypes.guess_type(path)[0] or "application/octet-stream"
        route.fulfill(path=path, content_type=mime)


def jump(page: Page, number: int) -> None:
    field = page.get_by_label("页码", exact=True)
    field.fill(str(number))
    field.press("Enter")
    page.locator(f'[data-page="{number}"] .pv-text span').first.wait_for()
    assert page.evaluate("events.at(-1)[0]") == number


def check_reader(page: Page) -> None:
    page.evaluate("pdf.open('/sample.pdf')")
    assert page.evaluate("events.at(-1)") == [1, 15]
    assert "论文阅读测试" in page.evaluate("pdf.getContext()")["pageText"].replace(" ", "")
    first = page.locator('[data-page="1"] canvas')
    assert first.evaluate("c => c.width >= c.clientWidth * 1.98")
    page.get_by_label("页内查找", exact=True).click()
    query = page.get_by_label("在本页查找")
    query.fill("sample")
    assert page.locator(".pv-search output").inner_text() == "1 / 2"
    query.press("Enter")
    assert page.locator(".pv-search output").inner_text() == "2 / 2"
    query.press("Escape")
    page.evaluate("""() => {
      const r = new Range();
      r.selectNodeContents(document.querySelector('.pv-text span'));
      getSelection().removeAllRanges(); getSelection().addRange(r);
    }""")
    page.wait_for_function("window.selected?.includes('Sample')")
    page.locator("textarea").fill("question")
    assert "Sample" in page.evaluate("pdf.getContext()")["selection"]
    jump(page, 15)
    assert page.evaluate("pdf.getContext()")["selection"] == ""
    assert page.locator("canvas").count() <= 4
    assert first.count() == 0
    page.get_by_label("放大", exact=True).click()
    page.wait_for_function("document.querySelector('.pv-scroll').scrollWidth > 800")
    page.evaluate("host.style.width='280px'")
    page.get_by_label("适合宽度").click()
    page.wait_for_function("""() => {
      const s = document.querySelector('.pv-scroll');
      const b = document.querySelector('.pv-bar');
      return s.scrollWidth <= s.clientWidth && b.scrollWidth <= b.clientWidth;
    }""")
    jump(page, 14)
    page.get_by_label("页内查找", exact=True).click()
    query.fill("sample")
    page.wait_for_function("document.querySelector('.pv-active')")
    assert page.evaluate("pdf.getContext()")["page"] == 14
    query.press("Escape")
    jump(page, 15)
    page.evaluate("host.style.width='750px'")
    page.evaluate("""Promise.all([pdf.open('/sample.pdf',{page:13}),
      pdf.open('/sample.pdf',{page:4})])""")
    assert "Sample page 4" in page.evaluate("pdf.getContext()")["pageText"]


def check_duet(page: Page) -> None:
    page.evaluate("pdf.open('/report.pdf')")
    assert page.evaluate("events.at(-1)") == [1, 83]
    assert "DuetHarness" in page.evaluate("pdf.getContext()")["pageText"]
    jump(page, 83)
    assert "fix_interaction_nav" in page.evaluate("pdf.getContext()")["pageText"]
    assert page.locator("canvas").count() <= 4
    page.evaluate("pdf.open('/source.pdf')")
    assert page.evaluate("events.at(-1)") == [1, 31]
    assert "DUETHARNESS" in page.evaluate("pdf.getContext()")["pageText"]
    assert page.locator('[data-page="83"]').count() == 0


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--duet", action="store_true")
    duet = parser.parse_args().duet
    documents = {"/sample.pdf": sample()}
    if duet:
        directory = ROOT.parent / "reports/deep-reads/2612.30014"
        for filename in ("report.pdf", "source.pdf"):
            documents["/" + filename] = (directory / filename).read_bytes()
    with sync_playwright() as runtime:
        browser = runtime.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(device_scale_factor=2)
        page.set_default_timeout(6000)
        problems = []
        page.on("pageerror", lambda error: problems.append(str(error)))
        page.route("**/*", lambda route: serve(route, documents))
        page.goto(ORIGIN)
        check_reader(page)
        assert any(worker.url.endswith('/pdf.worker.min.mjs') for worker in page.workers)
        if duet:
            check_duet(page)
        page.evaluate("pdf.destroy()")
        assert not page.locator(".pv-reader").count()
        assert not page.evaluate("errors"), page.evaluate("errors")
        assert not problems, problems
        browser.close()


if __name__ == "__main__":
    main()
