"""Check the offline model against all 224 uncached NumPy trajectories in each reader."""
import argparse
import json
from pathlib import Path
import sys

import numpy as np
from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.check_journey import DESK, PHONE, check_book_section, download, follow_reference
from turnlab import checkpoint, page_eval
from turnlab.resume import ATOL, RTOL

CORRECT_NOTE = "位置 13，页长 4，页号 3，偏移 1。"
WRONG_NOTE = "0 × 7 + 7 = 7，但 <b>偏移超界</b>。"


def answers(panel):
    solutions = panel.locator("details").filter(has_text="参考解答")
    expect(solutions).to_have_count(1)
    expect(solutions.locator("li")).to_have_count(6)
    expect(solutions.locator("li").first).to_be_hidden()
    solutions.locator("summary").click()
    expect(solutions.locator("li").last).to_be_visible()
    assert all(text.strip() for text in solutions.locator("li").all_text_contents())


def reading(page):
    text = page.locator("#p-text")
    text.locator(":scope > summary").click()
    expect(text).to_contain_text("迁移练习")
    answers(text)
    text.locator(":scope > summary").click()
    manual = page.locator("#p-manual")
    manual.locator(":scope > summary").click()
    expect(manual).to_contain_text("turnlab.page_eval")
    expect(manual).to_contain_text("practice.greedy_check")
    manual.locator(":scope > summary").click()


def sources(page, mobile):
    files = {
        "turnlab/checkpoint.py": "def load(",
        "turnlab/page_task.py": "def prompt(",
        "turnlab/page_train.py": "def forward(",
        "turnlab/page_eval.py": "def inspect_answer(",
        "turnlab/page_device.py": "def capture(",
        "practice/greedy_starter.py": "def first_diff(",
        "practice/greedy_solution.py": "def first_diff(",
        "practice/greedy_check.py": "def model_check(",
    }
    for file, symbol in files.items():
        page.locator(f'[data-p-src="{file}"]').click()
        expect(page.locator("#sheetbody pre" if mobile else "#hits pre")).to_contain_text(symbol)
        page.locator("#sheetbar button" if mobile else "#close").click()


# Read one block of 32 cases at a time. Move the actual controls and read each
# trace once, after all three choices. No access to the JavaScript model object.
WALK = r"""(root,length)=>{
    const get=s=>root.querySelector(s)
    const select=(selector,n)=>{
        const control=get(selector)
        control.value=String(n)
        control.dispatchEvent(new Event('change',{bubbles:true}))
        if(get(selector).value!==String(n))throw Error(selector+' did not select '+n)
    }
    select('#p-page',length)
    const cases=[]
    for(let i=0;i<32;i++){
        select('#p-pos',i)
        if(get('.p-result').dataset.step!=='0')throw Error('Position change should reset step')
        const steps=[]
        for(let j=0;j<3;j++){
            get('[data-p-step="'+j+'"]').click()
            const {step,tokens,first}=get('.p-result').dataset
            const top=Array.from(root.querySelectorAll('.p-result .p-top [data-token]'),
                el=>[el.dataset.token,el.dataset.logit,el.dataset.prob])
            const seq=Array.from(root.querySelectorAll('.p-seq b'),el=>el.textContent)
            const winner=get('.p-foot strong').textContent
            const active=get('[data-p-step][aria-pressed=true]').dataset.pStep
            steps.push({step,tokens,first,cached:get('.p-cached').textContent.trim(),top,seq,winner,active})
        }
        cases.push({steps,trace:get('.p-result').dataset.trace,split:get('.p-split').textContent})
    }
    return cases
}"""


def label(i):
    return {32: "页长", 33: "位置", 34: "求", 35: "止"}.get(i, str(i) if i < 32 else f"〈{i}〉")


