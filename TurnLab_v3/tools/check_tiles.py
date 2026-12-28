"""Check the causal attention lesson in both offline readers, without a GPU."""
import argparse
from itertools import product
import json
from pathlib import Path
import re
import sys

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.check_journey import DESK, PHONE, ROOT, check_book_section, download, follow_reference
from turnlab import tiles

ROUTE = "axes-tiles"
FIELDS = ("prefix", "rows", "cols", "reverse", "wrong")
DEFAULTS = (0, 2, 2, 0, 0)
NOTE = "P = 2 时先对齐到第 2 行。<b>空块不改状态</b>"


def current(page):
    expect(page.locator(".a-book .j-nav a[aria-current]")).to_have_attribute("href", "#" + ROUTE)


def answers(panel):
    answers = panel.locator("details").filter(has_text="参考解答")
    expect(answers).to_have_count(1)
    expect(answers.locator("li")).to_have_count(6)
    expect(answers.locator("li").last).to_be_hidden()
    answers.locator("summary").click()
    expect(answers.locator("li").last).to_be_visible()
    assert all(s.strip() for s in answers.locator("li").all_text_contents())


def reading(page):
    book = page.locator(".a-book")
    for panel in ("t-reading", "t-manual"):
        section = book.locator("." + panel)
        section.locator(":scope > summary").click()
        if panel == "t-reading":
            answers(section)
        else:
            expect(section).to_contain_text("turnlab.prefill")
            expect(section).to_contain_text("practice.tile_check")
        section.locator(":scope > summary").click()


def quiz(page):
    loc = page.locator
    expect(loc("[data-t-key]")).to_have_count(4)
    expect(loc('[data-t-key][aria-pressed="true"]')).to_have_count(0)
    # Miss the current key, include it, then admit one key from the future.
    for change, correct in (((0, 1), False), ((2,), True), ((3,), False), ((3,), True)):
        for j in change:
            loc(f'[data-t-key="{j}"]').click()
        loc("[data-t-check]").click()
        expect(loc("[data-t-feedback]")).to_contain_text("正确" if correct else "再想")
    loc("[data-t-try]").click()
    expect(loc('[data-t-key][aria-pressed="true"]')).to_have_count(0)
    expect(loc("[data-t-feedback]")).to_have_text("")


def settings(page, values):
    for key, value in zip(FIELDS, values, strict=True):
        expect(page.locator(f"[data-t-field={key}]")).to_have_value(str(value))


def controls(page):
    loc = page.locator
    settings(page, DEFAULTS)
    for key, value in zip(FIELDS, (2, 4, 3, 1, 1), strict=True):
        expect(loc("[data-t-step]")).to_have_text(re.compile(r"^1\s*/\s*4$"))
        loc("[data-t-next]").click()
        expect(loc("[data-t-panel]")).to_have_attribute("data-block", "0,2,2,4,0")
        loc("[data-t-prev]").click()
        expect(loc("[data-t-panel]")).to_have_attribute("data-block", "0,2,0,2,3")
        loc("[data-t-next]").click()
        loc(f"[data-t-field={key}]").select_option(str(value))
        expect(loc("[data-t-step]")).to_have_text(re.compile(r"^1\s*/\s*\d+$"))
        loc("[data-t-reset]").click()
        settings(page, DEFAULTS)
    loc("[data-t-resume]").click()
    settings(page, (2, 2, 2, 0, 0))
    loc("[data-t-empty]").click()
    settings(page, (1, 2, 2, 1, 0))
    expect(loc("tr[data-t-i='0']")).to_have_attribute("data-state", "")
    loc("[data-t-reset]").click()


# Drive public controls and capture the rendered state of every row after every
# rectangle. A completely skipped tile is still a step in the pencil exercise.
WALK = r"""(root,[fields,cases])=>{
  const get=s=>root.querySelector(s)
  const read=key=>get('[data-t-'+key+']').textContent.trim()
  function select(key,value){
    const el=get('[data-t-field='+key+']')
    if(el.value===String(value))return
    el.value=value
    if(el.value!==String(value))throw Error('missing '+key+'='+value)
    el.dispatchEvent(new Event('change',{bubbles:true}))
  }
  return cases.map(args=>{
    fields.forEach((key,i)=>select(key,args[i]))
    const [p,r,c]=args, total=Math.ceil((4-p)/r)*Math.ceil(4/c)
    return Array.from({length:total},(_,step)=>{
      if(step)get('[data-t-next]').click()
      const grid=Array.from(root.querySelectorAll('.t-map span'))
      return {
        step:read('step').replace(/\s/g,''),
        prev:get('[data-t-prev]').disabled,next:get('[data-t-next]').disabled,
        grid:grid.map(x=>x.textContent).join(''),
        marked:grid.flatMap((x,n)=>x.classList.contains('t-now')?[n]:[]),
        command:read('command'),
        pairs:read('pairs'),computed:read('computed'),output:read('output'),
        block:get('[data-t-panel]').getAttribute('data-block'),
        rows:Array.from(root.querySelectorAll('tr[data-t-i]'),
          tr=>[Number(tr.dataset.tI),tr.getAttribute('data-state'),...Array.from(tr.cells,x=>x.textContent)])
      }
    })
  })
}"""


