"""Compare the offline timing lesson with the integer model and both measurement archives."""
import argparse
from copy import deepcopy
from itertools import product
import json
from pathlib import Path
from random import Random
import sys

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.check_journey import DESK, PHONE, check_book_section, download, follow_reference
from turnlab import sync_bench, sync_model

REFS = ('ch9-1', 'ch14-2', 'ch16-4', 'c07s3', 'c09s1', 'c17s6')
SOURCES = {f'turnlab/sync_{part}.py' for part in ('model', 'bench', 'cpu', 'device')}
NOTES = {'model': '第 9 格归还，第 11 格写完。', 'data': '先在同一轮内相减，再求中位数。',
         'read': 'Z 可能推迟整批的结束时刻。'}
MODEL = ('x', 'y', 'z', 'c', 'period', 'phase')
DATA = ('device', 'load', 'field', 'method')


def visit(page, tab):
    page.locator(f'button[data-sy-tab="{tab}"]').click()
    target = {'model': '#sy-grid', 'data': '#sy-device', 'read': '[data-sy-src]'}[tab]
    expect(page.locator(target).first).to_be_visible()


def model_inputs():
    # Cover every legal phase for every period, then change only one
    # condition at a time and include both ends of the range.
    rng = Random(173)
    for period in range(1, 17):
        for phase in range(period):
            yield (*(rng.randint(1, 16) for _ in range(4)), period, phase)
    yield from ((8, 3, 12, 2, 3, 0), (8, 3, 12, 2, 3, 2), (8, 3, 12, 2, 6, 0),
                (8, 3, 1, 2, 6, 0), (8, 3, 16, 2, 6, 0), (16, 16, 16, 16, 1, 0),
                (16, 16, 16, 16, 16, 15), (1, 1, 1, 1, 1, 0))


# Select only through the form controls. Query the DOM again after a
# change because period changes may rebuild the list of possible phases.
WALK = r"""choices => {
    const q = key => document.querySelector('#sy-'+key)
    const options = key => Array.from(q(key).options, o => o.value)
    function select(key, value) {
        const field = q(key)
        if (field.value !== String(value)) {
            field.value = String(value)
            field.dispatchEvent(new Event('change', {bubbles:true}))
        }
        if (q(key).value !== String(value)) throw Error(key+' failed to select '+value)
    }
    function model() {
        const grid = Array.from(q('grid').querySelectorAll('tbody tr'), tr =>
            Array.from(tr.cells).slice(1,4).map(td => td.textContent.trim()))
        const chart = Array.from(document.querySelectorAll('[data-sy-row]'), el => {
            const {syRow, release, reuse, drain} = el.dataset
            const bars = ['wait','write','rest'].flatMap(k => {
                const style = el.querySelector('.sy-'+k).style
                return [style.left, style.width]
            })
            const checks = Array.from(el.querySelectorAll('em'), e => e.style.left)
            return [syRow, [release, reuse, drain], [...bars, ...checks]]
        })
        return [options('phase'), grid, chart, q('checks').textContent.replace(/\s/g,'')]
    }
    function data() {
        const rounds = options('round')
        return [rounds, rounds.map(id => {
            select('round', id)
            const values = ['paired','marginal','base','other','diff'].map(k => q(k).dataset.ns)
            return [...values, q('wins').textContent.trim()]
        })]
    }
    return choices.map(values => {
        for (const [key, value] of Object.entries(values)) select(key, value)
        return 'period' in values ? model() : data()
    })
}"""