def every_case(page, expected):
    root = page.locator(".p-lab")
    for field, options in (("page", range(2, 9)), ("pos", range(32))):
        values = root.locator(f"#p-{field} option").evaluate_all("xs=>xs.map(x=>x.value)")
        assert values == list(map(str, options)), (field, values)
    traces, top = [], []
    for length in range(2, 9):
        for pos, item in enumerate(root.evaluate(WALK, length)):
            ref = expected[len(traces)]
            tokens = ref[4:, :64].argmax(axis=1).tolist()
            goal = [pos // length, pos % length, 35]
            first = next((str(i) for i in range(3) if tokens[i] != goal[i]), "")
            assert item["split"] == ("留出题" if (pos+3*length) % 7 == 0 else "训练题")
            for i, step in enumerate(item["steps"]):
                top.append(step.pop("top"))
                seq = [label(t) for t in [32, length, 33, pos, 34, *tokens[:i+1]]] + ["？"]*(2-i)
                assert step == dict(step=str(i), active=str(i), tokens=",".join(map(str, tokens)),
                                    first=first, cached=str(i+5), seq=seq, winner=label(tokens[i])), (
                                        length, pos, i, step, tokens, first)
            trace = np.asarray(json.loads(item["trace"]), dtype=np.float64)
            assert trace.shape == (7, 128), (length, pos, trace.shape)
            assert np.isfinite(trace).all(), (length, pos, "nonfinite")
            assert trace[4:, :64].argmax(axis=1).tolist() == tokens, (length, pos)
            traces.append(trace)
    actual = np.stack(traces)
    assert actual.shape == expected.shape == (224, 7, 128)
    np.testing.assert_allclose(actual, expected, atol=ATOL, rtol=RTOL, equal_nan=False)
    # Read the three candidates actually attached to each displayed table. Use
    # the entire vocabulary to compute the denominator, even for a top-3 view.
    top = np.asarray(top, dtype=np.float64)
    assert top.shape == (672, 3, 3) and np.isfinite(top).all()
    logits = expected[:, 4:, :64].astype(np.float64).reshape(-1, 64)
    best = np.argsort(-logits, kind="stable")[:, :3]
    prob = np.exp(logits-logits.max(axis=1, keepdims=True))
    prob /= prob.sum(axis=1, keepdims=True)
    np.testing.assert_array_equal(top[:, :, 0], best)
    for index, values in enumerate((logits, prob), 1):
        np.testing.assert_allclose(top[:, :, index], np.take_along_axis(values, best, axis=1),
                                   rtol=RTOL, atol=ATOL, equal_nan=False)
    differences = np.abs(actual-expected).reshape(-1, 128)
    return float(differences[:, :64].max()), float(differences[:, 64:].max())


def evaluation(page, expected):
    """Check the solved-example shortcuts, score table, legal remainders and clickable test set."""
    loc = page.locator
    for pair in ("4,13", "4,16", "7,7"):
        loc(f'[data-p-choose="{pair}"]').click()
        length, pos = pair.split(",")
        expect(loc("#p-page")).to_have_value(length)
        expect(loc("#p-pos")).to_have_value(pos)
        expect(loc(".p-result")).to_have_attribute("data-step", "0")
    loc(".p-audit summary").click()
    expect(loc(".p-audit")).to_contain_text("等式成立")
    expect(loc(".p-audit")).to_contain_text("超出规定范围")
    loc(".p-all summary").click()
    candidates = loc(".p-scores [data-token]")
    expect(candidates).to_have_count(64)
    for step in (0, 1, 2):
        loc(f'[data-p-step="{step}"]').click()
        data = np.asarray(candidates.evaluate_all(
            "xs=>xs.map(el=>[el.dataset.token,el.dataset.logit,el.dataset.prob])"), dtype=float)
        logits = expected[32*(7-2)+7, 4+step, :64].astype(float)
        order = np.argsort(-logits, kind="stable")
        prob = np.exp(logits-logits.max())
        np.testing.assert_array_equal(data[:, 0], order)
        np.testing.assert_allclose(data[:, 1], logits[order], atol=ATOL, rtol=RTOL)
        np.testing.assert_allclose(data[:, 2], prob[order]/prob.sum(), atol=ATOL, rtol=RTOL)
    loc(".p-all summary").click()
    loc(".p-eval").click()
    expect(loc(".p-test output")).to_contain_text("224 / 224")
    expect(loc(".p-eval")).to_be_enabled()
    cells = loc(".p-totals table tbody tr").evaluate_all(
        "xs=>xs.map(tr=>Array.from(tr.cells,td=>td.textContent.trim()))")
    assert cells == [["训练", "192", "192", "192"], ["留出", "32", "5", "3"]], cells
    cases = loc("[data-p-pos]").evaluate_all("xs=>xs.map(b=>[b.dataset.pPos,b.textContent.trim()])")
    labels = []
    for p in range(2, 9):
        for t in range(32):
            if (t+3*p) % 7:
                continue
            q, r, end = expected[32*(p-2)+t, 4:, :64].argmax(axis=1)
            mark = "✓" if (q, r, end) == (*divmod(t, p), 35) else "!" if r >= p else "×"
            labels.append([f"{p},{t}", f"{t} {mark}"])
    assert cases == labels, cases
    loc('[data-p-pos="5,6"]').click()
    expect(loc("#p-page")).to_have_value("5")
    expect(loc("#p-pos")).to_have_value("6")
    expect(loc(".p-result")).to_have_attribute("data-tokens", "0,6,35")
    expect(loc(".p-result")).to_have_attribute("data-step", "0")
    loc('[data-p-pos="7,7"]').click()
    expect(loc(".p-result")).to_have_attribute("data-tokens", "0,7,35")
    loc(".p-audit summary").click()
    expect(loc(".p-audit")).to_contain_text("超出规定范围")


def select(page, length, pos, step):
    page.locator("#p-page").select_option(str(length))
    expect(page.locator(".p-result")).to_have_attribute("data-step", "0")
    page.locator("#p-pos").select_option(str(pos))
    page.locator(f'[data-p-step="{step}"]').click()
    expect(page.locator(".p-result")).to_have_attribute("data-step", str(step))


def restored(page):
    expect(page.locator(".p-lab")).to_be_visible()
    expect(page.locator("#p-page")).to_have_value("7")
    expect(page.locator("#p-pos")).to_have_value("7")
    expect(page.locator(".p-result")).to_have_attribute("data-step", "2")
    expect(page.locator("#p-note")).to_have_value(WRONG_NOTE)


def notes(page):
    note = page.locator("#p-note")
    select(page, 4, 13, 1)
    note.fill(CORRECT_NOTE)
    select(page, 7, 7, 2)
    expect(note).to_have_value("")
    note.fill(WRONG_NOTE)
    select(page, 4, 7, 0)
    expect(note).to_have_value("")
    select(page, 7, 13, 2)
    expect(note).to_have_value("")
    select(page, 4, 13, 0)
    expect(note).to_have_value(CORRECT_NOTE)
    select(page, 7, 7, 2)
    page.reload()
    restored(page)


def links(page, mobile):
    loc = page.locator
    for target in ("ch6-1", "ch6-3"):
        href = "#" + ("" if mobile else "read-") + target
        follow_reference(loc(f'.p-lab .j-refs a[href="{href}"]').first, mobile)
        if mobile:
            expect(loc("#" + target)).to_be_in_viewport()
            loc(f'#{target} + .pair a[href="#weights"]').tap()
        else:
            check_book_section(page, "#" + target)
            page.frame_locator("#r-frame").locator(
                f'#{target} + .turnlab-links [data-supplement="weights"]').click()
        restored(page)
    follow_reference(loc('.p-lab .j-refs a[href="#c05s2"]').first, mobile)
    expect(loc("#c05s2")).to_be_in_viewport()
    loc('#c05 a[href="#weights"]').first.click()
    restored(page)


def narrow(page):
    page.set_viewport_size(dict(width=320, height=750))
    page.evaluate("""()=>{document.documentElement.style.setProperty('--read','22px')
                     document.documentElement.dataset.theme='dark'}""")
    page.locator(".p-eval").click()
    expect(page.locator(".p-test output")).to_contain_text("224 / 224")
    page.locator(".p-lab details").evaluate_all("xs=>xs.forEach(x=>x.open=true)")
    for length, pos in [(2, 31), (4, 13), (7, 7), (8, 18)]:
        for step in range(3):
            select(page, length, pos, step)
            page.locator(".p-all,.p-audit").evaluate_all("xs=>xs.forEach(x=>x.open=true)")
            assert page.evaluate("document.documentElement.scrollWidth<=320"), (length, pos, step)
            clipped = page.locator(".p-lab button:visible,.p-result,.p-lab select").evaluate_all(
                "xs=>xs.filter(x=>x.scrollWidth>x.clientWidth+1).map(x=>x.textContent.slice(0,80))")
            assert not clipped, (length, pos, step, clipped)


def exports(page, mobile):
    if mobile:
        page.goto(PHONE + "#self")
        backup = json.loads(download(page, "[data-action=backup]"))
        page.locator("#sheetbar button").click()
        notes = backup["state"]["journey"]["weights"]["notes"]
        assert notes == {"4-13": CORRECT_NOTE, "7-7": WRONG_NOTE}
        text = download(page, "[data-action=markdown]")
    else:
        text = download(page, "#s-export")
    assert CORRECT_NOTE in text and WRONG_NOTE in text and "从词元编号到模型输出" in text


def check(browser, mobile, expected):
    ctx = browser.new_context(viewport=dict(width=390 if mobile else 1360, height=840),
                              is_mobile=mobile, has_touch=mobile)
    issues = []
    ctx.on("request", lambda req: issues.append(req.url) if req.url.startswith(("http:", "https:")) else None)
    ctx.route("http*://**/*", lambda route: route.abort())
    page = ctx.new_page()
    page.on("pageerror", lambda exc: issues.append(str(exc)))
    page.set_default_timeout(8000)
    try:
        page.goto(PHONE if mobile else DESK)
        page.locator('#feed a[href="#weights"]' if mobile else 'a[href="#weights"]:visible').first.click()
        expect(page.locator(".p-lab")).to_be_visible()
        expect(page.locator("#p-page")).to_have_value("4")
        expect(page.locator("#p-pos")).to_have_value("13")
        expect(page.locator(".p-result")).to_have_attribute("data-step", "0")
        reading(page)
        sources(page, mobile)
        logits, kv = every_case(page, expected)
        evaluation(page, expected)
        notes(page)
        links(page, mobile)
        if mobile:
            narrow(page)
        exports(page, mobile)
        assert not issues, issues
    finally:
        ctx.close()
    print("OK:", "phone" if mobile else "desktop",
          "224 questions, 672 choices, 200704 values, 2016 candidates, 8 sources, 3 references and notes.",
          f"Max abs logits {logits:.6g}, K/V {kv:.6g}.")


def static_phone(browser):
    page = browser.new_page(java_script_enabled=False, viewport=dict(width=320, height=750))
    try:
        page.goto(PHONE)
        page.locator("summary#weights").click()
        panel = page.locator("details:has(> summary#weights)")
        answers(panel)
        expect(panel).to_contain_text("turnlab.page_eval")
        expect(panel).to_contain_text("practice.greedy_check")
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    finally:
        page.close()
    print("OK: static phone lesson, exercises and model manual.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--channel")
    parser.add_argument("--webkit", action="store_true")
    args = parser.parse_args()
    questions = [(p, t) for p in range(2, 9) for t in range(32)]
    expected = page_eval.reference(checkpoint.load(), questions)
    with sync_playwright() as pw:
        browser = pw.webkit.launch() if args.webkit else pw.chromium.launch(channel=args.channel)
        try:
            for phone in (False, True):
                check(browser, phone, expected)
            static_phone(browser)
        finally:
            browser.close()
