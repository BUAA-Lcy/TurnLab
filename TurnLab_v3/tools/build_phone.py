"""Build the standalone, offline phone reader from the same sources as the desktop course."""
import argparse
from collections import defaultdict
from html import escape, unescape
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.build_guide import convert, md
from tools.edition import read_lesson, typography, render_guided_lesson, review_navigation
from tools.catalog import COURSE, load
from tools import journey_book, prestudy, roadmap
from tools.phone.figures import figure_script
from tools.reading import SUPPLEMENTS, sections, validate
from turnlab.common import read, write_text

ASSETS = ROOT / "tools" / "phone"
OUTPUT = ROOT.parent / "TurnLab_手机学习版.html"


def asset(name):
    return (ASSETS / name).read_text(encoding='utf-8')


def payload(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(',', ':')).replace('<', r'\u003c')


def book_chapters(book, titles, cards):
    groups = re.findall(r'<section class="chapter" id="(ch\d+)"[^>]*>.*?</section>', book, re.S)
    fragments = re.findall(r'<section class="chapter" id="ch\d+"[^>]*>.*?</section>', book, re.S)
    if not groups or groups != [key for key in titles if '-' not in key]:
        raise ValueError('review the chapter boundaries in the new edition')
    links = defaultdict(list)
    for key, item in cards.items():
        for section in item['refs']:
            links[section].append(f'<a href="#c{key}">实验 {key}</a>')
    links['ch24-2'].append('<a href="#join-coding">原书三选二</a>')
    links['ch27-7'].append('<a href="#join-recovery">恢复试算</a>')
    for ref, items in SUPPLEMENTS.items():
        for target, label in items:
            links[ref].append(f'<a href="#{target}">{escape(label)}</a>')

    def bridge(m):
        items = links.get(m[1])
        return m[0] + ('<div class="pair">' + ''.join(items) + '</div>' if items else '')

    for key, chapter in zip(groups, fragments):
        chapter = re.sub(r'<h2 id="(ch\d+-\d+)">.*?</h2>', bridge, chapter)
        chapter = chapter.replace('页顶计时器可选择 40 分钟。', '在本节的“原书三选二”中可设置 40 分钟计时。')
        yield key, titles[key], chapter


def course_chapter(item, next_id, card, titles):
    key = item["id"]
    lesson = read_lesson(key)
    questions = lesson.questions
    toc = []
    headings = []

    def mark(m):
        headings.append(unescape(m[1]))
        number = len(toc)+1
        slug = f'c{key}s{number}'
        toc.append(f'<a href="#{slug}"><small>{number:02}</small>{m[1]}</a>')
        return f'<h2 id="{slug}"><span>{key}.{number}</span>{m[1]}</h2>'

    body = re.sub('<h2>(.*?)</h2>', mark, convert(lesson.text))
    refs = ''.join(f'<a href="#{x}">{escape(titles[x])}</a>' for x in card['refs']) if card else ''
    timer = '<button data-action="timer">开启限时练习</button>' if key in ('11', '16') else ''
    handheld = {'17':'page', '18':'trim', '12':'recovery'}.get(key)
    mini = f'<a href="#mini-{handheld}">演示实验</a>' if handheld else ''
    chunks = [f'<section class="chapter" id="c{key}"><div class="kicker">实验课 {key}　·　{item["minutes"]} 分钟</div>',
              f'<h1>{escape(lesson.title)}</h1><div class="goals"><strong>学习目标</strong>{escape(item["objective"])}</div>',
              '<div class="desk-tip">本节可在手机上阅读和推演。运行实验命令请使用电脑。</div>',
              f'<div class="pair">{timer}{mini}<a href="#talk-{key}">本课口试</a><a href="#link-{key}">联读题</a><a href="#roadmap">12 周主线</a></div>',
              '<details class="pre"><summary>原理篇相关章节与本课目录</summary><div class="tocline">'+refs+''.join(toc)+'</div></details>',
              body]
    for i, exercise in enumerate(questions, 1):
        q,answer = exercise.question,exercise.answer
        qa = (f'<details class="quiz" id="cq{key}-{i}"><summary><span class="tag">{i:02}</span>'
                      f'<span class="qname">{md.renderInline(q)}</span><b class="sign"></b></summary>'
                      f'<div class="ans">{convert(answer.strip())}<div class="act"><span>自评</span>'
                      '<button data-rate="again">需要复习</button><button data-rate="ok">已掌握</button></div></div></details>')
        chunks.append(render_guided_lesson(qa,exercise,key,headings))
    link = f'<a href="#c{next_id}">主线下一课 {next_id}　→</a>' if next_id else '<a href="#project">结课项目　→</a>'
    chunks.append(f'<div class="tail"><button class="done">读完本课</button>{link}</div></section>')
    return ''.join(chunks)


