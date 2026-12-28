"""Print the three-page rotation worksheet, validating the illustrations and numerical key."""
import argparse
from math import cos, pi, sin
from pathlib import Path
import sys

import numpy as np
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from turnlab.position import logits
from turnlab.page_task import cases
from turnlab.resume import ATOL, RTOL
from turnlab.common import read

TEMPLATE = ROOT / 'tools/position_sheet.html'
OUTPUT = ROOT / 'output/pdf/TurnLab_旋转位置学案.pdf'


def check_worksheet(page):
    def table(selector):
        return page.locator(selector+' tbody tr').evaluate_all(
            """rows=>rows.map(row=>Array.from(row.cells,td=>td.textContent.replaceAll('−','-')))""")

    circles = table('#circle')
    assert page.locator('#blanks svg').count() == 3 and page.locator('#blanks line').count() == 0
    assert len(circles) == 3
    for i, ((_, m, n, delta, dot), (q,k)) in enumerate(zip(circles, [(4,1),(11,8),(1,1)])):
        assert [int(m),int(n),int(delta),int(dot)] == [q,k,k-q,round(cos((k-q)*pi/2))]
        xy = page.locator('#answers svg').nth(i).locator('line').evaluate_all(
            """xs=>xs.map(l=>[+l.getAttribute('x2'),+l.getAttribute('y2')])""")
        assert xy == [[round(57*cos(t*pi/2)),round(-57*sin(t*pi/2))] for t in (q,k)]

    record = read(ROOT/'examples/position.json')
    samples = next(group['examples'] for group in record['groups'] if group['reuse']==2)
    rows = next(item['rows'] for item in samples if (item['page'],item['pos'])==(2,13))
    for mode, output in [('full', table('article:nth-child(2) .sheet:first-of-type')[3][1:]),
                         ('reset',page.locator('#dots').text_content()[1:-1].replace('−','-').split(', '))]:
        assert output == [f'{v:.3f}' for v in rows[mode]['dots']]
    expected = []
    for reuse in [4, 2]:
        scores = logits(reuse)
        ref = scores['full'].astype(np.float64)
        for mode, title in [('shift','全部加 7'),('reset','后缀归零')]:
            if reuse==2 and mode=='shift':
                continue
            values = scores[mode]
            ok = abs(values-ref) <= ATOL + RTOL * abs(ref)
            same = values.argmax(1) == ref.argmax(1)
            valid = ok.all(1)
            if reuse==2:
                i = cases().index((2,13))
                assert same[i] and values[i].argmax()==6 and not ok[i].any()
            expected.append([str(reuse),title,str(valid.sum()),str(same.sum()),str((same & ~valid).sum())])
    assert table('#result')==expected
    gaps = page.locator('article').evaluate_all("""xs=>xs.map(x=>
        x.querySelector('footer').getBoundingClientRect().top-x.querySelector('main').getBoundingClientRect().bottom)""")
    if len(gaps)!=3 or min(gaps)<8:
        raise ValueError(f'正文与页脚间距不足，请检查字体和分页。间距为 {gaps} px。')
    print('Verified six graphs and the answer tables. Footer gaps (px)',gaps)

def render(channel):
    with sync_playwright() as p:
        browser = p.chromium.launch(channel=channel)
        try:
            page = browser.new_page(locale='zh-CN')
            page.emulate_media(media='print')
            page.goto(TEMPLATE.as_uri())
            page.evaluate('document.fonts.ready')
            check_worksheet(page)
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
