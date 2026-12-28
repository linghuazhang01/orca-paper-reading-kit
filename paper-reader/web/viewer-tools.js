// Keep the stylesheet relative to this module, including deployments under /web/.
const sheet = document.createElement("link");
sheet.rel = "stylesheet";
sheet.href = new URL("./viewer.css", import.meta.url);
document.head.append(sheet);

const icons = {
  prev: "M6 15l6-6 6 6",
  next: "M6 9l6 6 6-6",
  minus: "M5 12h14",
  plus: "M5 12h14M12 5v14",
  find: "M17 17l4 4M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 1 1 15 0",
  close: "M6 6l12 12M6 18L18 6",
};

function button(name, title, label = "") {
  const icon = label || `<svg width="16" height="16" viewBox="0 0 24 24" fill="none"
    stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"
    aria-hidden="true"><path d="${icons[name]}"/></svg>`;
  return `<button type="button" data-action="${name}" title="${title}"
    aria-label="${title}">${icon}</button>`;
}

// PDF.js splits lines into runs. Map matches back to DOM ranges without editing
// those runs, so selecting or copying text is unaffected by highlights.
function matches(layer, term) {
  const chars = [];
  let text = "";
  for (const span of layer.querySelectorAll("span")) {
    const node = span.firstChild;
    if (node?.nodeType !== Node.TEXT_NODE) continue;
    for (let i = 0; i < node.length; i++) {
      const char = node.data[i];
      if (/\s/.test(char)) continue;
      const lower = char.toLowerCase();
      text += lower;
      for (let k = 0; k < lower.length; k++) chars.push({ node, i });
    }
  }
  const ranges = [];
  for (let i = text.indexOf(term); i >= 0; i = text.indexOf(term, i + term.length)) {
    const start = chars[i];
    const end = chars[i + term.length - 1];
    const range = new Range();
    range.setStart(start.node, start.i);
    range.setEnd(end.node, end.i + 1);
    ranges.push(range);
  }
  return ranges;
}

export function makeTools(root, jump, zoom) {
  root.innerHTML = `
    <div class="pv-bar" role="group" aria-label="PDF 阅读工具">
      <div>
        ${button("prev", "上一页")}
        <input aria-label="页码" inputmode="numeric" maxlength="6" autocomplete="off">
        <span class="pv-count"></span>
        ${button("next", "下一页")}
      </div>
      <div>
        ${button("minus", "缩小")}
        <span class="pv-scale"></span>
        ${button("plus", "放大")}
        ${button("fit", "适合宽度", "适宽")}
        ${button("find", "页内查找")}
      </div>
    </div>
    <div class="pv-search" hidden>
      <input type="search" placeholder="在本页查找" aria-label="在本页查找" autocomplete="off">
      <output></output>
      ${button("prev", "上一个匹配")}
      ${button("next", "下一个匹配")}
      ${button("close", "关闭查找")}
    </div>
    <div class="pv-scroll" tabindex="0" role="region" aria-label="PDF 正文"></div>
    <div class="pv-status" role="status"></div>`;
  const bar = root.querySelector(".pv-bar");
  const number = bar.querySelector("input");
  const search = root.querySelector(".pv-search");
  const input = search.querySelector("input");
  const count = search.querySelector("output");
  const scroll = root.querySelector(".pv-scroll");
  const status = root.querySelector(".pv-status");
  const control = name => bar.querySelector(`[data-action="${name}"]`);
  let page = 0;
  let layer;
  let hits = [];
  let current = 0;
  const marks = document.createElement("div");
  marks.className = "pv-marks";

  function paint(reveal) {
    marks.replaceChildren();
    for (const button of search.querySelectorAll("button:not([data-action=close])")) {
      button.disabled = !hits.length;
    }
    if (!hits.length) return;
    count.textContent = `${current + 1} / ${hits.length}`;
    const box = marks.getBoundingClientRect();
    let active;
    hits.forEach((range, index) => {
      for (const rect of range.getClientRects()) {
        if (!rect.width || !rect.height) continue;
        const mark = document.createElement("i");
        Object.assign(mark.style, {
          left: `${rect.left - box.left}px`, top: `${rect.top - box.top}px`,
          width: `${rect.width}px`, height: `${rect.height}px`,
        });
        if (index === current) {
          mark.className = "pv-active";
          active ??= mark;
        }
        marks.append(mark);
      }
    });
    if (active && reveal) {
      const hit = active.getBoundingClientRect();
      const frame = scroll.getBoundingClientRect();
      const left = hit.left < frame.left || hit.right > frame.right
        ? hit.left - frame.left - 12 : 0;
      const top = hit.top < frame.top || hit.bottom > frame.bottom
        ? hit.top - frame.top - Math.min(60, frame.height / 8) : 0;
      scroll.scrollBy(left, top);
    }
  }

  function refresh(target, reveal = false) {
    layer = target;
    marks.remove();
    current = 0;
    const term = search.hidden ? "" : input.value.toLowerCase().replace(/\s/g, "");
    hits = term && layer ? matches(layer, term) : [];
    count.textContent = term ? (layer ? "未找到" : "…") : "";
    if (hits.length) layer.parentElement.append(marks);
    paint(reveal);
  }

  function toggle(show) {
    search.hidden = !show;
    control("find").setAttribute("aria-expanded", String(show));
    if (show) input.select();
    else input.value = "";
    refresh(layer);
  }

  function move(step) {
    if (!hits.length) return;
    current = (current + step + hits.length) % hits.length;
    paint(true);
  }

  function update(next, total, scale, fit) {
    page = next;
    bar.hidden = !page;
    number.value = String(page);
    bar.querySelector(".pv-count").textContent = "/ " + total;
    bar.querySelector(".pv-scale").textContent = Math.round(scale * 100) + "%";
    control("prev").disabled = page <= 1;
    control("next").disabled = page >= total;
    control("fit").setAttribute("aria-pressed", String(fit));
  }

  number.onfocus = () => number.select();
  number.onblur = () => {
    const value = Number(number.value);
    if (Number.isInteger(value) && value > 0 && value !== page) jump(value);
    number.value = String(page);
  };
  number.onkeydown = event => {
    if (event.key === "Escape") number.value = String(page);
    if (["Escape", "Enter"].includes(event.key)) number.blur();
  };
  input.oninput = () => refresh(layer, true);
  input.onkeydown = event => {
    if (event.key === "Enter" && !event.isComposing) move(event.shiftKey ? -1 : 1);
    if (event.key === "Escape") toggle(false);
  };
  bar.onclick = event => {
    const action = event.target.closest("button")?.dataset.action;
    if (action === "find") toggle(search.hidden);
    if (action === "prev") jump(page - 1);
    if (action === "next") jump(page + 1);
    if (action === "plus") zoom(1.2);
    if (action === "minus") zoom(1 / 1.2);
    if (action === "fit") zoom(0);
  };
  search.onclick = event => {
    const action = event.target.closest("button")?.dataset.action;
    if (action === "close") toggle(false);
    if (action === "prev") move(-1);
    if (action === "next") move(1);
  };
  root.onkeydown = event => {
    if (page && (event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "f") {
      event.preventDefault();
      toggle(true);
    }
  };
  function reset() {
    refresh(null);
    toggle(false);
    update(0, 0, 1, true);
    scroll.replaceChildren();
    status.textContent = "";
  }
  reset();
  return { scroll, status, update, refresh, reset };
}
