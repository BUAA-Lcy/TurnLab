"""Exercise the printed examples, geometry and checkpoint in both offline readers."""
import argparse
import json
import math
from pathlib import Path
import sys

import numpy as np
from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.check_journey import DESK, PHONE, check_book_section, download, follow_reference
from tests.test_position import oracle
from turnlab import checkpoint

NOTES = ['平移 7 格，夹角不变。<b>旧键</b>', '前两个键的内积变了。']
METHODS = ['full', 'resume', 'shift', 'reset']


def reference():
    model = checkpoint.load()
    ref = {}
    for r in [4, 2]:
        numbers = [range(5), range(5), range(7, 12), [*range(r), *range(5-r)]]
        scores, dots = zip(*(oracle(model, list(positions)) for positions in numbers))
        ref[r] = np.stack(scores, axis=-1), np.stack(dots, axis=-1)
    return ref


# Fire real change and click events. Compare both endpoints in the SVG in
# addition to the numbers, since the screen coordinate system reverses y.
DRAW = r"""(root,r)=>{
    const q=name=>root.querySelector(name)
    const change=(k,v)=>{
      const field=q('#ro-'+k)
      field.value=v
      if(field.value!==String(v))throw Error('missing value '+v)
      field.dispatchEvent(new Event('change',{bubbles:true}))
    }
    const rows=[]
    change('r',r)
    for(let j=0;j<=3;j++){
      change('j',j)
      for(let f=0;f<5;f++){
        change('f',f)
        for(let k=0;k<=1;k++){
          change('k',k)
          for(let shift=0;shift<=1;shift++){
            q('[data-ro-shift="'+shift+'"]').click()
            for(let i=0;i<=r+j;i++){
              q('[data-ro-key="'+i+'"]').click()
              if(q('[data-ro-key][aria-pressed=true]').dataset.roKey!==String(i))throw Error('wrong key')
              const circles=Array.from(root.querySelectorAll('.ro-wheels > div'),el=>{
                const lines=Array.from(el.querySelectorAll('line'),l=>{
                  const matrix=l.parentNode.transform.baseVal.getItem(0).matrix
                  const v=new DOMPoint(+l.getAttribute('x2'),+l.getAttribute('y2')).matrixTransform(matrix)
                  return [v.x/57,-v.y/57]
                })
                const d=el.dataset,v=el.querySelector('strong').textContent.split('　').pop().replace('−','-')
                return [+d.q,+d.k,+d.dot,+v,...lines.flat()]
              })
              rows.push([j,f,k,shift,i,circles])
            }
          }
        }
      }
    }
    return rows
}"""


def geometry(page):
    root = page.locator('.ro-body')
    loc = root.locator
    assert loc('.ro-wheels strong').all_text_contents() == ['内积　0','内积　1']
    loc('[data-ro-key="3"]').click()
    assert loc('.ro-wheels strong').all_text_contents() == ['内积　0','内积　0']
    loc('[data-ro-set="turn"]').click()
    expect(loc('.ro-feedback')).to_contain_text('一周')
    loc('[data-ro-set="rad"]').click()
    assert loc('.ro-wheels strong').all_text_contents() == ['内积　−0.6536436','内积　1']
    seen = set()
    for r in range(7):
        for j,f,k,shift,i,circles in root.evaluate(DRAW,r):
            seen.add((r,j,f,k,shift,i))
            w = [math.pi/2,1,.1,.01,.001][f]
            m = r+j
            alt = (m+7,i+7) if shift else (j,i if i<r else i-r)
            assert len(circles)==2
            assert (abs(circles[0][2]-circles[1][2])>1e-12)==(circles[0][3]!=circles[1][3]), circles
            for values,(q,n) in zip(circles,[(m,i),alt]):
                assert values[:2]==[q,n]
                dot = math.cos((n-q)*w+k*math.pi/2)
                assert abs(values[2]-dot)<1e-12 and abs(values[3]-dot)<6e-8
                for t,x,y in [(q*w,*values[4:6]), (n*w+k*math.pi/2,*values[6:])]:
                    assert abs(x-math.cos(t))<1e-12 and abs(y-math.sin(t))<1e-12, (r,j,f,k,shift,i,q,n,t,x,y,values)
    assert len(seen)==3080
    loc('[data-ro-set="book"]').click()
    loc('#ro-k').select_option("1")
    loc('[data-ro-shift="1"]').click()
    loc('#ro-note').fill(NOTES[0])
    page.reload()
    expect(page.locator('#ro-note')).to_have_value(NOTES[0])
    assert page.locator('.ro-wheels strong').all_text_contents()==['内积　−1','内积　−1']


