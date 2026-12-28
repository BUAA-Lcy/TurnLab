"""Compare both offline receipt lessons with the archived trace and fresh SQLite reads."""
import argparse
import json
from pathlib import Path
import sys

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.check_journey import DESK, PHONE, check_book_section, download, follow_reference
from turnlab import commit_race, receipts

TABS = ('receipts-read', 'receipts', 'receipts-race', 'receipts-run')
NOTES = {
    'before': '提交前已丢弃旧回执。<b>v1</b>',
    'after': '提交后收到的旧回执不属于本轮。',
    'ABCD': '只读最后一行会漏掉 C 的错发。',
    'ABDC': 'D 先发布，C 随后覆盖。'
}


def visit(page, tab):
    page.locator(f'.rc-book .j-nav a[href="#{tab}"]').click()
    expect(page.locator('.rc-book .j-nav a[aria-current="page"]')).to_have_attribute('href', '#'+tab)


# Scrub the actual slider. Read only rendered fields, never the JS replay model.
SCRUB = """root => {
    const q = s => root.querySelector(s)
    const text = s => q(s).textContent.trim()
    const count = Number(q('#rc-step').max)
    return Array.from({length:count}, (_, i) => {
        const step = q('#rc-step')
        step.value = i+1
        step.dispatchEvent(new Event('input', {bubbles:true}))
        const rows = id => Array.from(root.querySelectorAll(id+' tbody tr'),
            tr => Array.from(tr.cells, c => c.textContent.trim()))
        const refs = Array.from(root.querySelectorAll('#rc-conclusion li'), el => el.textContent)
        return [Number(q('#rc-step').value), text('#rc-active'), text('#rc-event'),
                JSON.parse(text('#rc-current')), q('#rc-prev').disabled, q('#rc-next').disabled,
                rows('#rc-valid'), rows('#rc-log'), text('#rc-conclusion'), refs]
    })
}"""


def check_traces(page, runs):
    loc = page.locator
    selector = loc('select#rc-scene')
    options = selector.locator('option').evaluate_all('xs => xs.map(x => x.value)')
    assert sorted(options) == sorted(runs), options
    slider = loc('input[type=range]#rc-step')
    note = loc('textarea#rc-note')
    total = 0
    for scene, run in runs.items():
        selector.select_option(scene)
        trace = run['trace']
        expect(slider).to_have_attribute('min', '1')
        expect(slider).to_have_attribute('max', str(len(trace)))
        actual = loc('.rc-body').evaluate(SCRUB)
        assert len(actual) == len(trace)
        active = 1
        valid, log = {}, []
        decision = None
        for n, (event, fields) in enumerate(zip(trace, actual), 1):
            step, shown, label, current, prev, nxt, rows, history, summary, refs = fields
            if event['event'] in ('observe', 'supersede'):
                active = event['version']
            if event['event'] == 'tool_end':
                r = event['row']
                delta = '—' if r['metric'] == 'release' else str(r['now'] - r['before'])
                valid.setdefault(r['version'], []).append([r['id'], str(r['before']), str(r['now']), delta])
            if event['event'] in ('commit', 'abstain'):
                decision = event
            log.append([str(n), f"{event['t_ms']:.4f}", f"v{event['version']}"])
            assert (step, shown, label, current, prev, nxt) == (
                n, f'v{active}', event['event'], event, n == 1, n == len(trace)
            ), (scene, n, fields)
            expected = valid.get(active, [])
            assert rows == expected, (scene, n, rows, expected)
            assert [r[:3] for r in history] == log, (scene, n, history)
            assert refs == (decision['evidence'] if decision else []), (scene, n, refs)
            assert (run['status'] in summary) == bool(decision), (scene, n, summary)
            total += 1
        if scene in NOTES:
            expect(note).to_have_value('')
            note.fill(NOTES[scene])
    assert total == 142
    selector.select_option('after')
    expect(note).to_have_value(NOTES['after'])
    for scene in ('before', 'after'):
        selector.select_option(scene)
        for text, kind in [('取消','cancelled'), ('旧回执','stale_dropped'),
                           ('换版','supersede'), ('结论','commit')]:
            click = loc('#rc-jump').get_by_role('button', name=text, exact=True)
            click.click()
            expect(click).to_have_attribute('aria-pressed', 'true')
            event = json.loads(loc('#rc-current').text_content())
            assert event['event'] == kind and (kind != 'cancelled' or event['tool'] == 'queue')
    slider.press('End')
    expect(loc('#rc-event')).to_have_text('stale_dropped')
    loc('#rc-prev').click()
    expect(loc('#rc-event')).to_have_text('commit')
    loc('#rc-next').click()
    page.reload()
    expect(selector).to_have_value('after')
    expect(slider).to_have_value(str(len(runs['after']['trace'])))
    expect(loc('#rc-event')).to_have_text('stale_dropped')
    expect(note).to_have_value(NOTES['after'])
    selector.select_option('before')
    expect(note).to_have_value(NOTES['before'])