def validate_quick(quick, ids):
    if [x['id'] for x in quick] != ids:
        raise ValueError('phone_quiz.json must have one question per lesson, in order')
    for x in quick:
        if (len(set(x['options'])) != 3 or len(x['options']) != 3 or type(x['answer']) is not int
                or x['answer'] not in range(3) or not all(t.strip() for t in [*x['options'],x['prompt'],x['why']])):
            raise ValueError(f'bad multiple choice question {x["id"]}')


def build():
    catalog = load()
    lessons = {row['id']: row for row in catalog['lessons']}
    ids = list(lessons)
    quick = read(COURSE/'phone_quiz.json')
    validate_quick(quick, ids)
    book = (COURSE/'textbook.html').read_text(encoding='utf-8')
    titles = sections(book)
    rows = read(COURSE/'reading.json')
    validate(rows, lessons, titles)
    cards = {row['id']: row for row in rows}
    chapters = list(book_chapters(book, titles, cards))
    fig_titles = dict(re.findall(r"^lab\('([\w-]+)',\s*'([^']+)'", book, re.M))
    if set(fig_titles) != set(re.findall(r'<figure class="lab" id="lab-([\w-]+)"', book)):
        raise ValueError('missing diagram title in the phone gallery')
    preface = re.search(r'<details class="preface">.*?</details>', book, re.S)[0]
    preface = preface.replace('封面芯片为原理插画，具体产品结构见正文。','')
    preface = re.sub(r'复习时可以由定义与公式索引.*?自评与阅读进度', '可在首页搜索正文或从练习进入题库。自评与阅读进度', preface)
    index = [f'<a href="#{key}">{i:02}　{escape(title)}</a>' for i, (key, title, _) in enumerate(chapters, 1)]
    material = [body for _, _, body in chapters]
    for key in ids:
        index.append(f'<a href="#c{key}">实验 {key}　{escape(lessons[key]["title"])}</a>')
        material.append(course_chapter(lessons[key], roadmap.next_lesson(catalog, key), cards.get(key), titles))
    content = ''.join(material)
    sources = {p.relative_to(ROOT).as_posix():p.read_text(encoding='utf-8')
               for pattern in ('turnlab/*.py','practice/*.py','infra/*.sh','infra/*.cu','tests/test*.py','start.py',
                               'Makefile','Dockerfile','.github/workflows/check.yml','docs/recovery.md','examples/diagnose.json')
               for p in sorted(ROOT.glob(pattern)) if p.stat().st_size}
    if any(row['source'] not in sources for row in rows):
        raise ValueError('a linked source was not embedded')
    # Only excerpts used by the two worked examples. No remote calls at runtime.
    trace = read(ROOT/'examples/retention.json')['records'][0]
    task = next(x for x in trace['changes'] if x['id']==59)
    if trace['seed']!=101:
        raise ValueError('expected retention example from seed 101')
    journey = journey_book.material(convert, titles)
    prep = prestudy.material(titles)
    data = dict(roadmap=roadmap.material(catalog, convert, phone=True), journey=journey, prep=prep, lessons=catalog['lessons'], paths=catalog['paths'], cards=cards, quick=quick,
                figures=fig_titles, task=task)
    scripts = [prestudy.asset('reader.js'),review_navigation(), figure_script(book), asset('labs.js'),
               journey_book.scripts(), roadmap.asset('roadmap.js'),
               ";(()=>{\n'use strict'\n" + asset('icons.js') + '\n' + asset('app.js') + '\n})()']
    if any('</script' in script.lower() for script in scripts):
        raise ValueError('unsafe script boundary')
    parts = dict(css=asset('style.css')+'\n'+asset('figures.css')+'\n'+asset('labs.css')+typography()+journey_book.asset('style.css')+prestudy.asset('style.css')+roadmap.asset('roadmap.css'),
                 studytext=prestudy.static(prep)+journey_book.static_study(journey), toc=''.join(index), content=content,
                 cover=asset('cover.svg'), preface=preface, data=payload(data), sources=payload(sources),
                 scripts='\n'.join(scripts))
    doc = re.sub(r'@@(\w+)@@', lambda m: parts[m[1]], asset('index.html'))
    exercises = content.count('class="quiz"')
    print(f"{len(chapters)} chapters · {len(lessons)} lessons · {len(fig_titles)} diagrams · "
          f"{exercises} exercises · {len(quick)} quick checks · {len(sources)} files")
    return doc


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=OUTPUT)
    args = parser.parse_args()
    if args.out.suffix.lower()!='.html':
        parser.error('output must be an HTML file')
    doc = build()
    write_text(args.out, doc)
    print(args.out, len(doc.encode('utf-8')), 'bytes')
