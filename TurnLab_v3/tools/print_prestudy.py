"""Typeset four A4 practice pages and four answer pages directly from the two readers' source."""
import argparse
from html import escape
from pathlib import Path
import sys

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.prestudy import GROUPS, material, asset
from tools.reading import sections

OUTPUT = ROOT / 'output/pdf/TurnLab_课前自测学案.pdf'
TIPS = (
    '写出计算式和单位。下标从几开始？数一次元素，再数一次字节。',
    '在表中圈出参与计算的数。条件改变时，把不能沿用的部分划去。',
    '把各项工作画在同一条时间轴上。求平均数时，标明每个权重的意义。',
    '逐项写明排序的对象、相减的方向和总数。检查同一行或同一列表示什么。',
)
ORAL = (
    '合上书，解释下标和存储偏移有什么区别。哪一种变化会使二者的对应关系改变？',
    '合上书，解释整页复用的限制。若改变保存的内容，结论是否仍然成立？',
    '合上书，说明一个工具已完成而调度器仍在等待的原因。怎样测得这段时间？',
    '合上书，分别举出一个需要保持配对关系、一个需要保留逐个任务结果的例子。',
)


def block(t, n, answer):
    book, lab = t['book'].split('　')[0], t['lab'].split('　')[0]
    heading = (f'<div class="caption"><h2><b>{n:02}</b>{escape(t["name"])}</h2>'
               f'<span>原理篇 {book}　·　实验篇 {lab}</span></div>')
    qs = t['questions']
    rows = ''.join(f'<p class="question"><span>({i})</span>'
                   f'{escape(q["solution" if answer else "ask"])}</p>' for i, q in enumerate(qs, 1))
    if answer:
        errors = ''.join(f'<p><b>({i}) 若填 {q["error"]}</b>{escape(q["why"])}</p>'
                         for i, q in enumerate(qs, 1))
        content = rows + '<div class="contrast">' + errors + '</div>'
    else:
        cells = []
        for i, row in enumerate(t['table']):
            tags = ['th' if i == 0 or j == 0 else 'td' for j in range(len(row))]
            cells.append('<tr>'+''.join(f'<{tag}>{escape(c)}</{tag}>' for c, tag in zip(row, tags))+'</tr>')
        content = (f'<div><p>{escape(t["stem"])}</p><table>{"".join(cells)}</table></div>'
                   f'<div>{rows}</div>')
    return f'<section>{heading}<div class="body">{content}</div></section>'


def paper():
    topics = material(sections((ROOT/'course/textbook.html').read_text(encoding='utf-8')))
    parts = ['<!doctype html><html lang="zh-CN"><meta charset="utf-8">',
             '<title>TurnLab · 课前自测学案</title><style>', asset('paper.css'), '</style><body>']
    if [t['group'] for t in topics] != [g for g in GROUPS for _ in range(3)]:
        raise ValueError('每组排三题，请检查分组。')
    for answer in (False, True):
        for i, name in enumerate(GROUPS):
            page = i + (5 if answer else 1)
            label = '参考解答' if answer else '课前自测'
            aside = f'对照第 {page-4} 页' if answer else '姓名　　　　　　　　日期　　　　　'
            footer = '根据原错答，另换一组数据复算。' if answer else f'先列式，再核对第 {page+4} 页。'
            parts.append(f'<article class="{"key" if answer else "ex"}">'
                         f'<header><b>TurnLab　自学教材　 /　 {label}</b><span>第{"一二三四"[i]}单元　·　每题两问</span></header>'
                         f'<div class="title"><h1>{name}</h1><span>{aside}</span></div>'
                         f'<p class="lead">{(ORAL if answer else TIPS)[i]}</p>')
            parts.extend(block(topics[k], k+1, answer) for k in range(3*i, 3*i+3))
            parts.append(f'<footer><span>{footer}</span><b>{page:02}　/　08</b></footer></article>')
    return ''.join(parts) + '</body></html>'


def render(channel):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=channel)
        try:
            page = browser.new_page(locale='zh-CN')
            page.emulate_media(media='print')
            page.set_content(paper())
            page.evaluate('document.fonts.ready')
            gaps = page.locator('section').evaluate_all("""nodes => nodes.map(node => {
                const next = node.nextElementSibling.getBoundingClientRect().top
                const content = node.querySelector('.body').getBoundingClientRect().bottom
                return Math.round(next - content)
            })""")
            print('Section clearances (px)', gaps)
            if len(gaps) != 24 or min(gaps) < 6:
                raise ValueError('版面间距不足。请检查所装的中文字体。')
            return page.pdf(format='A4', print_background=True, prefer_css_page_size=True)
        finally:
            browser.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--channel', help='For installed Google Chrome use --channel chrome.')
    parser.add_argument('--out', type=Path, default=OUTPUT)
    args = parser.parse_args()
    if args.out.suffix.lower() != '.pdf':
        parser.error('output must be a PDF file')
    pdf = render(args.channel)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(pdf)
    print(args.out, len(pdf), 'bytes')