def every_step(page):
    traces = {(end, c, rev): {s['j0']: s['after'] for s in tiles.trace(end, c, rev)}
              for end, c, rev in product(range(4), range(1, 5), (False, True))}
    steps = skipped = rows = 0
    for p in range(4):
        cases = list(product([p], range(1, 5), range(1, 5), (0, 1), (0, 1)))
        rendered = page.locator(".a-book").evaluate(WALK, [FIELDS, cases])
        for args, result in zip(cases, rendered, strict=True):
            _, r, c, rev, wrong = args
            schedule = tiles.schedule(p, r, c, bool(rev), bool(wrong))
            blocks = schedule["blocks"]
            grid = ["旧"] * 16
            for b in blocks:
                for i in range(b["i0"], b["i1"]):
                    for j in range(b["j0"], b["j1"]):
                        visible = j <= (i if wrong else p+i)
                        grid[4*(p+i)+j] = "●" if visible else "漏" if j <= p+i else "○" if b["computed"] else "—"
            command = (f"python -m turnlab.tiles --prefix {p} --rows {r} --cols {c}"
                       + (" --reverse" if rev else "") + (" --wrong" if wrong else ""))
            for k, (actual, b) in enumerate(zip(result, blocks, strict=True), 1):
                state = []
                marked = []
                for i in range(b["i0"], b["i1"]):
                    marked.extend(4*(p+i)+j for j in range(b["j0"], b["j1"]))
                    end = i if wrong else p+i
                    after = traces[end, c, bool(rev)][b["j0"]]
                    cells = [*map(str, after), str(after[2]/after[1])] if after else ["—"] * 4
                    state.append([i, ",".join(cells[:3]) if after else "", str(p+i), *cells])
                expected = dict(
                    prev=k == 1, next=k == len(blocks), command=command,
                    grid="".join(grid), marked=marked,
                    step=f"{k}/{len(blocks)}", pairs=str(schedule["pairs"]),
                    computed=str(schedule["computed"]), output="、".join(map(str, schedule["output"])),
                    block=",".join(str(b[key]) for key in ("i0", "i1", "j0", "j1", "valid")),
                    rows=state)
                assert actual == expected, (args, k, actual, expected)
                steps += 1
                skipped += b["valid"] == 0
                rows += len(state)
    assert (steps, skipped, rows) == (900, 212, 1440)
    page.locator("[data-t-reset]").click()
    settings(page, DEFAULTS)


def links(page, mobile):
    loc = page.locator
    href = "#ch6-4" if mobile else "#read-ch6-4"
    follow_reference(loc(f'.a-book .j-refs a[href="{href}"]'), mobile)
    if mobile:
        expect(loc("#ch6-4")).to_be_in_viewport()
        loc('#ch6-4 + .pair a[href="#axes-tiles"]').tap()
    else:
        check_book_section(page, "#ch6-4")
        page.frame_locator("#r-frame").locator(
            '#ch6-4 + .turnlab-links [data-supplement="axes-tiles"]').click()
    current(page)
    follow_reference(loc('.a-book .j-refs a[href="#c05s1"]'), mobile)
    expect(loc("#c05s1")).to_be_in_viewport()
    loc('#c05 a[href="#axes-tiles"]').first.click()
    current(page)


def measured(page):
    loc = page.locator
    devices = loc("[data-t-device]")
    for device in ("cpu", "mps"):
        archive = json.loads((ROOT / f"examples/sdpa-{device}.json").read_text(encoding="utf-8"))
        devices.select_option(device)
        box = loc("[data-t-measured]")
        expect(box).to_contain_text(archive["hardware"])
        expect(box).to_contain_text(archive["torch"])
        for p in range(4):
            loc("[data-t-field=prefix]").select_option(str(p))
            case = archive["results"][p]
            assert case["prefix"] == p
            expect(box).to_contain_text(f"P = {p}")
            expect(box.locator("pre")).to_have_text(f"python -m turnlab.sdpa --read examples/sdpa-{device}.json")
            rows = box.locator("tbody tr").evaluate_all(
                "xs=>xs.map(tr=>Array.from(tr.cells,td=>Number(td.textContent)))")
            methods = ("square", "offset", "upper_left")
            expected = [[p+i, *(round(case[m][0][i][0], 5) for m in methods)] for i in range(4-p)]
            assert rows == expected, (device, p, rows, expected)


