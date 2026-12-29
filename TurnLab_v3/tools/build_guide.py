"""Compile lessons and repository snapshot into a self-contained study book."""
import html
import json
from pathlib import Path
from urllib.parse import unquote
import re
import sys
from markdown_it import MarkdownIt

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from turnlab.common import read, write_text
from turnlab.report import render

from tools.catalog import load
from tools import journey_book, prestudy, roadmap
from tools.edition import read_lesson, typography, render_guided_lesson, review_navigation
from tools.reading import load_reading, links
STUDIO = ROOT / 'tools/studio'
md=MarkdownIt("commonmark",{"html":False}).enable('table')
def fence(tokens,idx,options,env):
    t=tokens[idx]
    return '<div class="snippet"><div class="codetop">'+html.escape(t.info.upper())+'<button>复制</button></div><pre tabindex="0"><code>'+html.escape(t.content)+'</code></pre></div>\n'
md.renderer.rules['fence']=fence
def convert(s):
    # Markdown links also work from the source tree. Keep the compiled file movable.
    s=s.replace('](../TurnLab_v3_实验课.html#','](#')
    rendered = re.sub(r'<p><strong>([^<>\n]*[=≤≥≈][^<>\n]*)</strong></p>',
                      r'<p><strong class="ed-equation">\1</strong></p>', md.render(s))
    return rendered.replace('<table>','<div class="tb" tabindex="0"><table>').replace('</table>','</table></div>').replace('<a href="https://','<a target="_blank" rel="noopener noreferrer" href="https://')
def reading_manual(files):
    """Resolve links from the Markdown location before moving the guide into the offline reader."""
    path = ROOT / 'docs/联读指南.md'

    def local_link(match):
        href, label = match.groups()
        if href.startswith(('#', 'https:', 'http:')):
            return match.group()
        target = (path.parent / unquote(html.unescape(href))).resolve().relative_to(ROOT).as_posix()
        if target in files:
            return f'<a href="#reading" data-source="{html.escape(target, quote=True)}">{label}</a>'
        if target.startswith('output/pdf/') and target.endswith('.pdf'):
            return f'{label}（见工程包 <code>{html.escape(target)}</code>）'
        raise ValueError(f'联读指南所引资料未收入教材 {target}')

    return re.sub(r'<a href="([^"]+)">([^<]+)</a>', local_link, convert(path.read_text(encoding='utf-8')))


