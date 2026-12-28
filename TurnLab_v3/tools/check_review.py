"""Check hints, level filters and independent review navigation offline."""
import argparse
from collections import Counter
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
BOOK = (ROOT / "course/textbook.html").as_uri()
DESK = (ROOT / "TurnLab_v3_实验课.html").as_uri()
PHONE = (ROOT.parent / "TurnLab_手机学习版.html").as_uri()


def inventory(page, selector):
    rows = page.locator(selector).evaluate_all("""blocks => blocks.map(node=>{
      const item=node.querySelector('.exercise,.quiz'), id=item.dataset.qid||item.id
      const link=node.querySelector('a.ed-review'), hint=node.querySelector('.ed-hint div')
      const target=document.getElementById(link.hash.slice(1))
      const heading=target?.textContent.replace(/^[.0-9]+/,'').trim()
      const valid=target?.matches('h2') && target.closest('article,.chapter')===item.closest('article,.chapter') &&
         !/小结|^习题|^课后习题/.test(heading) && link.title===heading &&
         !item.open && !item.contains(hint) && !hint.parentElement.open &&
         hint.textContent.trim().length>0 && item.querySelector('.answer,.ans').textContent.trim()!==hint.textContent
      return [id,node.dataset.level,link.hash,hint.textContent,valid]
    })""")
    bad = [row for row in rows if not row[4]]
    assert not bad, bad[:4]
    hints = {row[0]: row[1:4] for row in rows}
    assert len(hints) == len(rows) == len({row[3] for row in rows})
    return hints


def reveal_hint(root, selector):
    question = root.locator(selector).first
    row = question.locator('..')
    hint = row.locator('.ed-hint')
    expect(row.locator('.ans,.answer')).to_be_hidden()
    hint.locator('summary').click()
    expect(hint.locator('div')).to_be_visible()
    expect(row.locator('.ans,.answer')).to_be_hidden()
    return row


def roundtrip(root, selector, expected):
    row = reveal_hint(root, selector)
    row.locator('.ed-review').click()
    expect(root.locator(expected)).to_be_in_viewport()
    root.locator('.ed-return').click()
    expect(row.locator('.ed-hint div')).to_be_in_viewport()
    expect(row.locator('.ans,.answer')).to_be_hidden()
    row.locator('.quiz>summary,.exercise>summary').click()
    expect(row.locator('.ans,.answer')).to_be_visible()


def filters(page, hints, open_button, query):
    page.locator(open_button).click()
    select = page.locator('select[aria-label="习题层次"]')
    for key, count in Counter(x[0] for x in hints.values()).items():
        select.select_option(key)
        expect(page.locator(query)).to_have_count(count)
    page.keyboard.press('Escape')


def check(browser):
    ctx = browser.new_context(viewport=dict(width=1250, height=840), has_touch=True)
    errors = []
    ctx.on('request', lambda req: errors.append(req.url) if req.url.startswith(('https:', 'http:')) else None)
    ctx.route('http*://**/*', lambda r: r.abort())
    page = ctx.new_page()
    page.set_default_timeout(6000)
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.goto(BOOK+'#ch7')
    book = inventory(page,'.chapter .ed-problem')
    assert len(book)==123
    filters(page,book,'#revbtn','#hits a')
    roundtrip(page,'#q25','#ch7-2')
    page.goto(DESK+'#c17')
    lessons = inventory(page,'article .ed-problem')
    assert len(lessons)==94
    filters(page,lessons,'#quiz','#hits button')
    roundtrip(page,'#c17 .exercise','#c17s2')
    page.goto(DESK+'#read-ch7')
    frame = page.frame_locator('#r-frame')
    # Wait for the inner book's postMessage navigation, not just the first layout.
    expect(frame.locator('#ch7 h1')).to_be_in_viewport()
    roundtrip(frame,'#q25','#ch7-2')
    print('OK: standalone and desktop filters, independent hints and return from both volumes.')
    page.set_viewport_size(dict(width=320, height=775))
    page.goto(PHONE+'#practice')
    all_items = inventory(page,'#content .ed-problem')
    assert all_items == {**book, **lessons}
    for kind, name in [('basic','基础'),('apply','应用'),('inquiry','探究')]:
        page.goto(PHONE+'#practice')
        page.locator(f'#feed a[href="#drill-{kind}"]').tap()
        card=page.locator('#card')
        expect(card.locator('.ed-level')).to_have_text(name)
        expect(page.locator('#feed .line').first).to_contain_text('1 / '+str(sum(x[0]==name for x in all_items.values())))
        card.locator('.ed-hint summary').tap()
        expect(card.locator('.ed-hint div')).to_be_visible()
        expect(card.locator('#solution')).to_be_hidden()
        prompt = card.locator('.prompt').inner_text()
        link = card.locator('.ed-review')
        target = link.get_attribute('href')
        link.tap()
        expect(page.locator(target)).to_be_in_viewport()
        page.locator('.ed-return').tap()
        expect(card.locator('.prompt')).to_have_text(prompt)
        expect(card.locator('.ed-hint div')).to_be_visible()
        expect(card.locator('#solution')).to_be_hidden()
        card.locator('[data-action=reveal]').tap()
        expect(card.locator('#solution')).to_be_visible()
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    # Reading from the target section itself must still allow a return to the question.
    page.goto(PHONE+'#ch7-2')
    roundtrip(page,'#q25','#ch7-2')
    page.goto(PHONE+'#c17')
    roundtrip(page,'#cq17-1','#c17s2')
    assert not errors, errors
    ctx.close()
    print('OK: all 217 review links and hints match across editions, 3 phone decks, hint and answer separation at 320px.')


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--channel')
    parser.add_argument('--webkit',action='store_true')
    args=parser.parse_args()
    with sync_playwright() as pw:
        browser = pw.webkit.launch() if args.webkit else pw.chromium.launch(channel=args.channel)
        try:
            check(browser)
        finally:
            browser.close()