def scales_and_sources(page, mobile):
    page.locator('[data-t-scale]>summary').click()
    for n,b in product((4,512,513,8192), (2,16,64,128)):
        for key, value in [('length', n), ('side', b)]:
            page.locator(f'[data-t-size={key}]').select_option(str(value))
        case = tiles.scale(n, b)
        panel = page.locator('.t-size-info')
        for key in ('visited', 'computed', 'pairs'):
            expect(panel.locator(f'[data-t-stat={key}]')).to_have_text(f"{case[key]:,}")
        for row, width in enumerate((2,4)):
            cells = panel.locator('tbody tr').nth(row).locator('td').all_text_contents()
            amount = []
            for cell in cells:
                digits, unit = cell.split()
                amount.append(int(digits.replace(',', '')) * dict(B=1, KiB=1024, MiB=1048576)[unit])
            assert amount == [n*n*width, min(b,n)**2*width]
        expect(panel.locator('pre')).to_have_text(f'python -m turnlab.tiles --scale {n} {b}')
    page.locator('[data-t-scale]>summary').click()
    for path, signature in [('turnlab/tiles.py', 'def trace('), ('turnlab/sdpa.py','def audit('),
                            ('turnlab/prefill.py','def tiled('), ('turnlab/resume.py','class Decoder'),
                            ('practice/tile_solution.py','def tiles('), ('practice/tile_starter.py','def tiles('),
                            ('practice/tile_check.py','--solution')]:
        page.locator(f'[data-t-src="{path}"]').click()
        expect(page.locator('#sheetbody pre' if mobile else '#hits pre')).to_contain_text(signature)
        page.locator('#sheetbar button' if mobile else '#close').click()


def narrow(page):
    page.set_viewport_size(dict(width=320, height=750))
    page.evaluate("""()=>{document.documentElement.style.setProperty('--read','22px')
                    document.documentElement.dataset.theme='dark'}""")
    page.locator(".a-book details").evaluate_all("xs=>xs.forEach(x=>x.open=true)")
    page.locator("[data-t-reset]").click()
    page.locator("[data-t-field=rows]").select_option("4")
    page.locator("[data-t-field=reverse]").select_option("1")
    for button in ("next", "prev"):
        page.locator(f"[data-t-{button}]").click()
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        clipped = page.locator(".a-book button:visible").evaluate_all(
            "xs=>xs.filter(x=>x.scrollWidth>x.clientWidth+1).map(x=>x.textContent)")
        assert not clipped, clipped
        over = page.locator(".a-book .tb, .a-book pre, .a-book .j-table, .a-book .t-state").evaluate_all(
            "xs=>xs.filter(x=>x.scrollWidth>x.clientWidth+1).map(x=>x.textContent.slice(0,90))")
        assert not over, over


def notes(page, mobile):
    if mobile:
        page.goto(PHONE + "#self")
        backup = json.loads(download(page, "[data-action=backup]"))
        page.locator("#sheetbar button").click()
        assert backup["state"]["journey"]["axes"]["notes"]["tiles"] == NOTE
        text = download(page, "[data-action=markdown]")
    else:
        text = download(page, "#s-export")
    assert "从一行到整幅注意力图" in text and NOTE in text


def check(browser, mobile):
    ctx = browser.new_context(viewport=dict(width=390 if mobile else 1250, height=840),
                              is_mobile=mobile, has_touch=mobile)
    issues = []
    ctx.on("request", lambda req: issues.append(req.url) if req.url.startswith(("http:", "https:")) else None)
    ctx.route("http*://**/*", lambda route: route.abort())
    page = ctx.new_page()
    page.on("pageerror", lambda exc: issues.append(str(exc)))
    page.set_default_timeout(8000)
    try:
        page.goto(PHONE if mobile else DESK)
        page.locator('#feed a[href="#axes-read"]' if mobile else ".a-entry").click()
        page.locator('.a-book .j-nav a[href="#axes-tiles"]').click()
        current(page)
        reading(page)
        quiz(page)
        controls(page)
        every_step(page)
        measured(page)
        # The last measured case leaves P=3. Preserve a noninitial step as well.
        page.locator("[data-t-next]").click()
        page.locator("[data-t-notes]").fill(NOTE)
        page.reload()
        current(page)
        settings(page, (3, 2, 2, 0, 0))
        expect(page.locator("[data-t-step]")).to_have_text("2/2")
        expect(page.locator("[data-t-notes]")).to_have_value(NOTE)
        links(page, mobile)
        expect(page.locator("[data-t-step]")).to_have_text("2/2")
        expect(page.locator("[data-t-notes]")).to_have_value(NOTE)
        if mobile:
            narrow(page)
        notes(page, mobile)
        assert not issues, issues
    finally:
        ctx.close()
    print("OK:", "phone" if mobile else "desktop",
          "256 layouts, 900 steps, 1440 row states, 16 sizes, 7 sources, quiz, SDPA archives, links and notes.")


def static_phone(browser):
    page = browser.new_page(java_script_enabled=False, viewport=dict(width=320, height=750))
    try:
        page.goto(PHONE)
        page.locator("#axes-tiles").click()
        answers(page.locator(".t-reading"))
        expect(page.locator(".t-manual")).to_contain_text("practice.tile_check")
        expect(page.locator(".t-manual")).to_contain_text("turnlab.prefill")
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    finally:
        page.close()
    print("OK: static phone lesson, exercises and lab manual.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--channel")
    parser.add_argument("--webkit", action="store_true")
    args = parser.parse_args()
    with sync_playwright() as pw:
        browser = pw.webkit.launch() if args.webkit else pw.chromium.launch(channel=args.channel)
        try:
            for phone in (False, True):
                check(browser, phone)
            static_phone(browser)
        finally:
            browser.close()
