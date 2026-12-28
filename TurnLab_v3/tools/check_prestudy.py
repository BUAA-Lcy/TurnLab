"""Exercise the offline preparatory questions in the desktop and phone readers."""
import argparse
import json
from pathlib import Path
import sys

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import prestudy, reading
from tools.check_journey import DESK, PHONE, check_book_section, download, follow_reference

TOPICS = prestudy.material(reading.sections((prestudy.COURSE / 'textbook.html').read_text(encoding='utf-8')))
ROWS = [('prep-' + t['slug'] + ('-2' if i else ''), t, q)
        for t in TOPICS for i, q in enumerate(t['questions'])]
TABLE = 't => Array.from(t.rows, r => Array.from(r.cells, c => c.textContent))'


def answer(page, value):
    field = page.locator('.ps-row input')
    field.fill(str(value))
    field.press('Enter')


def visit(page, mobile, route, target):
    """Follow one reference and return to the same question, including the variant."""
    embedded = target.startswith('ch') and not mobile
    href = ('#read-' if embedded else '#') + target
    page.locator(f'.ps-follow a[href="{href}"]').click()
    back = page.locator('#r-return' if embedded else 'a.ps-back')
    if embedded:
        check_book_section(page, '#'+target)
    else:
        expect(page.locator('#'+target)).to_be_in_viewport()
    expect(back).to_have_attribute('href', '#'+route)
    back.click()
    expect(page.locator('.ps-study nav a[aria-current]')).to_have_attribute('href', '#'+route)


def questions(page, mobile):
    loc = page.locator
    loc('#feed a[href="#prep"]' if mobile else '#s-lab a[href="#prep"]').click()
    expect(loc('.ps-grid h2')).to_have_text(prestudy.GROUPS)
    assert loc('.ps-unit a').evaluate_all('xs => xs.map(x=>x.hash)') == ['#'+k for k, _, _ in ROWS]
    loc('.ps-summary a').click()
    field, status = loc('.ps-row input'), loc('.ps-status')
    for i, (route, t, q) in enumerate(ROWS):
        expect(loc('#ps-ask')).to_have_text(q['ask'])
        expect(loc('.ps-study h1')).to_have_text(t['name'])
        expect(loc('.ps-spread section:first-child > p').first).to_have_text(t['stem'])
        expect(loc('.ps-hint p')).to_have_text(q['hint'])
        assert loc('.ps-study table').evaluate(TABLE) == t['table'], route
        expect(loc('.ps-row span')).to_have_text(q['unit'])
        expect(field).to_have_value('')
        expect(loc('.ps-analysis p')).to_be_hidden()
        if i == 0:
            for value in ('', '-1', '1.0', '１字节', '1e2', '1000000'):
                answer(page, value)
                expect(field).to_have_attribute('aria-invalid', 'true')
                expect(status).to_contain_text('未记录')
            page.reload()
            expect(field).to_have_value('')
            expect(status).to_be_empty()
            loc('.ps-hint summary').click()
            expect(loc('.ps-hint p')).to_be_visible()
        answer(page, q['error'])
        expect(status.locator('.ps-wrong')).to_contain_text(q['why'])
        expect(loc('.ps-analysis p')).to_be_hidden()
        if i == 0:
            loc('.ps-top a').click()
            expect(loc('.ps-summary a')).to_have_attribute('href', '#'+route)
            expect(loc('.ps-unit a').first).to_have_text('待订正')
            loc('.ps-summary a').click()
            expect(field).to_have_value(str(q['error']))
            answer(page, '1234567')
            expect(status).to_contain_text('未记录')
            page.reload()
            expect(field).to_have_value(str(q['error']))
            answer(page, '999999')
            expect(status).to_contain_text(q['hint'])
            field.fill('  '+''.join(chr(ord(c)+65248) for c in str(q['key']))+'  ')
            loc('.ps-row button').click()
        else:
            answer(page, q['key'])
        expect(status.locator('.ps-right b')).to_have_text('已订正')
        expect(loc('.ps-analysis p')).to_be_visible()
        expect(loc('.ps-analysis p')).to_have_text(q['solution'])
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), route
        # Alternate which half of the pair opens the upper volume.
        visit(page, mobile, route, t['section'] if i % 4 in (0, 3) else t['target'])
        expect(field).to_have_value(str(q['key']))
        expect(status.locator('small')).to_have_text(f"首次填写 {q['error']}　最近填写 {q['key']}")
        link = loc('.ps-follow .ps-next')
        follow_reference(link, mobile)
    expect(loc('.ps-summary a')).to_have_attribute('href', '#c00')
    page.reload()
    expect(loc('.ps-unit a.ps-right')).to_have_count(24)
    loc('.ps-unit a').first.click()
    answer(page, ROWS[0][2]['error'])
    page.reload()
    expect(status).to_contain_text(ROWS[0][2]['why'])


