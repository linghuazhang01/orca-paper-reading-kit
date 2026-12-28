import { getDocument, GlobalWorkerOptions, TextLayer } from "./vendor/pdfjs/pdf.min.mjs";
import { makeTools } from "./viewer-tools.js";

const asset = path => new URL("./vendor/pdfjs/" + path, import.meta.url).href;
GlobalWorkerOptions.workerSrc = asset("pdf.worker.min.mjs");
const MAX_PIXELS = 6_000_000;
const CSS_UNITS = 96 / 72;
const clamp = (x, min, max) => Math.max(min, Math.min(max, x));

function extract(content) {
  return content.items.map(item => (item.str || "") + (item.hasEOL ? "\n" : "")).join("").trim();
}

export function createViewer(container, { onPageChange, onSelection, onError } = {}) {
  const root = document.createElement("div");
  root.className = "pv-reader";
  container.append(root);
  const tools = makeTools(root, jump, zoom);
  const { scroll, status } = tools;
  const live = new Map();
  let pages = [];
  let task;
  let doc;
  let page = 0;
  let selection = "";
  let scale = 1;
  let fit = true;
  let width = 0;
  let frame;
  let disposed = false;

  function select(text) {
    if (selection === text) return;
    selection = text;
    onSelection?.(text);
  }

  function readSelection() {
    const range = document.getSelection();
    if (!range || range.isCollapsed || !scroll.contains(range.anchorNode) ||
        !scroll.contains(range.focusNode)) return;
    const anchor = range.getRangeAt(0).startContainer;
    const element = anchor.nodeType === Node.ELEMENT_NODE ? anchor : anchor.parentElement;
    const origin = element?.closest(".pv-page")?.dataset.page;
    if (origin && Number(origin) !== page) setCurrent(Number(origin));
    select(range.toString().trim());
  }

  // Retain the last PDF selection when focus moves into the question box.
  scroll.addEventListener("pointerdown", () => select(""));
  document.addEventListener("selectionchange", readSelection);

  function release(n) {
    const entry = live.get(n);
    if (!entry) return;
    live.delete(n);
    entry.paint?.cancel();
    entry.text?.cancel();
    if (entry.canvas) entry.canvas.width = entry.canvas.height = 0;
    pages[n - 1].el.replaceChildren();
    entry.pdfPage?.cleanup();
  }

  function clear() {
    cancelAnimationFrame(frame);
    for (const n of live.keys()) release(n);
    tools.reset();
    pages = [];
    doc = null;
    page = 0;
    select("");
    task?.destroy().catch(() => {});
    task = null;
  }

  function size(item) {
    const { el, base } = item;
    el.style.width = base.width * scale + "px";
    el.style.height = base.height * scale + "px";
    el.style.setProperty("--total-scale-factor", scale * base.userUnit);
  }

  function setCurrent(n) {
    const changed = page !== n;
    page = n;
    tools.update(n, pages.length, scale / CSS_UNITS, fit);
    if (changed) {
      select("");
      tools.refresh(live.get(n)?.layer);
      onPageChange?.(page, pages.length);
    }
  }

  function schedule() {
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(sync);
  }

  async function render(n, entry) {
    const active = () => live.get(n) === entry;
    const item = pages[n - 1];
    const { el } = item;
    try {
      const pdfPage = await doc.getPage(n);
      if (!active()) return;
      entry.pdfPage = pdfPage;
      const base = pdfPage.getViewport({ scale: 1 });
      if (base.width !== item.base.width || base.height !== item.base.height) {
        const anchor = pages[page - 1].el;
        const before = anchor.offsetTop;
        item.base = base;
        size(item);
        scroll.scrollTop += anchor.offsetTop - before;
        schedule();
      }
      const viewport = pdfPage.getViewport({ scale });
      const { width, height } = viewport;
      const ratio = Math.min(devicePixelRatio || 1, Math.sqrt(MAX_PIXELS / (width * height)),
        8192 / width, 8192 / height);
      const canvas = document.createElement("canvas");
      canvas.width = Math.max(1, Math.floor(width * ratio));
      canvas.height = Math.max(1, Math.floor(height * ratio));
      entry.canvas = canvas;
      entry.paint = pdfPage.render({
        canvas, viewport,
        transform: [canvas.width / width, 0, 0, canvas.height / height, 0, 0],
      });
      const [content] = await Promise.all([pdfPage.getTextContent(), entry.paint.promise]);
      if (!active()) return;
      el.replaceChildren(canvas);
      entry.pageText = extract(content);
      const layer = document.createElement("div");
      layer.className = "pv-text";
      el.append(layer);
      entry.text = new TextLayer({ textContentSource: content, container: layer, viewport });
      await entry.text.render();
      if (!active()) return;
      entry.layer = layer;
      if (page === n) tools.refresh(layer);
    } catch {
      if (!active()) return;
      const message = `第 ${n} 页${el.contains(entry.canvas) ? "文字加载失败" : "渲染失败"}`;
      if (!el.contains(entry.canvas)) el.textContent = message;
      onError?.(message);
    }
  }

  function ensure(n) {
    if (!live.has(n)) {
      const entry = {};
      live.set(n, entry);
      entry.ready = render(n, entry);
    }
    return live.get(n);
  }

  // Binary search uses measured offsets, even for mixed page formats.
  function at(y) {
    let lo = 1;
    let hi = pages.length;
    while (lo < hi) {
      const mid = Math.ceil((lo + hi) / 2);
      if (pages[mid - 1].el.offsetTop <= y) lo = mid;
      else hi = mid - 1;
    }
    return lo;
  }

  function sync() {
    if (!page || !scroll.clientHeight) return;
    const top = scroll.scrollTop;
    const bottom = top + scroll.clientHeight;
    const current = pages[page - 1].el;
    const fullyVisible = current.offsetTop >= top - 1 &&
      current.offsetTop + current.clientHeight <= bottom + 1;
    const atEnd = top > 0 && bottom >= scroll.scrollHeight - 1;
    const focus = top + Math.min(0.25 * scroll.clientHeight, current.clientHeight * 0.5);
    const n = fullyVisible ? page : atEnd ? pages.length : at(focus);
    if (n !== page) setCurrent(n);
    const start = Math.max(1, at(top) - 1);
    const end = Math.min(pages.length, at(bottom) + 1);
    for (const key of live.keys()) {
      if (key < start || key > end) release(key);
    }
    ensure(page);
    for (let i = start; i <= end; i++) ensure(i);
  }

  function jump(n) {
    if (!page) return;
    n = clamp(n, 1, pages.length);
    setCurrent(n);
    scroll.scrollTop = pages[n - 1].el.offsetTop - 12;
    schedule();
  }

  function fitted() {
    return Math.max(0.1, (Math.max(160, scroll.clientWidth) - 24) / pages[0].base.width);
  }

  function zoom(multiplier) {
    if (!page) return;
    const anchor = pages[page - 1].el;
    const offset = Math.max(-12, scroll.scrollTop - anchor.offsetTop) / scale;
    const center = (scroll.scrollLeft + scroll.clientWidth / 2 - anchor.offsetLeft) / scale;
    fit = !multiplier;
    scale = fit ? fitted() : clamp(scale * multiplier, 0.15, CSS_UNITS * 5);
    tools.refresh(null);
    for (const n of live.keys()) release(n);
    pages.forEach(size);
    setCurrent(page);
    scroll.scrollTop = anchor.offsetTop + offset * scale;
    scroll.scrollLeft = fit ? 0 : anchor.offsetLeft + center * scale - scroll.clientWidth / 2;
    schedule();
  }

  scroll.addEventListener("scroll", schedule, { passive: true });
  const resize = new ResizeObserver(() => {
    if (!scroll.clientWidth) return;
    if (page && width !== scroll.clientWidth && fit) zoom(0);
    width = scroll.clientWidth;
    schedule();
  });
  resize.observe(scroll);

  async function open(url, { page: initial = 1 } = {}) {
    if (disposed) throw new Error("阅读器已关闭");
    clear();
    status.textContent = "正在载入 PDF…";
    let loading;
    try {
      loading = task = getDocument({
        url, cMapUrl: asset("cmaps/"), cMapPacked: true,
        standardFontDataUrl: asset("standard_fonts/"), wasmUrl: asset("wasm/"),
        iccUrl: asset("iccs/"), isEvalSupported: false,
      });
      loading.onPassword = () => {
        if (task !== loading) return;
        clear();
        status.textContent = "暂不支持需要密码的 PDF";
        onError?.(status.textContent);
      };
      const pdf = await loading.promise;
      if (task !== loading) return;
      const first = await pdf.getPage(1);
      if (task !== loading) return;
      doc = pdf;
      const base = first.getViewport({ scale: 1 });
      status.textContent = "";
      const fragment = document.createDocumentFragment();
      pages = Array.from({ length: pdf.numPages }, (_, index) => {
        const el = document.createElement("div");
        el.className = "pv-page";
        el.dataset.page = String(index + 1);
        el.setAttribute("aria-label", `第 ${index + 1} 页`);
        fragment.append(el);
        return { el, base };
      });
      scroll.append(fragment);
      fit = true;
      width = scroll.clientWidth;
      scale = fitted();
      pages.forEach(size);
      scroll.scrollLeft = 0;
      setCurrent(clamp(Math.trunc(initial) || 1, 1, pages.length));
      jump(page);
      await ensure(page).ready;
    } catch {
      if (task !== loading) return;
      clear();
      status.textContent = "PDF 加载失败，请检查文件后重试";
      onError?.(status.textContent);
    }
  }

  async function getContext() {
    if (!page) return { page: 1, selection: "", pageText: "" };
    const source = doc;
    const n = page;
    const selected = selection;
    const entry = ensure(n);
    await entry.ready;
    if (source !== doc) throw new Error("文档已切换，请重新提问");
    return { page: n, selection: selected, pageText: entry.pageText || "" };
  }

  function destroy() {
    disposed = true;
    resize.disconnect();
    document.removeEventListener("selectionchange", readSelection);
    clear();
    root.remove();
  }

  return { open, getContext, destroy };
}
