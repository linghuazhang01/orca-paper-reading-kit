"""arXiv 网页高级检索，逐页缓存，可重复运行续跑（Python 3.9+，只用标准库）。

用法:
  python3 search_arxiv.py --queries arxiv_queries.example.json --out ./arxiv-search [--from 2026-12-01] [--to 2026-12-28]

查询文件是 JSON 对象，键为查询名，值为 {"terms": [...], "and": "可选的限定词"}：
同一查询的 terms 之间为 OR，"and" 给出时作为第一个 AND 条件（与原始脚本相同的网页检索写法）。
每页结果缓存到 <out>/raw/web/<查询名>_<起>_<止>_<偏移>.html，汇总写到 <out>/raw/web.json。
已缓存的页面不会重新请求；中断后用同样参数重跑即可续跑。
"""
import argparse, datetime, re, json, time, html, urllib.parse, urllib.request
from pathlib import Path

D0 = D1 = ''
def url(terms, extra, start):
    p = [('advanced', '1')]; i = 0
    if extra: p += [('terms-0-operator', 'AND'), ('terms-0-term', extra), ('terms-0-field', 'all')]; i = 1
    # 网页检索按顺序求值，带限定词的查询逐词发送
    for k, t in enumerate(terms):
        p += [(f'terms-{i+k}-operator', 'AND' if k == 0 else 'OR'), (f'terms-{i+k}-term', t), (f'terms-{i+k}-field', 'all')]
    p += [('classification-include_cross_list', 'include'), ('date-filter_by', 'date_range'), ('date-from_date', D0), ('date-to_date', D1),
          ('date-date_type', 'submitted_date_first'), ('abstracts', 'show'), ('size', '200'), ('order', '-submitted_date'), ('start', str(start))]
    return 'https://arxiv.org/search/advanced?' + urllib.parse.urlencode(p)
def fetch(u, f):
    if f.exists(): return f.read_text()
    for k in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': 'Mozilla/5.0 literature-ledger/1.0'}), timeout=60) as r: s = r.read().decode()
            f.write_text(s); time.sleep(3); return s
        except Exception as e: print('  retry', f.name, k, e, flush=True); time.sleep(10 * (k + 1))
strip = lambda s: ' '.join(html.unescape(re.sub(r'<[^>]+>', '', s)).split())
def parse(s):
    for b in s.split('<li class="arxiv-result">')[1:]:
        m = re.search(r'arxiv.org/abs/([\d.]+)', b)
        t = re.search(r'<p class="title[^>]*>(.*?)</p>', b, re.S); d = re.search(r'v1</span>\s*submitted\s*([^;<]+)', b) or re.search(r'Submitted</span>\s*([^;<]+)', b)
        a = re.search(r'abstract-full[^>]*>(.*?)<a class', b, re.S) or re.search(r'abstract-full[^>]*>(.*?)</span>', b, re.S)
        o = re.search(r'originally announced</span>\s*([^.<]+)', b); c = re.search(r'Comments:</span>\s*<span[^>]*>(.*?)</span>', b, re.S)
        if m: yield dict(id=m[1], title=strip(t[1]) if t else '', date=time.strftime('%Y-%m-%d', time.strptime(d[1].strip(), '%d %B, %Y')) if d else '',
            abstract=re.sub(r'^▽ More ', '', strip(a[1])) if a else '', authors=[strip(x) for x in re.findall(r'searchtype=author[^>]*>(.*?)</a>', b)], comment=strip(c[1]) if c else '')
def load_queries(path):
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    if not isinstance(data, dict) or not data:
        raise SystemExit('查询文件必须是非空 JSON 对象')
    out = {}
    for name, spec in data.items():
        if not re.fullmatch(r'[A-Za-z0-9_.-]{1,64}', name):
            raise SystemExit('查询名只能用字母、数字、下划线、点和短横线: ' + name)
        terms, extra = spec.get('terms'), spec.get('and')
        if not (isinstance(terms, list) and terms and all(isinstance(t, str) and t.strip() for t in terms)):
            raise SystemExit('查询 %s 需要非空 terms 列表' % name)
        if extra is not None and not (isinstance(extra, str) and extra.strip()):
            raise SystemExit('查询 %s 的 and 必须是非空字符串' % name)
        out[name] = (terms, extra)
    return out


def main():
    global D0, D1
    today = datetime.date.today()
    ap = argparse.ArgumentParser(description='arXiv 网页高级检索（逐页缓存、可续跑）')
    ap.add_argument('--queries', required=True, help='查询 JSON 文件')
    ap.add_argument('--out', default='arxiv-search', help='输出目录（默认 ./arxiv-search）')
    ap.add_argument('--from', dest='start', default=str(today - datetime.timedelta(days=7)), help='首次提交起始日期 YYYY-MM-DD（默认 7 天前）')
    ap.add_argument('--to', dest='end', default=str(today), help='首次提交截止日期 YYYY-MM-DD（默认今天）')
    a = ap.parse_args()
    for d in (a.start, a.end):
        datetime.date.fromisoformat(d)
    D0, D1 = a.start, a.end
    Q = load_queries(a.queries)
    R = Path(a.out).resolve(); C = R / 'raw/web'
    C.mkdir(parents=True, exist_ok=True)
    db, log = {}, []
    for n, (terms, extra) in Q.items():
        start = got = new = 0; tot = 1
        while start < tot and start < 1000:
            s = fetch(url(terms, extra, start), C / f'{n}_{D0}_{D1}_{start}.html')
            if not s: log.append((n, 'FAILED', start)); print(n, 'FAILED', start, flush=True); break
            m = re.search(r'of ([\d,]+) results', s); tot = int(m[1].replace(',', '')) if m else 0
            for r in parse(s):
                got += 1
                if r['id'] not in db: db[r['id']] = r | dict(src=[]); new += 1
                if 'q:' + n not in db[r['id']]['src']: db[r['id']]['src'].append('q:' + n)
            start += 200
        log.append((n, tot, got, new)); print(n, 'total', tot, 'got', got, 'new', new, flush=True)
        (R / 'raw/web.json').write_text(json.dumps(dict(papers=db, log=log), ensure_ascii=False))
    print('ALL', len(db), '->', R / 'raw/web.json')


if __name__ == '__main__':
    main()
