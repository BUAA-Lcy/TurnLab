"""Exercise both editions of the roofline lesson against the exact Python model."""
import argparse
from copy import deepcopy
from itertools import product
import json
import math
from pathlib import Path
import re
import sys

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests.test_gemm_bench import synthetic
from tools.check_gemm import current, go, upload
from tools.check_journey import DESK, PHONE, check_book_section, download, follow_reference
from turnlab import kv_traffic, roofline


ROUTE = "gemm-roof"
DEVICES = [(120, 1.5), (240, 1.5), (120, 3), (240, 3)]
NOTE = "传输量和带宽须取自同一界面。<b>先核对量纲</b>"
SOURCES = {
    "turnlab/roofline.py": "def from_record(",
    "turnlab/kv_traffic.py": "def account(",
    "turnlab/gpu_attention.py": "def _paged_gqa(",
    "practice/roof_starter.py": "raise NotImplementedError",
    "practice/roof_solution.py": "def max_bytes(",
    "practice/roof_check.py": "def oracle(",
}


def near(actual, expected, label, rel_tol=1e-12):
    assert math.isclose(float(actual), expected, rel_tol=rel_tol, abs_tol=1e-13), (label, actual, expected)


def values(items, expected, required):
    """Check both the full value and the rounded quantity actually shown to the learner."""
    keys = set()
    for name, value, label in items:
        keys.add(name)
        near(value, expected[name], name)
        near(label.replace(",", ""), expected[name], name, rel_tol=5e-6)
    assert keys >= set(required), (keys, required)


READ_VALUES = """items=>items.map(el=>[el.dataset.rfValue,el.dataset.number,el.textContent])"""


def answers(panel):
    solutions = panel.locator("details").filter(has_text="参考解答")
    expect(solutions).to_have_count(1)
    expect(solutions.locator("li")).to_have_count(6)
    expect(solutions.locator("li").last).to_be_hidden()
    solutions.locator("summary").click()
    expect(solutions.locator("li").last).to_be_visible()
    assert all(s.strip() for s in solutions.locator("li").all_text_contents())


def introduction(page):
    loc = page.locator
    loc(".g-book .rf-reading > summary").click()
    answers(loc(".g-book .rf-reading"))
    loc(".g-book .rf-reading > summary").click()
    bars = loc(".rf-bars i").evaluate_all("xs=>xs.map(x=>x.getBoundingClientRect().width)")
    assert len(bars) == 2 and bars[0] > 0 and abs(bars[0]*2 - bars[1]) < 1, bars
    expect(loc("[data-rf-counter]")).to_be_hidden()
    for choice in (2, 4, 6, 4):
        button = loc(f'[data-rf-choice="{choice}"]')
        button.click()
        expect(button).to_have_attribute("aria-pressed", "true")
        expect(loc("[data-rf-choice][aria-pressed=true]")).to_have_count(1)
        correct = choice == 4
        expect(loc("[data-rf-explain] .j-good" if correct else "[data-rf-explain] .j-bad")).to_be_visible()
        assert loc("[data-rf-counter]").is_visible() == correct
    expect(loc("[data-rf-time]")).to_have_count(4)
    for t in (5, 4, 1, 3):
        loc(f'[data-rf-time="{t}"]').click()
        expect(loc("[data-rf-time][aria-pressed=true]")).to_have_attribute("data-rf-time", str(t))
        stats = roofline.model(240000000, 6000000, time_us=t)
        expect(loc("[data-rf-breach]")).to_have_attribute("data-rf-breach", ",".join(stats["violations"]))
        check = dict(observed_tflops=stats["observed_tflops"], tb=stats["effective_gbs"]/1000)
        values(loc("[data-rf-verdict] [data-rf-value]").evaluate_all(READ_VALUES), check, check)
        expect(loc("[data-rf-command]")).to_have_text(
            f"python -m turnlab.roofline model --work 240000000 --bytes 6000000 --time-us {t}")


