"""Check the offline prefix-reuse lesson against the planner and the recorded tensors."""
import argparse
from base64 import b64decode, b64encode
from copy import deepcopy
from itertools import product
import json
from pathlib import Path
import struct
import sys

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.check_journey import DESK, PHONE, check_book_section, download, follow_reference
from tools.check_sync import answers
from turnlab import page_task, prefix_bench, prefix_plan

REFS = ('ch7-1', 'ch9-3', 'ch27-7', 'c05s3', 'c09s4', 'c18s5')
SOURCES = {f'turnlab/{name}.py' for name in
           ('prefix_plan', 'prefix_bench', 'prefix_device', 'prefix_edit', 'page_train')}
NOTES = {'prefix': '改位置以后，第二页不能沿用。',
         'prefix-time': '用同一轮不复用的时间减去复用的时间。',
         'prefix-read': '两条路径给出相同的词元，仍须核对题目的答案。'}


def visit(page, route):
    page.locator(f'.pf-book .j-nav a[href="#{route}"]').click()
    expect(page.locator('.pf-book .j-nav a[aria-current="page"]')).to_have_attribute('href', '#'+route)


# Change the same controls a reader uses, in batches to avoid one
# browser round trip per cell. Read only rendered DOM, never app state.
WALK = """cases => {
    const q = k => document.querySelector('#pf-'+k)
    return cases.map(values => {
        for (const [k,v] of Object.entries(values)) {
            const field = q(k)
            if (field.value !== String(v)) {
                field.value = String(v)
                field.dispatchEvent(new Event('change',{bubbles:true}))
            }
            if (q(k).value !== String(v)) throw Error(k+' failed to select '+v)
        }
        if ('change' in values) {
            const count = name => q('matrix').querySelectorAll(name).length
            const rows = Array.from(q('matrix').querySelectorAll('.pf-line')).slice(1).map(line =>
                [line.querySelector('b').textContent, Array.from(line.querySelectorAll('i'),
                    el => el.classList.contains('pf-visible') ? 'V' : 'H').join('')])
            return [{...q('counts').dataset}, count('.pf-visible'), count('.pf-hidden'),
                    count('.pf-visible.pf-hidden'), rows]
        }
        if ('question' in values) return [
            [q('got').dataset.tokens, q('target').dataset.tokens], {...q('fault').dataset}]
        const times = ['base','other','diff','paired'].map(k => q(k).dataset.ns)
        return [...times, q('wins').textContent.trim()]
    })
}"""


def check_plans(page):
    groups = prefix_plan.groups()
    cases = [dict(change=ch, keep=k, width=w, outputs=n)
             for ch, k, w, n in product(groups, range(3), range(1, 5), range(1, 5))]
    assert len(cases) == 144
    expect(page.locator('#pf-matrix')).to_be_visible()
    for case, row in zip(cases, page.evaluate(WALK, cases), strict=True):
        args = groups[case['change']]
        expected = prefix_plan.plan(args['old'], args['new'], case['width'], case['keep'], case['outputs'])
        counts, visible, hidden, overlap, rows = row
        assert {k: int(counts[k]) for k in expected} == expected, (case, counts, expected)
        assert (visible, visible+hidden, overlap) == (expected['pairs'], expected['dense'], 0), (case, row)
        # Checking the totals alone would miss a mask shifted to the wrong row.
        n = len(args['new'])
        wanted = [[str(i), 'V'*(i+1) + 'H'*max(0, n-i-1)]
                  for i in range(expected['reused'], n+case['outputs']-1)]
        assert rows == wanted, (case, rows, wanted)
    page.locator('#pf-default').click()
    for key, value in (('change', 'stable'), ('width', '2'), ('keep', '2'), ('outputs', '3')):
        expect(page.locator('#pf-'+key)).to_have_value(value)
    return len(cases)


