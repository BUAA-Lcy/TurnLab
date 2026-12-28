"""Compare both offline page-lifetime lessons with the independently checked Python runs."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import re
import sys

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.check_journey import DESK, PHONE, check_book_section, download, follow_reference
from turnlab import lease, lease_device

TABS = ('lease-read', 'lease', 'lease-compare', 'lease-run')
CONTROLS = ('pages', 'readers', 'need')
SOURCES = ('turnlab/page_pool.py', 'turnlab/lease.py', 'turnlab/lease_device.py',
           'practice/lease_starter.py', 'practice/lease_check.py', 'practice/lease_solution.py')
NOTES = {'3-1-1': '取消甲后，仍有 <b>一次读取</b>。',
         '3-2-1': '第一次读完仍不能归还尾页。', '5-2-2': '乙尚未结束，丙已可取得两个空闲页。'}


def visit(page, tab):
    page.locator(f'.le-book .j-nav a[href="#{tab}"]').click()
    expect(page.locator('.le-book .j-nav a[aria-current="page"]')).to_have_attribute('href', '#'+tab)


def choose(page, case):
    for key in CONTROLS:
        select = page.locator('select#le-'+key)
        value = str(case[key])
        if select.input_value() != value:
            select.select_option(value)
    chosen = [page.locator('#le-'+key).input_value() for key in CONTROLS]
    assert chosen == [str(case[k]) for k in CONTROLS]
    return '-'.join(chosen)


def shown(value):
    return '—' if value is None else str(value)


# Scrub the visible control and read the rendered table, without accessing the
# JS model. In particular, zero is not interchangeable with an empty cell.
SCRUB = """root => {
    const q = selector => root.querySelector(selector)
    const text = selector => q(selector).textContent.trim()
    return Array.from({length:9}, (_, t) => {
        const slider = q('#le-t')
        slider.value = t
        slider.dispatchEvent(new Event('input', {bubbles:true}))
        const rows = Array.from(root.querySelectorAll('#le-pool tbody tr'),
            tr => [Array.from(tr.cells, c => c.textContent.trim()),
                   ...['le-free','le-hold','le-risk'].map(k => tr.classList.contains(k))])
        const paths = Array.from(root.querySelectorAll('#le-logic > div:nth-child(even)'),
            div => Array.from(div.children, item => item.textContent.trim()))
        const lookup = Array.from(root.querySelectorAll('[data-le-slot]'), button => {
            button.click()
            const cell = q('#le-pool .le-point')
            return [cell.parentElement.sectionRowIndex, cell.cellIndex-1,
                    Number(button.querySelector('b').textContent), cell.textContent.trim()]
        })
        return [Number(q('#le-t').value), q('#le-prev').disabled, q('#le-next').disabled,
                text('#le-free'), text('#le-admit'), text('#le-read'), rows, paths, lookup]
    })
}"""


def check_pages(page, cases):
    loc = page.locator
    slider = loc('input[type=range]#le-t')
    expect(slider).to_have_attribute('min', '0')
    expect(slider).to_have_attribute('max', '8')
    note = loc('#le-note')
    total = 0
    for case in cases:
        key = choose(page, case)
        expect(note).to_have_value('')
        if key in NOTES and key != '5-2-2':
            note.fill(NOTES[key])
        for method in lease.POLICIES:
            loc(f'[data-le-method="{method}"]').click()
            actual = loc('.le-body').evaluate(SCRUB)
            for frame, state in zip(case[method]['frames'], actual, strict=True):
                t = frame['t']
                mean = frame['observed']['mean'] if frame['observed'] else None
                rows = []
                for i, cells in enumerate(frame['cells']):
                    refs, holds = frame['refs'][i], frame['holds'][i]
                    risk = method == 'unsafe' and t >= 3 and bool(frame['pending']) and i == 1
                    rows.append([[str(i), *map(shown, cells), str(refs), str(holds)], not refs, bool(holds), risk])
                paths = [[f'{name} → {nums}' for name, nums in frame[k].items()] for k in ('tables', 'pending')]
                expected = [t, t == 0, t == 8, str(frame['free']), shown(frame['admitted']), shown(mean), rows, paths]
                name = frame['observed']['name'] if frame['observed'] else (
                    'A' if t == 0 else 'B' if t == 1 else 'X' if t <= 4 else None)
                points = []
                if name:
                    source = case[method]['frames'][t-1] if frame['observed'] else frame
                    pages = (source['tables'] | source['pending'])[name]
                    length = {'A':3, 'B':4, 'C':2*case['need'], 'X':3, 'Y':3}[name]
                    for j in range(length):
                        index, slot = pages[j//2], j%2
                        points.append([index, slot, source['cells'][index][slot], shown(frame['cells'][index][slot])])
                expected.append(points)
                assert state == expected, (key, method, t, state, expected)
                total += 1
    assert total == 324
    choose(page, cases[0])
    expect(note).to_have_value(NOTES['3-1-1'])
    loc('[data-le-method="unsafe"]').click()
    slider.press('Home')
    for _ in range(5):
        loc('#le-next').click()
    expect(loc('#le-read')).to_have_text('10/3')
    loc('#le-prev').click()
    expect(loc('#le-read')).to_have_text('—')
    loc('#le-next').click()
    page.reload()
    expect(slider).to_have_value('5')
    expect(loc('#le-read')).to_have_text('10/3')
    expect(note).to_have_value(NOTES['3-1-1'])


def check_compare(page, cases):
    visit(page, 'lease-compare')
    note = page.locator('#le-note')
    for case in cases:
        key = choose(page, case)
        if key == '5-2-2':
            note.fill(NOTES[key])
        expect(note).to_have_value(NOTES.get(key, ''))
        expect(page.locator('#le-compare-tbl')).to_be_hidden()
        guesses = page.locator('[data-le-guess]').evaluate_all("""buttons => buttons.map(b => {
            b.click()
            return [b.dataset.leGuess, document.querySelector('#le-answer').textContent]
        })""")
        wait = case['held']['wait']
        for trial, (n, answer) in enumerate(guesses):
            assert str(trial) == n
            assert answer.startswith('计算正确' if trial == wait else '再核对一次'), (key, trial, answer)
            assert f"{case['held']['admit']} − 4 = {wait}" in answer
        assert len(guesses) == 4
        expect(page.locator('#le-compare-tbl')).to_be_visible()
        rows = page.locator('#le-compare-tbl tbody tr').evaluate_all(
            'rs => rs.map(tr => Array.from(tr.cells, c => c.textContent.trim()))')
        assert [row[0] for row in rows] == ['只看请求', '读完归还', '整批归还'], rows
        for method, cells in zip(lease.POLICIES, rows, strict=True):
            run = case[method]
            mean = run['frames'][5]['observed']['mean']
            assert cells[1:] == [str(run['admit']), str(run['wait']), mean], (key, method, cells)
    visit(page, 'lease')
    expect(note).to_have_value(NOTES['5-2-2'])
    visit(page, 'lease-compare')


def check_records(page):
    field = page.locator('#le-file')
    status = page.locator('#le-status')

    def upload(data, good):
        field.set_input_files(dict(name='observation.json', mimeType='application/json', buffer=data))
        expect(status).to_contain_text(re.compile(r'^(?!.*未通过).*通过' if good else '未通过', re.S))
        expect(page.locator('#le-import tbody tr')).to_have_count(2 if good else 0)

    # Alternate successes and failures so an unchanged status cannot pass.
    for device in ('cpu', 'mps'):
        data = (ROOT / f'examples/lease-{device}.json').read_bytes()
        source = json.loads(data)
        lease_device.verify(source)
        assert source['device'] == device
        for key, field_name in (('unsafe', 'outputs'), ('held', 'after_drop')):
            upload(data, True)
            wrong = deepcopy(source)
            if field_name == 'outputs':
                wrong[key]['outputs']['A'] = 2.0
            else:
                wrong[key]['after_drop']['holds'][1] = 0
            upload(json.dumps(wrong).encode(), False)
    upload(data, True)
    upload(b'{', False)
    upload(data, True)
    upload(b'{"device":"cpu",' + data.lstrip()[1:], False)


def answers(box):
    details = box.locator('details').filter(has_text='参考解答')
    expect(details.locator('li')).to_have_count(6)
    expect(details.locator('li').first).to_be_hidden()
    details.locator('summary').click()
    expect(details.locator('li').last).to_be_visible()
    assert all(t.strip() for t in details.locator('li').all_text_contents())


def check_reading(page, mobile):
    loc = page.locator
    visit(page, 'lease-read')
    answers(loc('.le-body'))
    visit(page, 'lease-run')
    expect(loc('.le-body')).to_contain_text('turnlab.lease --verify')
    sources = loc('[data-le-src]')
    expect(sources).to_have_count(len(SOURCES))
    for i, path in enumerate(SOURCES):
        sources.nth(i).click()
        code = loc('#sheetbody pre' if mobile else '#hits pre')
        expect(code).to_be_visible()
        assert code.text_content().strip() == (ROOT / path).read_text(encoding='utf-8').strip(), path
        loc('#sheetbar button' if mobile else '#close').click()
    for key in ('ch7-3', 'ch8-2', 'ch15-4', 'c02s2', 'c04s3', 'c06s3', 'c17s7'):
        supplement = 'lease-compare' if key == 'ch8-2' else 'lease'
        book = key.startswith('ch')
        href = '#'+('read-' if book and not mobile else '')+key
        follow_reference(loc(f'.le-book .j-refs a[href="{href}"]'), mobile)
        if book and not mobile:
            check_book_section(page, '#'+key)
            page.frame_locator('#r-frame').locator(
                f'#{key} + .turnlab-links [data-supplement="{supplement}"]').click()
        elif book:
            expect(loc('#'+key)).to_be_in_viewport()
            loc(f'#{key} + .pair a[href="#{supplement}"]').tap()
        else:
            expect(loc('#'+key)).to_be_in_viewport()
            loc(f'#{key[:3]} a[href="#{supplement}"]').first.click()
        expect(loc('.le-book .j-nav a[aria-current="page"]')).to_have_attribute('href', '#'+supplement)
    expect(loc('#le-note')).to_have_value(NOTES['5-2-2'])


def check_phone(page):
    page.set_viewport_size(dict(width=320, height=740))
    page.evaluate("""() => {
        document.documentElement.style.setProperty('--read', '22px')
        document.documentElement.dataset.theme = 'dark'
    }""")
    for tab in TABS:
        visit(page, tab)
        page.locator('.le-body details').evaluate_all('xs => xs.forEach(x => x.open=true)')
        if tab == 'lease':
            page.locator('[data-le-method="held"]').tap()
            page.locator('#le-t').press('End')
            expect(page.locator('#le-free')).to_have_text('5')
        assert page.evaluate('document.documentElement.scrollWidth<=320'), tab
        clipped = page.locator('.le-body button,.le-body .j-table,.le-body select,.le-body pre').evaluate_all(
            'xs => xs.filter(x => x.scrollWidth>x.clientWidth+1).map(x => x.textContent.slice(0,60))')
        assert not clipped, (tab, clipped)
    page.goto(PHONE+'#self')
    backup = download(page, '[data-action=backup]')
    state = json.loads(backup)['state']['journey']['lease']
    assert state['notes'] == NOTES, state
    page.locator('#sheetbar button').click()
    page.goto(PHONE+'#lease')
    page.locator('#le-note').fill('')
    page.reload()
    expect(page.locator('#le-note')).to_have_value('')
    page.goto(PHONE+'#self')
    page.locator('#import').set_input_files(dict(
        name='notes.json', mimeType='application/json', buffer=backup.encode('utf-8')))
    page.locator('#confirm-import').click()
    expect(page.locator('#confirm-import')).to_be_hidden()
    page.goto(PHONE+'#lease')
    expect(page.locator('#le-note')).to_have_value(NOTES['5-2-2'])
    page.goto(PHONE+'#self')


def check(browser, mobile, cases):
    ctx = browser.new_context(viewport=dict(width=390 if mobile else 1360, height=850),
                              is_mobile=mobile, has_touch=mobile)
    issues = []
    ctx.on('request', lambda req: issues.append(req.url) if req.url.startswith(('http:', 'https:')) else None)
    ctx.route('http*://**/*', lambda route: route.abort())
    page = ctx.new_page()
    page.on('pageerror', lambda exc: issues.append(str(exc)))
    page.set_default_timeout(8500)
    try:
        page.goto(PHONE if mobile else DESK)
        page.locator('#feed a[href="#lease"]' if mobile else 'a[href="#lease"]:visible').first.click()
        expect(page.locator('#le-t')).to_be_visible()
        tabs = page.locator('.le-book .j-nav a').evaluate_all('xs => xs.map(x => x.hash)')
        assert tabs == ['#'+tab for tab in TABS], tabs
        check_pages(page, cases)
        check_compare(page, cases)
        check_records(page)
        check_reading(page, mobile)
        if mobile:
            check_phone(page)
        md = download(page, '[data-action=markdown]' if mobile else '#s-export')
        assert all(note in md for note in NOTES.values())
        assert not issues, issues
    finally:
        ctx.close()
    print('OK:', 'phone' if mobile else 'desktop',
          '12 conditions, 36 lifetimes, 324 states, 1296 rows, 48 guesses, 2 device archives, '
          '6 sources, 7 references and 3 notes.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--channel')
    parser.add_argument('--webkit', action='store_true')
    args = parser.parse_args()
    data = lease.material()
    lease.verify(data)
    with sync_playwright() as pw:
        browser = pw.webkit.launch() if args.webkit else pw.chromium.launch(channel=args.channel)
        try:
            for mobile in (False, True):
                check(browser, mobile, data['cases'])
            page = browser.new_page(java_script_enabled=False, viewport=dict(width=320, height=750))
            page.goto(PHONE)
            page.locator('summary#lease').click()
            answers(page.locator('#lease-read'))
            expect(page.locator('#lease-run')).to_be_visible()
            expect(page.locator('#lease-run')).to_contain_text('turnlab.lease --verify')
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
            print('OK: static phone page-lifetime exercises and manual.')
        finally:
            browser.close()


if __name__ == '__main__':
    main()