def check_model(page):
    expect(page.locator('#sy-grid')).to_be_visible()
    for key in MODEL[:-1]:
        values = page.locator(f'select#sy-{key} option').evaluate_all('xs => xs.map(x => x.value)')
        assert values == list(map(str, range(1, 17))), (key, values)
    inputs = list(model_inputs())
    actual = page.evaluate(WALK, [dict(zip(MODEL, args, strict=True)) for args in inputs])
    for args, (phases, grid, chart, checks) in zip(inputs, actual, strict=True):
        assert phases == list(map(str, range(args[4]))), (args, phases)
        expected = sync_model.schedule(*args)
        times = {method: [str(row[k]) for k in ('release', 'reuse', 'drain')]
                 for method, row in expected.items()}
        assert grid == [times[k] for k in sync_bench.METHODS], (args, grid, times)
        assert sorted(k for k, _, _ in chart) == sorted(times), (args, chart)
        end = max(row['drain'] for row in expected.values())
        for method, labels, percentages in chart:
            assert labels == times[method], (args, method, labels, times)
            # The labels alone cannot detect a misplaced segment or dot.
            # Convert inline percentages back to ticks on the common axis.
            ticks = [float(v.removesuffix('%')) * end / 100 for v in percentages]
            row = expected[method]
            t, u, d = row['release'], row['reuse'], row['drain']
            wanted = [0, t, t, u-t, u, d-u, *row['checks']]
            assert len(ticks) == len(wanted) and all(abs(a-b) < .001 for a, b in zip(ticks, wanted)), (
                args, method, ticks, wanted)
        assert checks == '、'.join(map(str, expected['poll']['checks'])), (args, checks)
    for period, phase in ((3, 2), (6, 0), (3, 0)):
        page.locator(f'[data-sy-params="{period},{phase}"]').click()
        current = [int(page.locator('#sy-'+k).input_value()) for k in MODEL]
        assert current == [8, 3, 12, 2, period, phase], current
        checks = sync_model.schedule(*current)['poll']['checks']
        expect(page.locator('#sy-checks')).to_have_text('、'.join(map(str, checks)))
    return len(inputs)


def check_data(page, archives):
    inputs = list(product(archives, sync_bench.STEPS, sync_bench.TIMES, sync_bench.METHODS[1:]))
    actual = page.evaluate(WALK, [dict(zip(DATA, args, strict=True)) for args in inputs])
    for args, (rounds, readings) in zip(inputs, actual, strict=True):
        device, z, field, method = args
        comp = sync_bench.compare(archives[device], z, field, method)
        assert rounds == list(map(str, range(1, 25))), (args, rounds)
        for i, ((a, b), delta, row) in enumerate(zip(comp['pairs'], comp['delta'], readings, strict=True), 1):
            # The data attributes retain nanoseconds and half nanoseconds
            # even when the displayed time is rounded to milliseconds.
            expected = [comp['paired'], comp['marginal'], a, b, delta, comp['earlier']]
            assert list(map(float, row)) == expected, (args, i, row, expected)
    # Selecting a column and stepping must address the same pair as the list.
    chart = page.locator('#sy-plot svg')
    rect = chart.bounding_box()
    chart.click(position={'x': rect['width'] * 2.5 / 24, 'y': rect['height'] / 2})
    expect(page.locator('#sy-round')).to_have_value('3')
    page.locator('#sy-back').click()
    expect(page.locator('#sy-round')).to_have_value('2')
    page.locator('#sy-next').click()
    expect(page.locator('#sy-round')).to_have_value('3')
    return len(inputs)


