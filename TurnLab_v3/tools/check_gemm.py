"""Cross-check the offline matrix multiplication lessons, exercises and report reader."""
import argparse
from copy import deepcopy
from itertools import product
import json
import math
from pathlib import Path
import sys

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests.test_gemm_bench import synthetic
from tools.check_journey import DESK, PHONE, check_book_section, download, follow_reference
from turnlab import gemm
from turnlab.gemm_bench import statistics


NOTES = dict(basic="先保留 3，再加 24 <b>部分和</b>", edge="区分补零与读入零",
             scale="十七列需要第二个块", lab="先逐元素核对，再比较同轮时差")


def current(page, route):
    expect(page.locator(".g-book .j-nav [aria-current]")).to_have_attribute("href", "#" + route)


def go(page, route):
    page.locator(f'.g-book .j-nav [href="#{route}"]').click()
    current(page, route)


def links(page, mobile):
    loc = page.locator
    routes = ("gemm", "gemm-scale", "gemm-run")
    for section, route in enumerate(routes, 2):
        chapter = f"ch3-{section}"
        href = "#" + ("" if mobile else "read-") + chapter
        follow_reference(loc(f'.g-book .j-refs a[href="{href}"]'), mobile)
        if mobile:
            expect(loc("#" + chapter)).to_be_in_viewport()
            loc(f'#{chapter} + .pair a[href="#{route}"]').tap()
        else:
            book = page.frame_locator("#r-frame")
            check_book_section(page, "#" + chapter)
            book.locator(f'#{chapter} + .turnlab-links [data-supplement="{route}"]').click()
        current(page, route)
    for route in reversed(routes):
        follow_reference(loc('.g-book .j-refs a[href="#c05s2"]'), mobile)
        expect(loc("#c05s2")).to_be_in_viewport()
        loc(f'#c05 a[href="#{route}"]').first.click()
        current(page, route)


# Select via the reader's handlers, never via its internal state.
PICK = """const get=q=>root.querySelector(q), all=q=>Array.from(root.querySelectorAll(q))
  function pick(key,value){
    const input=get('[data-g-select='+key+']')
    if(input.value===String(value))return
    input.value=value
    if(input.value!==String(value))throw Error(key+' missing '+value)
    input.dispatchEvent(new Event('change'))
  }"""