# Walk through every actual selector and extract unrounded entries as well
# as the visible choice and number of failed components in the results table.
SCAN = r"""(root,[r,p])=>{
    const change=(k,v)=>{
      const f=root.querySelector('#ro-'+k)
      f.value=v
      f.dispatchEvent(new Event('change',{bubbles:true}))
      if(f.value!==String(v))throw Error('could not change '+k)
    }
    change('reuse',r);change('page',p)
    const array=k=>Array.from(root.querySelectorAll('[data-ro-'+k+']'),x=>+x.getAttribute('data-ro-'+k))
    const rows=[]
    for(let t=0;t<32;t++){
      change('pos',t)
      const table=Array.from(root.querySelectorAll('.ro-results tbody tr'),
          tr=>Array.from(tr.cells,c=>c.textContent))
      rows.push([array('score'),array('dot'),array('weight'),table])
    }
    return rows
}"""


def scan(page,ref):
    loc = page.locator
    root = loc('.ro-body')
    loc('[data-ro-case="2,2"]').click()
    expect(loc('.ro-results p')).to_contain_text('首选仍为 6，64 个')
    for block in ('dots','mass','logits'):
        loc('.ro-'+block).locator('..').locator('summary').click()
    expect(loc('[data-ro-score]')).to_have_count(256)
    same = []
    for r in (4,2):
        a,b = ref[r]
        cases = [row for p in range(2,9) for row in root.evaluate(SCAN,[r,p])]
        scores,dots,weights,tables = zip(*cases)
        measured = np.array(scores).reshape(224,64,4)
        np.testing.assert_allclose(measured,a,atol=2e-11,rtol=1e-11)
        np.testing.assert_allclose(np.array(dots).reshape(224,5,4),b,atol=1e-11,rtol=1e-11)
        w=np.exp(b[:,:,[0,3]]/math.sqrt(8))
        np.testing.assert_allclose(np.array(weights).reshape(224,5,2),w/w.sum(axis=1,keepdims=True),
                                   atol=1e-17,rtol=1e-10)
        choices=a.argmax(axis=1)
        failed=(abs(a-a[:,:,:1])>3e-5+3e-5*abs(a[:,:,:1])).sum(axis=1)
        for i,table in enumerate(tables):
            expected=['止' if t==35 else str(t) for t in choices[i]]
            assert [row[1] for row in table]==expected, (r,i,table)
            assert [row[2] for row in table[1:]]==[str(t)+' / 64' for t in failed[i,1:]]
            for j in (1,2,3):
                delta=np.abs(measured[i,:,j]-measured[i,:,0]).max()
                assert math.isclose(float(table[j][3]),delta,rel_tol=.006)
            if choices[i,0]==choices[i,3] and failed[i,3]:
                same.append((i//32+2,i%32,r))
    loc('#ro-start').click()
    expect(loc('.ro-summary')).to_contain_text('三列计数与随书 NumPy 记录一致')
    picks=loc('[data-ro-pick]')
    assert len(same)==17
    assert picks.evaluate_all("xs=>xs.map(x=>x.dataset.roPick)")==[','.join(map(str,x)) for x in same]
    for index,(p,t,r) in enumerate(same):
        picks.nth(index).click()
        for field,v in zip(['page','pos','reuse'],[p,t,r]):
            expect(loc('#ro-'+field)).to_have_value(str(v))
        expect(loc('.ro-results p')).to_contain_text('首选仍为')
    loc('[data-ro-case="2,2"]').click()
    loc('#ro-note').fill(NOTES[1])
    page.reload()
    expect(loc('#ro-note')).to_have_value(NOTES[1])
    expect(loc('.ro-results p')).to_contain_text('首选仍为 6')


def visit(page,tab):
    page.locator('.ro-book nav a[href="#position'+tab+'"]').click()
    expect(page.locator('.ro-book a[aria-current="page"]')).to_have_attribute("href","#position"+tab)


def text_and_links(page,mobile):
    loc=page.locator
    visit(page,'-read')
    answers=loc('.ro-body details')
    expect(answers.locator('li')).to_have_count(6)
    answers.locator('summary').click()
    expect(answers.locator('li').last).to_be_visible()
    visit(page,'-run')
    expect(loc('.ro-body')).to_contain_text('turnlab.position --verify')
    for index,symbol in enumerate(['def material(', 'class Decoder:', 'def rope(', 'def rotation_reference(', 'def rope(']):
        loc('[data-ro-src]').nth(index).click()
        expect(loc('#sheetbody pre' if mobile else '#hits pre')).to_contain_text(symbol)
        loc('#sheetbar button' if mobile else '#close').click()
    for key in ('ch6-2','ch20-5','c05s1','c11s6'):
        book = key.startswith('ch')
        target='#'+('read-' if book and not mobile else '')+key
        follow_reference(loc(f'.ro-book .j-refs a[href="{target}"]'),mobile)
        if book and not mobile:
            check_book_section(page,'#'+key)
            page.frame_locator('#r-frame').locator(f'#{key} + .turnlab-links [data-supplement="position"]').click()
        elif book:
            expect(loc('#'+key)).to_be_in_viewport()
            loc(f'#{key} + .pair a[href="#position"]').tap()
        else:
            expect(loc('#'+key)).to_be_in_viewport()
            loc(f'#{key[:3]} a[href="#position"]').first.click()
        expect(loc('#ro-note')).to_have_value(NOTES[0])


def check(browser,mobile,ref):
    ctx=browser.new_context(viewport=dict(width=390 if mobile else 1360,height=850),
                            is_mobile=mobile,has_touch=mobile)
    issues=[]
    ctx.on('request',lambda req:issues.append(req.url) if req.url.startswith(('http:','https:')) else None)
    ctx.route("http*://**/*",lambda route:route.abort())
    page=ctx.new_page()
    page.on('pageerror',lambda exc:issues.append(str(exc)))
    page.set_default_timeout(8500)
    try:
        page.goto(PHONE if mobile else DESK)
        page.locator('#feed a[href="#position"]' if mobile else 'a[href="#position"]:visible').first.click()
        expect(page.locator('.ro-wheels')).to_be_visible()
        geometry(page)
        visit(page,'-lab')
        scan(page,ref)
        text_and_links(page,mobile)
        if mobile:
            page.set_viewport_size(dict(width=320,height=740))
            page.evaluate("""()=>{document.documentElement.style.setProperty('--read','22px')
                             document.documentElement.dataset.theme='dark'}""")
            for tab in ('-read','-run','','-lab'):
                visit(page,tab)
                page.locator('.ro-body details').evaluate_all("xs=>xs.forEach(x=>x.open=true)")
                if tab=='-lab':
                    expect(page.locator('[data-ro-score]')).to_have_count(256)
                assert page.evaluate('document.documentElement.scrollWidth<=320')
                clipped=page.locator('.ro-body button,.ro-body .j-table,.ro-wheels,.ro-body select,.ro-body pre').evaluate_all(
                    "xs=>xs.filter(x=>x.scrollWidth>x.clientWidth+1).map(x=>x.textContent.slice(0,60))")
                assert not clipped, (tab,clipped)
            page.goto(PHONE+'#self')
            state=json.loads(download(page,'[data-action=backup]'))['state']['journey']['position']
            assert state['notes']==dict(zip(('circle','model'),NOTES))
            page.locator('#sheetbar button').click()
            md=download(page,'[data-action=markdown]')
        else:
            md=download(page,'#s-export')
        assert all(note in md for note in NOTES)
        assert not issues,issues
    finally:
        ctx.close()
    print('OK:', 'phone' if mobile else 'desktop',
          '3080 diagrams, 114688 scores, 8960 dots, 4480 weights, 17 counterexamples, 5 sources, 4 references and notes.')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--channel')
    parser.add_argument('--webkit',action='store_true')
    args=parser.parse_args()
    ref=reference()
    with sync_playwright() as pw:
        browser=pw.webkit.launch() if args.webkit else pw.chromium.launch(channel=args.channel)
        try:
            for mobile in (False,True):
                check(browser,mobile,ref)
            page=browser.new_page(java_script_enabled=False,viewport=dict(width=320,height=750))
            page.goto(PHONE)
            page.locator('summary#position').click()
            expect(page.locator('#position-read details li')).to_have_count(6)
            expect(page.locator('#position-run')).to_contain_text("turnlab.position --verify")
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
            print('OK: static phone geometry, exercises and position manual.')
        finally:
            browser.close()


if __name__=='__main__':
    main()