def check_files(page, archives):
    page.locator('.sy-import > summary').click()
    expect(page.locator('#sy-file')).to_be_visible()

    def upload(content, valid):
        page.locator('#sy-file').set_input_files(dict(
            name='timings.json', mimeType='application/json', buffer=content))
        expect(page.locator('#sy-status')).to_contain_text('核对通过' if valid else '核对未通过')

    # Alternate success and failure so a stale status cannot pass.
    for device, source in archives.items():
        raw = (ROOT / f'examples/sync-{device}.json').read_bytes()
        upload(raw, True)
        wrong = deepcopy(source)
        wrong['blocks'][0]['runs'].reverse()
        upload(json.dumps(wrong).encode(), False)
        upload(raw, True)
        wrong = deepcopy(source)
        row = wrong['blocks'][-1]['runs'][-1]
        row['drain_ns'] = row['reuse_ns'] - 1
        upload(json.dumps(wrong).encode(), False)
        upload(raw, True)
        upload(json.dumps({**source, 'blocks': source['blocks'][:-1]}).encode(), False)
    upload(raw, True)
    upload(b'{', False)
    upload(raw, True)
    upload(b'{"blocks":[],' + raw.lstrip()[1:], False)
    upload(raw, True)
    upload(raw.replace(b'"warmups": 2', b'"warmups": 2.0'), False)
    upload(raw, True)
    upload(raw.replace(b'"warmups": 2', b'"warmups": 2.0000000000000000001'), False)
    for index in range(1, 4):
        source = ROOT / f'examples/sync-repeat/mps-{index}.json'
        upload(source.read_bytes(), True)
        page.locator('#sy-load').select_option('32')
        page.locator('#sy-method').select_option('direct')
        page.locator('#sy-field').select_option('drain_ns')
        value = page.locator('#sy-paired').get_attribute('data-ns')
        assert float(value) == sync_bench.compare(sync_bench.load(source), 32, 'drain_ns')['paired']
        page.locator('#sy-clear').click()
        expect(page.locator('#sy-status')).to_be_empty()


def answers(root):
    summary = root.locator('details > summary').filter(has_text='参考解答')
    block = summary.locator('..')
    items = block.locator('li')
    expect(items.first).to_be_attached()
    expect(items.first).to_be_hidden()
    summary.click()
    expect(items.last).to_be_visible()
    assert all(t.strip() for t in items.all_text_contents())


def check_reading(page, mobile):
    loc = page.locator
    answers(loc('.st-book'))
    sources = loc('[data-sy-src]')
    paths = sources.evaluate_all('xs=>xs.map(x=>x.dataset.sySrc)')
    assert len(paths) == len(SOURCES) and set(paths) == SOURCES, paths
    for i, path in enumerate(paths):
        sources.nth(i).click()
        code = loc('#sheetbody pre' if mobile else '#hits pre')
        expect(code).to_be_visible()
        assert code.text_content().strip() == (ROOT / path).read_text(encoding='utf-8').strip(), path
        loc('#sheetbar button' if mobile else '#close').click()

    refs = loc('.st-book .j-refs a')
    targets = ['#'+('read-' if k.startswith('ch') and not mobile else '')+k for k in REFS]
    assert refs.evaluate_all('xs=>xs.map(x=>x.hash)') == targets
    for i, section in enumerate(REFS):
        follow_reference(refs.nth(i), mobile)
        if section.startswith('ch') and not mobile:
            check_book_section(page, '#'+section)
            page.frame_locator('#r-frame').locator(
                f'#{section} + .turnlab-links [data-supplement="streams-time"]').click()
        elif section.startswith('ch'):
            expect(loc('#'+section)).to_be_in_viewport()
            loc(f'#{section} + .pair a[href="#streams-time"]').tap()
        else:
            expect(loc('#'+section)).to_be_in_viewport()
            loc(f'#{section[:3]} a[href="#streams-time"]').first.click()
        expect(loc('.st-book .j-nav a[aria-current="page"]')).to_have_attribute('href', '#streams-time')