def every_round(page):
    book = page.locator(".g-book")
    steps = 0
    for name, (a, right) in gemm.EXAMPLES.items():
        m, n, k = len(a), len(right[0]), len(right)
        expected = [[str(sum(x*y for x, y in zip(line, col, strict=True)))
                     for col in zip(*right, strict=True)] for line in a]
        for block, depth in product((1, 2, 3), repeat=2):
            rows = book.evaluate("""(root,[id,b,d])=>{""" + PICK + """
              pick('id',id);pick('b',b);pick('d',d)
              const matrix=table=>Array.from(table.tBodies[0].rows,
                row=>Array.from(row.querySelectorAll('td'),cell=>cell.textContent))
              return all('[data-g-target] button').map(button=>{
                button.click()
                const rounds=all('[data-g-step]').map(tab=>{
                  tab.click()
                  const result=get('[data-g-result]'),hidden=result.hidden
                  get('[data-g-reveal]').click()
                  const panels=all('[data-g-panels] table')
                  return {hidden: hidden&&!result.hidden,
                    step:Number(get('[data-g-step][aria-pressed=true]').dataset.gStep),
                    prev:Number(get('[data-g-equation] b').textContent),
                    terms:get('[data-g-equation] div:last-child').textContent,
                    sum:Number(get('[data-g-sum]').textContent),
                    panels:panels.map(matrix),partial:matrix(get('[data-g-result] table')),
                    marked:panels.map(t=>Array.from(t.querySelectorAll('td.g-on'),
                      td=>[td.parentElement.sectionRowIndex,td.cellIndex-1])),
                    pads:all('[data-g-panels] td.g-pad').map(el=>el.textContent),
                    result:result.querySelector('details table')?matrix(result.querySelector('details table')):null}
                })
                return {rounds,where:get('[data-g-where]').textContent,cmd:get('[data-g-command]').textContent,
                        cost:all('[data-g-cost] tbody tr').map(row=>Array.from(row.cells).slice(1).map(x=>Number(x.textContent))),
                        selected:all('[data-g-target] button[aria-pressed=true]').map(el=>el.textContent)}
              })
            }""", [name, block, depth])
            assert len(rows) == m*n
            for idx, cell in enumerate(rows):
                i, j = divmod(idx, n)
                trace = gemm.trace(name, i, j, block, depth)
                totals = trace["totals"]
                y0, x0 = trace["origin"]
                key = (name, block, depth, i, j)
                assert cell["selected"] == [f"{i},{j}"], key
                assert cell["where"] == f"C({i}, {j})　块的左上角 ({y0}, {x0})", key
                assert cell["cmd"] == (f"python -m turnlab.gemm trace --example {name} --row {i} --col {j} "
                                       f"--block {block} --depth {depth}"), key
                assert cell["cost"] == [[2*m*n*k, m*n, totals["direct"]],
                                        [totals["load_a"]+totals["load_b"], m*n, totals["tiled"]]], key
                previous = 0
                for r, (sample, step) in enumerate(zip(cell["rounds"], trace["steps"], strict=True)):
                    where = (*key, r)
                    assert sample["hidden"] and sample["step"] == r, where
                    assert (sample["prev"], sample["sum"]) == (previous, step["value"]), where
                    previous = step["value"]
                    panels = (a, right, step["a"], step["b"])
                    assert sample["panels"] == [[["补0" if x is None else str(x) for x in line]
                                                  for line in mat] for mat in panels], where
                    pads = sum(x is None for mat in panels for line in mat for x in line)
                    assert sample["pads"] == ["补0"] * pads, where
                    terms = []
                    for t in range(depth):
                        factors = (step["a"][i-y0][t] or 0, step["b"][t][j-x0] or 0)
                        terms.append(" × ".join(str(x) if x >= 0 else f"({x})" for x in factors))
                    assert sample["terms"] == "本轮增加　" + " + ".join(terms), where
                    start = step["start"]
                    active = range(min(depth, k-start))
                    assert sample["marked"] == [[[i, start+t] for t in active], [[start+t, j] for t in active],
                                                [[i-y0, t] for t in active], [[t, j-x0] for t in active]], where
                    assert sample["partial"] == [
                        [str(x) if y0+y < m and x0+z < n else "—" for z, x in enumerate(line)]
                        for y, line in enumerate(step["partial"])], where
                    final = r == len(trace["steps"])-1
                    assert sample["result"] == (expected if final else None), where
                    steps += 1
    assert steps == 342, steps


def answers(page):
    loc = page.locator
    loc("[data-g-reset]").click()
    expect(loc("[data-g-prev]")).to_be_disabled()
    guess = loc("#g-guess")
    feedback = loc("[data-g-feedback]")

    def submit(text, message, correct=False):
        guess.fill(text)
        expect(loc("[data-g-result]")).to_be_hidden()
        loc(".g-guess button[type=submit]").click()
        expect(guess).to_have_attribute("aria-invalid", str(not correct).lower())
        expect(feedback).to_contain_text(message)
        expect(loc("[data-g-result]")).to_be_visible(visible=correct)

    submit("3.0", "请填一个整数")
    submit("3", "正确", True)
    loc("#g-note").fill(NOTES["basic"])
    loc("[data-g-next]").click()
    expect(loc("[data-g-next]")).to_be_disabled()
    submit("24", "上一轮的和")
    submit("3", "新增的各项乘积")
    submit("27", "正确", True)
    loc("[data-g-prev]").click()
    expect(guess).to_have_value("")
    loc("[data-g-select=id]").select_option("edge")
    expect(loc("#g-note")).to_have_value("")
    submit("−5", "正确", True)
    loc("#g-note").fill(NOTES["edge"])
    loc("[data-g-next]").click()
    page.reload()
    expect(loc("#g-note")).to_have_value(NOTES["edge"])
    expect(loc("[data-g-select=id]")).to_have_value("edge")
    expect(loc("[data-g-step][aria-pressed=true]")).to_have_attribute("data-g-step", "1")
    submit("-3", "正确", True)
    loc("[data-g-reset]").click()
    expect(loc("#g-note")).to_have_value(NOTES["basic"])


