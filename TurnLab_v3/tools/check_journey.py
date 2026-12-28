"""Exercise both offline editions and compare every rendered time with the archive."""
import argparse
import json
from pathlib import Path
from time import monotonic
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
LAB = json.loads((ROOT / 'examples/journey.json').read_text(encoding='utf-8'))
EXAM = json.loads((ROOT / 'course/journey_exam.json').read_text(encoding='utf-8'))
DESK = (ROOT / 'TurnLab_v3_实验课.html').as_uri()
PHONE = (ROOT.parent / 'TurnLab_手机学习版.html').as_uri()


def follow_reference(link, mobile):
    """Move back from the embedded textbook before a single real click.

    In Chrome, the first pointer move after hiding the iframe can miss the
    parent document even though the link already has a stable bounding box.
    Verify the hit target without clicking twice or changing the URL.
    """
    if not mobile:
        deadline = monotonic() + 5
        while True:
            # Chromium can leave :hover on an old frame even when the link is
            # reachable. Check the centre of the visible part in the parent.
            link.page.mouse.move(8, 8)
            link.hover()
            if link.evaluate("""el => {
                const r=el.getBoundingClientRect()
                const x=(Math.max(0,r.left)+Math.min(innerWidth,r.right))/2
                const y=(Math.max(0,r.top)+Math.min(innerHeight,r.bottom))/2
                return el.contains(document.elementFromPoint(x,y))
            }"""):
                break
            if monotonic() >= deadline:
                raise AssertionError(f"Pointer did not reach {link}")
    link.click()


def check_book_section(page, selector):
    """A reopened book may not be painted when the link's click returns.

    Check both viewports without scrolling. Starting an intersection observer
    in the still hidden iframe can hang Chrome past the assertion timeout.
    """
    shell = page.locator("#r-frame")
    expect(shell).to_be_visible()
    expect(shell).to_be_in_viewport(ratio=0.99)
    frame = shell.element_handle().content_frame()
    assert frame is not None
    frame.wait_for_function("""selector => {
        const el = document.querySelector(selector)
        if (!el || getComputedStyle(el).visibility !== 'visible') return false
        const r = el.getBoundingClientRect()
        return r.width > 0 && r.height > 0 && r.left < innerWidth && r.right > 0
               && r.top < innerHeight && r.bottom > 0
    }""", arg=selector, timeout=5000, polling=50)


def download(page, selector):
    with TemporaryDirectory() as d:
        with page.expect_download() as req:
            page.locator(selector).click()
        path = Path(d) / 'result'
        req.value.save_as(path)
        return path.read_text(encoding='utf-8')