def check_times(page, archives):
    # Start from an explicit comparison, independent of the last paper example.
    for key, value in (('device', 'cpu'), ('metric', 'end'), ('reuse', '4'), ('round', '1')):
        page.locator('#pf-'+key).select_option(value)
    total = 0
    for device, metric, reuse in product(archives, ('first', 'split', 'end'), (2, 4)):
        comp = prefix_bench.compare(archives[device], reuse, metric)
        cases = [dict(device=device, metric=metric, reuse=reuse, round=i) for i in range(1, 25)]
        shown = page.evaluate(WALK, cases)
        for case, row, (a, b), delta in zip(cases, shown, comp['pairs'], comp['delta'], strict=True):
            expected = [a, b, delta, comp['paired'], comp['earlier']]
            assert list(map(float, row)) == expected, (case, row, expected)
            total += 1
    # The chart must select the same round as the drop-down.
    chart = page.locator('#pf-plot')
    rect = chart.bounding_box()
    chart.click(position=dict(x=rect['width'] * 2.5/24, y=rect['height']/2))
    expect(page.locator('#pf-round')).to_have_value('3')
    expect(page.locator('#pf-diff')).to_have_attribute('data-ns', str(comp['delta'][2]))
    return total


def check_questions(page, archives, ref):
    total = 0
    fields = dict(correct='correct_path', stale='stale_path', target='target',
                  outside='outside', index='index', old='old', new='new', max='max_error')
    for device, data in archives.items():
        audit = prefix_bench.audit(data, ref)
        edits = json.loads((ROOT / f'examples/prefix-edit-{device}.json').read_text(encoding='utf-8'))
        assert edits['device'] == device and edits['model'] == data['model']
        cases = [dict(device=device, question=i) for i in range(1, 33)]
        correct = 0
        shown = page.evaluate(WALK, cases)
        for case, pair, got, (row, fault), sample in zip(
                cases, data['questions'], audit['choices'], shown, edits['rows'], strict=True):
            target = page_task.answer(*pair)
            expected = [','.join(map(str, ids)) for ids in (got, target)]
            assert row == expected, (case, row, expected)
            correct += row[0] == row[1]
            # The fault experiment changes the old input, not the new question.
            # Only the first choice is comparable before the two paths diverge.
            assert sample['question'] == case['question'] and [sample['page'], sample['new']] == pair
            assert sample['correct_path'] == got[0] and sample['target'] == target[0]
            for attr, key in fields.items():
                value = float(fault[attr]) if attr == 'max' else int(fault[attr])
                assert value == sample[key], (case, key, value, sample[key])
            total += 1
        assert correct == audit['exact'], (device, correct, audit['exact'])
        expect(page.locator('#pf-correct')).to_contain_text(f'{correct} / 32')
        fault = page.locator('details#pf-fault')
        summary = fault.locator('summary')
        expect(summary).to_contain_text('沿用旧页')
        summary.click()
        expect(fault).to_have_js_property('open', True)
        rows = edits['rows']
        counts = (sum(r['outside'] > 0 and r['correct_path'] == r['stale_path'] for r in rows),
                  sum(r['stale_path'] == r['target'] for r in rows),
                  sum(r['correct_path'] == r['target'] for r in rows))
        assert counts == (16, 21, 11), (device, counts)
        for count in counts:
            expect(fault).to_contain_text(f'{count} / 32', use_inner_text=True)
        summary.click()
    return total


def corruptions(data):
    # Preserve the base64 encoding, byte count and shape. Change one logit,
    # one cached key or the very last value component in separate tests.
    for i, offset in enumerate((0, 5*prefix_bench.ROW, -1)):
        bad = deepcopy(data)
        payload = bytearray(b64decode(bad['traces'][i], validate=True))
        struct.pack_into('<f', payload, 4*offset, 12345.0)
        bad['traces'][i] = b64encode(payload).decode('ascii')
        yield bad
    bad = deepcopy(data)
    bad['blocks'][0]['runs'].reverse()
    yield bad
    bad = deepcopy(data)
    block = next(b for b in bad['blocks'] if b['mode'] == 'end')
    block['runs'][0]['first_ns'] = 1
    yield bad


