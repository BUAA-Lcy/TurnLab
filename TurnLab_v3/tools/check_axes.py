"""Exercise the exact arithmetic and the deliberately wrong algorithms offline."""
import argparse
import json
from pathlib import Path
import sys

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.check_journey import DESK, PHONE, check_book_section, download, follow_reference
from turnlab.axes import INPUTS, MASKS, MODES, calculate


def vector(values):
    return '(' + ', '.join(map(str, values)) + ')'


def calculations(page):
    # Drive each button through its event handler. Read tables rather than JS state.
    for head in range(4):
        for i, (r, skip) in enumerate(MASKS):
            result = page.locator('.a-book').evaluate("""(box, [head, mask])=>{
              const get=s=>box.querySelector(s)
              const pick=(id,n)=>get('[data-ax='+id+'][data-pick="'+n+'"]').click()
              pick('head',head)
              get('[data-mask]').value=mask
              get('[data-mask]').dispatchEvent(new Event('change'))
              const highlights=s=>Array.from(box.querySelectorAll(s+' .a-lit'),x=>Number(x.textContent))
              const cells=[0,1,2,3].map(j=>{
                pick('t',j)
                pick('d',j)
                return [highlights('[data-product]'),highlights('[data-value]'),
                        get('[data-component]').textContent, get('[data-dot]').textContent]
              })
              return {cells, w:get('[data-w]').textContent,out:get('[data-vector]').textContent}
            }""", [head,i])
            row=calculate(head,r,skip=skip)
            assert result['out']==vector(row['out']) and result['w']==vector(row['weights'])
            for j,(keys, column, element, equation) in enumerate(result['cells']):
                assert keys==INPUTS['k'][head//2][j]*2
                assert column==[v[j] for v in INPUTS['v'][head//2]]
                assert element==str(row['out'][j]) and equation.endswith(' = '+str(row['powers'][j]))


def errors(page):
    for head in range(4):
        for i,(r,skip) in enumerate(MASKS):
            a=calculate(head,r,skip=skip)
            for mode in MODES[1:]:
                b=calculate(head,r,mode,skip=skip)
                answer=next((i for i,k in enumerate(('kv','powers','denom')) if a[k]!=b[k]),3)
                result=page.locator('.a-book').evaluate("""(box,[head,mask,mode,answer])=>{
                  const get=s=>box.querySelector(s)
                  get('[data-ax=head][data-pick="'+head+'"]').click()
                  get('[data-mask]').value=mask
                  get('[data-mask]').dispatchEvent(new Event('change'))
                  get('[data-ax=mode][data-pick='+mode+']').click()
                  if(get('[data-show]').open||get('[data-reason]').textContent)throw Error('old feedback')
                  const answers=[0,1,2,3].map(n=>{
                    get('[data-guess="'+n+'"]').click()
                    return get('[data-correct]').dataset.correct==='true'
                  })
                  const rows=s=>Array.from(box.querySelectorAll(s+' tbody tr'),r=>Array.from(r.cells,c=>c.textContent))
                  return {answers,open:get('[data-show]').open,proof:rows('.a-comparison'),out:rows('[data-results]')}
                }""",[head,i,mode,answer])
                assert result['answers']==[n==answer for n in range(4)] and result['open']
                for col,row in enumerate((a,b),1):
                    assert [p[col] for p in result['proof']]==[
                        str(row["kv"]),vector(row["powers"]),str(row["denom"]),
                        vector(row["weights"]),str(row["total"])]
                    assert [p[col] for p in result['out']]==list(map(str,row["out"]))
                assert [p[3] for p in result['out']]==['相同' if x==y else '不同'
                                                       for x,y in zip(a["out"],b["out"])]


def check(browser, mobile):
    url=PHONE if mobile else DESK
    ctx=browser.new_context(viewport=dict(width=390 if mobile else 1250,height=840),
                            is_mobile=mobile,has_touch=mobile)
    issues=[]
    ctx.on('request',lambda req:issues.append(req.url) if req.url.startswith(('http:','https:')) else None)
    ctx.route('http*://**/*', lambda r:r.abort())
    page=ctx.new_page()
    page.on('pageerror',lambda e:issues.append(str(e)))
    page.set_default_timeout(6500)
    loc=page.locator
    page.goto(url)
    loc('#feed a[href="#axes-read"]' if mobile else '.a-entry').click()
    expect(loc('.a-book .a-text')).to_contain_text('点积')
    loc('.a-book .a-text details summary').click()
    expect(loc('.a-book .a-text details li')).to_have_count(4)
    loc('.a-book .j-nav a[href="#axes"]').click()
    expect(loc('[data-vector]')).to_have_text('(5, 9/4, 2, 7/4)')
    for chapter,route in [('ch3-1','axes-read'),('ch6-2','axes')]:
        follow_reference(loc('.a-book .j-refs a[href="#'+('' if mobile else 'read-')+chapter+'"]'), mobile)
        if mobile:
            expect(loc('#'+chapter)).to_be_in_viewport()
            loc('#'+chapter+' + .pair a[href="#'+route+'"]').tap()
        else:
            book=page.frame_locator('#r-frame')
            check_book_section(page, "#" + chapter)
            book.locator('#'+chapter+' + .turnlab-links [data-supplement="'+route+'"]').click()
        expect(loc('.a-book .j-nav a[aria-current]')).to_have_attribute('href','#'+route)
    calculations(page)
    # A missed reset leaves the last exercise active. Check the entire vector
    # here, before a component click can hide the origin of the discrepancy.
    follow_reference(loc('[data-original]'), mobile)
    expect(loc('[data-vector]')).to_have_text('(5, 9/4, 2, 7/4)')
    loc('[data-ax=t][data-pick="3"]').click()
    expect(loc('[data-product]')).to_contain_text('被遮挡')
    loc('[data-ax=d][data-pick="1"]').click()
    expect(loc('[data-component]')).to_have_text('9/4')
    loc('.a-book .j-nav a[href="#axes-check"]').click()
    loc('[data-guess="1"]').click()
    expect(loc('[data-proof]')).to_contain_text('偏差相抵')
    loc('#a-note').fill('第二个分量 9/4 <b>对照</b>')
    errors(page)
    expect(loc('#a-note')).to_have_value('')
    loc('#a-note').fill('另一组记录')
    page.reload()
    expect(loc('#a-note')).to_have_value('另一组记录')
    loc('[data-original]').click()
    expect(loc('#a-note')).to_have_value('第二个分量 9/4 <b>对照</b>')
    loc('[data-axes-src="practice/axes_starter.py"]').click()
    expect(loc('#sheetbody pre' if mobile else '#hits pre')).to_contain_text('def grouped')
    loc('#sheetbar button' if mobile else '#close').click()
    if mobile:
        page.set_viewport_size(dict(width=320,height=750))
        page.evaluate("""()=>{document.documentElement.style.setProperty('--read','22px')
                       document.documentElement.dataset.theme='dark'}""")
        for route in ('axes-check','axes-read','axes'):
            page.goto(url+'#'+route)
            expect(loc('.a-book .j-nav a[aria-current]')).to_have_attribute('href','#'+route)
            loc('.a-book details').evaluate_all('items=>items.forEach(el=>el.open=true)')
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'),route
            bad=loc('.a-book .a-block td, .a-weights span').evaluate_all(
                'els=>els.filter(el=>el.scrollWidth>el.clientWidth+1).map(el=>el.textContent)')
            assert not bad,bad
        page.goto(url+'#self')
        backup=json.loads(download(page,'[data-action=backup]'))
        loc('#sheetbar button').click()
        notes=backup['state']['journey']['axes']['notes']
        assert len(notes)==2 and '9/4' in notes['0-2-transpose']
        for old in (True,False):
            snapshot=json.loads(json.dumps(backup))
            if old:
                del snapshot['state']['journey']['axes']
            else:
                snapshot['state']['journey']['axes']={'mask':99,'t':-1,'mode':['late'],
                    'notes':{'1-0-late':'导入记录','0-5-late':'应丢弃'}}
            loc('#import').set_input_files(dict(name='check.json',mimeType='application/json',
                                                buffer=json.dumps(snapshot).encode()))
            loc('#confirm-import').click()
            expect(loc('#confirm-import')).to_be_hidden()
            md=download(page,'[data-action=markdown]')
            loc('#sheetbar button').click()
            assert '另一组记录' in md and '9/4 <b>对照</b>' in md
        assert '导入记录' in md and '应丢弃' not in md
    else:
        md=download(page,'#s-export')
        assert '另一组记录' in md and '9/4 <b>对照</b>' in md
    assert '(5, 18/5, 2, 2/5)' in md
    for lesson,target in [('c01','axes'),('c11','axes-check')]:
        page.goto(url+'#'+lesson)
        loc('#'+lesson+' a[href="#'+target+'"]').click()
        expect(loc('.a-book .j-nav a[aria-current]')).to_have_attribute('href','#'+target)
    assert not issues,issues
    ctx.close()
    print('OK:', 'phone' if mobile else 'desktop',
          '20 exact rows, 60 counterexample settings, 240 responses, source and notes.')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--channel')
    parser.add_argument('--webkit',action='store_true')
    args=parser.parse_args()
    with sync_playwright() as pw:
        b=pw.webkit.launch() if args.webkit else pw.chromium.launch(channel=args.channel)
        try:
            for mobile in (False,True):
                check(b,mobile)
            page=b.new_page(java_script_enabled=False,viewport=dict(width=320,height=780))
            page.goto(PHONE)
            page.locator('#axes').click()
            page.locator('#axes-read details summary').click()
            expect(page.locator('#axes-read details li')).to_have_count(4)
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
            print('OK: static phone text and solutions.')
        finally:
            b.close()
