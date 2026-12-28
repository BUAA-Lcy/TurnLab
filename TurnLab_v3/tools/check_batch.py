"""Check both offline continuous batching lessons against the Python scheduler."""
import argparse
import json
from pathlib import Path
import sys

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.check_journey import DESK, PHONE, check_book_section, download, follow_reference
from turnlab import batching

CASES = ("mixed", "equal", "chunk", "small", "solo", "agent", "tight", "fork", "cancel")
NOTE = "空出席位时，仍需核对预算与可用页数。<b>预留和占用</b>"
OTHER = "连续批处理只改变席位补入的时机。"
PHASE = {"prefill": "预填充", "decode": "解码"}


def current(page):
    expect(page.locator(".b-lab")).to_be_visible()
    expect(page.locator(".b-lab .b-run")).to_have_count(2)
    expect(page.locator("#b-case")).to_be_visible()


def answers(panel):
    key = panel.locator("details").filter(has_text="参考解答")
    expect(key).to_have_count(1)
    expect(key.locator("li")).to_have_count(6)
    expect(key.locator("li").last).to_be_hidden()
    key.locator("summary").click()
    expect(key.locator("li").last).to_be_visible()
    assert all(s.strip() for s in key.locator("li").all_text_contents())


def reading(page):
    text = page.locator("#b-text")
    text.locator(":scope > summary").click()
    expect(text).to_contain_text("迁移练习")
    answers(text)
    text.locator(":scope > summary").click()
    manual = page.locator("#b-manual")
    manual.locator(":scope > summary").click()
    expect(manual).to_contain_text("turnlab.batching")
    expect(manual).to_contain_text("practice.batch_check")
    manual.locator(":scope > summary").click()


def sources(page, mobile):
    files = {
        "turnlab/batching.py": "class _Engine", "turnlab/page_pool.py": "class PagePool",
        "turnlab/batch_model.py": "class BatchModel", "practice/batch_starter.py": "def plan(",
        "practice/batch_check.py": "--solution", "practice/batch_solution.py": "def plan(",
    }
    for path, expected in files.items():
        page.locator(f'[data-b-src="{path}"]').click()
        expect(page.locator("#sheetbody pre" if mobile else "#hits pre")).to_contain_text(expected)
        page.locator("#sheetbar button" if mobile else "#close").click()


# Travel forward with the step button, then jump back with the range control.
# Numbers are read from visible fields, never from an embedded copy of the data.
WALK = r"""(root,length)=>{
  const get=s=>root.querySelector(s)
  const read=()=>({
    step:Number(get('#b-step').value),label:get('.b-buttons output').textContent,
    prev:get('.b-prev').disabled,next:get('.b-next').disabled,
    runs:Array.from(root.querySelectorAll('.b-run'),r=>{
      const text=key=>Array.from(r.querySelectorAll('.b-'+key),x=>x.textContent.trim()).join(' ')
      const chart=Array.from(r.querySelectorAll('.b-line'),line=>
        Array.from(line.querySelectorAll('span'),x=>[x.textContent,x.title,x.className.trim()]))
      return {end:text('end'),rows:text('rows'),used:text('used'),work:text('work'),chart,
              time:text('time'),budget:text('budget'),share:text('share'),tables:text('tables'),
              events:text('events'),done:r.textContent.includes('已结束')}
    })
  })
  const frames=[]
  for(let i=0;i<length;i++){
    if(i)get('.b-next').click()
    frames.push(read())
  }
  for(let i=length-1;i>=0;i--){
    const pos=get('#b-step')
    pos.value=i
    pos.dispatchEvent(new Event('input',{bubbles:true}))
    if(JSON.stringify(read())!==JSON.stringify(frames[i]))
      throw Error('Slider disagrees with next button at '+get('#b-case').value+' '+i)
  }
  return frames
}"""


def chart(run, step, width):
    """Expand a waiting frame to all its time units. Both columns use the same time axis."""
    lines = [[] for _ in range(1 + run["config"]["slots"])]
    frames = {t: (i, f) for i, f in enumerate(run["frames"]) for t in range(f["start"], f["end"])}
    for t in range(width):
        index, frame = frames.get(t, (None, None))
        highlight = "b-focus" if index == step else ""
        lines[0].append([str(t+1), "", highlight])
        for i, line in enumerate(lines[1:]):
            name = frame["slots"][i] if frame else None
            label, color = ("空席" if frame else "全部结束"), ""
            if name:
                work = {w["name"]: w for w in frame["work"]}
                if name in work:
                    w = work[name]
                    label = f"{name} {PHASE[w['phase']]} {w['n']}"
                    color = "b-dec" if w["phase"] == "decode" else "b-pre"
                else:
                    label, color = name + " 等待预算", "b-hold"
            line.append([name or ("·" if frame else ""), label, (color+" "+highlight).strip()])
    return lines