def scale(page):
    go(page, "gemm-scale")
    book = page.locator(".g-book")
    fields = ("load_a", "load_b", "writes", "slots", "useful", "flop", "tiled", "direct", "once")
    shapes = list(product(gemm.SIDES, gemm.WIDTHS, gemm.BLOCKS))
    samples = book.evaluate("""(root, shapes)=>{""" + PICK + """
      return shapes.map(([side,n,b])=>{
        pick('side',side);pick('n',n);pick('block',b)
        return {stats:Object.fromEntries(all('[data-g-stat]').map(e=>[e.dataset.gStat,Number(e.textContent.replaceAll(',',''))])),
                cmd:get('[data-g-command]').textContent,
                bands:all('.g-bands').map(el=>[el.childElementCount,el.querySelectorAll('.g-filled').length]),
                rates:all('[data-g-model] tbody tr').map(row=>Number(row.lastChild.textContent))}
      })
    }""", shapes)
    assert len(samples) == 42
    for (side, n, block), sample in zip(shapes, samples, strict=True):
        model = gemm.count(side, n, side, block, 16)
        assert sample["stats"] == {field: model[field] for field in fields}, (side, n, block)
        assert sample["bands"] == [[math.ceil(16/block), 16], [model["gx"], n]]
        assert sample["cmd"] == f"python -m turnlab.gemm count --m {side} --n {n} --k {side} --block {block} --depth 16"
        for key, rate in zip(("direct", "tiled", "once"), sample["rates"], strict=True):
            assert abs(rate - model["flop"] / model[key]) <= .000501
    owners = book.evaluate("""root=>{""" + PICK + """
      return Array.from({length:64},(_,i)=>{
        pick('tx',i%8);pick('ty',Math.floor(i/8))
        return all('[data-g-owner] .g-on').map(x=>[Number(x.dataset.i),Number(x.dataset.j)])
      })
    }""")
    assert len(owners) == 64
    for index, cells in enumerate(owners):
        y, x = divmod(index, 8)
        assert cells == [[i, j] for i in (y, y+8) for j in (x, x+8)], (x, y, cells)
    book.locator("#g-note").fill(NOTES["scale"])
    page.reload()
    expect(book.locator("#g-note")).to_have_value(NOTES["scale"])
    expect(book.locator("[data-g-select=tx]")).to_have_value("7")
    expect(book.locator("[data-g-select=n]")).to_have_value("128")


def upload(page, slot, data):
    page.locator(f'input[type=file][data-file="{slot}"]').set_input_files(
        dict(name="summary.json", mimeType="application/json", buffer=json.dumps(data).encode()))
    return page.locator(f'[data-readout="{slot}"]')


