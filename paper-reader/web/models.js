import {$, action, api, element} from './common.js';

const storageKey = 'reader:chat:model';
const model = $('model');
const effort = $('effort');
const fast = $('fast');
const status = $('model-status');

function savedChoice() {
  try {
    const value = JSON.parse(localStorage.getItem(storageKey));
    if (typeof value?.model === 'string') return value;
  } catch { /* Use service defaults when storage is unavailable. */ }
}

function listModels(models) {
  const groups = new Map();
  model.replaceChildren(new Option('请选择模型', ''));
  model.firstChild.disabled = true;
  for (const entry of models) {
    if (!groups.has(entry.provider)) {
      const group = element('optgroup');
      group.label = entry.provider;
      groups.set(entry.provider, group);
      model.append(group);
    }
    const reason = entry.available ? '' : ' · ' + (entry.reason || '不可用');
    const option = new Option(entry.label + reason, entry.id);
    option.disabled = !entry.available;
    groups.get(entry.provider).append(option);
  }
  model.disabled = !models.length;
  $('model-controls').hidden = false;
}

function configure({models, defaults}, onChange) {
  const saved = savedChoice();
  const preferred = saved ?? defaults;
  listModels(models);
  const initial = models.find(entry => entry.id === preferred.model);
  model.value = initial?.available && (!saved?.provider || saved.provider === initial.provider)
    ? initial.id : '';

  function update(persist) {
    const entry = models.find(item => item.id === model.value && item.available);
    if (!entry) {
      const reason = initial?.reason || '原模型不可用或提供商已变更';
      status.textContent = models.some(item => item.available)
        ? reason + '，请选择模型。' : '暂无可用模型。' + (initial?.reason || '');
      onChange(null);
      return;
    }
    const options = {model: entry.id, effort: effort.value, fast: fast.checked};
    const target = entry.provider + ' · ' + entry.label;
    model.title = target + ' (' + entry.id + ')';
    status.hidden = true;
    if (persist) {
      try {
        localStorage.setItem(storageKey, JSON.stringify({...options, provider: entry.provider}));
      } catch { /* Keep the selection in memory. */ }
    }
    onChange({provider: entry.provider, target, options});
  }

  function selectModel(choice, persist) {
    const entry = models.find(item => item.id === model.value && item.available);
    const efforts = entry?.efforts ?? [];
    effort.replaceChildren(...efforts.map(value => new Option(value, value)));
    if (!efforts.length) effort.append(new Option('不支持', ''));
    effort.value = [choice.effort, defaults.effort].find(value => efforts.includes(value))
      ?? efforts[0] ?? '';
    effort.disabled = !efforts.length;
    fast.disabled = !entry?.fast;
    fast.checked = !fast.disabled && choice.fast === true;
    fast.parentElement.title = fast.disabled ? '此模型不支持 Fast' : 'Fast';
    update(persist);
  }

  model.onchange = () => selectModel(defaults, true);
  effort.onchange = fast.onchange = () => update(true);
  selectModel(preferred, false);
}

export async function loadModels(onChange) {
  status.textContent = '正在读取模型列表…';
  try {
    const catalog = await api('/api/models');
    configure(catalog, onChange);
  } catch (error) {
    if ([404, 405].includes(error.status)) {
      status.textContent = '当前使用旧版默认问答。选择模型需启动新版服务。';
      onChange({provider: '服务默认', target: '服务默认', options: {}});
      return;
    }
    status.replaceChildren('无法读取模型列表。', action('重试', () => loadModels(onChange)));
  }
}
