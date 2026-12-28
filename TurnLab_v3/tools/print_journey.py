"""Print the current offline worksheet with Chrome's native CJK text rendering."""
import argparse
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / 'output/pdf/TurnLab_综合实验学案.pdf'


def render(channel):
    with sync_playwright() as p:
        browser = p.chromium.launch(channel=channel)
        try:
            page = browser.new_page()
            page.goto((ROOT/'TurnLab_v3_实验课.html').as_uri()+'#journey-sheet')
            page.locator('.j-sheet').wait_for()
            page.emulate_media(media='print')
            page.evaluate("document.fonts.ready")
            assert not page.locator('.j-solutions').is_visible()
            assert page.locator('.j-grid').is_visible()
            page.evaluate("document.title='两次推理之间　综合实验学案'")
            footer = ('<div style="width:100%;display:flex;justify-content:space-between;'
                      'margin:0 16mm;padding-top:5pt;border-top:1px solid #9aafc0;'
                      'font:9pt sans-serif;color:#34526f"><span>TurnLab　·　综合实验学案</span>'
                      '<span><span class="pageNumber"></span>　/　<span class="totalPages"></span></span></div>')
            return page.pdf(format='A4', print_background=True, display_header_footer=True,
                            header_template='<div></div>', footer_template=footer,
                            margin=dict(top='15mm', bottom='18mm', left='16mm', right='16mm'))
        finally:
            browser.close()


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--channel', help='For installed Google Chrome use --channel chrome.')
    ap.add_argument('--out', type=Path, default=OUTPUT)
    args = ap.parse_args()
    if args.out.suffix.lower() != '.pdf':
        ap.error('output must be a PDF file')
    data = render(args.channel)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(data)
    print(args.out, len(data), 'bytes')
