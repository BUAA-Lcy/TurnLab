"""Browser checks for the queue exercise, single-intervention replay and paired counts."""
import argparse
import json
from pathlib import Path
from collections import Counter

from playwright.sync_api import expect, sync_playwright

if __package__:
    from .check_journey import DESK, PHONE, download
else:
    from check_journey import DESK, PHONE, download


ROOT = Path(__file__).resolve().parents[1]
DATA = json.loads((ROOT / 'examples/dispatch.json').read_text())
TRIALS = json.loads((ROOT / 'examples/intervention.json').read_text())


def check_queues(page):
    """Scrub every event in seed 108; ask for the next job using only visible candidates."""
    for mode in ('whole', 'trim'):
        page.locator('[data-mode='+mode+']').click()
        items = page.locator('[data-player]').evaluate("""player=>{
            const knob=player.querySelector('[data-position]')
            return Array.from({length:Number(knob.max)},(_,j)=>{
              knob.value=j+1
              knob.dispatchEvent(new Event('input'))
              const buttons=[...player.querySelectorAll('[data-pick]')]
              const options=buttons.map(b=>[Number(b.dataset.pick),Number(b.dataset.round)])
              const key=b=>[2,1].map(i=>Number(b.children[i].textContent))
              const earliest=buttons.sort((a,b)=>key(a)[0]-key(b)[0]||key(a)[1]-key(b)[1]||
                Number(a.dataset.pick)-Number(b.dataset.pick))[0]
              earliest.click()
              if(!player.querySelector('[data-feedback-line] .j-good'))throw Error('EDF mismatch')
              return [options,Number(earliest.dataset.pick),Number(earliest.dataset.round)]
            })
        }""")
        calls = next(row[mode] for row in DATA['records'] if row['seed']==108)
        assert len(items)==len(calls)==192
        for j,(options,k,turn) in enumerate(items):
            assert [k, turn] == calls[j][:2]
            assert options == sorted(x[:2] for x in calls if x[2] <= calls[j][3] <= x[3])


def check_trial_table(page, seed):
    """Exercise all admission choices. Independently read the first changed order."""
    trials = next(r['trials'] for r in TRIALS['records'] if r['seed']==seed)
    base = next(r['whole'] for r in DATA['records'] if r['seed']==seed)
    rendered = page.locator('[data-dispatch]').evaluate("""root=>
      [...root.querySelectorAll('[data-kpick]')].map(button=>{
        const list=root.querySelector('[data-list]')
        list.value=button.dataset.kpick
        list.dispatchEvent(new Event('change'))
        const rows=[...root.querySelectorAll('[data-side] tbody tr')].map(r=>
          [...r.cells].slice(1).map(td=>td.textContent))
        return [Number(root.querySelector('[data-scrub]').value),rows,
          root.querySelector('[data-single-diff]').textContent]
      })""")
    assert len(rendered)==len(trials)==96
    for (pos,rows,text),trial in zip(rendered,trials,strict=True):
        single = base.copy()
        for step,*row in trial['patches']:
            single[step-1]=row
        swap = next((i for i,(x,y) in enumerate(zip(base,single),1) if x[:2]!=y[:2]),None)
        assert pos == (swap or (trial['first'] or trial)['step'])
        for values,trace in zip(rows,(base,single),strict=True):
            k,turn,_,start,end,_ = trace[pos-1]
            assert values==[f'{k} · {turn}',f'{start/1000:.3f}',f'{end/1000:.3f}']
        diff = trial['ontime'] - next(r['baseline'] for r in TRIALS['records'] if r['seed']==seed)
        assert ('整批按时数变化 '+(f'{diff:+d}'.replace('-','−') if diff else '0')+' 项') in text


def check_matrix(page):
    stats=Counter()
    for row in DATA['records']:
        a,b=[{x[0]:x for x in row[m] if x[1]==2} for m in ('whole','trim')]
        for k,d in enumerate(row['deadlines']):
            change=(b[k][4]<=d)-(a[k][4]<=d)
            hit=(b[k][5]>a[k][5])-(b[k][5]<a[k][5])
            stats[3*(hit+1)+change+1]+=1
    loc=page.locator
    counts=list(map(int,loc('[data-cell]').all_text_contents()))
    assert counts==[stats[i] for i in range(9)]==[3,76,4,3,2629,68,2,273,14]
    loc('[data-cell="4"]').click()
    loc('[data-more]').click()
    expect(loc('[data-index]')).to_contain_text('2 / 329')
    loc('[data-cell="5"]').click()
    loc('[data-more]').click()
    expect(loc('[data-index]')).to_contain_text('2 / 9')
    loc('[data-cell="6"]').click()
    assert loc('[data-index] a').all_text_contents()==['101 · 59 →','106 · 31 →']
    loc('[data-index] a').last.click()
    expect(loc('.d-tag')).to_contain_text('106　·　任务 31')
    loc('[data-derivation] summary').click()
    expect(loc('[data-delta]')).to_have_text('+125.340 ms')


