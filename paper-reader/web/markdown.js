import {element} from './common.js';

// Build DOM directly. Raw HTML and image URLs are always inert.
function inline(parent, line) {
  let start = 0;
  const tokens = /`([^`]+)`|\*\*([^*]+)\*\*|\*([^*]+)\*|~~([^~]+)~~|\[([^\]]{1,500})\]\((https?:\/\/[^\s)]+)\)/g;
  for (const match of line.matchAll(tokens)) {
    parent.append(line.slice(start, match.index));
    const [, code, strong, em, del, link, url] = match;
    if (link) {
      const a = element('a', link);
      a.href = url;
      a.target = '_blank';
      a.rel = 'noopener noreferrer';
      parent.append(a);
    } else {
      parent.append(element(code ? 'code' : strong ? 'strong' : em ? 'em' : 'del',
        code || strong || em || del));
    }
    start = match.index + match[0].length;
  }
  parent.append(line.slice(start));
}

export function markdown(target, text) {
  const fragment = document.createDocumentFragment();
  let code, list, paragraph;
  for (const line of text.split(/\r?\n/)) {
    if (/^\s*```/.test(line)) {
      paragraph = list = null;
      if (code) code = null;
      else {
        code = element('pre');
        fragment.append(code);
      }
      continue;
    }
    if (code) {
      code.append(line + '\n');
      continue;
    }
    const item = line.match(/^\s*([-+*]|\d+\.)\s+(.*)$/);
    if (item) {
      paragraph = null;
      const tag = item[1].endsWith('.') ? 'ol' : 'ul';
      if (list?.localName !== tag) {
        list = element(tag);
        fragment.append(list);
      }
      const li = element('li');
      inline(li, item[2]);
      list.append(li);
      continue;
    }
    list = null;
    const heading = line.match(/^(#{1,6})\s+(.*)$/);
    if (heading || line.startsWith('>') || /^-{3,}$/.test(line)) {
      paragraph = null;
      const block = element(heading ? 'h' + heading[1].length : line[0] === '>' ? 'blockquote' : 'hr');
      if (block.localName !== 'hr') inline(block, heading?.[2] ?? line.slice(1).trimStart());
      fragment.append(block);
    } else if (!line.trim()) paragraph = null;
    else {
      if (!paragraph) {
        paragraph = element('p');
        fragment.append(paragraph);
      } else paragraph.append(element('br'));
      inline(paragraph, line);
    }
  }
  target.replaceChildren(fragment);
}