def graph(sample, model, device):
    """Read coordinates back from the SVG. The axes span 0..160 and 0..240."""
    def check_path(name, pattern, expected):
        path = sample[name]
        assert re.fullmatch(pattern, path), (name, path)
        actual = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", path)]
        for x, y in zip(actual, expected, strict=True):
            near(x, y, (name, path))

    knee_x, knee_y = 47 + 2*model["ridge"], 226 - .79*model["peak"]
    point_x, point_y = 47 + 2*model["intensity"], 226 - .79*model["ceiling_tflops"]
    roof = r"M[\d.]+ [\d.]+L[\d.]+ [\d.]+H[\d.]+"
    check_path("roof", roof, [47, 226, knee_x, knee_y, 367])
    if device:
        check_path("base", roof, [47, 226, 207, 226-.79*120, 367])
    else:
        assert sample["base"] is None
    check_path("guide", r"M[\d.]+ [\d.]+V[\d.]+H[\d.]+", [point_x, 226, point_y, 47])
    x, y, width, height = sample["knee"]
    near(x+width/2, knee_x, "knee x")
    near(y+height/2, knee_y, "knee y")
    assert width > 0 and height > 0
    cx, cy, r = sample["point"]
    near(cx, point_x, "point x")
    near(cy, point_y, "point y")
    assert r > 0 and "FLOP/B" in sample["label"] and "TFLOP/s" in sample["label"]


def squares(page):
    inputs = list(product((384, 480, 768), (1, 2, 4), range(len(DEVICES))))
    # Use the actual change handlers, keeping the surrounding lesson mounted.
    data = page.locator(".g-book").evaluate("""(root,inputs)=>{
        const get=sel=>root.querySelector(sel), vals=""" + READ_VALUES + """
        function choose(key,n){
          const el=get('[data-rf-field='+key+']')
          if(el.value===String(n))return
          el.value=n
          if(el.value!==String(n))throw Error(key+' missing '+n)
          el.dispatchEvent(new Event('change',{bubbles:true}))
        }
        const coords=(sel,keys)=>keys.map(k=>Number(get(sel).getAttribute(k)))
        const path=sel=>get(sel)?.getAttribute('d')??null
        return inputs.map(([n,r,d])=>{
          choose('n',n);choose('reads',r);choose('device',d)
          const body=get('[data-rf-result]').parentElement
          return {
            stats:vals(Array.from(body.querySelectorAll('[data-rf-value]'))),
            text:body.textContent, label:get('.rf-plot').getAttribute('aria-label'),
            limit:get('[data-rf-result] [data-rf-limit]').dataset.rfLimit,
            command:get('[data-rf-steps] code').textContent,
            roof:path('.rf-roof'),base:path('.rf-base'),guide:path('.rf-guide'),
            knee:coords('.rf-knee',['x','y','width','height']),
            point:coords('.rf-point',['cx','cy','r'])}
        })
    }""", inputs)
    for (n, r, d), row in zip(inputs, data, strict=True):
        model = roofline.square(n, r, *DEVICES[d])
        assert row["limit"] == model["limit"]
        assert all(f"{model[key]:,}" in row["text"] for key in ("work", "bytes"))
        assert f"n = {2*(2*r+1)*model['ridge']:g}。" in row["text"]
        assert row["command"] == (f"python -m turnlab.roofline square --n {n} --reads {r} "
                                  f"--peak {model['peak']:g} --bandwidth {model['bandwidth']:g}")
        values(row["stats"], model, ("intensity", "ridge", "compute_us", "memory_us",
                                     "lower_us", "ceiling_tflops"))
        graph(row, model, d)
    page.reload()
    current(page, ROUTE)
    expect(page.locator("#g-note")).to_have_value(NOTE)
    expect(page.locator("[data-rf-time][aria-pressed=true]")).to_have_attribute("data-rf-time", "3")
    for key, expected in (("n", 768), ("reads", 4), ("device", 3)):
        expect(page.locator(f"[data-rf-field={key}]")).to_have_value(str(expected))
    page.locator("[data-rf-reset]").click()
    for key, expected in (("n", 480), ("reads", 1), ("device", 0)):
        expect(page.locator(f"[data-rf-field={key}]")).to_have_value(str(expected))


