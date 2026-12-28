"""Print the editable three-page matrix worksheet with a local CJK-capable Chrome.

From the project directory, run python3 tools/print_gemm.py --channel chrome.
"""
import argparse
from pathlib import Path
import sys

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from turnlab import gemm, gemm_bench

TEMPLATE = ROOT / 'tools/gemm_sheet.html'
OUTPUT = ROOT / 'output/pdf/TurnLab_矩阵乘法学案.pdf'


def check_worksheet(page):
    """Check printed figures against the lesson code, including signs and padding."""
    def table(selector):
        return page.locator(selector + ' tbody tr').evaluate_all(
            """rows => rows.map(r => [...r.querySelectorAll('td')].map(
                cell => cell.textContent.replaceAll('−', '-').replaceAll(' ', '')))""")

    def compare(selector, rows):
        if table(selector) != [[str(x) for x in row] for row in rows]:
            raise ValueError(f'请按 turnlab.gemm 核对表格 {selector}')

    for example in ('basic', 'edge'):
        a, b = gemm.EXAMPLES[example]
        compare(f'#{example}-a', a)
        compare(f'#{example}-b', b)

    first, last = [[x for row in s['partial'] for x in row] for s in gemm.trace()['steps']]
    compare('#sums', [first, [y-x for x, y in zip(first, last)], last])

    def pair(numbers):
        return '，'.join('0*' if n is None else str(n) for n in numbers)

    rows, previous = [], 0
    for s in gemm.trace('edge', 2, 4)['steps']:
        rows.append([pair(s['a'][0]), pair(r[0] for r in s['b']),
                     s['value']-previous, s['value']])
        previous = s['value']
    compare('#corner', rows)

    rows = []
    for n in (16, 17):
        t = gemm.count(128, n, 128)
        rows.append([t['gx'], t['load_a'], t['load_b'], t['writes'],
                     f"{t['tiled']/1024:g}", f"{100*t['useful']/t['slots']:g}%"])
    compare('#requests', rows)
    if page.locator('.data tbody th').all_text_contents() != list(gemm_bench.METHODS):
        raise ValueError('实验记录表与计时程序的算法不一致')
    compare('.data', [[''] * 6 for _ in gemm_bench.METHODS])

    gaps = page.locator('article').evaluate_all("""articles => articles.map(a =>
        a.querySelector('footer').getBoundingClientRect().top -
        a.querySelector('main').getBoundingClientRect().bottom)""")
    if len(gaps) != 3 or min(gaps) < 8:
        raise ValueError(f'正文与页脚间距不足，请检查中文字体和分页。间距为 {gaps} px。')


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
