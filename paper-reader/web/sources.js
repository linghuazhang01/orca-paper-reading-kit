import {$, action, api, element} from './common.js';
import {notesBusy} from './notes.js';
import {chatBusy} from './chat.js';

const dialog = $('sources');
const filter = $('source-filter');
const status = $('source-status');
let sources = [], apply, busy = false;
const channel = typeof BroadcastChannel === 'function' && new BroadcastChannel('paper-reader-sources');

function hasWork(source) {
  return notesBusy(source) || chatBusy(source);
}

// Check responsive same-origin tabs before revoking access to their files.
if (channel) channel.onmessage = ({data}) => {
  if (data?.probe && hasWork(data.source)) channel.postMessage({busy: data.probe});
};

async function anotherTabBusy(source) {
  if (!channel) return false;
  const probe = crypto.randomUUID();
  let pending = false;
  const reply = ({data}) => { if (data?.busy === probe) pending = true; };
  channel.addEventListener('message', reply);
  channel.postMessage({probe, source});
  await new Promise(resolve => setTimeout(resolve, 200));
  channel.removeEventListener('message', reply);
  return pending;
}

export function initSources(onChange, onFilter) {
  apply = onChange;
  filter.onchange = onFilter;
  $('manage-sources').onclick = () => {
    status.textContent = '';
    dialog.showModal();
  };
  $('close-sources').onclick = () => dialog.close();
  $('add-source').onclick = () => change('add');
  $('refresh-sources').onclick = () => change('refresh');
  dialog.oncancel = event => {
    if (busy) event.preventDefault();
  };
}

function remove(source) {
  if (hasWork(source.id)) {
    status.textContent = '此来源还有未保存的笔记或正在进行的问答，请完成后再移除。';
    return;
  }
  if (confirm('从书库移除此来源？文件和笔记会保留。\n' + source.path)) {
    void change('remove', {id: source.id});
  }
}

async function change(kind, payload = {}) {
  if (busy) return;
  if (kind === 'refresh' && hasWork()) {
    status.textContent = '请在笔记保存、问答完成后刷新。';
    return;
  }
  busy = true;
  for (const btn of dialog.querySelectorAll('button')) btn.disabled = true;
  status.textContent = kind === 'add' ? '请在系统窗口选择文件夹…' : '正在更新书库…';
  try {
    if (kind === 'remove' && await anotherTabBusy(payload.id)) {
      status.textContent = '其他标签页还有未保存的笔记或正在进行的问答，请完成后再移除。';
      return;
    }
    const data = await api('/api/sources/' + kind, 'POST', payload);
    if (!data.cancelled) apply(data);
    status.textContent = data.cancelled ? '已取消选择' :
      kind === 'remove' ? '已移除来源，文件和笔记已保留。' : '书库已更新，共 ' + data.papers.length + ' 篇。';
  } catch (error) {
    status.textContent = error.message;
  } finally {
    busy = false;
    for (const btn of dialog.querySelectorAll('button')) btn.disabled = false;
  }
}

export function updateSources(items) {
  $('source-tools').hidden = !items;
  sources = (items ?? []).map(item => {
    if (!items.some(other => other.name === item.name && other.id !== item.id)) return item;
    return {...item, name: item.name + ' · ' + item.id.slice(0, 6)};
  });
  const selected = filter.value;
  filter.replaceChildren(new Option('全部来源', ''));
  $('source-list').replaceChildren();
  for (const source of sources) {
    const state = source.available === false ? '不可用' : source.count + ' 篇';
    const caption = source.name + ' · ' + state;
    const option = new Option(caption, source.id);
    option.title = source.path;
    filter.add(option);
    const row = element('div', undefined, 'source-item');
    const info = element('div');
    info.append(element('strong', caption), element('div', source.path, 'muted'));
    const btn = action('移除', () => remove(source));
    btn.dataset.id = source.id;
    btn.setAttribute('aria-label', '移除 ' + source.name);
    row.append(info, btn);
    $('source-list').append(row);
  }
  if (sources.some(item => item.id === selected)) filter.value = selected;
}

export function caption(paper) {
  const source = sources.find(item => item.id === paper.source);
  return (source ? source.name + ' · ' : '') + (paper.label || paper.id);
}

function searchKey(value) {
  return value.normalize('NFKC').toLowerCase().replace(/[\s_\p{Pd}]+/gu, '');
}

export function matching(papers) {
  const query = searchKey($('query').value);
  return papers.filter(paper => {
    if (filter.value && paper.source !== filter.value) return false;
    return !query || [paper.title, paper.id, caption(paper), ...paper.files]
      .some(value => searchKey(value).includes(query));
  });
}
