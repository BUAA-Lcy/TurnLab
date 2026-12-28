"""Optional touch-flow tests for the single-file phone edition. Uses an isolated browser context."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from playwright.sync_api import expect, sync_playwright

DEFAULT = Path(__file__).resolve().parents[2]/"TurnLab_手机学习版.html"


def verify(browser, guide):
    context = browser.new_context(viewport=dict(width=390, height=844), is_mobile=True, has_touch=True)
    errors, requests = [], []
    context.on("request", lambda req: requests.append(req.url) if req.url.startswith(('https:', 'http:')) else None)
    context.route('http*://**/*', lambda route:route.abort())
    page = context.new_page()
    page.on('pageerror', lambda error:errors.append(str(error)))
    page.set_default_timeout(5500)
    page.goto(guide.as_uri())
    loc = page.locator
    def tap(selector):
        loc(selector).tap()
    def at(href):
        page.goto(guide.as_uri()+'#'+href)
        page.wait_for_function("h=>location.hash==='#'+h", arg=href)
    def action(name):
        tap('[data-action="'+name+'"]:visible')
    def out(s):
        expect(loc('#feed')).to_contain_text(s)
    def no_overflow():
        assert page.evaluate('document.documentElement.scrollWidth<=window.innerWidth'),page.url

    expect(loc('.hero')).to_be_visible()
    loc('#quick .choice').last.tap()
    expect(loc('#quick')).to_contain_text('加入再练')
    tap('#nav a[href="#practice"]')
    out('还有 1 道')
    tap('a[href="#drill-again"]')
    loc('#card .choice').first.tap()
    out('答对了')
    action('next-card')
    out('本轮小结')
    tap('#nav a[href="#practice"]')
    out('选错或标记')
    tap('a[href="#drill-book"]')
    action('reveal')
    out('128 MiB')
    action('miss')
    at('q1')
    expect(loc('#q1 [data-rate=again]')).to_have_attribute('aria-pressed','true')
    tap('#q1 [data-rate=ok]')
    expect(loc('#q1 [data-rate=ok]')).to_have_attribute('aria-pressed','true')
    at('talk-17')
    expect(loc('#quick-clock .time')).to_have_text('01:30')
    tap('#quick-clock button:first-of-type')
    expect(loc('#quick-clock')).to_contain_text('暂停')
    action('reveal')
    loc('#solution input').first.tap()
    out('1 / 3')
    out('预分配')
    action('pass')
    out('2 / 19')
    at('join-coding')
    action('timer')
    tap('#exambar button:first-of-type')
    tap('#feed a[href="#ch24-2"]')
    expect(loc('#ch24-2')).to_be_in_viewport()
    expect(loc('#exambar')).to_contain_text('暂停')
    loc('#exambar button').last.tap()
    print('OK: quick checks, review, in-chapter feedback, oral scoring, programming timer.')

    at('ch7-3')
    expect(loc('#ch7-3')).to_be_in_viewport()
    tap('#save-place')
    expect(loc('#save-place')).to_have_attribute('aria-pressed','true')
    action('note')
    loc('#write').fill('页表 · 物理 0，逻辑 2 <b>观察</b>')
    tap('#sheetbody [data-action=close]')
    action('settings')
    tap('[data-value=dark]')
    tap('[data-value="22"]')
    tap('#sheetbody [data-action=close]')
    expect(loc('html')).to_have_attribute('data-theme','dark')
    expect(loc('#ch7-3')).to_be_in_viewport()
    page.reload()
    expect(loc('#ch7-3')).to_be_in_viewport()
    expect(loc('#save-place')).to_have_attribute('aria-pressed','true')
    action('toc')
    tap('#sheetbody a[href="#home"]')
    expect(loc('.hero')).to_contain_text('继续阅读')
    tap('.hero')
    expect(loc('#ch7-3')).to_be_in_viewport()
    action('pair')
    tap('#sheetbody a[href="#c17"]')
    expect(loc('#c17 h1')).to_be_in_viewport()
    action('back')
    expect(loc('#ch7-3')).to_be_in_viewport()
    page.evaluate('window.scrollBy(0,310)')
    page.wait_for_function("() => JSON.parse(localStorage.getItem('turnlab.phone.v1')).pos.ch7.offset>0.1")
    before=page.evaluate('scrollY')
    page.reload()
    page.wait_for_function('start=>Math.abs(scrollY-start)<5',arg=before)
    page.wait_for_timeout(180)
    assert abs(page.evaluate('scrollY')-before)<5
    at('lab-pages')
    tap('#lab-pages button.lab-zoom')
    expect(loc('#lab-pages .lab-viewport')).to_have_class('lab-viewport expanded')
    no_overflow()
    at('find')
    loc('#query').fill('静态批处理')
    expect(loc('#results')).to_contain_text('静态批处理')
    loc('#results a').first.tap()
    expect(loc('#content .chapter.active')).to_have_count(1)
    at('link-02')
    action('reveal')
    action('source')
    expect(loc('#sheetbody pre')).to_contain_text('PagedKV')
    tap('#sheetbar button')
    print('OK: notes, bookmarks, dark mode, font scaling, reload, resume, links, history, diagram zoom, search, source.')

    at('mini-page')
    loc('#demo button').filter(has_text='513').tap()
    out('278,528')
    at('mini-trim')
    loc('#demo button').last.tap()
    out('96.74')
    at('mini-recovery')
    loc('#demo button').filter(has_text='16 GiB/s').tap()
    out('90.5')
    loc('#demo button').last.tap()
    out('70.5')
    for width in (320,430,740):
        page.set_viewport_size(dict(width=width,height=740))
        for route in ('home','book','course','figs','practice','self','mini-trim','mini-page','mini-recovery','drill-test','talk-07'):
            at(route)
            page.wait_for_function("()=>document.querySelector('#feed').childElementCount>0")
            if route=='mini-trim':
                loc('#demo button').last.tap()
                out('96.74')
            no_overflow()
    print('OK: three phone labs and multi-width navigation.')
    at('self')
    with TemporaryDirectory() as temp:
        for name in ('markdown','backup'):
            with page.expect_download() as event:
                action(name)
            f=Path(temp)/name
            event.value.save_as(f)
            s=f.read_text(encoding='utf-8')
            assert '页表 · 物理' in s
            if name=='backup':
                backup=json.loads(s)
                assert backup['state']['marks']['ch7-3']
                assert backup['state']['scores']['q1']=='ok'
            tap('#sheetbar button')
    loc('#import').set_input_files(dict(name='broken.json',mimeType='application/json',buffer=b'{}'))
    expect(loc('#toast')).to_contain_text('未能读取')
    backup['state']['notes']['ch7-3']='新笔记 <i>保留文本</i>'
    loc('#import').set_input_files(dict(name='state.json',mimeType='application/json',
                                        buffer=json.dumps(backup).encode('utf-8')))
    tap('#confirm-import')
    tap('#feed a[href="#notes"]')
    out('新笔记 <i>保留文本</i>')
    expect(loc('#feed .savednote i')).to_have_count(0)
    assert not errors,errors
    assert not requests,requests
    context.close()
    print('OK: Markdown and JSON export, malformed file handling, restore, no auto network access.')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--channel', help='chrome for the locally installed Chrome')
    parser.add_argument('--webkit', action='store_true')
    parser.add_argument('--guide',type=Path,default=DEFAULT)
    args=parser.parse_args()
    with sync_playwright() as p:
        browser=p.webkit.launch() if args.webkit else p.chromium.launch(channel=args.channel)
        try:
            verify(browser,args.guide.resolve(strict=True))
        finally:
            browser.close()