def check_files(page, archives):
    page.locator('.pf-import > summary').click()
    field, status = page.locator('#pf-file'), page.locator('#pf-status')
    expect(field).to_be_visible()

    def upload(raw, valid):
        field.set_input_files(dict(name='prefix.json', mimeType='application/json', buffer=raw))
        expect(status).to_contain_text('核对通过' if valid else '核对未通过', timeout=12000)
        assert (page.locator('#pf-device').input_value() == 'local') == valid
        # A local timing file carries no edited-input comparison.
        if valid:
            expect(page.locator('#pf-fault')).to_be_hidden()
        else:
            expect(page.locator('details#pf-fault')).to_be_visible()

    # Alternate accepted and rejected records. A stale success or failure
    # from the previous file must never satisfy the next assertion.
    rejected = 0
    for device, data in archives.items():
        raw = (ROOT / f'examples/prefix-{device}.json').read_bytes()
        other = 'mps' if device == 'cpu' else 'cpu'
        page.locator('#pf-device').select_option(other)
        page.locator('#pf-metric').select_option('end')
        page.locator('#pf-reuse').select_option('4')
        for bad in corruptions(data):
            upload(raw, True)
            upload(json.dumps(bad, separators=(',', ':')).encode(), False)
            rejected += 1
        upload(raw, True)
        upload(b'{"blocks":[],' + raw.lstrip()[1:], False)
        rejected += 1
        upload(raw, True)
        value = page.locator('#pf-paired').get_attribute('data-ns')
        assert float(value) == prefix_bench.compare(data, 4, 'end')['paired'], (device, value)
        page.locator('#pf-clear').click()
        expect(page.locator('#pf-device')).to_have_value(other)
        expect(page.locator('details#pf-fault')).to_be_visible()
        expect(status).to_be_empty()
    return rejected


def check_sources(page, mobile):
    answers(page.locator('.pf-book'))
    sources = page.locator('[data-pf-src]')
    paths = sources.evaluate_all('xs=>xs.map(x=>x.dataset.pfSrc)')
    assert len(paths) == len(SOURCES) and set(paths) == SOURCES, paths
    for i, path in enumerate(paths):
        sources.nth(i).click()
        code = page.locator('#sheetbody pre' if mobile else '#hits pre')
        expect(code).to_be_visible()
        assert code.text_content().strip() == (ROOT / path).read_text(encoding='utf-8').strip(), path
        page.locator('#sheetbar button' if mobile else '#close').click()


def check_references(page, mobile):
    loc = page.locator
    refs = loc('.pf-book .j-refs a')
    targets = ['#'+('read-' if k.startswith('ch') and not mobile else '')+k for k in REFS]
    for route in NOTES:
        visit(page, route)
        assert refs.evaluate_all('xs=>xs.map(x=>x.hash)') == targets, route
        expect(loc('#pf-note')).to_have_value(NOTES[route])
    for i, section in enumerate(REFS):
        follow_reference(refs.nth(i), mobile)
        if section.startswith('ch') and not mobile:
            check_book_section(page, '#'+section)
            page.frame_locator('#r-frame').locator(
                f'#{section} + .turnlab-links [data-supplement="prefix"]').click()
        elif section.startswith('ch'):
            expect(loc('#'+section)).to_be_in_viewport()
            loc(f'#{section} + .pair a[href="#prefix"]').tap()
        else:
            expect(loc('#'+section)).to_be_in_viewport()
            loc(f'#{section[:3]} a[href="#prefix"]').first.click()
        expect(loc('.pf-book .j-nav a[aria-current="page"]')).to_have_attribute('href', '#prefix')


