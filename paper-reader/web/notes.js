import {$, action, api, base, element} from './common.js';
import {markdown} from './markdown.js';

const editor = $('editor');
const records = new Map();
let active;
const tabId = crypto.randomUUID();

function keyPrefix(note) {
  return 'reader:draft:' + encodeURIComponent(note.paper.id) + '/';
}

// Each tab owns a different recovery record, even when a tab is duplicated.
function backup(note) {
  const key = keyPrefix(note) + tabId;
  try {
    if (note.dirty) localStorage.setItem(key, JSON.stringify({
      text: note.text, version: note.version, time: Date.now(),
    }));
    else {
      localStorage.removeItem(key);
      const draft = note.recovered;
      if (draft && draft.text === note.text) {
        const stored = JSON.parse(localStorage.getItem(draft.key));
        if (stored?.time === draft.time && stored.text === draft.text) localStorage.removeItem(draft.key);
        note.drafts = note.drafts.filter(item => item !== draft);
      }
      note.recovered = null;
    }
    note.volatile = false;
  } catch {
    note.volatile = note.dirty;
  }
}

function findDrafts(note) {
  try {
    const prefix = keyPrefix(note);
    return Object.keys(localStorage)
      .filter(key => key.startsWith(prefix) && key !== prefix + tabId)
      .map(key => ({...JSON.parse(localStorage.getItem(key)), key}))
      .filter(item => typeof item.text === 'string' && item.text !== note.text)
      .sort((a, b) => b.time - a.time);
  } catch {
    return [];
  }
}

function showWarnings(note) {
  const problem = $('problem');
  const expanded = problem.dataset.paper === note.paper.id && problem.querySelector('details')?.open;
  const scrollTop = expanded ? problem.scrollTop : 0;
  problem.dataset.paper = note.paper.id;
  problem.replaceChildren();
  if (note.error) {
    problem.append(element('div', note.error),
      action(note.ready ? '重试保存' : '重新加载', () => note.ready ? save(note) : load(note)));
  }
  if (note.conflict) {
    problem.append(element('div', '笔记版本冲突，已暂停自动保存。请对照磁盘内容后选择。'));
    if (note.disk) {
      const details = element('details');
      details.open = Boolean(expanded);
      details.append(element('summary', '查看磁盘版本'), element('pre', note.disk.text || '（空笔记）'));
      problem.append(details,
        action('保存编辑区版本', () => resolve(note, true)),
        action('使用磁盘版本', () => resolve(note, false)));
    } else if (!note.checking) {
      problem.append(element('div', note.checkError), action('重新读取磁盘', () => compare(note)));
    }
  }
  if (note.volatile) problem.append(element('div', '浏览器无法备份草稿，请在关闭前保存。'));
  if (!note.dirty && note.drafts?.length) {
    const draft = note.drafts[0];
    problem.append(element('div', '发现本机草稿 · ' + new Date(draft.time).toLocaleString()),
      action('对照草稿', () => {
        note.recovered = draft;
        note.disk = {text: note.text, version: note.version};
        note.conflict = true;
        editor.value = draft.text;
        edit(note, draft.text);
        preview(false);
      }), action('忽略', () => {
        note.drafts.shift();
        render(note);
      }));
  }
  problem.hidden = !problem.childElementCount;
  if (expanded) problem.scrollTop = scrollTop;
}

export function firstProblem() {
  return [...records.values()].find(note => note.dirty && (note.conflict || note.error))?.paper;
}

function render(note) {
  const issue = firstProblem();
  $('unsaved').hidden = !issue;
  if (issue) {
    $('unsaved').textContent = '未保存';
    $('unsaved').title = '查看未保存的笔记 · ' + issue.title;
  }
  if (note !== active) return;
  editor.disabled = !note.ready;
  $('save').disabled = !note.dirty || note.saving || note.conflict;
  $('length').textContent = note.ready ? note.text.length + ' 字符' : '';
  $('status').textContent = note.error ? (note.ready ? '保存失败' : '读取失败')
    : note.conflict ? '待解决冲突' : !note.ready ? '读取中…'
    : note.saving ? '正在保存…' : note.dirty ? '待保存' : '已保存';
  $('status').classList.toggle('warning', Boolean(note.error || note.conflict));
  showWarnings(note);
  if (editor.hidden) markdown($('render'), note.text || '还没有笔记');
}

async function read(note) {
  const disk = await api(base(note.paper) + '/note', 'GET', undefined, {signal: AbortSignal.timeout(20000)});
  if (typeof disk.text !== 'string' || typeof disk.version !== 'string') throw new Error('笔记格式错误');
  return disk;
}

