"""Optional phone book audit. Run with Playwright and a local Chrome or Chromium."""
import argparse
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[1]
BOOK = [f"ch{i}" for i in range(1, 28)]
LABS = [f"c{i:02}" for i in range(19)]
WIDTH = 320


def check_ids(page):
    duplicates = page.evaluate("""() => {
        const ids = new Set(), duplicates = new Set()
        for (const el of document.querySelectorAll('[id]')) {
            if (ids.has(el.id)) duplicates.add(el.id)
            ids.add(el.id)
        }
        return [...duplicates]
    }""")
    assert not duplicates, (page.url, "repeated IDs", duplicates)


def check_width(page):
    width = page.evaluate("document.documentElement.scrollWidth")
    assert width <= WIDTH, (page.url, f"document is {width}px wide at {WIDTH}px")


def check_static(page, url):
    page.goto(url)
    check_ids(page)
    units = page.locator("#content .chapter")
    counts = units.evaluate_all("""units => Object.fromEntries(
        units.map(unit => [unit.id, unit.querySelectorAll('details.quiz').length])
    )""")
    assert sorted(counts) == sorted(BOOK + LABS), sorted(counts)
    assert units.locator(".ed-think details").count() == len(BOOK)
    assert units.locator(".ed-start").count() == len(BOOK)
    assert units.locator(".ed-fig").count() == 6
    expect(page.locator("#content .chapter:visible")).to_have_count(46)
    assert sum(counts[k] for k in BOOK) == 123, counts
    assert sum(counts[k] for k in LABS) == 94, counts
    invalid = units.locator("details.quiz").evaluate_all("""quizzes => quizzes.filter(q => {
        const answer = q.querySelector('.ans')?.cloneNode(true)
        if (!q.id || !q.querySelector('summary .qname')?.textContent.trim()
                || !answer || !q.querySelector('.act')) return true
        answer.querySelectorAll('.act').forEach(el => el.remove())
        return !answer.textContent.trim()
    }).map(q => q.id || q.outerHTML.slice(0, 70))""")
    assert not invalid, ("empty prompt, answer or missing grading controls", invalid)
    expect(units.locator(".lab")).to_have_count(27)
    for key in (BOOK[0], LABS[0]):
        quiz = page.locator(f"#{key} details.quiz").first
        tip = quiz.locator("..").locator(".ed-hint")
        tip.locator("summary").tap()
        expect(tip.locator("div")).to_be_visible()
        expect(quiz.locator(".ans")).to_be_hidden()
        quiz.locator("summary").tap()
        expect(quiz.locator(".ans")).to_be_visible()
        check_width(page)
    print("OK: reading without JavaScript, 46 chapters, 123 + 94 complete exercises.")


def check_enhanced(page, url):
    for target in ("ch7-3", "c17"):
        page.goto(f"{url}#{target}")
        expect(page.locator(f"#{target}")).to_be_in_viewport()
        expect(page.locator("#content .chapter:visible")).to_have_count(1)
    page.goto(url+"#figs")
    expect(page.locator('#feed a[href^="#lab-"]')).to_have_count(27)
    expect(page.locator('#feed a[href="#lab-batch"]')).to_contain_text("静态批处理")
    figures = 0
    for key in BOOK + LABS:
        page.goto(f"{url}#{key}")
        chapter = page.locator(f"#content .chapter#{key}")
        expect(chapter).to_be_visible()
        expect(page.locator("#content .chapter:visible")).to_have_count(1)
        for figure in chapter.locator(".lab").all():
            expect(figure.locator("svg.scene")).to_be_visible()
            step = figure.locator(".playbar input")
            before = int(step.input_value())
            figure.locator(".playbar button.next").tap()
            expect(step).to_have_value(str(before + 1))
            figures += 1
        check_width(page)
        check_ids(page)
    assert figures == 27, ("figures checked", figures)
    print(f"OK: direct anchors, 46 individual chapters at {WIDTH}px, 27 interactive diagrams.")


def verify(browser, guide):
    for enabled, check in ((False, check_static), (True, check_enhanced)):
        context = browser.new_context(java_script_enabled=enabled, is_mobile=True,
                                      has_touch=True, viewport=dict(width=WIDTH, height=700))
        errors, requests = [], []
        try:
            # Record and prevent any automatic network access, including on file://.
            context.on("request", lambda req: requests.append(req.url)
                       if req.url.startswith(("https:", "http:")) else None)
            context.route("http*://**/*", lambda route: route.abort())
            page = context.new_page()
            page.set_default_timeout(8000)
            page.on("pageerror", lambda err: errors.append(str(err)))
            check(page, guide.as_uri())
            assert not errors, errors
            assert not requests, requests
        finally:
            context.close()
    print("OK: no script errors or external HTTP requests.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--channel", help="e.g. chrome to use an installed Google Chrome")
    parser.add_argument("--webkit", action="store_true")
    parser.add_argument("--guide", type=Path, default=ROOT.parent / "TurnLab_手机学习版.html")
    args = parser.parse_args()
    with sync_playwright() as pw:
        browser = pw.webkit.launch() if args.webkit else pw.chromium.launch(channel=args.channel, headless=True)
        try:
            verify(browser, args.guide.resolve(strict=True))
        finally:
            browser.close()