def verify_run(run, step, width, card, context):
    assert card["end"] == str(run["end"]), (context, card, run["end"])
    assert card["rows"] == str(run["rows"]), (context, card, run["rows"])
    assert card["chart"] == chart(run, step, width), (context, card["chart"])
    if step >= len(run["frames"]):
        assert card["done"] and not card["work"] and not card["used"], (context, card)
        return
    frame = run["frames"][step]
    work = [f"{w['name']} {PHASE[w['phase']]} {w['n']}" + (" ↑" if w["emit"] else "")
            for w in frame["work"]]
    budget = "".join(w["name"]*w["n"] for w in frame["work"])
    expected = {
        "time": f"时刻 {frame['start']} 至 {frame['end']}　" + ("计算" if work else "等待工具"),
        "work": "　".join(work) or "无计算",
        "budget": budget.ljust(run["config"]["budget"], "·"),
        "used": str(frame["used"]),
        "tables": "　".join(f"{n} {t}" for n, t in frame["tables"].items()) or "页表为空",
        "share": "、".join(f"第 {i} 页有 {n} 个引用" for i, n in enumerate(frame["refs"]) if n > 1),
        "events": "".join(head+"　"+"，".join(lines) for head, lines in
                          (("轮初", frame["events"]), ("轮末", frame["after"])) if lines),
    }
    for key, value in expected.items():
        assert card[key] == value, (context, key, card[key], value)


def calls(page, runs):
    tables = page.locator(".b-calls table").evaluate_all(
        "xs=>xs.map(t=>Array.from(t.tBodies[0].rows,r=>Array.from(r.cells,td=>td.textContent)))")
    for run, actual in zip(runs, tables, strict=True):
        expected = []
        for c in run["calls"]:
            label = c["name"] + (" ②" if c["turn"] == 2 else "") + ("（取消）" if c["cancel"] is not None else "")
            expected.append([label, "、".join(map(str, c["emits"])) or "无",
                             *("—" if c[k] is None else str(c[k]) for k in ("ttft", "max_gap"))])
        assert actual == expected, (actual, expected)


def answer(name, runs):
    left, right = runs
    def call(run, request, turn=1):
        return next(c for c in run["calls"] if c["name"] == request and c["turn"] == turn)

    if name == "mixed":
        return call(right, "C")["admit"] + 1
    if name == "equal":
        return left["end"] - right["end"]
    if name == "chunk":
        return call(left, "A")["max_gap"]
    if name == "small":
        return call(left, "B")["ttft"]
    if name == "solo":
        return sum(w["n"] for f in right["frames"] for w in f["work"]
                   if w["turn"] == 2 and w["phase"] == "prefill")
    if name == "agent":
        c = call(right, "A", 2)
        return c["admit"] - c["ready"]
    if name == "tight":
        return right["frames"][call(right, "C")["admit"]]["reserved"]
    if name == "fork":
        return right["frames"][1]["used"]
    if name == "cancel":
        return right["frames"][2]["refs"][0]
    raise ValueError(name)


def quiz(page, correct):
    field = page.locator("#b-answer")
    status = page.locator(".b-lab form [role=status]")
    expect(field).to_have_value("")
    expect(status).to_have_text("")
    expect(page.locator(".b-answer")).to_be_hidden()
    for text, message in (("-1", "非负整数"), (str(correct+1), "再想"), (str(correct), "正确")):
        field.fill(text)
        field.press("Enter")
        expect(status).to_contain_text(message)
    page.locator(".b-lab details:has(.b-answer)>summary").click()
    expect(page.locator(".b-answer")).to_be_visible()
    assert page.locator(".b-answer").text_content().strip()


def every_case(page):
    select = page.locator("#b-case")
    values = select.locator("option").evaluate_all("xs=>xs.map(x=>x.value)")
    assert values == list(CASES), values
    examples = batching.material()
    frames = steps = 0
    for name in CASES:
        runs = examples[name]
        assert len(runs) == 2
        length = max(len(run["frames"]) for run in runs)
        width = max(run["end"] for run in runs)
        select.select_option(name)
        slider = page.locator("#b-step")
        expect(slider).to_have_value("0")
        expect(slider).to_have_attribute("min", "0")
        expect(slider).to_have_attribute("max", str(length-1))
        calls(page, runs)
        quiz(page, answer(name, runs))
        rendered = page.locator(".b-lab").evaluate(WALK, length)
        for step, pair in enumerate(rendered):
            assert pair["step"] == step, (name, step, pair["step"])
            assert pair["label"] == f"{step+1} / {length}"
            assert pair["prev"] == (step == 0) and pair["next"] == (step == length-1), (name, step)
            for side, (run, card) in enumerate(zip(runs, pair["runs"], strict=True)):
                verify_run(run, step, width, card, (name, step, side))
                frames += step < len(run["frames"])
            steps += 1
    return steps, frames


