import {$, action, api, base, element, label} from './common.js';
import {markdown} from './markdown.js';
import {insert} from './notes.js';
import {loadModels} from './models.js';

const chats = new Map();
const messages = $('messages');
const question = $('question');
let view, current, destination;

void loadModels(value => {
  destination = value;
  if (current) updateSettings(current);
});

function recentTurns(chat, provider) {
  const turns = [];
  for (let i = chat.turns.length - 1; i >= 0 && turns.length < 3; i--) {
    const turn = chat.turns[i];
    if (turn.provider !== provider) break;
    if (turn.answer) turns.unshift(turn);
  }
  return turns;
}

export function chatBusy(source) {
  return [...chats.values()].some(chat =>
    (!source || chat.paper.source === source) && chat.pending);
}

export function closeChat() {
  view = current = null;
  messages.replaceChildren();
  question.value = $('destination').textContent = '';
  question.disabled = true;
  contextChanged();
}

export function openChat(doc) {
  question.disabled = false;
  view = doc;
  current = chats.get(doc.paper.id) ?? {turns: [], draft: '', paper: doc.paper};
  current.paper = doc.paper;
  chats.set(doc.paper.id, current);
  question.value = current.draft;
  render(current);
  contextChanged();
}

function updateButtons() {
  $('send').disabled = !destination || !view?.ready || Boolean(current?.pending) || !question.value.trim();
}

export function contextChanged() {
  const span = $('context').querySelector('span');
  span.textContent = view?.ready
    ? label(view.file) + ' · 第 ' + view.page + ' 页' + (view.selection ? ' · 选区「' + view.selection + '」' : '')
    : '等待文档就绪';
  span.title = span.textContent;
  updateButtons();
}

function answerBlock(chat, turn) {
  const answer = element('article', undefined, 'prose');
  markdown(answer, turn.answer);
  const add = action('插入笔记', () => {
    const text = '### ' + turn.question + '\n\n' + turn.source + '\n\n' + turn.answer;
    if (insert(chat.paper, text)) {
      $('tab-note').click();
      $('editor').focus();
      $('editor').scrollTop = $('editor').scrollHeight;
      add.textContent = '已插入';
      add.disabled = true;
      turn.added = true;
    } else add.textContent = '笔记未就绪，点击重试';
  });
  if (turn.added) {
    add.textContent = '已插入';
    add.disabled = true;
  }
  messages.append(answer, add);
}

function updateSettings(chat) {
  updateButtons();
  const count = destination && recentTurns(chat, destination.provider).length;
  $('destination').textContent = destination
    ? '发往 ' + destination.provider + (count ? ' · 附 ' + count + ' 轮对话' : ' · 不附历史') : '';
  const retry = $('retry-question');
  if (retry) {
    const turn = chat.turns.at(-1);
    retry.hidden = destination?.provider !== turn.provider ||
      Object.keys(turn.options).some(key => turn.options[key] !== destination.options[key]);
  }
}

function render(chat) {
  if (chat !== current) return;
  messages.replaceChildren();
  if (!chat.turns.length) {
    const intro = element('div', undefined, 'intro');
    intro.append(element('h2', '从这一页开始'),
      element('p', '可在 PDF 中选中段落后提问。发送时会附上当前页文字、选区和相关片段。切换提供商后不附之前的对话。'));
    for (const prompt of ['这一页的核心观点是什么？', '作者如何验证这个结论？']) {
      intro.append(action(prompt, () => {
        chat.draft = question.value = prompt;
        question.focus();
        updateButtons();
      }));
    }
    messages.append(intro);
  }
  for (const turn of chat.turns) {
    messages.append(element('div', turn.source + ' · ' + turn.target, 'muted'),
      element('p', turn.question, 'bubble'));
    if (turn.answer) answerBlock(chat, turn);
    else if (turn.error) {
      messages.append(element('div', turn.error, 'message'));
      if (turn === chat.turns.at(-1)) {
        if (turn.payload) {
          const retry = action('按原上下文重试', () => run(chat, turn));
          retry.id = 'retry-question';
          messages.append(retry);
        }
        messages.append(action('重新编辑', () => {
          if (question.value && !confirm('用这个问题替换正在输入的内容？')) return;
          question.value = chat.draft = turn.question;
          question.focus();
          updateButtons();
        }));
      }
    } else {
      messages.append(element('span', '正在思考…', 'thinking'),
        action('停止等待', () => turn.abort.abort()));
    }
  }
  updateSettings(chat);
  messages.scrollTop = messages.scrollHeight;
}

async function run(chat, turn, doc) {
  if (chat.pending) return;
  chat.pending = true;
  turn.error = '';
  turn.abort = new AbortController();
  const {signal} = turn.abort;
  render(chat);
  const start = Date.now();
  const timer = setInterval(() => {
    const thinking = messages.querySelector('.thinking');
    if (current === chat && thinking) {
      thinking.textContent = '正在思考 · ' + Math.floor((Date.now() - start) / 1000) + ' 秒';
    }
  }, 1000);
  try {
    if (!turn.payload) {
      const {page, selection, pageText} = await doc.viewer.getContext();
      if (doc !== view) throw new Error('文档已切换，请重新提问。');
      const history = recentTurns(chat, turn.provider).flatMap(item => [
        {role: 'user', content: item.question},
        {role: 'assistant', content: item.answer.slice(0, 6000)},
      ]);
      turn.payload = {...turn.options, question: turn.question, filename: doc.file, page,
        selection: selection.slice(0, 3000), pageText: pageText.slice(0, 7500), history};
      turn.source = source(doc.file, page, selection);
    }
    signal.throwIfAborted();
    const {answer} = await api(base(chat.paper) + '/ask', 'POST', turn.payload, {signal});
    if (typeof answer !== 'string' || !answer.trim()) throw new Error('未收到回答。');
    turn.answer = answer;
    delete turn.payload;
  } catch (error) {
    turn.error = signal.aborted ? '已停止等待，服务端可能仍在处理。' : error.message;
  } finally {
    clearInterval(timer);
    chat.pending = false;
    render(chat);
  }
}

function source(file, page, selection) {
  return label(file) + ' · 第 ' + page + ' 页' + (selection ? ' · 选区' : '');
}

question.oninput = () => {
  if (current) current.draft = question.value;
  updateButtons();
};
question.onkeydown = event => {
  if ((event.ctrlKey || event.metaKey) && event.key === 'Enter' && !event.isComposing) {
    event.preventDefault();
    $('ask').requestSubmit();
  }
};
$('ask').onsubmit = event => {
  event.preventDefault();
  if ($('send').disabled) return;
  const turn = {...destination, question: question.value.trim(),
    source: source(view.file, view.page, view.selection)};
  question.value = current.draft = '';
  current.turns.push(turn);
  void run(current, turn, view);
};
