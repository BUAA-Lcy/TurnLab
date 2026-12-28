"""Check the offline transpose lessons against the Python model and synthetic reports."""
import argparse
from copy import deepcopy
import json
import math
from pathlib import Path
import sys

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests.test_transpose import synthetic
from tools.check_journey import DESK, PHONE, check_book_section, download, follow_reference
from turnlab.transpose import follow, statistics, trace


NOTES = {"0": "读入 999，写出 2506 <b>同一元素</b>", "1": "第 3 束仅读共享数组", "lab": "先核对三组输出"}


def current(page, route):
    expect(page.locator(".w-book .j-nav a[aria-current]")).to_have_attribute("href", "#" + route)


def every_instruction(page):
    """Exercise the actual form handlers and read both tables, all lanes and bank diagrams."""
    book = page.locator(".w-book")
    total = 0
    for shape, (rows, cols) in enumerate(((64, 96), (35, 37), (2, 3))):
        gx, gy = trace(rows, cols)["grid"]
        for block in range(gx * gy):
            by, bx = divmod(block, gx)
            samples = book.evaluate("""(box, [shape, block])=>{
              const get=s=>box.querySelector(s), all=s=>Array.from(box.querySelectorAll(s))
              function pick(name,value){
                const field=get('[data-warp='+name+']')
                if(field.value===String(value))return
                field.value=value
                field.dispatchEvent(new Event('change'))
              }
              pick('shape',shape)
              pick('block',block)
              return Array.from({length:32},(_,r)=>{
                pick('k',Math.floor(r/8))
                pick('w',r%8)
                const j=(7*r+3*block+shape)%32
                get('[data-lane="'+j+'"]').click()
                const tables=all('[data-global] table').map(t=>Array.from(t.tBodies[0].rows,
                  row=>Array.from(row.cells,c=>c.textContent)))
                const cells=all('[data-banks] [data-pitch]').map(el=>({
                  pitch:Number(el.dataset.pitch),
                  degree:Number(el.querySelector('h3 b').textContent),
                  selected:Array.from(el.querySelectorAll('[aria-current] small'),s=>Number(s.textContent)),
                  counts:Array.from(el.querySelectorAll('.w-banks b'),s=>s.textContent==='·'?0:Number(s.textContent))
                }))
                return {j,tables,cells,path:get('[data-lane-info] .w-path')?.textContent??null,
                        marks:all('[data-lane] small').map(el=>el.textContent),
                        active:Number(get('[data-lane][aria-pressed=true]').dataset.lane),
                        hidden:get('[data-follow]').hidden,cmd:get('[data-command]').textContent,
                        sectors:all('[data-sectors] p').map(p=>p.textContent)}
              })
            }""", [shape, block])
            assert len(samples) == 32
            for r, got in enumerate(samples):
                step, w = divmod(r, 8)
                a = trace(rows, cols, bx, by, w, step)
                j = got["j"]
                where = (rows, cols, bx, by, w, step, j)
                assert got["active"] == j, where
                assert got["cmd"] == (f"python -m turnlab.transpose trace --rows {rows} --cols {cols} "
                                      f"--bx {bx} --by {by} --warp {w} --step {step} --lane {j}"), where
                expected, detail, sectors = [], [], []
                for name, label in (("load", "全局读"), ("direct", "直接写"), ("tiled", "分块写")):
                    data = a[name]
                    expected.append([label, str(data["lanes"]), str(len(data["sectors"]))])
                    sectors.append(label + "　" + ("、".join(map(str, data["sectors"])) or "无"))
                    word = data["words"][j]
                    if word is None:
                        detail.append([label, "—", "—", "—"])
                    else:
                        matrix, width = ("A", cols) if name == "load" else ("B", rows)
                        detail.append([label, matrix + str(divmod(word, width)), str(4 * word), str(word // 8)])
                assert got["tables"] == [expected, detail], (where, got["tables"], expected, detail)
                assert got["sectors"] == sectors, where
                marks = [("读" if x is not None else "–") + ("写" if y is not None else "–")
                         for x, y in zip(a["load"]["words"], a["tiled"]["words"], strict=True)]
                assert got["marks"] == marks and got["hidden"] == (j == r or marks[j] == "––"), where
                path = None
                if marks[j] != "––":
                    x, y = (r, j) if marks[j].startswith("读") else (j, r)
                    row, col = by * 32 + x, bx * 32 + y
                    path = f"A({row}, {col}) → S({x}, {y}) → B({col}, {row})"
                assert got["path"] == path, (where, got["path"], path)
                assert [c["pitch"] for c in got["cells"]] == [32, 33], where
                for c in got["cells"]:
                    bank = a[f"tile{c['pitch']}"]
                    word = bank["words"][j]
                    assert (c["counts"], c["degree"]) == (bank["counts"], bank["degree"]), where
                    assert c["selected"] == ([] if word is None else [word % 32]), where
                total += 1
    assert total == 352, total


def links(page, mobile):
    loc = page.locator
    for chapter, route in (("ch2-2", "warp-read"), ("ch2-4", "warp"), ("ch25-5", "warp"), ("ch2-5", "warp-run")):
        href = "#" + ("" if mobile else "read-") + chapter
        follow_reference(loc(f'.w-book .j-refs a[href="{href}"]'), mobile)
        if mobile:
            expect(loc("#" + chapter)).to_be_in_viewport()
            loc(f'#{chapter} + .pair a[href="#{route}"]').tap()
        else:
            book = page.frame_locator("#r-frame")
            check_book_section(page, "#" + chapter)
            book.locator(f'#{chapter} + .turnlab-links [data-supplement="{route}"]').click()
        current(page, route)
    follow_reference(loc('.w-book .j-refs a[href="#c17s3"]'), mobile)
    expect(loc("#c17s3")).to_be_in_viewport()
    loc('#c17 a[href="#warp"]').first.click()
    current(page, "warp")


def exchange(page):
    loc = page.locator
    preset = loc("[data-warp=preset]")
    info = loc("[data-lane-info]")
    example = "A(10, 39) → S(10, 7) → B(39, 10)"
    preset.select_option("0")
    expect(info.locator(".w-path")).to_have_text(example)
    expect(info).to_contain_text("A(10, 39)")
    expect(info).to_contain_text("B(42, 7)")
    loc("[data-extra]").locator("..").locator("summary").click()
    for pitch, degree in ((34, 2), (36, 4), (40, 8)):
        loc("[data-stride]").select_option(str(pitch))
        expect(loc("[data-extra] h3 b")).to_have_text(str(degree))
        expect(loc("[data-extra] .w-busy")).to_have_count(32 // degree)
    loc("#w-note").fill(NOTES["0"])
    other = follow(trace(64, 96, bx=1, warp=2, step=1), 7)
    loc("[data-follow]").click()
    expect(loc("[data-warp=w]")).to_have_value(str(other["warp"]))
    expect(loc("[data-warp=k]")).to_have_value(str(other["step"]))
    expect(loc("[data-lane][aria-pressed=true]")).to_have_attribute("data-lane", str(other["lane"]))
    expect(info).to_contain_text("B(39, 10)")
    expect(info.locator(".w-path")).to_have_text(example)
    loc("[data-follow]").click()
    expect(preset).to_have_value("0")
    expect(info.locator(".w-path")).to_have_text(example)
    expect(loc("#w-note")).to_have_value(NOTES["0"])
    preset.select_option("2")
    partial = "A(32, 35) → S(0, 3) → B(35, 32)"
    expect(info.locator(".w-path")).to_have_text(partial)
    expect(loc("[data-cycle]")).to_contain_text("只有 3 个线程取数")
    expect(loc("[data-extra] h3 b")).to_have_text("1")
    expect(info).to_contain_text("本轮不读")
    expect(info).to_contain_text("B(35, 32)")
    expect(loc("#w-note")).to_have_value("")
    loc("#w-note").fill(NOTES["1"])
    loc("[data-follow]").click()
    expect(info).to_contain_text("A(32, 35)")
    expect(info).to_contain_text("本轮不写")
    expect(info.locator(".w-path")).to_have_text(partial)
    page.reload()
    expect(loc("#w-note")).to_have_value(NOTES["1"])
    expect(info).to_contain_text("A(32, 35)")
    loc('[data-lane="8"]').click()
    expect(loc("[data-follow]")).to_be_hidden()
    expect(info).to_contain_text("块内屏障")
    preset.select_option("0")
    expect(loc("#w-note")).to_have_value(NOTES["0"])


def upload(page, slot, data):
    page.locator(f'input[type=file][data-file="{slot}"]').set_input_files(
        dict(name="summary.json", mimeType="application/json", buffer=json.dumps(data).encode()))
    return page.locator(f'[data-readout="{slot}"]')


def check_cuda(panel, data):
    rows = panel.locator("table").first.locator("tbody tr")
    expect(rows).to_have_count(3)
    result = statistics(data)
    for i, key in enumerate(("direct", "tile32", "tile33")):
        method, *values = rows.nth(i).locator("td").all_text_contents()
        assert method == key and len(values) == 3, (method, values)
        for column, value in zip(("median_ms", "p95_ms", "effective_gbs"), values, strict=True):
            assert math.isclose(float(value), result[key][column], rel_tol=5e-6), (key, column, value)
    expected = [result["paired_ms"][k] for k in ("tile32-direct", "tile33-tile32")]
    assert list(map(float, panel.locator("[data-delta]").all_text_contents())) == expected
    samples = panel.locator("details tbody tr").evaluate_all(
        "rows=>rows.map(tr=>Array.from(tr.cells,c=>Number(c.textContent)))")
    for i, (sample, raw) in enumerate(zip(samples, data["rounds"], strict=True), 1):
        measured = dict(zip(raw["order"], raw["ms"], strict=True))
        assert sample == [i, measured["direct"], measured["tile32"], measured["tile33"]], sample


def lab(page, mobile):
    loc = page.locator
    loc('.w-book .j-nav a[href="#warp-run"]').click()
    current(page, "warp-run")
    loc('.w-book [data-w-src="infra/transpose.cu"]').first.click()
    expect(loc("#sheetbody pre" if mobile else "#hits pre")).to_contain_text("__global__ void tile33")
    loc("#sheetbar button" if mobile else "#close").click()
    loc("#w-note").fill(NOTES["lab"])
    data = synthetic()
    # Ordinary metadata must stay text even when it looks like an HTML tag.
    data["device"]["name"] = '<i id="warp-sentinel">synthetic</i>'
    first = upload(page, 0, data)
    check_cuda(first, data)
    expect(first).to_contain_text(data["device"]["name"])
    expect(loc("#warp-sentinel")).to_have_count(0)
    second = upload(page, 1, synthetic("host"))
    expect(second).to_contain_text("主机对照")
    expect(second.locator("table, [data-delta]")).to_have_count(0)
    expect(loc("[data-warning]")).to_contain_text("主机对照")
    different = deepcopy(data)
    different["rows"] += 1
    different["checks"] = dict.fromkeys(different["checks"], different["rows"] * different["cols"])
    check_cuda(upload(page, 1, different), different)
    expect(loc("[data-warning]")).to_contain_text("条件不同")
    for key in ("checks", "rounds", "device", "source_sha256"):
        broken = deepcopy(data)
        del broken[key]
        upload(page, 1, broken)
        expect(second.locator("p.j-bad")).to_have_count(1)
        expect(second.locator("table, [data-delta]")).to_have_count(0)
        check_cuda(first, data)
        check_cuda(upload(page, 1, data), data)
    expect(loc("[data-warning]")).not_to_contain_text("条件不同")
    loc('[data-clear="1"]').click()
    expect(second).to_be_empty()
    expect(loc("[data-warning]")).to_be_hidden()
    page.reload()
    expect(loc("#w-note")).to_have_value(NOTES["lab"])
    expect(first).to_be_empty()


def narrow(page):
    page.set_viewport_size(dict(width=320, height=750))
    page.evaluate("""()=>{document.documentElement.style.setProperty('--read','22px')
                   document.documentElement.dataset.theme='dark'}""")
    for route in ("warp-read", "warp", "warp-run"):
        page.locator(f'.w-book .j-nav a[href="#{route}"]').click()
        current(page, route)
        page.locator(".w-book details").evaluate_all("xs=>xs.forEach(x=>x.open=true)")
        if route == "warp-run":
            check_cuda(upload(page, 0, synthetic()), synthetic())
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), route
        clipped = page.locator(".w-banks span, .w-lanes button").evaluate_all(
            "xs=>xs.filter(x=>x.scrollWidth>x.clientWidth+1).map(x=>x.textContent)")
        assert not clipped, clipped


def exports(page, mobile):
    if not mobile:
        md = download(page, "#s-export")
        assert all(value in md for value in NOTES.values())
        return
    page.goto(PHONE + "#self")
    backup = json.loads(download(page, "[data-action=backup]"))
    page.locator("#sheetbar button").click()
    assert backup["state"]["journey"]["warp"]["notes"] == NOTES
    for old in (True, False):
        incoming = deepcopy(backup)
        journey = incoming["state"]["journey"]
        if old:
            del journey["warp"]
        else:
            journey["warp"] = dict(shape=99, bx=-1, notes={"2": "第三种尺寸", "3": "不应导入"})
        page.locator("#import").set_input_files(
            dict(name="backup.json", mimeType="application/json", buffer=json.dumps(incoming).encode()))
        page.locator("#confirm-import").click()
        expect(page.locator("#confirm-import")).to_be_hidden()
        md = download(page, "[data-action=markdown]")
        page.locator("#sheetbar button").click()
        assert all(value in md for value in NOTES.values())
    assert "第三种尺寸" in md and "不应导入" not in md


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
    page.locator('#feed a[href="#warp-read"]' if mobile else ".w-entry").click()
    current(page, "warp-read")
    page.locator(".w-book details summary").first.click()
    expect(page.locator(".w-book details li")).to_have_count(5)
    links(page, mobile)
    every_instruction(page)
    exchange(page)
    lab(page, mobile)
    if mobile:
        narrow(page)
    exports(page, mobile)
    assert not issues, issues
    ctx.close()
    print("OK:", "phone" if mobile else "desktop",
          "352 warp instructions, exchange, source, synthetic reports, links and notes.")


def static_phone(browser):
    page = browser.new_page(java_script_enabled=False, viewport=dict(width=320, height=750))
    page.goto(PHONE)
    page.locator("#warp-read").click()
    page.locator("#warp details summary").click()
    expect(page.locator("#warp details li")).to_have_count(5)
    expect(page.locator("#warp details li").last).to_be_visible()
    page.locator("#warp-run").click()
    expect(page.locator("#warp-run").locator("..")).to_contain_text("turnlab.transpose")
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