READ_RACE = """root => {
    const buttons = root.querySelectorAll('button[data-rc-add]')
    const read = id => {
        const box = root.querySelector('#rc-'+id)
        const text = field => box.querySelector('.rc-'+field).textContent.trim()
        return [text('active'), text('visible'), text('answer'), text('reason'),
                box.classList.contains('rc-stale')]
    }
    const history = Array.from(root.querySelectorAll('#rc-history tbody tr'),
        tr => Array.from(tr.cells, c => c.textContent.trim()))
    const controls = ['#rc-reset', '#rc-undo'].map(id => root.querySelector(id).disabled)
    return [root.querySelector('#rc-order').textContent.trim(),
            Array.from(buttons, b => [b.dataset.rcAdd, b.disabled]),
            read('split'), read('guarded'), history, controls]
}"""


def version(number):
    return f'v{number}' if number is not None else '—'


def check_prefix(page, case, length):
    prefix = case['order'][:length]
    order, choices, split, guarded, history, controls = page.locator('.rc-body').evaluate(READ_RACE)
    assert order == (prefix or '—'), (prefix, order)
    assert controls == [not length, not length], (prefix, controls)
    legal = {s[length] for s in commit_race.ORDERS if s.startswith(prefix) and length < len(s)}
    assert sorted(choices) == [[k, k not in legal] for k in 'ABCD'], (prefix, choices)
    assert len(history) == length, (prefix, history)
    for i, cells in enumerate(history):
        old = case['split']['steps'][i]
        safe = case['guarded']['steps'][i]
        visible = version(old['visible']) + ('（过期）' if old['stale'] else '')
        assert cells == [prefix[i], version(old['active']), visible, version(safe['visible'])], (prefix, cells)
    for method, actual in [('split', split), ('guarded', guarded)]:
        if not length:
            assert actual == ['v1', '—', '—', 'initial', False], actual
            continue
        step = case[method]['steps'][length-1]
        expected = [version(step['active']), version(step['visible']),
                    step['answer'] or '—', step['reason'], step['stale']]
        assert actual == expected, (prefix, method, actual, expected)


def check_races(page, report):
    loc = page.locator
    visit(page, 'receipts-race')
    note = loc('textarea#rc-note')
    for case in report['cases']:
        order = case['order']
        if loc('#rc-reset').is_enabled():
            loc('#rc-reset').click()
        check_prefix(page, case, 0)
        for n, letter in enumerate(order, 1):
            loc(f'button[data-rc-add="{letter}"]').click()
            check_prefix(page, case, n)
        if order in NOTES:
            expect(note).to_have_value('')
            note.fill(NOTES[order])
            page.reload()
            expect(note).to_have_value(NOTES[order])
            check_prefix(page, case, 4)
            loc('#rc-undo').click()
            check_prefix(page, case, 3)
            loc(f'button[data-rc-add="{order[-1]}"]').click()
            expect(note).to_have_value(NOTES[order])
    loc('.rc-body details summary').click()
    counts = loc('.rc-body details tbody tr').evaluate_all(
        'rs => rs.map(r => Array.from(r.cells).slice(1).map(c => Number(c.textContent)))')
    assert counts == [[report['summary'][method][k] for k in commit_race.FLAGS]
                      for method in commit_race.METHODS], counts
    for case in report['cases']:
        order = case['order']
        loc(f'[data-rc-order="{order}"]').click()
        check_prefix(page, case, 4)
        expect(note).to_have_value(NOTES.get(order, ''))


def check_reading(page, mobile):
    loc = page.locator
    visit(page, 'receipts-read')
    answers = loc('.rc-body details')
    expect(answers.locator('li')).to_have_count(6)
    answers.locator('summary').click()
    expect(answers.locator('li').last).to_be_visible()
    visit(page, 'receipts-run')
    expect(loc('.rc-body')).to_contain_text('turnlab.commit_race --verify')
    sources = loc('[data-rc-src]')
    symbols = {'agent': 'class Diagnosis:', 'agent_data': 'class Window:',
               'receipts': 'class Controlled(Diagnosis):', 'commit_race': 'def _publish('}
    paths = sources.evaluate_all('xs => xs.map(x => x.dataset.rcSrc)')
    assert sorted(Path(p).stem for p in paths) == sorted(symbols)
    for i, path in enumerate(paths):
        sources.nth(i).click()
        expect(loc('#sheetbody pre' if mobile else '#hits pre')).to_contain_text(symbols[Path(path).stem])
        loc('#sheetbar button' if mobile else '#close').click()

    for key, target in [('ch10-3', 'receipts-read'), ('ch10-4', 'receipts-race'),
                        ('ch14-4', 'receipts'), ('ch15-4', 'receipts'),
                        ('c03s2', 'receipts'), ('c04s3', 'receipts')]:
        book = key.startswith('ch')
        href = '#'+('read-' if book and not mobile else '')+key
        follow_reference(loc(f'.rc-book .j-refs a[href="{href}"]'), mobile)
        if book and not mobile:
            check_book_section(page, '#'+key)
            page.frame_locator('#r-frame').locator(
                f'#{key} + .turnlab-links [data-supplement="{target}"]').click()
        elif book:
            expect(loc('#'+key)).to_be_in_viewport()
            loc(f'#{key} + .pair a[href="#{target}"]').tap()
        else:
            expect(loc('#'+key)).to_be_in_viewport()
            loc(f'#{key[:3]} a[href="#{target}"]').first.click()
        expect(loc('.rc-book .j-nav a[aria-current="page"]')).to_have_attribute('href', '#'+target)
    expect(loc('#rc-note')).to_have_value(NOTES['before'])


