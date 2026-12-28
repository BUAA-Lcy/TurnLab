"""Check the two offline tensor-parallel lessons against the Python examples and raw record."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import sys

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.check_journey import DESK, PHONE, check_book_section, download, follow_reference
from tools.check_sync import answers
from turnlab import tp, tp_run

NOTES = {'tp': '交换的是两列还是两个部分积？', 'tp-run': '两层合计参加十二次通信。',
         'tp-read': '各进程只保留一个键值头。'}
REFS = {'ch3-1':'tp','ch5-2':'tp','ch5-4':'tp-read','ch8-4':'tp-run','c05s2':'tp','c10s3':'tp'}


def visit(page, route):
    page.locator(f'.tp-book .j-nav a[href="#{route}"]').click()
    expect(page.locator('.tp-book .j-nav a[aria-current]')).to_have_attribute('href', '#'+route)


def check_math(page):
    rows = page.evaluate("""() => {
      const select=(id,v)=>{
        const el=document.querySelector('#tp-'+id)
        el.value=v
        el.dispatchEvent(new Event('change'))
      }
      const values=grid=>Array.from(grid.querySelectorAll('b'),b=>Number(b.textContent.replace('−','-')))
      const rows=[]
      for(let bias=-30;bias<=0;bias++){
        select('bias',bias)
        const correct=[],wrong=[]
        for(let k=0;k<4;k++){
          select('cell',k)
          correct.push(values(document.querySelectorAll('#tp-ways .tp-mats')[1]))
          const eq=[...document.querySelectorAll('#tp-ways .j-eq b')].map(b=>b.textContent)
          if(eq.length!==2||eq[0]!==eq[1])throw Error('两种算法的值不同')
          const dest=[...document.querySelectorAll('#tp-ways .tp-grid')].at(-1)
          if(eq[0]!==dest.querySelector('.tp-hit').textContent||
              [...dest.querySelectorAll('b')].indexOf(dest.querySelector('.tp-hit'))!==k)throw Error('标记错误')
        }
        for(const key of ['flat','late_relu','double_bias']){
          select('fault',key)
          wrong.push([values(document.querySelector('#tp-wrong .tp-grid:last-child')),
            Number(document.querySelector('#tp-wrong [data-count]').dataset.count)])
        }
        rows.push([correct,wrong])
      }
      return rows
    }""")
    for bias,(correct,wrong) in enumerate(rows,-30):
        e = tp.example(bias)
        assert correct == [sum(e['parts'][0]+e['parts'][1]+e['y'], [])]*4
        for (values,count), key in zip(wrong,('flat','late_relu','double_bias'), strict=True):
            assert values == sum(e[key], [])
            assert count == sum(x != y for x,y in zip(values, sum(e['y'], []), strict=True))
    page.locator('#tp-reset').click()
    expect(page.locator('#tp-wrong [data-count]')).to_have_attribute('data-count','4')
    page.locator('#tp-try').click()
    expect(page.locator('#tp-wrong [data-count]')).to_have_attribute('data-count','0')


def check_times(page, d):
    loc = page.locator
    for i in range(12):
        loc('#tp-event').select_option(str(i+1))
        for m,run in enumerate(d['ranks'][0]['runs']):
            dims = run['events'][i][2]
            values = loc(f'#tp-traffic tbody tr td:nth-child({m+2})').all_text_contents()
            assert values == [' × '.join(map(str,dims)), f'{4*dims[0]*dims[1]*dims[2]:,} B',
                              ('86,016 B','114,688 B')[m], f'{run["parameters"]:,}']
    result = tp_run.compare(d)
    for i, (a,b) in enumerate(result['pairs']):
        loc('#tp-round').select_option(str(i+1))
        ns = [run['ns'][i] for r in d['ranks'] for run in r['runs']] + [a,b]
        times = loc('#tp-time table').first.locator('tbody td:not(:first-child)').all_text_contents()
        assert times[:6] == [f'{t/1e6:.6f}' for t in ns]
        assert loc('#tp-time .j-box b').text_content().replace('−','-') == f'{(a-b)/1e6:+.6f} ms'
    assert loc('#tp-time p b').text_content().replace('−','-') == f'{result["paired"]/1e6:+.6f} ms'
    expect(loc('#tp-proof')).to_contain_text('3/32')


def check_files(page, d):
    field, status = page.locator('#tp-file'), page.locator('#tp-status')

    def upload(raw, valid):
        field.set_input_files(dict(name='tp.json', mimeType='application/json', buffer=raw))
        expect(status).to_contain_text('核对通过' if valid else '核对未通过', timeout=12000)
        expect(page.locator('#tp-machine')).to_contain_text('所选文件' if valid else '随书记录')

    raw = tp_run.SAMPLE.read_bytes()
    changed = deepcopy(d)
    changed['ranks'][0]['hardware'] = '<b>text</b>'
    changed['ranks'][0]['runs'][0]['ns'][0] += 10000000
    upload(json.dumps(changed).encode(), True)
    assert not page.locator('#tp-machine b').count()
    check_times(page, changed)
    page.locator('#tp-clear').click()
    expect(status).to_be_empty()
    bad = [b'{"schema":1,'+raw[1:], b'x'*(1024*1024+1)]
    for path, value in [(('orders',0),['reduce','gather']), (('questions',0),[8,31]),
                        (('ranks',0,'runs',0,'data'),d['ranks'][1]['runs'][0]['data']),
                        (('ranks',1,'runs',1,'ns',12),0), (('ranks',1,'rank'),True),
                        (('ranks',1,'runs',0,'events',0,2),[32,5,32])]:
        copy = deepcopy(d)
        obj = copy
        for k in path[:-1]:
            obj = obj[k]
        obj[path[-1]] = value
        bad.append(json.dumps(copy).encode())
    for blob in bad:
        upload(raw, True)
        upload(blob, False)
    check_times(page, d)


def check_reading(page, mobile):
    loc = page.locator
    answers(loc('.tp-book'))
    assert loc('.tp-book .p-handout details li').count() == 6
    sources = loc('[data-tp-src]')
    assert sources.count() == 6
    for el in sources.all():
        path = el.get_attribute('data-tp-src')
        el.click()
        code = loc('#sheetbody pre' if mobile else '#hits pre')
        expect(code).to_be_visible()
        assert code.text_content().strip() == (ROOT/path).read_text(encoding='utf-8').strip()
        loc('#sheetbar button' if mobile else '#close').click()
    for i,(section,route) in enumerate(REFS.items()):
        link = loc('.tp-book .j-refs a').nth(i)
        assert link.text_content() not in ('','undefined')
        follow_reference(link, mobile)
        if section.startswith('ch') and not mobile:
            check_book_section(page, '#'+section)
            page.frame_locator('#r-frame').locator(
                f'#{section} + .turnlab-links [data-supplement="{route}"]').click()
        elif section.startswith('ch'):
            expect(loc('#'+section)).to_be_in_viewport()
            loc(f'#{section} + .pair a[href="#{route}"]').tap()
        else:
            expect(loc('#'+section)).to_be_in_viewport()
            loc(f'#{section[:3]} a[href="#tp"]').first.click()
        expect(loc('.tp-book .j-nav a[aria-current]')).to_have_attribute('href','#'+route)


def phone_check(page):
    for width in (320,360,390,430):
        page.set_viewport_size(dict(width=width,height=745))
        for route in NOTES:
            visit(page,route)
            page.locator('.tp-book details').evaluate_all('xs=>xs.forEach(x=>x.open=true)')
            for size in (16,18,20,22):
                assert page.evaluate("""n=>{
                    document.documentElement.style.setProperty('--read',n+'px')
                    return document.documentElement.scrollWidth<=innerWidth
                }""",size), (width,route,size)
    page.goto(PHONE+'#self')
    backup = download(page, '[data-action=backup]')
    assert json.loads(backup)['state']['journey']['tp']['notes'] == NOTES
    page.locator('#sheetbar button').click()
    page.goto(PHONE+'#tp')
    for route in NOTES:
        visit(page,route)
        page.locator('#tp-note').fill('')
    page.goto(PHONE+'#self')
    page.locator('#import').set_input_files(dict(
        name='notes.json',mimeType='application/json',buffer=backup.encode('utf-8')))
    page.locator('#confirm-import').click()
    expect(page.locator('#confirm-import')).to_be_hidden()
    page.goto(PHONE+'#tp')
    for route,text in NOTES.items():
        visit(page,route)
        expect(page.locator('#tp-note')).to_have_value(text)
    page.goto(PHONE+'#self')


def check(browser,mobile):
    ctx = browser.new_context(viewport=dict(width=390 if mobile else 1360,height=850),
                              is_mobile=mobile,has_touch=mobile)
    issues = []
    ctx.on('request',lambda req: issues.append(req.url) if req.url.startswith(('http:','https:')) else None)
    ctx.route('http*://**/*',lambda r: r.abort())
    page = ctx.new_page()
    page.on('pageerror', lambda exc: issues.append(str(exc)))
    page.set_default_timeout(9000)
    try:
        page.goto((PHONE if mobile else DESK)+'#home')
        page.locator('a[href="#tp"]:visible').first.click()
        for route,text in NOTES.items():
            visit(page,route)
            page.locator('#tp-note').fill(text)
            if route=='tp':
                check_math(page)
            elif route=='tp-run':
                check_files(page,tp_run.load(tp_run.SAMPLE))
            else:
                check_reading(page,mobile)
        page.reload()
        for route,text in NOTES.items():
            visit(page,route)
            expect(page.locator('#tp-note')).to_have_value(text)
        if mobile:
            phone_check(page)
        md = download(page, '[data-action=markdown]' if mobile else '#s-export')
        assert all(text in md for text in NOTES.values())
        assert not issues, issues
    finally:
        ctx.close()
    print('OK:', 'phone' if mobile else 'desktop',
          '124 cells, 93 wrong examples, 12 events, 20 pairs, 8 rejected files, 6 sources, 6 links and 3 notes.')


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--channel')
    ap.add_argument('--webkit',action='store_true')
    args = ap.parse_args()
    with sync_playwright() as pw:
        browser = pw.webkit.launch() if args.webkit else pw.chromium.launch(channel=args.channel)
        try:
            for mobile in (False,True):
                check(browser,mobile)
            page = browser.new_page(java_script_enabled=False, viewport=dict(width=320,height=740))
            page.goto(PHONE)
            summary = page.locator('summary#tp')
            summary.click()
            answers(summary.locator('..'))
            assert page.locator('#tp-run ~ .j-table tbody tr').count() == 20
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
            print('OK: no-script mobile lesson, solutions and 20 rows.')
        finally:
            browser.close()


if __name__ == '__main__':
    main()