def links(page, mobile):
    loc = page.locator
    href = "#ch3-3" if mobile else "#read-ch3-3"
    follow_reference(loc(f'.g-book .j-refs a[href="{href}"]').first, mobile)
    if mobile:
        expect(loc("#ch3-3")).to_be_in_viewport()
        loc('#ch3-3 + .pair a[href="#gemm-roof"]').tap()
    else:
        check_book_section(page, "#ch3-3")
        page.frame_locator("#r-frame").locator(
            '#ch3-3 + .turnlab-links [data-supplement="gemm-roof"]').click()
    current(page, ROUTE)
    follow_reference(loc('.g-book .j-refs a[href="#c17s2"]').first, mobile)
    expect(loc("#c17s2")).to_be_in_viewport()
    loc('#c17 a[href="#gemm-roof"]').first.click()
    current(page, ROUTE)


def sources(page, mobile):
    page.locator(".g-book summary").filter(has_text="核算所有程序").click()
    page.locator(".g-book summary").filter(has_text="实验与编程").click()
    for path, text in SOURCES.items():
        page.locator(f'.g-book [data-g-src="{path}"]').click()
        expect(page.locator("#sheetbody pre" if mobile else "#hits pre")).to_contain_text(text)
        page.locator("#sheetbar button" if mobile else "#close").click()


def trend(page):
    result = page.locator("[data-rf-trend-result]")
    table = result.locator("..").locator("table").first
    rows = table.locator("tbody tr").evaluate_all(
        """rows=>rows.map(r=>Array.from(r.cells,c=>Number(c.textContent.replaceAll(',',''))))""")
    models = [roofline.gemm(n=n) for n in (16, 17)]
    assert rows == [[x["n"], x["once"]["work"], x["once"]["bytes"], x["tiled"]["bytes"]]
                    for x in models]
    for response in ("same", "opposite", "same", "opposite"):
        page.locator(f'[data-rf-trend="{response}"]').click()
        if response == "same":
            expect(result.locator(".j-bad")).to_be_visible()
            expect(result.locator("table")).to_have_count(0)
        else:
            expect(result.locator(".j-good")).to_be_visible()
    expect(result).to_contain_text("分块请求")
    rates = result.locator("tbody tr").evaluate_all(
        "rows=>rows.map(r=>Array.from(r.cells,c=>Number(c.textContent)))")
    assert rates[0][1] < rates[1][1] and rates[0][2] > rates[1][2]
    for row, model in zip(rates, models, strict=True):
        assert row[0] == model["n"]
        for name, rate in zip(("once", "tiled"), row[1:], strict=True):
            near(rate, model[name]["intensity"], name, rel_tol=5e-6)
    page.locator('.g-book .j-refs a[href="#gemm-scale"]').first.click()
    current(page, "gemm-scale")
    go(page, ROUTE)