def build():
    n=words=anchor=0
    nav,sections='',''
    catalog = load()
    reading = load_reading(catalog)
    lessons = catalog["lessons"]
    for lesson in lessons:
        z, name = lesson["id"], html.escape(lesson["title"])
        key='c'+z
        lesson_text = read_lesson(z)
        if z in catalog["units"]:
            unit=html.escape(catalog["units"][z])
            nav+='<h5>'+unit+'</h5>'
        nav+=f'<a href="#{key}"><i>{z}</i>{name}</a>'
        qs = lesson_text.questions
        words+=len(re.findall('[一-龥]',re.sub(r'```.*?```','',lesson_text.text,flags=re.S)))
        toc=[]
        headings=[]
        def head(m):
            headings.append(html.unescape(m[1]))
            j=len(toc)+1
            id_=f'{key}s{j}'
            toc.append(f'<a href="#{id_}">{m[1]}</a>')
            return f'<h2 id="{id_}"><small>{z}.{j}</small>{m[1]}</h2>'
        body=re.sub(r'<h2>(.*?)</h2>',head,convert(lesson_text.text))
        def mark(m):
            nonlocal anchor
            anchor+=1
            return f'<{m[1]} id="ref-{anchor}" class="anchor">'
        body=re.sub(r'<(p|h3|li)>',mark,body)
        body=body.replace('</p>','</p><div class="subnav">'+''.join(toc)+'</div>',1)
        for j,item in enumerate(qs):
            q,a=item.question,item.answer
            n+=1
            exercise=f'<details class="exercise" id="q{n}" data-qid="cq{z}-{j+1}"><summary><b>{z}·{j+1:02}</b><span>{md.renderInline(q)}</span></summary><div class="answer">{convert(a.strip())}<div class="tools">自评<button data-action="again">需要再练</button><button data-action="ok">已掌握</button></div></div></details>'
            body+=render_guided_lesson(exercise,item,z,headings)
        next_id = roadmap.next_lesson(catalog, z)
        link = f'<a href="#c{next_id}">主线下一课 {next_id}　→</a>' if next_id else '<a href="#project">结课项目　→</a>'
        needs = ' · '.join(f'<a href="#c{v}">{v}</a>' for v in lesson["needs"]) or "无"
        goal = f'<div class="outcome"><b>学习目标</b>　{html.escape(lesson["objective"])}<br>先修课程　{needs}　　 <a href="#talk-{z}">本课口试 ↗</a>　<a href="#roadmap">12 周主线</a></div>'
        if z in reading["rows"]:
            row = reading["rows"][z]
            goal += (f'<details class="r-bridge"><summary>原理篇相关章节与思考题</summary><div>'
                     + links(row, reading["titles"]) + f'<p>{html.escape(row["prompt"])}</p>'
                     + f'<a href="#join-{z}">联读练习与参考解答 →</a></div></details>')
        sections+=f'<article id="{key}"><div class="kicker">第 {z} 课　 /　{unit}　 /　{len(qs)} 题</div><h1>{html.escape(lesson_text.title)}</h1>'+goal+body+f'<div class="foot"><button class="finish"></button>{link}</div></article>'
    files={}
    for pattern in ['start.py','tools/catalog.py','tools/roadmap.py','examples/diagnose.json','course/catalog.json','course/reading.json','turnlab/*.py','practice/*.py','tests/test*.py','infra/*.sh','infra/*.cu','Dockerfile','Makefile','.github/workflows/check.yml','docs/*.md','README.md']:
        for p in sorted(ROOT.glob(pattern)):
            if p.stat().st_size and p.is_file():
                files[p.relative_to(ROOT).as_posix()]=p.read_text(encoding="utf-8")
    script='<script type="application/json" id="files">'+json.dumps(files,ensure_ascii=False).replace('<','\\u003c')+'</script>'
    study = dict(roadmap=roadmap.material(catalog, convert), prep=prestudy.material(reading["titles"]), journey=journey_book.material(convert, reading["titles"]), catalog=catalog, questions=n, legacy=read(ROOT/'course/legacy_ratings.json'), replay=read(ROOT/'examples/retention.json'),
                 cpu=[read(ROOT / 'examples/boundary' / k / 'summary.json') for k in ('asc','desc')])
    payload = json.dumps(study, ensure_ascii=False, allow_nan=False, separators=(',', ':')).replace('<',r'\u003c')
    style = (STUDIO/'style.css').read_text(encoding="utf-8")
    shell = (STUDIO/'index.html').read_text(encoding="utf-8")
    sources = {row["source"] for row in reading["rows"].values()}
    if not sources <= files.keys():
        raise ValueError(f"missing embedded source files {sources-files.keys()}")
    style += (STUDIO/'reading.css').read_text(encoding='utf-8') + typography() + journey_book.asset("style.css") + prestudy.asset("style.css") + roadmap.asset("roadmap.css")
    shell = shell.replace('<!--reading-->',(STUDIO/'reading.html').read_text(encoding='utf-8'))
    shell = shell.replace('<!--manual-->',reading_manual(files))
    shell += (STUDIO/'reader-frame.html').read_text(encoding='utf-8')
    companion = json.dumps(reading, ensure_ascii=False, allow_nan=False).replace('<',r'\u003c')
    script += f'<script type="application/json" id="companion">{companion}</script>'
    design = convert((ROOT/'docs/architecture.md').read_text(encoding="utf-8").replace(
        '](权重与逐词元生成实验.md)', '](#weights)'))
    shell = shell.replace('<!--design-->', design)
    script += f'<script type="application/json" id="study">{payload}</script>'
    reader = prestudy.asset('reader.js') + '\n;' + (ROOT/'tools/reader.js').read_text(encoding='utf-8') + review_navigation()
    reader += '\n;'+(STUDIO/'reading.js').read_text(encoding='utf-8')
    reader += '\n;' + journey_book.scripts() + '\n;' + roadmap.asset('roadmap.js')
    reader += '\n;'+(STUDIO/'studio.js').read_text(encoding="utf-8")
    doc = render(read(ROOT/'examples/reference/results.json'), sections, nav, script, reader,
                 home=shell, extra_css=style)
    assert '[[ask:' not in sections and '@@lessons@@' not in doc
    write_text(ROOT/'TurnLab_v3_实验课.html',doc)
    print(f'{words} Han, {n} questions, {len(files)} code files, {len(doc.encode())} bytes')
if __name__=='__main__':
    build()

