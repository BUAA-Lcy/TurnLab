"""Validate the companion textbook and build reciprocal links without editing the original."""
import html
import json
from pathlib import Path
import re

from tools.catalog import COURSE

ROOT = COURSE.parent
STUDIO = ROOT / 'tools/studio'
SUPPLEMENTS = {
    'ch2-2': (('warp-read', '矩阵与线程编号'),),
    'ch2-4': (('warp', '逐束演算'),),
    'ch2-5': (('warp-run', '转置实验'),),
    'ch25-5': (('warp', '比较不同的行跨度'),),
    'ch3-1': (('axes-read', '点积与转置'), ('tp', '分列计算矩阵乘积')),
    'ch3-2': (('gemm', '逐轮计算矩阵乘积'),),
    'ch3-3': (('gemm-scale', '比较输入列数'), ('gemm-roof', '推算时间下界')),
    'ch3-4': (('gemm-run', '矩阵乘法实验'),),
    'ch5-2': (('tp', '按列拼接与逐项求和'),),
    'ch5-4': (('tp-read', '两台设备怎样合算一层'),),
    'ch6-1': (('weights', '从词元编号到模型输出'),),
    'ch6-3': (('weights', '逐词元生成与验算'),),
    'ch6-2': (('axes', '逐项演算例 1'), ('position', '旋转与内积')),
    'ch10-3': (('receipts-read', '辨认一条回执'),),
    'ch10-4': (('receipts-race', '排列四个操作'),),
    'ch9-1': (('streams-time', '画出归还与整批结束的时间线'),),
    'ch14-2': (('streams', '排出读取和改写的次序'), ('streams-time', '比较四种等待方法')),
    'ch16-4': (('streams-time', '复核同一轮内的时刻差'),),
    'ch7-1': (('prefix', '保存页数与复用长度'),),
    'ch9-3': (('prefix', '首步与三步计时'),),
    'ch27-7': (('streams', '核对完成条件'), ('prefix', '计算续算工作量')),
    'ch14-4': (('receipts', '回放两版观测'),),
    'ch15-4': (('receipts', '核对取消与返回'), ('lease', '追踪读取完成的时刻'), ('streams', '两个事件的先后关系')),
    'ch7-3': (('lease', '两种引用的计数'),),
    'ch20-5': (('position', '比较新键与旧键'),),
    'ch6-4': (('axes-tiles', '逐块合并注意力'),),
    'ch8-2': (('batch', '逐轮安排请求'), ('lease-compare', '计算等待格数')),
    'ch8-3': (('batch', '比较两种分配次序'),),
    'ch8-4': (('tp-run', '核对两个进程的通信量'),),
}
LABS = {
    'coding': ('给原书 A、B、C 三题判题', ['ch24-2','ch21-2','ch22-2','ch23-2']),
    'recovery': ('试算本地、重算与迁移', ['ch7-2','ch15-2','ch27-7']),
}


def sections(book):
    titles = {}
    for block in re.split(r'(?=<section class="chapter" id="ch\d+")', book)[1:]:
        chapter = re.match(r'<section class="chapter" id="(ch\d+)"', block)[1]
        titles[chapter] = html.unescape(re.search(r'<h1>(.*?)</h1>', block)[1])
        for anchor, number, name in re.findall(r'<h2 id="(ch\d+-\d+)"><span>([\d.]+)</span>(.*?)</h2>', block):
            if anchor in titles or anchor != 'ch'+number.replace('.', '-') or not anchor.startswith(chapter+'-'):
                raise ValueError('bad textbook section '+anchor)
            titles[anchor] = number+'　'+html.unescape(name)
    if not titles or book.count('<h2 id="ch') != sum('-' in k for k in titles):
        raise ValueError("unrecognized textbook section markup")
    return titles


def validate(rows, lessons, titles):
    unique = set()
    for row in rows:
        key = row['id']
        if key in unique or key not in lessons:
            raise ValueError(f"invalid or repeated reading card {key}")
        unique.add(key)
        if not row["refs"] or len(set(row["refs"])) != len(row["refs"]):
            raise ValueError(f"missing or duplicate section in {key}")
        for ref in row['refs']:
            if ref not in titles or '-' not in ref:
                raise ValueError(f"unknown book section {ref}")
        if not all(row.get(k,'').strip() for k in ('prompt','verify','source')):
            raise ValueError(f"empty reading card {key}")
        path = Path(row["source"])
        if not (ROOT/path).is_file() or path.is_absolute() or '..' in path.parts:
            raise ValueError(f"missing source {path}")
    missing = {key for key, lesson in lessons.items() if lesson.get("reading",True)}-unique
    if missing:
        raise ValueError(f"missing book references {missing}")


def links(row, titles):
    return ''.join(f'<a href="#read-{ref}">{html.escape(titles[ref])}</a>' for ref in row['refs'])


def load_reading(catalog):
    book=(COURSE/'textbook.html').read_text(encoding="utf-8")
    titles=sections(book)
    rows=json.loads((COURSE/'reading.json').read_text(encoding='utf-8'))
    lessons={c["id"]:c for c in catalog["lessons"]}
    validate(rows,lessons,titles)
    reciprocal={}
    for row in rows:
        key=row['id']
        for ref in row['refs']:
            reciprocal.setdefault(ref,[]).append((key, f'实验 {key}　'+lessons[key]["title"]))
    for lab, (name, refs) in LABS.items():
        for ref in refs:
            if ref not in titles:
                raise ValueError(f"missing capstone {ref}")
            reciprocal.setdefault(ref,[]).append((lab,name))
    for ref in dict.fromkeys([*reciprocal, *SUPPLEMENTS]):
        controls = ''.join(f'<button type="button" data-join="{k}">{html.escape(label)} ↗</button>'
                           for k, label in reciprocal.get(ref, ()))
        for target, label in SUPPLEMENTS.get(ref, ()):
            controls += f'<button type="button" data-supplement="{target}">{html.escape(label)} ↗</button>'
        pos=book.index('</h2>',book.index(f'<h2 id="{ref}">'))+len('</h2>')
        book=book[:pos]+'<div class="turnlab-links"><b>TurnLab</b>'+controls+'</div>'+book[pos:]
    # Keep the user's file intact. The sandbox receives only this book's progress.
    if book.count('<script>')!=1 or book.count("if(location.hash!=='#'+id)location.hash=id")!=1:
        raise ValueError("check textbook navigation before embedding a new edition")
    book=book.replace('localStorage.', 'turnlabStorage.')
    book=book.replace("if(location.hash!=='#'+id)location.hash=id","turnlabReport('position',id)")
    book=book.replace("lastChapter=id\n", "lastChapter=id\n    turnlabReport('chapter',chapters[id]?.id||'top')\n")
    bridge=(STUDIO/'inside-book.js').read_text(encoding='utf-8')
    book=book.replace('<script>', '<script>'+bridge+'</script>\n<script>',1)
    style=(STUDIO/'inside-book.css').read_text(encoding='utf-8')
    book=book.replace('</head>','<style>'+style+'</style></head>',1)
    return dict(book=book, titles=titles, rows={r['id']:r for r in rows},
                labRefs={key: refs for key, (_, refs) in LABS.items()},
                problems=book.count('class="quiz"'), figures=book.count('class="lab"'))
