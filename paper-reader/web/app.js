import {$, action, api, base, element, icons} from './common.js';
import {createViewer} from './viewer.js';
import {contextChanged, openChat, closeChat} from './chat.js';
import {openNote, firstProblem, closeNote} from './notes.js';
import {caption, initSources, matching, updateSources} from './sources.js';

const narrow = matchMedia('(max-width: 1030px)');
const files = [...document.querySelectorAll('[data-file]')];
const panelIds = ['library', 'desk'];
const positions = new Map();
let papers = [], current;

function syncPanels() {
  for (const id of panelIds) {
    const open = narrow.matches ? document.body.dataset.panel === id
      : !document.body.classList.contains('hide-' + id);
    $('toggle-' + id).setAttribute('aria-expanded', open);
    $(id).inert = !open;
  }
  $('reader').inert = narrow.matches && document.body.dataset.panel !== 'reader';
}

function panel(name) {
  document.body.dataset.panel = name;
  syncPanels();
}

for (const id of panelIds) {
  $('toggle-' + id).onclick = () => {
    if (narrow.matches) panel(document.body.dataset.panel === id ? 'reader' : id);
    else {
      document.body.classList.toggle('hide-' + id);
      syncPanels();
    }
  };
}
narrow.addEventListener('change', () => panel('reader'));
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && narrow.matches && !$('sources').open) panel('reader');
});

function showChat(on) {
  $('chat').hidden = !on;
  $('notes').hidden = on;
  $('tab-note').setAttribute('aria-pressed', !on);
  $('tab-chat').setAttribute('aria-pressed', on);
  if (on) $('messages').scrollTop = $('messages').scrollHeight;
}
$('tab-note').onclick = () => showChat(false);
$('tab-chat').onclick = () => showChat(true);

function preferred(paper) {
  if (paper === current?.paper && paper.files.includes(current.file)) return current.file;
  return paper.files.includes('report.pdf') ? 'report.pdf' : paper.files[0];
}

function address(paper, file) {
  return '/?' + new URLSearchParams({paper: paper.id, file});
}

function list() {
  const filtered = matching(papers);
  $('count').textContent = filtered.length + ' 篇';
  const rows = filtered.map(paper => {
    const item = element('div', undefined, 'paper-item');
    const row = element('button');
    row.title = paper.title + '\n' + caption(paper);
    row.dataset.id = paper.id;
    row.setAttribute('aria-current', paper === current?.paper);
    row.append(element('span', paper.title), element('small', caption(paper)));
    row.onclick = () => openPaper(paper);
    const link = element('a', '↗');
    link.href = address(paper, preferred(paper));
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    link.title = '在新标签页打开';
    link.setAttribute('aria-label', link.title + ' ' + paper.title);
    item.append(row, link);
    return item;
  });
  $('papers').replaceChildren(...rows);
  if (!rows.length) $('papers').append(element('p', papers.length ? '未找到匹配的论文' : '书库为空', 'muted'));
}

function syncDocument(paper, file) {
  $('title').textContent = paper.title;
  $('title').title = paper.title + '\n' + caption(paper);
  document.title = paper.title + ' · 论文书房';
  $('files').hidden = !files.some(btn => paper.files.includes(btn.dataset.file));
  for (const btn of files) {
    btn.disabled = !paper.files.includes(btn.dataset.file);
    btn.setAttribute('aria-pressed', file === btn.dataset.file);
  }
  for (const row of $('papers').querySelectorAll('button')) {
    row.setAttribute('aria-current', row.dataset.id === paper.id);
    if (row.dataset.id === paper.id) row.nextElementSibling.href = address(paper, file);
  }
  history.replaceState(null, '', address(paper, file));
}

function notice(message, retry) {
  $('notice').replaceChildren(element('span', message));
  if (retry) $('notice').append(action('重试', retry));
  $('notice').hidden = false;
}

async function openPaper(paper, file, force = false) {
  if (!$('sources').open) panel('reader');
  file ??= preferred(paper);
  if (!force && paper === current?.paper && file === current.file) return;
  const key = 'reader:page:' + paper.id + '/' + file;
  let page = positions.get(key);
  try { page ??= Number(localStorage.getItem(key)); } catch { /* Memory only. */ }
  if (!Number.isSafeInteger(page) || page < 1) page = 1;
  const old = current;
  const doc = {paper, file, page, selection: '', ready: false};
  current = doc;
  old?.viewer?.destroy();
  $('viewer').replaceChildren();
  $('notice').hidden = true;
  syncDocument(paper, file);
  openNote(paper);
  openChat(doc);
  function onError(message) {
    if (doc !== current) return;
    doc.failed = true;
    notice(message, () => openPaper(paper, file, true));
  }
  try {
    doc.viewer = createViewer($('viewer'), {
      onError,
      onPageChange(value) {
        if (doc !== current) return;
        doc.page = value;
        positions.set(key, value);
        try { localStorage.setItem(key, String(value)); } catch { /* Memory only. */ }
        contextChanged();
      },
      onSelection(text) {
        if (doc !== current) return;
        doc.selection = text;
        contextChanged();
      },
    });
    await doc.viewer.open(base(paper) + '/pdf/' + encodeURIComponent(file), {page});
    if (doc !== current || doc.failed) return;
    doc.ready = true;
    contextChanged();
  } catch (error) {
    onError(error.message);
  }
}

function catalog(data, initial = false) {
  updateSources(data.sources);
  const previous = new Map(papers.map(item => [item.id, item]));
  // Keep the same objects used by the active editor and pending answers.
  papers = data.papers.map(item => Object.assign(previous.get(item.id) ?? {}, item));
  list();
  const params = new URLSearchParams(location.search);
  const requested = initial || !current;
  const id = requested ? params.get('paper') : current.paper.id;
  const selected = papers.find(item => item.id === id);
  if (current && selected && selected.files.includes(current.file) && !current.failed) {
    syncDocument(selected, current.file);
    return;
  }
  const fallback = papers.find(item => item.id === '2612.30014') ?? papers[0];
  const missing = requested && id && !selected && id !== '2612.30014';
  const next = missing ? null : selected ?? fallback;
  if (next) {
    const file = selected?.files.includes(params.get('file')) ? params.get('file') : undefined;
    void openPaper(next, file, true);
    $('papers').querySelector('[aria-current=true]')?.scrollIntoView({block: 'nearest'});
    return;
  }
  current?.viewer?.destroy();
  current = undefined;
  closeNote();
  closeChat();
  $('viewer').replaceChildren();
  $('files').hidden = true;
  if (missing) {
    $('title').textContent = document.title = '论文不可用';
    notice('未找到链接中的论文。请检查书库来源，或从列表选择其他论文。', start);
    return;
  }
  $('title').textContent = document.title = '书库为空';
  history.replaceState(null, '', '/');
  notice(data.sources ? '请在书库的「管理来源」中添加文件夹。' : '未找到可阅读的 PDF', start);
  panel('library');
}

async function start() {
  $('notice').hidden = true;
  try {
    catalog(await api('/api/papers'), true);
  } catch (error) {
    $('title').textContent = '书库读取失败';
    notice(error.message, start);
  }
}
$('unsaved').onclick = () => {
  const paper = firstProblem();
  if (!paper) return;
  void openPaper(paper);
  showChat(false);
  document.body.classList.remove('hide-desk');
  panel('desk');
};
initSources(catalog, list);
icons();
syncPanels();
$('query').oninput = list;
for (const btn of files) btn.onclick = () => openPaper(current.paper, btn.dataset.file);
void start();