def kv_examples(page):
    cases = list(product((511, 512, 513), (1, 2, 4, 8)))
    shown = page.locator(".g-book").evaluate("""(root,cases)=>cases.map(([t,kv])=>{
        for(const [key,value] of [['length',t],['kv_heads',kv]]){
            const el=root.querySelector('[data-rf-field='+key+']')
            el.value=value
            el.dispatchEvent(new Event('change'))
        }
        return {
          bytes:Object.fromEntries(Array.from(root.querySelectorAll('[data-rf-bytes]'),
               el=>[el.dataset.rfBytes,Number(el.textContent.replaceAll(',',''))])),
          groups:Array.from(root.querySelectorAll('.rf-groups b'),el=>[+el.textContent,el.style.gridColumn]),
          command:root.querySelector('[data-rf-totals] code').textContent
        }
    })""", cases)
    for (t, kv), row in zip(cases, shown, strict=True):
        x = kv_traffic.account(t, kv_heads=kv)
        assert row["bytes"] == {k:x[k] for k in ("valid_bytes", "allocated_bytes", "kv_requests",
            "query_bytes", "table_requests", "output_bytes", "requests", "once")}
        assert row["groups"] == [[i, "span "+str(8//kv)] for i in range(kv)]
        assert row["command"] == f"python -m turnlab.kv_traffic --length {t} --kv-heads {kv} --check"
    page.reload()
    for key, value in (("length", 513), ("kv_heads", 8)):
        expect(page.locator(f"[data-rf-field={key}]")).to_have_value(str(value))
    page.locator("[data-rf-reset]").click()
    expect(page.locator("[data-rf-field=kv_heads]")).to_have_value("8")


def audit(page):
    go(page, "gemm-run")
    page.locator("[data-g-jump]").click()
    target = page.locator('input[data-file="0"]')
    expect(target).to_be_in_viewport()
    expect(target).to_be_focused()
    data = synthetic(True)
    panel = upload(page, 0, data)
    area = panel.locator(".rf-audit")
    area.locator("summary").click()
    form = area.locator("form")
    output = area.locator("[data-rf-record]")
    method = form.locator("select[name=method]")
    fields = [form.locator(f"input[name={key}]") for key in ("peak", "bandwidth", "traffic")]
    expect(method).to_have_value("shared")
    assert method.locator("option").all_text_contents() == data["methods"]

    def submit(peak, bandwidth, traffic="", *, invalid=False):
        for field, item in zip(fields, [peak, bandwidth, traffic], strict=True):
            field.fill(str(item))
        expect(output).to_be_empty()
        form.locator("button").click()
        if invalid:
            expect(output.locator(".j-bad")).to_be_visible()
            expect(output.locator("[data-rf-basis]")).to_have_count(0)
            return
        name = method.input_value()
        q = int(traffic) if traffic != "" else None
        model = roofline.from_record(data, name, str(peak), str(bandwidth), q)
        expect(output.locator("[data-rf-basis]")).to_have_attribute("data-rf-basis", model["basis"])
        expect(output.locator("[data-rf-limit]")).to_have_attribute("data-rf-limit", model["limit"])
        expect(output.locator("[data-rf-breach]")).to_have_attribute(
            "data-rf-breach", ",".join(model["violations"]))
        values(output.locator("[data-rf-value]").evaluate_all(READ_VALUES), model,
               ("time_us", "intensity", "lower_us", "ceiling_tflops", "observed_tflops", "effective_gbs"))
        expect(output.locator("code")).to_have_text(
            f"python -m turnlab.roofline read summary.json --method {name} --peak {peak} --bandwidth {bandwidth}"
            + (f" --traffic-bytes {q}" if q else ""))

    def change(name):
        method.select_option(name)
        for field in fields:
            expect(field).to_have_value("")
        expect(output).to_be_empty()

    submit(120, 1.5)
    submit(240, 3, 7654321)
    change("register")
    # In this fixture W = 14 858 FLOP and median(register) = 2 ms.
    # Q and Q+1 display the same rounded rate. Only the latter exceeds B.
    submit("0.000007429", 1.5, 3000000000)
    expect(output.locator("[data-rf-limit]")).to_have_attribute("data-rf-limit", "ridge")
    expect(output.locator("[data-rf-breach]")).to_have_attribute("data-rf-breach", "")
    shown = output.locator("[data-rf-value=effective_gbs]").text_content()
    submit("0.000007429", 1.5, 3000000001)
    expect(output.locator("[data-rf-breach]")).to_have_attribute("data-rf-breach", "memory")
    expect(output.locator("[data-rf-value=effective_gbs]")).to_have_text(shown)
    submit("0.000007428", 1.5, 3000000000)
    submit("0.000007428", 1.5, 3000000001)
    change("triton")
    for p, b, q in (("", 1, ""), (0, 1, ""), (120, "1e3", ""),
                    ("0.0000000001", 1, ""), (120, 1, 0), (120, 1, "3.5"),
                    (120, 1, 2**53), ("<em>5</em>", 1, 100)):
        submit(p, b, q, invalid=True)
    submit(120, 1.5, 2**53-1)
    if page.viewport_size["width"] == 320:
        fits(page)
    broken = deepcopy(data)
    del broken["checks"]
    upload(page, 0, broken)
    expect(panel.locator(".j-bad")).to_be_visible()
    expect(area).to_have_count(0)
    expect(upload(page, 0, synthetic()).locator(".rf-audit")).to_have_count(1)
    page.locator('[data-clear="0"]').click()
    expect(panel).to_be_empty()


def fits(page):
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    clipped = page.locator(".rf-options button:visible,.rf-fields label:visible").evaluate_all(
        "xs=>xs.filter(el=>el.scrollWidth>el.clientWidth+1).map(el=>el.textContent)")
    assert not clipped, clipped


def small_tables(page):
    tables = page.locator(".rf-reading:visible .tb")
    expect(tables).to_have_count(9)
    wide = tables.evaluate_all("""xs=>xs.filter(t=>t.scrollWidth>t.clientWidth+1)
        .map(t=>t.querySelector('th').textContent)""")
    assert not wide, wide


def narrow(page):
    page.set_viewport_size(dict(width=320, height=750))
    page.evaluate("""()=>{document.documentElement.style.setProperty('--read','22px')
                     document.documentElement.dataset.theme='dark'}""")
    page.locator("[data-rf-choice='4']").click()
    page.locator("[data-rf-trend=opposite]").click()
    page.locator(".g-book details").evaluate_all("xs=>xs.forEach(el=>el.open=true)")
    page.locator("[data-rf-field=device]").select_option("1")
    expect(page.locator(".rf-plot")).to_be_visible()
    expect(page.locator(".rf-base")).to_have_count(1)
    fits(page)
    small_tables(page)
    assert page.evaluate("getComputedStyle(document.documentElement).colorScheme") == "dark"
    assert page.locator(".rf-roof").evaluate("x=>getComputedStyle(x).stroke") != "none"
    clipped = page.locator(".rf-plot text").evaluate_all("""xs=>xs.filter(x=>{
        const r=x.getBoundingClientRect();return r.left<0||r.right>innerWidth+1
        }).map(x=>x.textContent)""")
    assert not clipped, clipped
    size = page.locator(".rf-plot").bounding_box()
    assert size and size["x"] >= 0 and size["x"] + size["width"] <= 321, size


def exports(page, mobile):
    if not mobile:
        assert NOTE in download(page, "#s-export")
        return
    page.goto(PHONE + "#self")
    backup = json.loads(download(page, "[data-action=backup]"))
    page.locator("#sheetbar button").click()
    assert backup["state"]["journey"]["gemm"]["notes"]["roof"] == NOTE
    assert NOTE in download(page, "[data-action=markdown]")


def check(browser, mobile):
    ctx = browser.new_context(viewport=dict(width=390 if mobile else 1250, height=840),
                              is_mobile=mobile, has_touch=mobile)
    issues = []
    ctx.on("request", lambda req: issues.append(req.url) if req.url.startswith(("http:", "https:")) else None)
    ctx.route("http*://**/*", lambda route: route.abort())
    page = ctx.new_page()
    page.on("pageerror", lambda e: issues.append(str(e)))
    page.set_default_timeout(8000)
    try:
        page.goto(PHONE if mobile else DESK)
        page.locator('#feed a[href="#gemm-read"]' if mobile else ".g-entry").click()
        current(page, "gemm-read")
        go(page, ROUTE)
        introduction(page)
        page.locator("#g-note").fill(NOTE)
        squares(page)
        kv_examples(page)
        trend(page)
        sources(page, mobile)
        links(page, mobile)
        expect(page.locator("#g-note")).to_have_value(NOTE)
        if mobile:
            narrow(page)
        audit(page)
        exports(page, mobile)
        assert not issues, issues
    finally:
        ctx.close()
    print("OK:", "phone" if mobile else "desktop",
          "6 exercises, 3 choices, 4 time checks, 36 roofline plots, 12 KV layouts, links, notes and synthetic records.")


def static_phone(browser):
    page = browser.new_page(java_script_enabled=False, viewport=dict(width=320, height=750))
    page.goto(PHONE)
    page.locator("#gemm-roof").click()
    answers(page.locator(".rf-reading"))
    expect(page.locator(".rf-manual")).to_contain_text("turnlab.roofline")
    expect(page.locator(".rf-manual")).to_contain_text("practice.roof_check")
    fits(page)
    small_tables(page)
    page.close()
    print("OK: static phone roofline lesson, exercises and lab manual.")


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
