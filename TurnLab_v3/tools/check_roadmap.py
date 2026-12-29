"""Browser regression for the shared 12-week plan. Run after make guide."""
import argparse
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]


def verify(page, url, phone):
    errors = []
    page.set_default_timeout(5000)
    page.on("pageerror", lambda error: errors.append(str(error)))
    if url.startswith("file:"):
        page.on("request", lambda request: errors.append(request.url)
                if request.url.startswith(("https:", "http:")) else None)
    page.goto(url)
    loc = page.locator
    home = "#feed" if phone else "#s-lab"
    loc(home + ' a[href="#roadmap"]').first.click()
    expect(loc(".rm-stage")).to_have_count(6)
    expect(loc(".rm-classes a")).to_have_count(20)  # revisit lesson 09 once
    first = loc('.rm-task input').first
    first.check()
    loc('[data-mode=gpu]').click()
    expect(first).not_to_be_checked()
    expect(loc(".rm-task p").first).to_contain_text("真实服务")
    page.reload()
    expect(loc('[data-mode=gpu]')).to_have_attribute("aria-pressed", "true")
    loc('[data-mode=local]').click()
    expect(first).to_be_checked()
    expect(loc(".rm-switch b")).to_contain_text("1 / 6")
    loc('.rm-title a').click()
    expect(loc(".rm-chart")).to_have_count(1)
    expect(loc(".rm-chart strong")).to_have_text(["42.64", "129.11", "117.57"])
    loc('[data-pick=repeat]').click()
    expect(loc('.rm-decision')).to_contain_text('证据还不够')
    loc('[data-pick=reset]').click()
    loc('[data-pick=lower]').click()
    expect(loc(".rm-chart").last.locator("strong")).to_have_text(["41.38", "36.68", "119.09"])
    loc('[data-pick=B]').click()
    expect(loc('.rm-decision')).to_contain_text('再看单请求')
    loc('[data-pick=reset]').click()
    loc('[data-pick=lower]').click()
    loc('[data-pick=A]').click()
    expect(loc('.rm-decision')).to_contain_text('判断正确')
    loc('.rm-links a[href="#c00"]').click()
    expect(loc('#c00 h1')).to_be_in_viewport()
    loc('#c00 a[href="#c03"]').last.click()
    expect(loc('#c03 h1')).to_be_in_viewport()
    loc('#c03 a[href="#roadmap"]').first.click()
    loc('.rm nav a[href="#project"]').click()
    loc('.rm-cost summary').click()
    expect(loc('.rm-cost strong')).to_contain_text('固定规则少损失 1 分')
    loc('.rm-cost input').first.fill("3")
    expect(loc('.rm-cost strong')).to_contain_text('总损失相同')
    loc('.rm-cost input').last.fill("1")
    expect(loc('.rm-cost strong')).to_contain_text('按需规则少损失 1 分')
    loc('.rm-contents button').last.click()
    expect(loc('.rm-manual h2').last).to_be_in_viewport()
    loc('.rm nav a[href="#extensions"]').click()
    expect(loc('.rm-manual')).to_contain_text("extensions_lab")
    expect(loc('.rm-manual .rm-links a')).to_have_count(4)
    for route in ("extensions", "project", "diagnose", "roadmap"):
        loc(f'.rm nav a[href="#{route}"]').click()
        expect(loc('.rm nav [aria-current]')).to_have_attribute("href", "#" + route)
        for width in ([320, 390, 600] if phone else [900, 1366]):
            page.set_viewport_size(dict(width=width, height=860))
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), (route, width)
    assert not errors, errors
    print("OK", "mobile" if phone else "desktop", "plan, dual progress, replay, navigation, costs, chapters and responsive layout")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--channel", help="chrome to use an installed Chrome")
    parser.add_argument("--site", help="base URL of the deployed site")
    args = parser.parse_args()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=args.channel)
        for phone, file in [(False, ROOT / "TurnLab_v3_实验课.html"), (True, ROOT.parent / "TurnLab_手机学习版.html")]:
            url = args.site.rstrip("/") + ("/mobile/" if phone else "/desktop/") if args.site else file.as_uri()
            verify(browser.new_page(viewport=dict(width=390 if phone else 1366, height=860)), url, phone)
        browser.close()