def check_report(panel, data):
    stats = statistics(data)
    expect(panel).not_to_be_empty()
    assert not panel.locator("p.j-bad").count(), panel.text_content()
    rows = panel.locator("table").first.locator("tbody tr")
    expect(rows).to_have_count(len(data["methods"]))
    for i, key in enumerate(data["methods"]):
        label, *values = rows.nth(i).locator("td").all_text_contents()
        assert label == key
        for column, value in zip(("median_ms", "p95_ms", "effective_tflops"), values, strict=True):
            assert math.isclose(float(value), stats[key][column], rel_tol=5e-6), (key, column, value)
    deltas = list(map(float, panel.locator("[data-delta]").all_text_contents()))
    assert deltas == list(stats["paired_ms"].values()), deltas
    samples = panel.locator("details tbody tr").evaluate_all(
        "rows=>rows.map(tr=>Array.from(tr.cells,c=>Number(c.textContent)))")
    for i, (sample, raw) in enumerate(zip(samples, data["rounds"], strict=True), 1):
        measured = dict(zip(raw["order"], raw["ms"], strict=True))
        assert sample == [i, *(measured[k] for k in data["methods"])], (sample, raw)


def lab(page, mobile):
    loc = page.locator
    go(page, "gemm-run")
    for file, text in (("infra/gemm.cu", "cublasGemmEx"), ("turnlab/gemm_bench.py", "tl.dot")):
        loc(f'.g-book [data-g-src="{file}"]').first.click()
        expect(loc("#sheetbody pre" if mobile else "#hits pre")).to_contain_text(text)
        loc("#sheetbar button" if mobile else "#close").click()
    loc("#g-note").fill(NOTES["lab"])
    five, six = synthetic(), synthetic(True)
    five["device"]["name"] = '<i id="gemm-sentinel">synthetic</i>'
    first = upload(page, 0, five)
    check_report(first, five)
    expect(first).to_contain_text(five["device"]["name"])
    expect(loc("#gemm-sentinel")).to_have_count(0)
    second = upload(page, 1, six)
    check_report(second, six)
    expect(loc("[data-warning]")).to_contain_text("条件不同")
    for key in ("runner_sha256", "source_sha256", "runtime", "checks", "rounds"):
        broken = deepcopy(six)
        del broken[key]
        upload(page, 1, broken)
        expect(second.locator("p.j-bad")).to_have_count(1)
        expect(second.locator("table, [data-delta]")).to_have_count(0)
        expect(loc("[data-warning]")).to_be_hidden()
        check_report(upload(page, 1, six), six)
    broken = deepcopy(six)
    broken["rounds"][-1]["order"].reverse()
    upload(page, 1, broken)
    expect(second.locator("p.j-bad")).to_contain_text("12")
    check_report(first, five)
    check_report(upload(page, 1, five), five)
    expect(loc("[data-warning]")).to_contain_text("参数相同")
    long_run = deepcopy(five)
    long_run["repeat"] = 20
    long_run["rounds"] += deepcopy(five["rounds"])
    long_run["rounds"][0]["ms"][0] = 1000
    check_report(upload(page, 1, long_run), long_run)
    expect(second).not_to_contain_text("不足 20 轮")
    loc('[data-clear="1"]').click()
    expect(second).to_be_empty()
    expect(loc("[data-warning]")).to_be_hidden()
    page.reload()
    expect(loc("#g-note")).to_have_value(NOTES["lab"])
    expect(first).to_be_empty()


def check_small_tables(page):
    tables = page.locator(".g-theory:visible .tb")
    expect(tables).to_have_count(12)
    overflow = tables.evaluate_all("""xs=>xs.filter(x=>x.scrollWidth>x.clientWidth+1)
                                   .map(x=>x.querySelector('th').innerText)""")
    assert not overflow, overflow