def check_phone(page):
    page.set_viewport_size(dict(width=320, height=740))
    page.evaluate("""() => {
        document.documentElement.style.setProperty('--read', '22px')
        document.documentElement.dataset.theme = 'dark'
    }""")
    for route in NOTES:
        visit(page, route)
        if route == 'prefix':
            page.locator('#pf-keep').select_option('0')
            page.locator('#pf-outputs').select_option('4')
        page.locator('.pf-book details').evaluate_all('xs => xs.forEach(x => x.open=true)')
        assert page.evaluate('document.documentElement.scrollWidth<=320'), route
        clipped = page.locator('.pf-book button,.pf-book .j-table,.pf-book select,.pf-book pre').evaluate_all(
            'xs => xs.filter(x => x.scrollWidth>x.clientWidth+1).map(x => x.textContent.slice(0,60))')
        assert not clipped, (route, clipped)

    page.goto(PHONE+'#self')
    backup = download(page, '[data-action=backup]')
    notes = json.loads(backup)['state']['journey']['prefix']['notes']
    assert notes == NOTES, notes
    page.locator('#sheetbar button').click()
    page.goto(PHONE+'#prefix')
    for route in NOTES:
        visit(page, route)
        page.locator('#pf-note').fill('')
    page.reload()
    for route in NOTES:
        visit(page, route)
        expect(page.locator('#pf-note')).to_have_value('')
    page.goto(PHONE+'#self')
    page.locator('#import').set_input_files(dict(
        name='notes.json', mimeType='application/json', buffer=backup.encode('utf-8')))
    page.locator('#confirm-import').click()
    expect(page.locator('#confirm-import')).to_be_hidden()
    page.goto(PHONE+'#prefix')
    for route, note in NOTES.items():
        visit(page, route)
        expect(page.locator('#pf-note')).to_have_value(note)
    page.goto(PHONE+'#self')


def check(browser, mobile, archives, ref):
    ctx = browser.new_context(viewport=dict(width=390 if mobile else 1360, height=850),
                              is_mobile=mobile, has_touch=mobile)
    issues = []
    ctx.on('request', lambda req: issues.append(req.url) if req.url.startswith(('http:', 'https:')) else None)
    ctx.route('http*://**/*', lambda route: route.abort())
    page = ctx.new_page()
    page.on('pageerror', lambda exc: issues.append(str(exc)))
    page.set_default_timeout(10000)
    page.set_default_navigation_timeout(30000)
    try:
        page.goto((PHONE if mobile else DESK)+'#prefix')
        expect(page.locator('#pf-note')).to_have_value('')
        page.locator('#pf-note').fill(NOTES['prefix'])
        matrices = check_plans(page)
        visit(page, 'prefix-time')
        expect(page.locator('#pf-note')).to_have_value('')
        page.locator('#pf-note').fill(NOTES['prefix-time'])
        pairs = check_times(page, archives)
        questions = check_questions(page, archives, ref)
        rejected = check_files(page, archives)
        visit(page, 'prefix-read')
        expect(page.locator('#pf-note')).to_have_value('')
        page.locator('#pf-note').fill(NOTES['prefix-read'])
        check_sources(page, mobile)
        page.reload()
        check_references(page, mobile)
        if mobile:
            check_phone(page)
        md = download(page, '[data-action=markdown]' if mobile else '#s-export')
        assert all(text in md for text in NOTES.values())
        assert not issues, issues
    finally:
        ctx.close()
    print('OK:', 'phone' if mobile else 'desktop', f'{matrices} matrices, {pairs} pairs,',
          f'{questions} answers, {rejected} rejected files, {len(SOURCES)} sources, 6 references and 3 notes.',
          f'{questions} stale-page comparisons.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--channel')
    parser.add_argument('--webkit', action='store_true')
    args = parser.parse_args()
    ref = prefix_bench.book_reference()
    archives = {name: prefix_bench.load(ROOT / f'examples/prefix-{name}.json', ref) for name in ('cpu', 'mps')}
    assert all(data['device'] == name for name, data in archives.items())
    with sync_playwright() as pw:
        browser = pw.webkit.launch() if args.webkit else pw.chromium.launch(channel=args.channel)
        try:
            for mobile in (False, True):
                check(browser, mobile, archives, ref)
            page = browser.new_page(java_script_enabled=False, viewport=dict(width=320, height=750))
            page.goto(PHONE)
            summary = page.locator('summary#prefix')
            summary.click()
            answers(summary.locator('..'))
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
            print('OK: static phone prefix lesson and answers.')
        finally:
            browser.close()


if __name__ == '__main__':
    main()