def check(browser, mobile):
    ctx=browser.new_context(viewport={'width':390 if mobile else 1250,'height':840},
                            has_touch=mobile,is_mobile=mobile)
    errors=[]
    ctx.on('request',lambda req:errors.append(req.url) if req.url.startswith(('http:','https:')) else None)
    ctx.route('http*://**/*', lambda r:r.abort())
    page=ctx.new_page()
    page.on('pageerror',lambda e: errors.append(str(e)))
    page.set_default_timeout(6500)
    url=PHONE if mobile else DESK
    loc=page.locator
    def go(route,selector):
        page.goto(url+'#'+route)
        expect(loc(selector).first).to_be_visible()

    go('mini-trim' if mobile else 'trim','#demo' if mobile else '#s-evidence')
    locator='#feed a[href="#dispatch-101-59-queue"]' if mobile else '#s-evidence a[href="#dispatch-108-35-queue"]'
    loc(locator).click()
    expect(loc('[data-player]')).to_be_visible()
    go('dispatch','[data-derivation] summary')
    loc('[data-derivation] summary').click()
    expect(loc('[data-delta]')).to_have_text('+96.740 ms')
    loc('#d-note').fill('第一轮等待多了 99.340 ms <b>原样</b>')
    loc('.d-book .j-nav a').nth(1).click()
    expect(loc('[data-wait=whole]')).to_have_text('15.961')
    expect(loc('[data-wait=trim]')).to_have_text('44.081')
    loc('[data-turn="1"]').click()
    expect(loc('[data-wait=whole]')).to_have_text('199.640')
    expect(loc('[data-wait=trim]')).to_have_text('298.980')
    expect(loc('#d-note')).to_have_value('第一轮等待多了 99.340 ms <b>原样</b>')
    loc('.d-presets a').nth(1).click()
    expect(loc('[data-wait=trim]')).to_have_text('256.570')
    expect(loc('#d-note')).to_have_value('')
    loc('[data-block="62"][data-which="trim"]').click()
    expect(loc('[data-pick="24"]')).to_have_count(0)
    loc('[data-pick="28"]').click()
    expect(loc('[data-feedback-line]')).to_contain_text('再试一次')
    loc('[data-pick="31"]').click()
    expect(loc('[data-readout] p').first).to_be_visible()
    loc('[data-mode=whole]').click()
    loc('[data-pick="24"]').click()
    expect(loc('[data-feedback-line]')).to_contain_text('选择正确')
    check_queues(page)
    loc('[data-return]').click()
    expect(loc('[data-stepno]')).to_contain_text('66 / 192')
    loc('.d-book .j-nav a').nth(2).click()
    expect(loc('[data-k]')).to_have_text('k = 6')
    check_trial_table(page,108)
    loc('.d-presets a').first.click()
    expect(loc('[data-k]')).to_have_text('k = 53')
    expect(loc('[data-nth]')).to_have_text('第 105 次')
    expect(loc('[data-side]')).to_contain_text('7482.348')
    loc('[data-backstep]').click()
    expect(loc('[data-side]')).to_contain_text('30.720')
    loc('[data-kpick="5"]').click()
    expect(loc('[data-one]')).to_contain_text('完全相同')
    check_trial_table(page,101)
    loc('[data-program] summary').click()
    loc('button[data-file="practice/wait_starter.py"]').click()
    expect(loc('#sheetbody pre' if mobile else '#hits pre')).to_contain_text('def wait_segments')
    loc('#sheetbar button' if mobile else '#close').click()
    loc('.d-book .j-nav a').nth(3).click()
    expect(loc('[data-cell="4"]')).to_be_visible()
    check_matrix(page)
    loc('.d-presets summary').click()
    loc('[data-batch]').select_option('132')
    loc('[data-focus]').select_option('95')
    loc('[data-apply]').click()
    expect(loc('.d-tag')).to_contain_text('132　·　任务 95')
    loc('.d-book .j-nav a').nth(2).click()
    expect(loc('[data-dispatch]')).to_contain_text('另选两个种子')
    if mobile:
        page.set_viewport_size({'width':320,'height':790})
        for suffix in ('','-queue','-once','-survey'):
            go('dispatch-101-59'+suffix,'.d-book')
            page.locator('#feed details').evaluate_all('items=>items.forEach(i=>i.open=true)')
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'),suffix
        go('self','[data-action=backup]')
        backup=json.loads(download(page,'[data-action=backup]'))
        assert '99.340' in backup['state']['journey']['dispatch']['101-59']
        loc('#sheetbar button').click()
        backup['state']['journey'].pop('dispatch')
        loc('#import').set_input_files(dict(name='old.json',mimeType='application/json',
                                            buffer=json.dumps(backup).encode()))
        loc('#confirm-import').click()
        expect(loc('#confirm-import')).to_be_hidden()
        text=download(page,'[data-action=markdown]')
    else:
        text=download(page,'#s-export')
    assert '99.340 ms <b>原样</b>' in text and '+96.740 ms' in text
    go('c18s5','#c18s5')
    loc('#c18 a[href="#dispatch-108-35-queue"]').click()
    expect(loc('[data-stepno]')).to_contain_text('62 / 192')
    assert not errors,errors
    ctx.close()
    print('OK:', 'phone' if mobile else 'desktop',
          '384 EDF candidate sets, 192 interventions, 3,072 pairs, drill, source and notes.')


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--channel')
    ap.add_argument('--webkit',action='store_true')
    args=ap.parse_args()
    with sync_playwright() as p:
        b=p.webkit.launch() if args.webkit else p.chromium.launch(channel=args.channel)
        try:
            for is_phone in (False,True):
                check(b,is_phone)
        finally:
            b.close()