def experiment(page, mobile):
    host = page.locator('#feed' if mobile else '#s-journey')
    loc = host.locator
    expect(loc('[data-policy]')).to_have_count(2)
    loc('[data-numeric]>summary').click()
    for step in (2, 4, 8, 13):
        loc('[data-step]').select_option(str(step))
        value = float(loc('[data-out]').inner_text())
        assert abs(value - LAB['inputs'][0]['attention']['output']) < 5.1e-9
        expect(loc('[data-integral] tbody tr')).to_have_count((13+step-1)//step)
    loc('[data-page]>summary').click()
    loc('[data-pos]').press('End')
    assert loc('.j-current').all_inner_texts() == ['3', '0', '1']
    loc('[data-pos]').press('Home')
    assert loc('.j-current').all_inner_texts() == ['0', '3', '0']
    loc('#j-note').fill('复用与排队 <b>甲</b>')
    loc('[data-choice=blocks][data-val="5"]').click()
    expect(loc('#j-note')).to_have_value('')
    loc('#j-note').fill('容量充足')
    # Select all combinations through the UI. Validate the numbers, units, and
    # deadline classification in the graph, then check the tabular breakdown.
    for case in LAB['cases']:
        if case['trim']:
            continue
        options = {k: str(case[k]).lower() for k in ('blocks', 'gap_ms', 'valid')}
        actual = host.evaluate("""(node,options)=>{
          for(const [k,v] of Object.entries(options))
            node.querySelector('[data-choice="'+k+'"][data-val="'+v+'"]').click()
          return {
            chart:Array.from(node.querySelectorAll('.j-timing'),el=>el.textContent.trim()),
            rows:Array.from(node.querySelectorAll('[data-calls] tbody tr'),
              tr=>Array.from(tr.cells,td=>td.textContent))
          }
        }""", options)
        for trim in (False, True):
            c = next(x for x in LAB['cases'] if x['trim']==trim and
                     all(x[k] == case[k] for k in options))
            for task in c['tasks']:
                i = task['id']
                r = next(q for q in c['calls'] if q['id']==i and q['turn']==2)
                idx = 2 * int(trim) + i
                row = actual['rows'][idx]
                assert row[0] == ('裁尾' if trim else '整体淘汰') + '·' + '甲乙'[i]
                assert list(map(float, row[1:])) == [
                    r['prefill'], r['ready_ms'], r['start_ms'], r['start_ms'] - r['ready_ms'],
                    r['end_ms'] - r['start_ms'], task['finish_ms']]
                assert (f"复用 {r['cached_tokens']} 个位置" in actual['chart'][idx] and
                        f"{r['end_ms']:g} ms　" + ('按时' if task['ontime'] else '逾期') in actual['chart'][idx])
    loc('[data-reset]').click()
    page.reload()
    expect(loc('#j-note')).to_have_value('复用与排队 <b>甲</b>')
    loc('[data-cause] summary').click()
    expect(loc('[data-cause]')).to_contain_text('提前 2 ms')
    loc('[data-source]').click()
    expect(page.locator('#sheetbody pre' if mobile else '#hits pre')).to_contain_text('def _attention')
    page.locator('#sheetbar button' if mobile else '#close').click()
    loc('a[href="#journey-sheet"]').click()
    expect(loc('.j-sheet .j-solutions > h3').first).to_be_hidden()
    loc('.j-solutions summary').click()
    expect(loc('.j-sheet')).to_contain_text('15.75')
    loc('.j-nav a[href="#journey-math"]').click()
    expect(loc('.j-text details')).to_have_count(3)
    loc('.j-text summary').first.click()
    expect(loc('.j-text details p').first).to_be_visible()
    loc('.j-nav a[href="#journey-exam"]').click()


def assessment(page, mobile):
    loc = page.locator
    expect(loc('input[data-q]')).to_have_count(12)
    expect(loc('[data-feedback]')).to_have_count(0)
    loc('[data-timer]').click()
    loc('[data-q=e01]').fill('１．５')
    page.reload()
    expect(loc('[data-timer]')).to_have_text('暂停计时')
    loc('[data-timer]').click()
    expect(loc('[data-q=e01]')).to_have_value('１．５')
    loc('[data-q=e02]').fill('-')
    loc('[data-grade]').click()
    expect(loc('[data-q=e02]')).to_have_attribute('aria-invalid', 'true')
    expect(loc('[data-score]')).to_have_count(0)
    loc('[data-q=e02]').fill('1')
    loc('[data-grade]').click()
    expect(loc('[data-score]')).to_have_text('得分 1 / 12')
    expect(loc('[data-feedback=e02]')).to_contain_text('需订正')
    expect(loc('[data-feedback=e03]')).to_contain_text('未填')
    loc('[data-feedback=e02] a').click()
    expect(loc('#c01s2')).to_be_in_viewport()
    page.go_back()
    expect(loc('[data-score]')).to_have_text('得分 1 / 12')
    if mobile:
        loc('#nav a[href="#self"]').click()
        text = download(page, '[data-action=markdown]')
        loc('#sheetbar button').click()
        backup = json.loads(download(page, '[data-action=backup]'))
        loc('#sheetbar button').click()
        journey = backup['state']['journey']
        assert len(journey['notes'])==2 and journey['exam']['graded']
        journey['notes']['4-8-1'] = '本机导入 <b>文本</b>'
        for old in (False, True):
            if old:
                del backup['state']['journey']
            loc('#import').set_input_files(dict(name='state.json',mimeType='application/json',
                                                buffer=json.dumps(backup).encode()))
            loc('#confirm-import').click()
            expect(loc('#confirm-import')).to_be_hidden()
        loc('#nav a[href="#home"]').click()
        loc('#feed a[href="#journey"]').click()
        expect(loc('#j-note')).to_have_value('本机导入 <b>文本</b>')
        loc('#feed a[href="#journey-exam"]').first.click()
        expect(loc('[data-score]')).to_have_text('得分 1 / 12')
    else:
        text = download(page, '#s-export')
    assert all(x in text for x in ('复用与排队', '容量充足', '得分 1 / 12', '订正'))
    loc('[data-retake]').click()
    expect(loc('[data-q=e01]')).to_have_value('')
    for group in EXAM['groups']:
        for q in group['items']:
            loc('[data-q='+q['id']+']').fill(str(q['answer']))
    loc('[data-grade]').click()
    page.reload()
    expect(loc('[data-score]')).to_have_text('得分 12 / 12')
    expect(loc('[data-feedback] .j-good')).to_have_count(12)


def check(browser, mobile):
    ctx = browser.new_context(viewport=dict(width=390 if mobile else 1280, height=860),
                              is_mobile=mobile, has_touch=mobile)
    errors = []
    ctx.on('request', lambda req:errors.append(req.url) if req.url.startswith(('http:', 'https:')) else None)
    ctx.route('http*://**/*', lambda r:r.abort())
    page = ctx.new_page()
    page.on('pageerror', lambda error:errors.append(str(error)))
    page.set_default_timeout(6500)
    url = PHONE if mobile else DESK
    page.goto(url)
    page.locator('#feed a[href="#journey"]' if mobile else '.j-entry[href="#journey"]').click()
    experiment(page, mobile)
    assessment(page, mobile)
    if mobile:
        for width in (320, 430):
            page.set_viewport_size(dict(width=width, height=740))
            for route in ('journey', 'journey-math', 'journey-exam', 'journey-sheet'):
                page.goto(url+'#'+route)
                page.locator('#feed .j-panel').first.wait_for()
                page.locator('#feed details').evaluate_all('items=>items.forEach(item=>item.open=true)')
                assert page.evaluate('document.documentElement.scrollWidth<=window.innerWidth'), (route,width)
    assert not errors, errors
    ctx.close()
    print('OK:', 'phone' if mobile else 'desktop',
          'offline, softmax, page maps, all 48 timelines, saved notes, marking, navigation, export.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--channel')
    parser.add_argument('--webkit', action='store_true')
    args = parser.parse_args()
    with sync_playwright() as p:
        browser = p.webkit.launch() if args.webkit else p.chromium.launch(channel=args.channel)
        try:
            for mobile in (False, True):
                check(browser, mobile)
        finally:
            browser.close()