def check_phone(page):
    page.set_viewport_size(dict(width=320, height=740))
    page.evaluate("""() => {
        document.documentElement.style.setProperty('--read', '22px')
        document.documentElement.dataset.theme = 'dark'
    }""")
    for tab in NOTES:
        visit(page, tab)
        page.locator('.st-book details').evaluate_all('xs => xs.forEach(x => x.open=true)')
        assert page.evaluate('document.documentElement.scrollWidth<=320'), tab
        clipped = page.locator('.st-book button,.st-book .j-table,.st-book select,.st-book pre').evaluate_all(
            'xs => xs.filter(x => x.scrollWidth>x.clientWidth+1).map(x => x.textContent.slice(0,60))')
        assert not clipped, (tab, clipped)
        if tab == 'model':
            assert page.locator('.sy-lane b').evaluate_all(
                'xs => xs.every(x => x.getBoundingClientRect().height <= x.parentElement.getBoundingClientRect().height)')

    page.goto(PHONE+'#self')
    backup = download(page, '[data-action=backup]')
    saved = json.dumps(json.loads(backup)['state']['journey'], ensure_ascii=False)
    assert all(note in saved for note in NOTES.values())
    page.locator('#sheetbar button').click()
    page.goto(PHONE+'#streams-time')
    for tab in NOTES:
        visit(page, tab)
        page.locator('#sy-note').fill('')
    page.reload()
    for tab in NOTES:
        visit(page, tab)
        expect(page.locator('#sy-note')).to_have_value('')
    page.goto(PHONE+'#self')
    page.locator('#import').set_input_files(dict(
        name='notes.json', mimeType='application/json', buffer=backup.encode('utf-8')))
    page.locator('#confirm-import').click()
    expect(page.locator('#confirm-import')).to_be_hidden()
    page.goto(PHONE+'#streams-time')
    for tab, note in NOTES.items():
        visit(page, tab)
        expect(page.locator('#sy-note')).to_have_value(note)
    page.goto(PHONE+'#self')


def check(browser, mobile, archives):
    ctx = browser.new_context(viewport=dict(width=390 if mobile else 1360, height=850),
                              is_mobile=mobile, has_touch=mobile)
    issues = []
    ctx.on('request', lambda req: issues.append(req.url) if req.url.startswith(('http:', 'https:')) else None)
    ctx.route('http*://**/*', lambda route: route.abort())
    page = ctx.new_page()
    page.on('pageerror', lambda exc: issues.append(str(exc)))
    page.set_default_timeout(8500)
    try:
        page.goto((PHONE if mobile else DESK)+'#streams')
        page.locator('.st-book .j-nav a[href="#streams-time"]').click()
        expect(page.locator('button[data-sy-tab]')).to_have_count(3)
        note = page.locator('#sy-note')
        expect(note).to_have_value('')
        note.fill(NOTES['model'])
        models = check_model(page)
        expect(note).to_have_value(NOTES['model'])
        visit(page, 'data')
        expect(note).to_have_value('')
        note.fill(NOTES['data'])
        comparisons = check_data(page, archives)
        check_files(page, archives)
        expect(note).to_have_value(NOTES['data'])
        visit(page, 'read')
        expect(note).to_have_value('')
        note.fill(NOTES['read'])
        check_reading(page, mobile)
        page.reload()
        for tab, text in NOTES.items():
            visit(page, tab)
            expect(note).to_have_value(text)
        if mobile:
            check_phone(page)
        md = download(page, '[data-action=markdown]' if mobile else '#s-export')
        assert all(text in md for text in NOTES.values())
        assert not issues, issues
    finally:
        ctx.close()
    print('OK:', 'phone' if mobile else 'desktop', f'{models} models, {comparisons} comparisons,',
          f'{comparisons * 24} pairs, 2 archives, 4 sources, 6 references and 3 notes.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--channel')
    parser.add_argument('--webkit', action='store_true')
    args = parser.parse_args()
    archives = {name: sync_bench.load(ROOT / f'examples/sync-{name}.json') for name in ('cpu', 'mps')}
    assert all(source['device'] == device for device, source in archives.items())
    with sync_playwright() as pw:
        browser = pw.webkit.launch() if args.webkit else pw.chromium.launch(channel=args.channel)
        try:
            for mobile in (False, True):
                check(browser, mobile, archives)
            page = browser.new_page(java_script_enabled=False, viewport=dict(width=320, height=750))
            page.goto(PHONE)
            page.locator('summary#streams').click()
            box = page.locator('#streams-time')
            expect(box).to_be_visible()
            answers(box)
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
            print('OK: static phone timing lesson and answers.')
        finally:
            browser.close()


if __name__ == '__main__':
    main()