def check_phone(page):
    page.set_viewport_size(dict(width=320, height=740))
    page.evaluate("""() => {
        document.documentElement.style.setProperty('--read', '22px')
        document.documentElement.dataset.theme = 'dark'
    }""")
    for tab in TABS:
        visit(page, tab)
        if tab == 'receipts':
            page.locator('#rc-step').press('End')
        page.locator('.rc-body details').evaluate_all('items => items.forEach(x => x.open=true)')
        if tab == 'receipts-race':
            page.locator('[data-rc-order="ABDC"]').tap()
            expect(page.locator('#rc-guarded .rc-reason')).to_have_text('guard_rejected')
            expect(page.locator('#rc-split.rc-stale')).to_be_visible()
        assert page.evaluate('document.documentElement.scrollWidth<=320'), tab
        clipped = page.locator('.rc-body button,.rc-body .j-table,.rc-body select,.rc-body pre,.rc-db section').evaluate_all(
            'xs => xs.filter(x => x.scrollWidth>x.clientWidth+1).map(x => x.textContent.slice(0,60))')
        assert not clipped, (tab, clipped)
    page.goto(PHONE+'#self')
    backup = download(page, '[data-action=backup]')
    state = json.loads(backup)['state']['journey']['receipts']
    assert state['notes'] == NOTES and state['scene'] == 'before' and state['order'] == 'ABDC', state
    page.locator('#sheetbar button').click()
    # Remove one note through the UI, then restore the downloaded file and
    # make sure the Markdown export below contains the restored note as well.
    page.goto(PHONE+'#receipts')
    page.locator('#rc-note').fill('')
    page.reload()
    expect(page.locator('#rc-note')).to_have_value('')
    page.goto(PHONE+'#self')
    page.locator('#import').set_input_files(dict(
        name='notes.json', mimeType='application/json', buffer=backup.encode('utf-8')))
    page.locator('#confirm-import').click()
    expect(page.locator('#confirm-import')).to_be_hidden()


def check(browser, mobile, runs, report):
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
        page.locator('#feed a[href="#receipts"]' if mobile else 'a[href="#receipts"]:visible').first.click()
        expect(page.locator('#rc-scene')).to_be_visible()
        tabs = page.locator('.rc-book .j-nav a').evaluate_all('xs => xs.map(x => x.hash)')
        assert tabs == ['#'+tab for tab in TABS], tabs
        check_traces(page, runs)
        check_races(page, report)
        check_reading(page, mobile)
        if mobile:
            check_phone(page)
        md = download(page, '[data-action=markdown]' if mobile else '#s-export')
        assert all(note in md for note in NOTES.values())
        assert not issues, issues
    finally:
        ctx.close()
    print('OK:', 'phone' if mobile else 'desktop',
          '142 events, 48 SQLite observations, 4 sources, 6 references and 4 exported notes.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--channel')
    parser.add_argument('--webkit', action='store_true')
    args = parser.parse_args()
    data = json.loads((ROOT/'examples/receipts.json').read_text(encoding='utf-8'))
    receipts.verify(data)
    report = commit_race.material()
    commit_race.verify(report)
    with sync_playwright() as pw:
        browser = pw.webkit.launch() if args.webkit else pw.chromium.launch(channel=args.channel)
        try:
            for mobile in (False, True):
                check(browser, mobile, data['runs'], report)
            page = browser.new_page(java_script_enabled=False, viewport=dict(width=320, height=750))
            page.goto(PHONE)
            page.locator('summary#receipts').click()
            answers = page.locator('#receipts-read details')
            expect(answers.locator('li')).to_have_count(6)
            answers.locator('summary').click()
            expect(answers.locator('li').last).to_be_visible()
            expect(page.locator('#receipts-run')).to_be_visible()
            expect(page.locator('#receipts-run')).to_contain_text('turnlab.commit_race --verify')
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
            print('OK: static phone receipt exercises and manual.')
        finally:
            browser.close()


if __name__ == '__main__':
    main()