def controls(page):
    loc = page.locator
    loc("#b-case").select_option("mixed")
    loc(".b-next").click()
    expect(loc("#b-step")).to_have_value("1")
    loc(".b-prev").click()
    expect(loc("#b-step")).to_have_value("0")
    loc("#b-step").press("End")
    expect(loc(".b-next")).to_be_disabled()
    loc(".b-reset").click()
    expect(loc("#b-step")).to_have_value("0")
    loc("#b-note").fill(OTHER)
    loc(".b-next").click()
    loc("#b-case").select_option("fork")
    expect(loc("#b-step")).to_have_value("0")
    expect(loc("#b-note")).to_have_value("")
    loc(".b-next").click()
    loc("#b-note").fill(NOTE)


def restored(page):
    current(page)
    expect(page.locator("#b-case")).to_have_value("fork")
    expect(page.locator("#b-step")).to_have_value("1")
    expect(page.locator("#b-note")).to_have_value(NOTE)


def links(page, mobile):
    loc = page.locator
    for target in ("ch8-2", "ch8-3"):
        href = "#" + ("" if mobile else "read-") + target
        follow_reference(loc(f'.b-lab .j-refs a[href="{href}"]').first, mobile)
        if mobile:
            expect(loc("#" + target)).to_be_in_viewport()
            loc(f'#{target} + .pair a[href="#batch"]').tap()
        else:
            check_book_section(page, "#" + target)
            page.frame_locator("#r-frame").locator(
                f'#{target} + .turnlab-links [data-supplement="batch"]').click()
        restored(page)
    for target in ("c06s1", "c09s1"):
        follow_reference(loc(f'.b-lab .j-refs a[href="#{target}"]').first, mobile)
        expect(loc("#" + target)).to_be_in_viewport()
        loc(f'#{target[:3]} a[href="#batch"]').first.click()
        restored(page)


def narrow(page):
    page.set_viewport_size(dict(width=320, height=750))
    page.evaluate("""()=>{document.documentElement.style.setProperty('--read','22px')
                     document.documentElement.dataset.theme='dark'}""")
    page.locator(".b-lab details").evaluate_all("xs=>xs.forEach(x=>x.open=true)")
    for name in CASES:
        page.locator("#b-case").select_option(name)
        # Check every event, including the long admission and cancellation messages.
        issues = page.locator(".b-lab").evaluate("""root=>{
            const bar=root.querySelector('#b-step'),issues=[]
            for(let i=0;i<=Number(bar.max);i++) {
                bar.value=i
                bar.dispatchEvent(new Event('input',{bubbles:true}))
                if(document.documentElement.scrollWidth>innerWidth)issues.push([i,'document'])
                for(const el of root.querySelectorAll('button,.b-run,.b-line span')){
                    if(el.scrollWidth>el.clientWidth+1)
                        issues.push([i,el.className,el.clientWidth,el.scrollWidth,el.textContent.slice(0,80)])
                }
                const [a,b]=Array.from(root.querySelectorAll('.b-run'),el=>el.getBoundingClientRect())
                if(a.bottom>b.top+1)issues.push([i,'overlapping columns'])
            }
            return issues
        }""")
        assert not issues, (name, issues)


def notes(page, mobile):
    if mobile:
        page.goto(PHONE + "#self")
        backup = json.loads(download(page, "[data-action=backup]"))
        page.locator("#sheetbar button").click()
        assert backup["state"]["journey"]["batch"]["notes"] == {"mixed": OTHER, "fork": NOTE}
        text = download(page, "[data-action=markdown]")
    else:
        text = download(page, "#s-export")
    assert NOTE in text and OTHER in text and "从一批请求到每一轮计算" in text


def check(browser, mobile):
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
        page.locator('#feed a[href="#batch"]' if mobile else '.j-entry[href="#batch"]').click()
        current(page)
        reading(page)
        sources(page, mobile)
        steps, frames = every_case(page)
        controls(page)
        page.reload()
        restored(page)
        links(page, mobile)
        if mobile:
            narrow(page)
        notes(page, mobile)
        assert not issues, issues
    finally:
        ctx.close()
    print("OK:", "phone" if mobile else "desktop",
          f"{len(CASES)} cases and quizzes, {steps} comparisons, {frames} frames, 6 sources, 4 references and notes.")


def static_phone(browser):
    page = browser.new_page(java_script_enabled=False, viewport=dict(width=320, height=750))
    try:
        page.goto(PHONE)
        page.locator("summary#batch").click()
        panel = page.locator("details:has(> summary#batch)")
        answers(panel)
        expect(panel).to_contain_text("turnlab.batching")
        expect(panel).to_contain_text("practice.batch_check")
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