def backups(page):
    loc = page.locator

    def restore(pack, count):
        loc('#import').set_input_files(dict(name='state.json', mimeType='application/json',
                                            buffer=json.dumps(pack).encode()))
        expect(loc('#sheetbody')).to_contain_text(f'另有 {count} 问课前自测')
        loc('#confirm-import').click()
        expect(loc('#confirm-import')).to_be_hidden()

    def backup():
        pack = json.loads(download(page, '[data-action=backup]'))
        loc('#sheetbar button').click()
        return pack

    original = backup()
    expected = {k: dict(first=q['error'], last=q['key'] if i else q['error'])
                for i, (k, _, q) in enumerate(ROWS)}
    assert original['state']['prep'] == expected
    old = dict(format='turnlab/phone/1', state=dict(pos={}, notes={'ch1-3': '查下标'}, scores={'q1': 'again'}))
    restore(old, 0)
    # Test first and last independently. A bad row must not overwrite the local record.
    first, _, q = ROWS[0]
    invalid = [None, '2', True, 0.5, -1, 1000000, [], {}]
    incoming = {'unknown': dict(first=0, last=1), first: dict(first=q['key'], last=q['key'], score=False)}
    for i, value in enumerate(invalid, 1):
        incoming[ROWS[2*i-1][0]] = dict(first=value, last=1)
        incoming[ROWS[2*i][0]] = dict(first=1, last=value)
    partial = dict(format=old['format'], state=dict(pos={}, notes={}, scores={}, prep=incoming))
    restore(partial, 1)
    changed = backup()['state']
    assert changed['prep'] == {**expected, first: dict(first=q['key'], last=q['key'])}
    page.goto(PHONE+'#prep')
    expect(loc('.ps-unit a').first).to_have_text('答对')
    page.goto(PHONE+'#self')
    restore(original, 24)
    page.reload()
    restored = backup()['state']
    assert restored['prep'] == expected
    assert restored['notes']['ch1-3'] == '查下标' and restored['scores'] == {'q1': 'again'}


def static(page):
    page.goto(PHONE)
    body = page.locator('details.ps-print')
    body.locator(':scope > summary').click()
    expect(body.locator('h3')).to_have_count(len(TOPICS))
    targets = ['#'+key for t in TOPICS for key in (t['section'], t['target'])]
    assert body.locator('a').evaluate_all('xs => xs.map(x=>x.hash)') == targets
    for i, t in enumerate(TOPICS):
        assert body.locator('table').nth(i).evaluate(TABLE) == t['table']
    text = body.inner_text()
    for i, (_, _, q) in enumerate(ROWS):
        assert q['ask'] in text, q['ask']
        answer = body.locator('details').nth(i)
        answer.locator('summary').click()
        expect(answer.locator('p')).to_be_visible()
        expect(answer.locator('p')).to_have_text(q['solution'])
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')


def check(browser, mobile, script=True):
    ctx = browser.new_context(viewport=dict(width=320 if mobile else 1360, height=850),
                              is_mobile=mobile, has_touch=mobile, java_script_enabled=script)
    issues = []
    ctx.on('request', lambda r: issues.append(r.url) if r.url.startswith(('http:', 'https:')) else None)
    ctx.route('http*://**/*', lambda route: route.abort())
    page = ctx.new_page()
    page.on('pageerror', lambda e: issues.append(str(e)))
    page.set_default_timeout(10000)
    page.set_default_navigation_timeout(30000)
    label = 'static phone' if not script else 'phone' if mobile else 'desktop'
    try:
        if not script:
            static(page)
        else:
            page.goto((PHONE if mobile else DESK)+'#home')
            questions(page, mobile)
            if mobile:
                page.goto(PHONE+'#self')
                backups(page)
            md = download(page, '[data-action=markdown]' if mobile else '#s-export')
            assert '## 课前自测' in md and '待订正 1 问' in md and '已订正 23 问' in md
            for i, (_, t, q) in enumerate(ROWS):
                first = q['error']
                last = q['key'] if i else first
                kind = '变式' if i % 2 else '基础'
                assert f"{t['name']}（{kind}）　首次 {first}，最近 {last}，参考值 {q['key']} {q['unit']}" in md
            assert '复习原理篇 '+ROWS[0][1]['book']+'，再读实验篇 '+ROWS[0][1]['lab'] in md
        assert not issues, issues
    except Exception:
        print(label, page.url, issues)
        raise
    finally:
        ctx.close()
    print('OK:', label, '24 prompts, tables and solutions.' if not script else
          '24 questions, targeted hints, corrections, 24 return trips, reload and export.' +
          (' Backup migration, filters and restore.' if mobile else ''))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--channel')
    parser.add_argument('--webkit', action='store_true')
    args = parser.parse_args()
    with sync_playwright() as pw:
        browser = pw.webkit.launch() if args.webkit else pw.chromium.launch(channel=args.channel)
        try:
            check(browser, False)
            check(browser, True)
            check(browser, True, False)
        finally:
            browser.close()


if __name__ == '__main__':
    main()

