"""Check every allowed order and every intermediate choice in both offline readers."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import sys

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.check_journey import DESK, PHONE, check_book_section, download, follow_reference
from turnlab import stream_device, streams

TABS = ('streams-read', 'streams', 'streams-check', 'streams-run', 'streams-time')
REFS = ('ch14-2', 'ch15-4', 'ch27-7', 'c04s1', 'c11s5', 'c17s6')
SOURCES = {'turnlab/streams.py', 'turnlab/completion.py', 'turnlab/stream_device.py',
           'practice/dependency_starter.py', 'practice/dependency_solution.py', 'practice/dependency_check.py'}
NOTES = {'late:direct:F': '漏等 X。<b>YFWXE</b>', 'late:direct:EF': '两次读取都在改写前。',
         'early:join:-': '事件 E 提早，且 W 未等待任何事件。'}


def visit(page, tab):
    page.locator(f'.st-book .j-nav a[href="#{tab}"]').click()
    expect(page.locator('.st-book .j-nav a[aria-current="page"]')).to_have_attribute('href', '#'+tab)


def key(c):
    return ':'.join(('early' if c['early'] else 'late', 'join' if c['join'] else 'direct', c['wait']))


def choose(page, case):
    for field in ('early', 'join', 'wait'):
        value = case['wait'] if field == 'wait' else str(int(case[field]))
        select = page.locator('select#st-'+field)
        if select.input_value() != value:
            select.select_option(value)
        expect(select).to_have_value(value)


# Drive the actual five buttons. Inspect the visible state and the enabled
# choices at the beginning and after every click, without reading JS state.
WALK = """(root, orders) => {
    const q = s => root.querySelector(s)
    const state = () => {
        const text = id => q('#st-'+id).textContent.trim()
        const enabled = Array.from(root.querySelectorAll('button[data-st-node]'))
            .filter(b => !b.disabled).map(b => b.dataset.stNode).sort().join('')
        const risk = q('#st-msg').classList.contains('st-risk')
        return [text('order'), text('slot'), text('x'), text('y'), enabled, risk]
    }
    const forward = orders.map(order => {
        q('#st-reset').click()
        const states = [state()]
        for (const action of order) {
            q('[data-st-node='+action+']').click()
            states.push(state())
        }
        return states
    })
    const reverse = []
    for (let i=0;i<5;i++) {
        q('#st-back').click()
        reverse.push(state())
    }
    const disabled = q('#st-witness').disabled
    q('#st-witness').click()
    return [forward, reverse, disabled, state()]
}"""


def expected(case, prefix):
    # The Python verifier independently filters 5! permutations. The set of
    # next letters from all completions tells us exactly which buttons to allow.
    n = len(prefix)
    enabled = {s[n] for s in case['orders'] if n < len(s) and s.startswith(prefix)}
    slot = '7' if 'W' in prefix else '3'
    values = ['—' if r not in prefix else '7' if 'W' in prefix.split(r)[0] else '3' for r in 'XY']
    # The risk cue should remain visible after both reads, even when W
    # happened late enough for each reader to see the intended value.
    order = next(o for o in case['orders'] if o.startswith(prefix))
    release = case['release'][order]
    risk = n >= release and any(r not in prefix[:release] for r in 'XY')
    return [prefix or '—', slot, *values, ''.join(sorted(enabled)), risk]


def check_orders(page, cases):
    loc = page.locator
    buttons = loc('button[data-st-node]')
    assert sorted(buttons.evaluate_all('bs => bs.map(b=>b.dataset.stNode)')) == sorted(streams.NODES)
    total = wrong = premature = 0
    for case in cases:
        choose(page, case)
        tag = key(case)
        arrows = [' → '.join(edge) for edge in case['edges']]
        expect(loc('#st-path')).to_contain_text('，'.join(arrows))
        expect(loc('#st-lines path')).to_have_count(len(arrows))
        expect(loc('#st-order')).to_have_text('—')
        expect(loc('#st-note')).to_have_value('')
        if tag in NOTES and tag != key(cases[-1]):
            loc('#st-note').fill(NOTES[tag])
        paths, reverse, disabled, witness = loc('.st-book').evaluate(WALK, case['orders'])
        bad = set()
        for order, states in zip(case['orders'], paths, strict=True):
            assert len(states) == 6
            for i, state in enumerate(states):
                wanted = expected(case, order[:i])
                assert state == wanted, (tag, order, i, state, wanted)
            total += 1
            premature += states[-1][-1]
            if '7' in states[-1][2:4]:
                bad.add(order)
        wrong += len(bad)
        assert len(bad) == case['wrong'] and disabled == (not bad), (tag, bad, disabled)
        assert reverse == paths[-1][-2::-1], (tag, reverse)
        if bad:
            assert witness[0] in bad and witness == expected(case, witness[0]), (tag, witness)
        else:
            assert witness == expected(case, ''), (tag, witness)
    assert (total, premature, wrong) == (210, 168, 94)

    # Repeat the first counterexample with individual pointer clicks and
    # check persistence of a partial order, including the wrong read of X.
    choice = cases[0]
    choose(page, choice)
    order = choice['witness']
    expect(loc('#st-order')).to_have_text('—')
    for action in order:
        loc(f'[data-st-node="{action}"]').click()
    expect(loc('#st-order')).to_have_text(order)
    loc('#st-back').click()
    page.reload()
    expect(loc('#st-order')).to_have_text(order[:-1])
    expect(loc('#st-x')).to_have_text('7')
    expect(loc('#st-y')).to_have_text('3')
    expect(loc('#st-note')).to_have_value(NOTES[key(choice)])


def check_comparisons(page, cases):
    visit(page, 'streams-check')
    note = page.locator('#st-note')
    for case in cases:
        choose(page, case)
        tag = key(case)
        if tag == key(cases[-1]):
            note.fill(NOTES[tag])
        expect(note).to_have_value(NOTES.get(tag, ''))
        expect(page.locator('#st-total')).to_have_text(str(len(case['orders'])))
        early = {o for o in case['orders'] if expected(case, o)[-1]}
        expect(page.locator('#st-risk')).to_have_text(str(len(early)))
        expect(page.locator('#st-wrong')).to_have_text(str(case['wrong']))
        buttons = page.locator('.st-orders button[data-st-order]')
        shown = buttons.evaluate_all("bs => bs.map(b=>[b.dataset.stOrder, b.querySelector('small').textContent])")
        assert sorted(o for o, _ in shown) == sorted(case['orders']), (tag, shown)
        for order, label in shown:
            category = '读错' if 7 in streams.replay(order) else '早还' if order in early else '读对'
            assert label == category, (tag, order, label, category)
        for path in case['paths'].values():
            if path:
                expect(page.locator('#st-proof')).to_contain_text(' → '.join(path))

    # Use a visible preset to cross from the comparison back to the graph.
    case = cases[-1]
    order = case['witness']
    selected = page.locator(f'.st-orders button[data-st-order="{order}"]')
    if not selected.is_visible():
        selected.locator('xpath=ancestor::details[1]/summary').click()
    selected.click()
    expect(page.locator('#st-order')).to_have_text(order)
    expect(page.locator('#st-x')).to_have_text(expected(case, order)[2])
    expect(page.locator('#st-y')).to_have_text(expected(case, order)[3])
    expect(note).to_have_value(NOTES[key(case)])
    visit(page, 'streams-check')


def check_records(page):
    field = page.locator('#st-file')
    status = page.locator('#st-status')

    def upload(data, good):
        field.set_input_files(dict(name='streams.json', mimeType='application/json', buffer=data))
        expect(status).to_contain_text('核对通过' if good else '核对未通过')
        expect(page.locator('#st-import tbody tr')).to_have_count(2 if good else 0)

    # Alternate accepted and rejected inputs to detect stale results.
    for device in ('cpu', 'mps'):
        path = ROOT / f'examples/streams-{device}.json'
        data = path.read_bytes()
        source = stream_device.load(path)
        assert source['device'] == device
        upload(data, True)
        wrong = deepcopy(source)
        wrong['schema'] = 'unrecognized'
        upload(json.dumps(wrong).encode(), False)
        upload(data, True)
        wrong = deepcopy(source)
        wrong['join']['values']['X'][-1] = 7
        upload(json.dumps(wrong).encode(), False)
        upload(data, True)
        wrong = deepcopy(source)
        wrong['direct']['required'] = ['F']
        upload(json.dumps(wrong).encode(), False)
    upload(data, True)
    upload(b'{', False)
    upload(data, True)
    upload(b'{"device":"cpu",' + data.lstrip()[1:], False)


def answers(root):
    block = root.locator('details').filter(has_text='参考解答')
    items = block.locator('li')
    expect(items.first).to_be_attached()
    expect(items.first).to_be_hidden()
    block.locator('summary').click()
    expect(items.last).to_be_visible()
    assert all(text.strip() for text in items.all_text_contents())


def check_reading(page, mobile):
    loc = page.locator
    visit(page, 'streams-read')
    answers(loc('.st-book'))
    visit(page, 'streams-run')
    expect(loc('.st-book')).to_contain_text('turnlab.streams --verify')
    sources = loc('[data-st-src]')
    paths = sources.evaluate_all('xs=>xs.map(x=>x.dataset.stSrc)')
    assert len(paths) == len(SOURCES) and set(paths) == SOURCES, paths
    for i, path in enumerate(paths):
        sources.nth(i).click()
        code = loc('#sheetbody pre' if mobile else '#hits pre')
        expect(code).to_be_visible()
        assert code.text_content().strip() == (ROOT / path).read_text(encoding='utf-8').strip(), path
        loc('#sheetbar button' if mobile else '#close').click()

    refs = loc('.st-book .j-refs a')
    targets = ['#'+('read-' if key.startswith('ch') and not mobile else '')+key for key in REFS]
    assert refs.evaluate_all('xs=>xs.map(x=>x.hash)') == targets
    for i, section in enumerate(REFS):
        follow_reference(refs.nth(i), mobile)
        if section.startswith('ch') and not mobile:
            check_book_section(page, '#'+section)
            page.frame_locator('#r-frame').locator(
                f'#{section} + .turnlab-links [data-supplement="streams"]').click()
        elif section.startswith('ch'):
            expect(loc('#'+section)).to_be_in_viewport()
            loc(f'#{section} + .pair a[href="#streams"]').tap()
        else:
            expect(loc('#'+section)).to_be_in_viewport()
            loc(f'#{section[:3]} a[href="#streams"]').first.click()
        expect(loc('#st-order')).to_be_visible()
    expect(loc('#st-note')).to_have_value(NOTES['early:join:-'])


def check_phone(page, last):
    page.set_viewport_size(dict(width=320, height=740))
    page.evaluate("""() => {
        document.documentElement.style.setProperty('--read', '22px')
        document.documentElement.dataset.theme = 'dark'
    }""")
    for tab in TABS:
        visit(page, tab)
        page.locator('.st-book details').evaluate_all('xs => xs.forEach(x => x.open=true)')
        assert page.evaluate('document.documentElement.scrollWidth<=320'), tab
        clipped = page.locator('.st-book button,.st-book .j-table,.st-book select,.st-book pre').evaluate_all(
            'xs => xs.filter(x => x.scrollWidth>x.clientWidth+1).map(x => x.textContent.slice(0,60))')
        assert not clipped, (tab, clipped)
    page.goto(PHONE+'#self')
    backup = download(page, '[data-action=backup]')
    state = json.loads(backup)['state']['journey']['streams']
    assert state['notes'] == NOTES and state['order'] == last['witness'], state
    page.locator('#sheetbar button').click()
    page.goto(PHONE+'#streams')
    page.locator('#st-note').fill('')
    page.locator('#st-reset').click()
    page.reload()
    expect(page.locator('#st-note')).to_have_value('')
    expect(page.locator('#st-order')).to_have_text('—')
    page.goto(PHONE+'#self')
    page.locator('#import').set_input_files(dict(
        name='notes.json', mimeType='application/json', buffer=backup.encode('utf-8')))
    page.locator('#confirm-import').click()
    expect(page.locator('#confirm-import')).to_be_hidden()
    page.goto(PHONE+'#streams')
    expect(page.locator('#st-note')).to_have_value(NOTES[key(last)])
    expect(page.locator('#st-order')).to_have_text(last['witness'])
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
        page.locator('#feed a[href="#streams"]' if mobile else 'a[href="#streams"]:visible').first.click()
        expect(page.locator('#st-order')).to_be_visible()
        tabs = page.locator('.st-book .j-nav a').evaluate_all('xs => xs.map(x => x.hash)')
        assert tabs == ['#'+tab for tab in TABS], tabs
        check_orders(page, cases)
        check_comparisons(page, cases)
        check_records(page)
        check_reading(page, mobile)
        if mobile:
            check_phone(page, cases[-1])
        md = download(page, '[data-action=markdown]' if mobile else '#s-export')
        assert all(note in md for note in NOTES.values())
        assert not issues, issues
    finally:
        ctx.close()
    print('OK:', 'phone' if mobile else 'desktop',
          '16 graphs, 210 orders, 1260 states, 168 early releases, 94 counterexamples, 2 device archives, '
          '6 sources, 6 references and 3 notes.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--channel')
    parser.add_argument('--webkit', action='store_true')
    args = parser.parse_args()
    data = streams.material()
    streams.verify(data)
    with sync_playwright() as pw:
        browser = pw.webkit.launch() if args.webkit else pw.chromium.launch(channel=args.channel)
        try:
            for mobile in (False, True):
                check(browser, mobile, data['cases'])
            page = browser.new_page(java_script_enabled=False, viewport=dict(width=320, height=750))
            page.goto(PHONE)
            page.locator('summary#streams').click()
            answers(page.locator('#streams-read'))
            expect(page.locator('#streams-run')).to_be_visible()
            expect(page.locator('#streams-run')).to_contain_text('turnlab.streams --verify')
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
            print('OK: static phone execution-stream exercises and manual.')
        finally:
            browser.close()


if __name__ == '__main__':
    main()