async function load(note) {
  const token = Symbol();
  note.loadToken = token;
  note.ready = false;
  note.error = '';
  render(note);
  try {
    const disk = await read(note);
    if (note.loadToken !== token) return;
    Object.assign(note, disk, {ready: true});
    note.drafts = findDrafts(note);
    if (active === note) editor.value = note.text;
  } catch (error) {
    if (note.loadToken === token) note.error = '读取失败 · ' + error.message;
  }
  render(note);
}

async function compare(note) {
  note.checking = true;
  note.disk = null;
  render(note);
  try {
    note.disk = await read(note);
    if (note.disk.text === note.text) {
      note.version = note.disk.version;
      note.conflict = note.dirty = false;
      backup(note);
    }
  } catch (error) {
    note.checkError = error.message;
  }
  note.checking = false;
  render(note);
}

function resolve(note, mine) {
  if (!confirm(mine ? '用当前编辑区内容覆盖已读取的磁盘版本？' : '放弃编辑区修改并载入磁盘版本？')) return;
  note.version = note.disk.version;
  note.conflict = false;
  if (mine) save(note);
  else {
    note.dirty = false;
    editor.value = note.text = note.disk.text;
    backup(note);
    render(note);
  }
}

async function save(note, closing = false) {
  if (!note?.ready || !note.dirty || note.saving || note.conflict) return;
  clearTimeout(note.timer);
  note.error = '';
  note.saving = true;
  render(note);
  const {text, version} = note;
  try {
    const body = {text, version};
    const data = await api(base(note.paper) + '/note', 'PUT', body, {
      keepalive: closing && new Blob([JSON.stringify(body)]).size < 60000,
      signal: AbortSignal.timeout(30000),
    });
    if (typeof data.version !== 'string' || data.text !== text) throw new Error('服务未确认保存内容');
    note.version = data.version;
    note.dirty = note.text !== text;
    backup(note);
  } catch (error) {
    clearTimeout(note.timer);
    if (error.status === 409) {
      note.conflict = true;
      void compare(note);
    } else note.error = '草稿尚未保存 · ' + error.message;
  } finally {
    note.saving = false;
    render(note);
    if (note.dirty && !note.error && !note.conflict) void save(note, closing);
  }
}

function edit(note, text) {
  note.text = text;
  note.dirty = true;
  backup(note);
  clearTimeout(note.timer);
  if (!note.conflict && !note.error) note.timer = setTimeout(() => save(note), 900);
  render(note);
}

function preview(on) {
  editor.hidden = on;
  $('render').hidden = !on;
  $('edit').setAttribute('aria-pressed', !on);
  $('preview').setAttribute('aria-pressed', on);
  if (active) render(active);
}

export function notesBusy(source) {
  return [...records.values()].some(note =>
    (!source || note.paper.source === source) && (note.dirty || note.saving));
}

export function closeNote() {
  active = null;
  editor.disabled = $('save').disabled = true;
  editor.value = $('length').textContent = $('render').textContent = '';
  $('status').textContent = '等待打开论文';
  $('problem').hidden = true;
}

export function openNote(paper) {
  editor.placeholder = '写下阅读笔记…\n\n' +
    (paper.files.length > 1 ? '精读与原文共用 Markdown 笔记。' : '保存到 ' + (paper.note || 'note.md'));
  $('status').title = paper.note || 'note.md';
  if (active?.paper === paper) return;
  if (active?.dirty && !active.error) void save(active);
  active = records.get(paper.id) ?? {paper, text: '', dirty: false};
  active.paper = paper;
  records.set(paper.id, active);
  editor.value = active.text;
  editor.scrollTop = 0;
  preview(false);
  if (!active.dirty) void load(active);
}

export function insert(paper, text) {
  if (active?.paper !== paper || !active.ready) return false;
  preview(false);
  editor.value = active.text + (active.text ? '\n\n' : '') + text + '\n';
  edit(active, editor.value);
  return true;
}

editor.oninput = () => edit(active, editor.value);
$('preview').onclick = () => preview(true);
$('edit').onclick = () => preview(false);
$('save').onclick = () => save(active);
window.addEventListener('keydown', event => {
  if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 's') {
    event.preventDefault();
    void save(active);
  }
});
function flush() {
  for (const note of records.values()) {
    if (note.dirty && !note.error) void save(note, true);
  }
}
window.addEventListener('pagehide', flush);
document.addEventListener('visibilitychange', () => {
  if (document.hidden) flush();
});
window.addEventListener('beforeunload', event => {
  if ([...records.values()].some(note => note.dirty)) {
    flush();
    event.preventDefault();
    event.returnValue = true;
  }
});
