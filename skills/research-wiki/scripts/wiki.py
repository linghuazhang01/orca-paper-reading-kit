"""Local catalogue. Human evidence review is required before publish."""
import argparse, datetime, json, os, re, shutil, subprocess, tempfile
from pathlib import Path
from urllib.parse import quote, unquote
from contextlib import contextmanager

def require(ok, msg):
    if not ok:
        raise ValueError(msg)

def component(s):
    require(isinstance(s,str) and s and s==s.strip() and not s.startswith('.')
            and not re.search(r'[/\\\x00-\x1f]',s), '非法目录名')
    return s

def key(m):
    s=re.sub(r'^(?:https?://(?:dx\.)?doi.org/|doi:|arxiv:|https?://arxiv.org/(?:abs|pdf)/)','',m['id'].strip().lower())
    return re.sub(r'^(\d{4}\.\d{4,5})v\d+$',r'\1',s.removesuffix('.pdf'))

def read(p):
    return json.loads((p/'metadata.json').read_text(encoding='utf8'))

def entries(root):
    for f in sorted(root.glob('*/*/metadata.json')):
        if f.relative_to(root).parts[0].startswith('.'):
            continue
        m=read(f.parent)
        if not isinstance(m,dict) or not {'domain','paper','checks'}<=m.keys():
            continue
        require(f.parent==root/component(m['domain'])/component(m['paper']), '元数据与路径不一致 '+str(f))
        yield f.parent,m

def validate(p,m):
    require(not any(x.is_symlink() for x in p.rglob('*')), '不接受符号链接')
    for k in ('domain','paper','title','id','version','url','finding'):
        require(isinstance(m.get(k),str) and m[k].strip(), '缺少 '+k)
    component(m['domain']); component(m['paper'])
    require(key(m) and isinstance(m.get('authors'),list) and m['authors'], '缺少标识或作者')
    datetime.date.fromisoformat(m['read_date'])
    require(m['url'].startswith(('https://','http://','file:///')), '缺少原文链接')
    for k in ('full_text','figures','translation','pdf','evidence'):
        require(m['checks'].get(k) is True,'未完成核验 '+k)
    n=m['source_pages']
    require(type(n) is int and n>0,'缺原文页数')
    for f in [p/'report.pdf']+([p/'source.pdf'] if (p/'source.pdf').exists() else []):
        with f.open('rb') as h:
            require(h.read(5)==b'%PDF-', '无效 PDF')
        if shutil.which('pdfinfo'):
            info=subprocess.check_output(['pdfinfo',str(f)],text=True,env=dict(os.environ,LC_ALL='C'))
            pages=int(re.search(r'(?m)^Pages:\s+(\d+)',info)[1])
            require(pages>0 and (f.name!='source.pdf' or pages==n),'原文页数不符')
    s=(p/'report.md').read_text(encoding='utf8')
    headings=re.findall(r'(?m)^##[ \t]+(.+)$',s)
    for pat in ('Positioning|研究定位','Motivation|研究动机','Method|方法','Experiment|实验','Extension|延伸|拓展','自主阅读'):
        require(any(re.search(pat,t,re.I) for t in headings),'缺章节 '+pat)
    marks=list(re.finditer(r'(?m)^###\s*原文第\s*(\d+)\s*页[^\n]*$',s))
    require([int(a[1]) for a in marks]==list(range(1,n+1)),'逐页译文不完整')
    for a,b in zip(marks,[t.start() for t in marks[1:]]+[len(s)]):
        require(s[a.end():b].strip(),'空白译文')
    photos=re.findall(r'!\[[^\]]*\]\(([^)]+)\)',s)
    require(len(photos)==s.count('!['),'无法识别图片引用')
    for raw in photos:
        f=(p/unquote(raw.strip('<>'))).resolve()
        require(f.is_relative_to(p.resolve()/'assets') and f.is_file() and f.stat().st_size,'图片缺失或越界 '+raw)

def index(root):
    out=['# 精读论文目录','', '<!-- research-wiki generated -->','']
    last=None
    for p,m in entries(root):
        if m['domain']!=last:
            last=m['domain'];out+=['## '+last,'']
        url=quote(p.relative_to(root).as_posix())
        title=' '.join(m['title'].split()).replace('[','(').replace(']',')')
        out+=['- ['+title+']('+url+'/report.md) · [PDF]('+url+'/report.pdf) · '+m['version']+' · '+m['read_date']+' · '+' '.join(m['finding'].split())]
    f=root/'catalog.md'
    require(not f.exists() or '<!-- research-wiki generated -->' in f.read_text(), '保留同名手写目录，请先确认位置')
    with tempfile.NamedTemporaryFile('w',dir=root,encoding='utf8',delete=False) as h:
        h.write('\n'.join(out)+'\n')
    os.replace(h.name,f)

@contextmanager
def lock(root):
    root.mkdir(exist_ok=True,parents=True)
    f=root/'.wiki-lock'
    with f.open('x'):
        try: yield
        finally: f.unlink()

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('op',choices=['publish','list','audit','reindex'])
    ap.add_argument('root',type=Path)
    ap.add_argument('stage',type=Path,nargs='?')
    ap.add_argument('--domain')
    a=ap.parse_args();root=a.root.resolve()
    if a.op in ('list','audit'):
        seen=set()
        for p,m in entries(root):
            print(m['id'],m['title'],p)
            if a.op=='audit':
                validate(p,m)
                require((key(m),m['version']) not in seen, '重复版本')
                seen.add((key(m),m['version']))
        return
    if a.op=='reindex':
        with lock(root): index(root)
        return
    require(a.stage and a.domain,'需要暂存目录和用户指定的 --domain')
    stage=a.stage.resolve()
    require(not stage.is_relative_to(root) and not root.is_relative_to(stage),'暂存目录必须独立于库')
    m=read(stage)
    require(component(a.domain)==m.get('domain'),'用户领域不匹配')
    validate(stage,m)
    dest=root/a.domain/m['paper']
    with lock(root):
        require(not dest.parent.is_symlink() and not dest.exists() and not dest.is_symlink(),'目录已存在或不安全')
        for p,old in entries(root):
            if key(old)==key(m):
                require(old['version']!=m['version'] and old['domain']==a.domain and m['paper'].endswith('-'+m['version']),'已存在，请核对版本 '+str(p))
        f=root/'catalog.md'
        require(not f.exists() or '<!-- research-wiki generated -->' in f.read_text(),'同名手写目录受保护')
        with tempfile.TemporaryDirectory(dir=root) as t:
            tmp=Path(t)/'entry'
            shutil.copytree(stage,tmp,symlinks=True)
            require(read(tmp)==m,'暂存内容发生变化')
            validate(tmp,m)
            dest.parent.mkdir(exist_ok=True)
            tmp.rename(dest)
        index(root)
        print(dest)

if __name__=='__main__':
    try: main()
    except (OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError) as exc:
        raise SystemExit('操作未完成 '+str(exc))