def narrow(page):
    page.set_viewport_size(dict(width=320, height=750))
    page.evaluate("""()=>{document.documentElement.style.setProperty('--read','22px')
                   document.documentElement.dataset.theme='dark'}""")
    for route in ("gemm-read", "gemm", "gemm-scale", "gemm-run"):
        go(page, route)
        if route == "gemm":
            page.locator("[data-g-select=id]").select_option("edge")
            for key in ("b", "d"):
                page.locator(f"[data-g-select={key}]").select_option("3")
            page.locator("[data-g-reveal]").click()
        if route == "gemm-run":
            check_report(upload(page, 0, synthetic(True)), synthetic(True))
        page.locator(".g-book details").evaluate_all("xs=>xs.forEach(x=>x.open=true)")
        if route == "gemm-read":
            check_small_tables(page)
        if route == "gemm-scale":
            page.locator("[data-g-select=block]").select_option("16")
            page.locator("[data-g-select=n]").select_option("17")
            blocks = page.locator(".g-bands").last.locator("div")
            expect(blocks).to_have_count(2)
            assert blocks.evaluate_all("xs=>xs[0].offsetTop===xs[1].offsetTop")
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), route
        clipped = page.locator(".g-owner small,.g-mat button,.g-steps button").evaluate_all(
            "xs=>xs.filter(x=>x.scrollWidth>x.clientWidth+1).map(x=>x.textContent)")
        assert not clipped, (route, clipped)


def exports(page, mobile):
    if not mobile:
        text = download(page, "#s-export")
        assert all(value in text for value in NOTES.values())
        return
    page.goto(PHONE + "#self")
    backup = json.loads(download(page, "[data-action=backup]"))
    page.locator("#sheetbar button").click()
    assert backup["state"]["journey"]["gemm"]["notes"] == NOTES
    for old in (True, False):
        incoming = deepcopy(backup)
        journey = incoming["state"]["journey"]
        if old:
            del journey["gemm"]
        else:
            journey["gemm"] = dict(id="edge", row=99, col=-1, notes={"edge": "订正后", "X": "应忽略"})
        page.locator("#import").set_input_files(
            dict(name="backup.json", mimeType="application/json", buffer=json.dumps(incoming).encode()))
        page.locator("#confirm-import").click()
        expect(page.locator("#confirm-import")).to_be_hidden()
        text = download(page, "[data-action=markdown]")
        page.locator("#sheetbar button").click()
        wanted = NOTES if old else dict(NOTES, edge="订正后")
        assert all(value in text for value in wanted.values()) and "应忽略" not in text


def check(browser, mobile):
    ctx = browser.new_context(viewport=dict(width=390 if mobile else 1250, height=840),
                              is_mobile=mobile, has_touch=mobile)
    issues = []
    ctx.on("request", lambda req: issues.append(req.url) if req.url.startswith(("http:", "https:")) else None)
    ctx.route("http*://**/*", lambda route: route.abort())
    page = ctx.new_page()
    page.on("pageerror", lambda e: issues.append(str(e)))
    page.set_default_timeout(8000)
    page.goto(PHONE if mobile else DESK)
    page.locator('#feed a[href="#gemm-read"]' if mobile else ".g-entry").click()
    current(page, "gemm-read")
    page.locator(".g-book details summary").first.click()
    expect(page.locator(".g-book details li")).to_have_count(6)
    expect(page.locator(".g-book details li").last).to_be_visible()
    links(page, mobile)
    every_round(page)
    answers(page)
    scale(page)
    lab(page, mobile)
    if mobile:
        narrow(page)
    exports(page, mobile)
    assert not issues, issues
    ctx.close()
    print("OK:", "phone" if mobile else "desktop",
          "342 partial sums, 42 shapes, 64 threads, links, notes and synthetic reports.")


def static_phone(browser):
    page = browser.new_page(java_script_enabled=False, viewport=dict(width=320, height=750))
    page.goto(PHONE)
    page.locator("#gemm-read").click()
    check_small_tables(page)
    page.locator("#gemm details summary").click()
    expect(page.locator("#gemm details li")).to_have_count(6)
    expect(page.locator("#gemm details li").last).to_be_visible()
    expect(page.locator("#gemm-scale")).to_contain_text("turnlab.gemm count")
    page.locator("#gemm-run").click()
    expect(page.locator("#gemm-run").locator("..")).to_contain_text("turnlab.gemm_bench")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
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
