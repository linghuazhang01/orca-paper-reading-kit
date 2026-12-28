export const $ = id => document.getElementById(id);
export const base = paper => '/api/papers/' + encodeURIComponent(paper.id);
export const label = file => file === 'report.pdf' ? '精读' : file === 'source.pdf' ? '原文' : file;

export function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

export function action(title, fn) {
  const button = element('button', title, 'action');
  button.type = 'button';
  button.onclick = fn;
  return button;
}

export async function api(url, method = 'GET', body, options = {}) {
  const response = await fetch(url, {
    cache: 'no-store', method,
    headers: body ? {'Content-Type': 'application/json', 'X-Reader': '1'} : {},
    body: JSON.stringify(body), ...options,
  });
  const data = await response.json().catch(() => null);
  if (!response.ok || !data) {
    const err = new Error(data?.error || '服务响应异常 (' + response.status + ')');
    err.status = response.status;
    throw err;
  }
  return data;
}

const paths = {
  left: 'M4 4h16v16H4z M10 4v16 M6.5 8h1 M6.5 11h1',
  right: 'M4 4h16v16H4z M14 4v16 M16.5 8h1 M16.5 11h1',
  search: 'M17 10.5a6.5 6.5 0 1 1-13 0 6.5 6.5 0 1 1 13 0 M15.5 15.5 21 21',
  note: 'M13 5H5v15h15v-8 M9 15l1-4 9-9 3 3-9 9z M17 4l3 3',
  chat: 'M4 17V5q0-1 2-1h12q2 0 2 2v10q0 2-2 2H9l-5 3z M8 9h8 M8 13h5',
  save: 'M4 4h13l3 3v13H4z M8 4v6h8V4 M8 20v-6h8v6',
  page: 'M6 3h8l5 5v13H6z M14 3v6h5 M9 13h7 M9 16h4',
};
export function icons() {
  const ns = 'http://www.w3.org/2000/svg';
  for (const item of document.querySelectorAll('[data-icon]')) {
    const icon = document.createElementNS(ns, 'svg');
    const path = document.createElementNS(ns, 'path');
    icon.setAttribute('viewBox', '0 0 24 24');
    icon.setAttribute('aria-hidden', 'true');
    path.setAttribute('d', paths[item.dataset.icon]);
    icon.append(path);
    item.prepend(icon);
  }
}
